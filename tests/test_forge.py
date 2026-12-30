"""--forge, cache_mode_default and fetch_actions: trust-path runs with Gitea's or Forgejo's rules, and the built-in rules
run it when their workflow directories change. A recording runner stands in for
the tools, so no audit tool needs to be installed."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from suite_gate import gate, mcp


class RecordingRunner(object):
    """Records each tool call and answers with an empty audit result."""

    def __init__(self):
        self.calls = []

    def exe(self, tool, command):
        return command

    def run(self, argv, stdin=b"", cwd=None):
        self.calls.append(argv)
        return 0, b"", b""

    def audit(self, tool, argv, stdin=b"", cwd=None):
        self.calls.append(argv)
        return {"format": "audit-result/1", "tool": {"name": tool, "version": "0"},
                "target": {"kind": "repository", "name": "r"}, "exit": 0, "findings": [],
                "errors": []}

    def trust_path(self):
        return [c for c in self.calls if c[0] == "trust-path"]


def git_out(repo, *args):
    return subprocess.run(["git"] + list(args), cwd=repo, check=True, stdout=subprocess.PIPE,
                          universal_newlines=True).stdout.strip()


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"] + list(args),
                   cwd=repo, env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class ForgeTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        git(self.repo, "init", "-q", "-b", "main")
        with open(os.path.join(self.repo, "README.md"), "w") as f:
            f.write("r\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "init")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def branch_changing(self, name, path):
        git(self.repo, "checkout", "-q", "-b", name, "main")
        full = os.path.join(self.repo, *path.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write("on: push\njobs:\n  j:\n    runs-on: x\n    steps:\n      - run: echo\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", name)
        git(self.repo, "checkout", "-q", "main")

    def run_gate(self, ref, **kw):
        runner = RecordingRunner()
        result = gate.gate(self.repo, "main", ref, runner=runner, **kw)
        status = [c for c in result["checks"] if c["tool"] == "trust-path"][0]
        return status, runner.trust_path()

    def test_gitea_and_forgejo_workflow_changes_run_trust_path(self):
        for path in (".gitea/workflows/ci.yml", ".forgejo/workflows/ci.yml",
                     ".github/workflows/ci.yml"):
            with self.subTest(path):
                name = path.split("/")[0].lstrip(".")
                self.branch_changing(name, path)
                status, calls = self.run_gate(name)
                self.assertEqual((status["status"], status["reason"]), ("ran", "changed: " + path))
                # REF, then the merge base, whose paths are left out
                self.assertEqual([c[c.index("--ref") + 1] for c in calls],
                                 [git_out(self.repo, "rev-parse", name),
                                  git_out(self.repo, "rev-parse", "main")])

    def test_forge_is_passed_to_trust_path_and_github_adds_nothing(self):
        self.branch_changing("ci", ".gitea/workflows/ci.yml")
        for forge in ("gitea", "forgejo"):
            with self.subTest(forge):
                _, calls = self.run_gate("ci", forge=forge)
                self.assertEqual(len(calls), 2)
                for argv in calls:
                    self.assertEqual(argv[argv.index("--forge") + 1], forge)
                    self.assertLess(argv.index("--forge"), argv.index("--"))
        for kw in ({}, {"forge": "github"}):
            _, calls = self.run_gate("ci", **kw)
            self.assertFalse(any("--forge" in argv for argv in calls))

    def rules(self, tool, **keys):
        """A rules file outside the repository, with KEYS added to TOOL's check."""
        with open(gate.DEFAULT_RULES) as f:
            rules = json.load(f)
        for check in rules["checks"]:
            if check["tool"] == tool:
                check.update(keys)
        handle, path = tempfile.mkstemp(suffix=".json")
        self.addCleanup(os.remove, path)
        with os.fdopen(handle, "w") as f:
            json.dump(rules, f)
        return path

    def test_cache_mode_default_is_passed_to_trust_path_for_both_commits(self):
        self.branch_changing("ci", ".github/workflows/ci.yml")
        for mode in ("read", "write"):
            with self.subTest(mode):
                _, calls = self.run_gate("ci", rules_path=self.rules(
                    "trust-path", cache_mode_default=mode))
                self.assertEqual(len(calls), 2)
                for argv in calls:
                    self.assertEqual(argv[argv.index("--cache-mode-default") + 1], mode)
                    self.assertLess(argv.index("--cache-mode-default"), argv.index("--"))
        _, calls = self.run_gate("ci")
        self.assertFalse(any("--cache-mode-default" in argv for argv in calls))

    def test_bad_cache_mode_default_is_refused(self):
        for tool, value in (("trust-path", "none"), ("trust-path", True), ("trust-path", None),
                            ("trust-path", ["write"]), ("git-surface", "write")):
            with self.subTest((tool, value)):
                with self.assertRaisesRegex(gate.GateError, "cache_mode_default"):
                    gate.load_rules(self.rules(tool, cache_mode_default=value))

    def test_fetch_actions_is_passed_to_trust_path_for_both_commits(self):
        self.branch_changing("ci", ".github/workflows/ci.yml")
        for value, want in ((True, [True, True]), (False, [False, False])):
            with self.subTest(value):
                _, calls = self.run_gate("ci", rules_path=self.rules(
                    "trust-path", fetch_actions=value))
                self.assertEqual(["--fetch-actions" in argv[:argv.index("--")] for argv in calls],
                                 want)
        _, calls = self.run_gate("ci")
        self.assertFalse(any("--fetch-actions" in argv for argv in calls))

    def test_bad_fetch_actions_is_refused(self):
        for tool, value in (("trust-path", "yes"), ("trust-path", 1), ("trust-path", None),
                            ("git-surface", True)):
            with self.subTest((tool, value)):
                with self.assertRaisesRegex(gate.GateError, "fetch_actions"):
                    gate.load_rules(self.rules(tool, fetch_actions=value))

    def test_an_action_change_runs_trust_path_in_both_built_in_rules(self):
        for name, path in (("own", ".github/actions/greet/action.yml"), ("top", "action.yaml")):
            self.branch_changing(name, path)
            for rules in ("default", "ci"):
                with self.subTest((path, rules)):
                    status, _ = self.run_gate(name, rules_path=rules)
                    self.assertEqual((status["status"], status["reason"]),
                                     ("ran", "changed: " + path))
        self.branch_changing("other", "docs/transaction.yml")
        self.assertEqual(self.run_gate("other")[0]["status"], "skipped")

    def test_unknown_forge_is_refused(self):
        with self.assertRaises(gate.GateError):
            gate.gate(self.repo, "main", "main", runner=RecordingRunner(), forge="gitlab")


class McpForgeTests(unittest.TestCase):
    def test_trust_path_tool_passes_forge(self):
        tmp = tempfile.mkdtemp()
        try:
            for args, want in (({}, None), ({"forge": "github"}, None),
                               ({"forge": "forgejo"}, "forgejo")):
                runner = RecordingRunner()
                mcp._trust_path(runner, dict(args, dir=tmp))
                argv = runner.calls[0]
                self.assertEqual(argv[argv.index("--forge") + 1] if "--forge" in argv else None,
                                 want, args)
            with self.assertRaises(mcp.ToolError):
                mcp._trust_path(RecordingRunner(), {"dir": tmp, "forge": "gitlab"})
        finally:
            shutil.rmtree(tmp)

    def test_schemas_offer_forge(self):
        for tool in ("gate", "trust_path"):
            schema = mcp.TOOLS[tool][1]
            self.assertEqual(schema["properties"]["forge"]["enum"], ["github", "gitea", "forgejo"])
            self.assertNotIn("forge", schema["required"])


if __name__ == "__main__":
    unittest.main()
