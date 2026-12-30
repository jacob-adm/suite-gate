"""suite-gate gate: the trust-path check reports only the paths REF adds to the merge base."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from suite_gate import gate
from tests.test_mcp import PINNED, installed

# A pull request title in a run: line under pull_request_target reaches the secret.
GREET = """on: pull_request_target
jobs:
  greet:
    runs-on: ubuntu-latest
    steps:
      - name: Greet
        run: echo "${{ github.event.pull_request.title }}"
        env:
          TOKEN: ${{ secrets.%s }}
"""

# A pull request's code runs in a job that saves a cache, and the release job restores it.
CACHE = """      - uses: actions/cache@v4
        with:
          path: node_modules
          key: deps
"""
SAVES = """on: pull_request_target
permissions: {}
jobs:
  size:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha }}
""" + CACHE + """      - run: npm install && npm run build
"""
RESTORES = """on:
  push:
    branches: [main]
permissions: {}
jobs:
  release:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
""" + CACHE + """      - run: ./release.sh
        env:
          TOKEN: ${{ secrets.RELEASE_TOKEN }}
"""

# A workflow hands a secret to an action of the repository, whose step runs TEXT.
CALLS = """on: pull_request_target
permissions: {}
jobs:
  j:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: %s
        with:
          token: ${{ secrets.BOT_TOKEN }}
"""
ACTION = """name: greet
description: d
inputs:
  token:
    description: t
runs:
  using: composite
  steps:
    - run: echo "%s"
      shell: bash
      env:
        TOKEN: ${{ inputs.token }}
"""


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"] + list(args),
                   cwd=repo, env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@unittest.skipUnless(installed().get("trust-path") == PINNED["trust-path"],
                     "needs trust-path from requirements-tools.txt")
class NewPathsTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        git(self.repo, "init", "-q", "-b", "main")
        self.commit("main", {".github/workflows/greet.yml": GREET % "OLD"})

    def commit(self, branch, files):
        if branch != "main":
            git(self.repo, "checkout", "-q", "-b", branch, "main")
        for path, text in files.items():
            full = os.path.join(self.repo, *path.split("/"))
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(text)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", branch)
        git(self.repo, "checkout", "-q", "main")

    def trust(self, ref, rules=None):
        result = gate.gate(self.repo, "main", ref, rules)
        return [c for c in result["checks"] if c["tool"] == "trust-path"][0], result

    def test_path_already_on_the_base_is_not_reported(self):
        self.commit("edit", {".github/workflows/greet.yml": GREET % "OLD" + "# edited\n"})
        check, _ = self.trust("edit")
        self.assertEqual((check["status"], check["result"]["findings"], check["result"]["exit"]),
                         ("ran", [], 0))

    def test_path_the_branch_adds_is_reported(self):
        self.commit("add", {".github/workflows/other.yml": GREET % "NEW"})
        check, result = self.trust("add")
        found = check["result"]["findings"]
        self.assertEqual(sorted(f["record"]["sink"] for f in found),
                         ["permissions:default", "secrets.NEW"])
        self.assertEqual(set(f["record"]["workflow"] for f in found), {".github/workflows/other.yml"})
        self.assertEqual(check["result"]["exit"], 1)
        self.assertEqual(result["verdict"], "fail")

    def rules(self, **keys):
        """A rules file outside the repository, with KEYS added to the trust-path check."""
        with open(gate.DEFAULT_RULES) as f:
            rules = json.load(f)
        for check in rules["checks"]:
            if check["tool"] == "trust-path":
                check.update(keys)
        handle, path = tempfile.mkstemp(suffix=".json")
        self.addCleanup(os.remove, path)
        with os.fdopen(handle, "w") as f:
            json.dump(rules, f)
        return path

    def test_cache_route_is_reported_only_with_cache_mode_default_write(self):
        self.commit("cache", {".github/workflows/size.yml": SAVES,
                              ".github/workflows/release.yml": RESTORES})

        def sinks(rules):
            check, _ = self.trust("cache", rules)
            self.assertEqual(check["status"], "ran")
            return [f["record"]["sink"] for f in check["result"]["findings"]
                    if ">cache:" in f["record"]["source"]]
        self.assertIn("secrets.RELEASE_TOKEN", sinks(self.rules(cache_mode_default="write")))
        self.assertEqual(sinks(self.rules(cache_mode_default="read")), [])
        self.assertEqual(sinks(None), [])

    def test_cache_route_already_on_the_base_is_not_reported(self):
        self.commit("main", {".github/workflows/size.yml": SAVES,
                             ".github/workflows/release.yml": RESTORES})
        self.commit("edit", {".github/workflows/size.yml": SAVES + "# edited\n"})
        check, _ = self.trust("edit", self.rules(cache_mode_default="write"))
        self.assertEqual((check["status"], check["result"]["findings"]), ("ran", []))

    def test_path_added_in_an_action_alone_is_reported(self):
        action = ".github/actions/greet/action.yml"
        self.commit("main", {".github/workflows/call.yml": CALLS % "./.github/actions/greet",
                             action: ACTION % "hello"})
        self.commit("title", {action: ACTION % "${{ github.event.pull_request.title }}"})
        check, _ = self.trust("title")
        self.assertEqual((check["status"], check["reason"]), ("ran", "changed: " + action))
        self.assertEqual([f["record"]["sink"] for f in check["result"]["findings"]],
                         ["secrets.BOT_TOKEN"])

    def test_an_action_that_cannot_be_fetched_is_an_error(self):
        """Every request goes to a proxy that is not there, so nothing leaves this machine."""
        self.commit("call", {".github/workflows/call.yml": CALLS % "example/greet@v1"})
        dead = "http://127.0.0.1:9"
        with mock.patch.dict(os.environ, {"https_proxy": dead, "HTTPS_PROXY": dead,
                                          "no_proxy": "", "NO_PROXY": ""}):
            check, result = self.trust("call", self.rules(fetch_actions=True))
            self.assertEqual(check["result"]["exit"], 2)
            self.assertIn("example/greet@v1", json.dumps(check["result"]["errors"]))
            self.assertNotIn(result["verdict"], ("pass", "warn"))
            check, _ = self.trust("call")
            self.assertEqual(check["result"]["errors"], [])

    def test_a_new_version_of_a_called_action_adds_no_path(self):
        """trust-path's record names the unnamed checkout step by its action and version."""
        text = SAVES.replace("permissions: {}", "permissions:\n  contents: write")
        size = ".github/workflows/size.yml"
        self.commit("main", {".github/workflows/greet.yml": "on: push\njobs: {}\n"})
        self.commit("add", {size: text})
        check, _ = self.trust("add")
        self.assertIn("actions/checkout@v4",
                      [f["record"]["step"] for f in check["result"]["findings"]])
        self.commit("main", {size: text})
        self.commit("bump", {size: text.replace("actions/checkout@v4", "actions/checkout@v5")})
        check, _ = self.trust("bump")
        self.assertEqual((check["status"], check["result"]["findings"]), ("ran", []))
