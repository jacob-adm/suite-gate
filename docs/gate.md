# Gate

`suite-gate gate BASE REF` runs the audit tools a rules file names on the changes REF makes
since its merge base with BASE, and gives one verdict: `pass`, `warn`, `fail` or `error`. The
verdict follows fixed rules; no model takes part. Every finding is kept as its tool wrote it,
with its rule, severity, sentence and evidence; the one change is that trust-path's result leaves
out the paths already at the merge base (see [Rules](#rules)).

```
suite-gate gate [--repo DIR] [--rules FILE] [--json] [--lockfile-cache DIR] [--forge FORGE] [--timeout SECONDS] BASE REF
```

For the `ci` branch of the test fixture, whose only change gives a CI workflow write permission:

```
FAIL: ci into main (rules default 2)
  git-surface    ran      1 high (always runs)
  trust-path     ran      nothing found (changed: .github/workflows/ci.yml)
  release-drift  skipped  no changed lockfile
  git-overlap    ran      nothing found (against 6 other branch(es) under refs/heads/)
high   git-surface.ci-risk  ci modifies CI file .github/workflows/ci.yml, adding a write permission  [.github/workflows/ci.yml]
```

The first line is the verdict. Then one line per check: whether it ran, was skipped or failed
to run, and why. Then each finding above `info`, most severe first, with its path and line.
A control character in a path, ref name or message (a line break, an escape sequence, a
bidirectional override) is shown as an escape such as `\n` or `\x1b`, so text from a branch
cannot add a line of its own to the report or the CI log.

<p align="center"><img src="diagrams/gate.svg" alt="How the gate picks its checks and reaches a verdict"></p>

The checks and conditions are the built-in rules; a rules file can change them. By default
`high` fails and `medium` and `low` warn.

## Rules

The built-in rules ([suite_gate/rules/default.json](../suite_gate/rules/default.json)):

| Check | When | Runs |
| --- | --- | --- |
| git-surface | always | `git surface --audit-json BASE` on REF |
| trust-path | a changed path matches `^\.github/workflows/`, `^\.gitea/workflows/` or `^\.forgejo/workflows/`, or is an action, `(^\|/)action\.ya?ml$` | `trust-path --audit-json --ref REF` and the same at the merge base, with `--forge FORGE` when it is given. Only the paths REF adds are kept: a finding whose record is also at the merge base is left out, and the result's `exit` is 0 when none is left. Raising an action's version (`OWNER/REPO@v1` to `@v2`) adds no path; if REF has both versions, the paths through the second are reported. If the merge base cannot be read, every path at REF is kept, and if it is read only in part, a path that was there can be reported; the reason says so |
| release-drift | for each changed lockfile (`package-lock.json`, `npm-shrinkwrap.json`, `uv.lock`, `poetry.lock`, `requirements*.txt`) | `release-drift lockfile --audit-json` on its version at the merge base and at REF; a lockfile added or deleted by REF is skipped, since there is nothing to compare. A changed lockfile of a format release-drift does not read, such as `yarn.lock`, `pnpm-lock.yaml` or `Cargo.lock`, is named in the reason of a skipped check |
| git-overlap | always, if another branch exists under `refs/heads/` | `git footprint BASE` of REF and every other branch there that REF does not already contain, then `git overlap --audit-json --with REF` |

and the verdict: `high` fails; `medium` and `low` warn.

git-surface 0.10.0 and later tell risky edits from ordinary ones:

- A GitHub, Gitea or Forgejo workflow edit fails (`git-surface.ci-risk`, `high`) when it adds a
  secret, a write permission, a trigger outsiders can set off or an unpinned action, falls back
  to the default token permissions, or cannot be read plainly, such as a YAML alias or a symbolic
  link. Any other edit warns (`git-surface.ci`, `medium`), also one that changes only a `run:`
  command. Actions of the `actions` and `github` owners, and actions the workflow already used
  unpinned, do not count as unpinned, so this does not enforce pinning.
- An agent instruction file, such as `AGENTS.md`, warns (`git-surface.agent`, `medium`) unless the
  edit adds a command or changes tool permissions. Any edit to agent settings, hooks, MCP servers
  or scripts fails (`git-surface.agent-risk`, `high`).

The full list is in git-surface's
[classes](https://github.com/jacob-adm/git-surface/blob/v0.11.0/docs/classes.md). An older
git-surface reports every such edit as `high`, so it fails. `warn_rules` with `git-surface.ci` or
`git-surface.agent` does not cover the `-risk` rules: from 0.10.0 those findings fail.

git-surface 0.11.0 and later tell HTML a reader can see from hidden content in Markdown files. All
of it is `git-surface.hidden`, for the
[tags git-surface lists](https://github.com/jacob-adm/git-surface/blob/v0.11.0/docs/classes.md):

- Images in the repository, visible `picture`, `source`, `svg`, `input` and `details` tags, and any
  listed tag shown as code are one finding per file and warn (`low`). An image from another server
  warns too (`medium`).
- Comments, invisible characters, `script` and other active tags, listed tags that are hidden, and
  a listed tag in old code that a change makes live fail (`high`). What it can miss is in its
  [limitations](https://github.com/jacob-adm/git-surface/blob/v0.11.0/docs/limitations-and-security.md).

An older git-surface warns about images too, but reports the other visible tags, and tags shown as
code, as `high`, so they fail. It does not report old code that a change makes live.

trust-path 0.17.0 and later tell AI agents by who can start them. A path from an agent to a secret, a
write permission, an OIDC token or the agent itself warns (`medium`) when only users with write
access can start the agent. It fails (`high`) when anyone can, or when bots are let in. A path to an
environment or to the default token permissions is always `medium`. The full rule is in trust-path's
[Audit result output](https://github.com/jacob-adm/trust-path/blob/v0.17.0/docs/commands.md#audit-result-output).

An older trust-path reports the first kind of path as `high` whoever can start the agent, and does
not report a change that only lets bots start an agent that was there before. git-surface can still
fail a branch that adds such a workflow, for example for its secret.

For a repository whose CI runs on Gitea or Forgejo, `--forge gitea` or `--forge forgejo` makes
trust-path apply that forge's workflow rules: which workflow directory it runs, its context
names and events (see trust-path's
[Gitea and Forgejo](https://github.com/jacob-adm/trust-path/blob/main/docs/commands.md#gitea-and-forgejo)).
It needs trust-path 0.9.0 or later. Without `--forge`, or with `--forge github`, trust-path is run
as before.

`--rules FILE` replaces the built-in rules with a file of the same shape:

```json
{
  "format": "gate-rules/1",
  "name": "default",
  "version": 2,
  "checks": [
    {"tool": "git-surface"},
    {"tool": "trust-path",
     "when_changed": ["^\\.github/workflows/", "^\\.gitea/workflows/", "^\\.forgejo/workflows/",
                      "(^|/)action\\.ya?ml$"]},
    {"tool": "release-drift", "for_each_changed": ["(^|/)(package-lock\\.json|...)$"]},
    {"tool": "git-overlap", "others": "refs/heads/"}
  ],
  "verdict": {"fail": ["high"], "warn": ["medium", "low"]}
}
```

- `checks` run in order. `tool` is one of `git-surface`, `trust-path`, `release-drift` and
  `git-overlap`. Patterns are Python regular expressions searched in each changed path.
- trust-path takes an optional `when_changed`; without it, it always runs. release-drift needs
  `for_each_changed`. git-overlap needs `others`, a ref prefix.
- trust-path also takes an optional `cache_mode_default`, `"read"` or `"write"`: the Actions cache
  access of an untrusted run whose workflow sets no `cache-mode`. It is passed to trust-path as
  `--cache-mode-default`, for REF and the merge base, and needs trust-path 0.12.0 or later; an
  older one reports an error, so the verdict is never `pass`. Without it trust-path uses its own
  default, `read`, which is what GitHub gives since 26 June 2026. Set `write` for a GitHub
  Enterprise Server without that change, or to judge a commit by the earlier behaviour. It has no
  effect with `--forge gitea` or `--forge forgejo`.
- trust-path also takes an optional `fetch_actions`, `true` or `false`. With `true` it runs with
  `--fetch-actions`, for REF and the merge base, and also reads the composite actions of other
  repositories that a workflow calls (see [Network](#network)). It needs trust-path 0.16.0 or
  later. An older one, an action that cannot be fetched, such as a private one, and
  `--forge gitea` or `--forge forgejo` give an error, so the verdict is never `pass`. The
  repository's own actions are read without it, from trust-path 0.16.0.
- `verdict.fail` and `verdict.warn` are lists of `high`, `medium` and `low`; a severity cannot be
  in both. A severity in neither does not affect the verdict.
- `ignore_paths`, optional, is a list of regular expressions. A finding whose path matches one
  does not count toward the verdict: a built bundle such as `dist/assets/index.js` can be left out
  this way. The finding is not removed. It stays in its tool's result unchanged, is listed under
  `ignored` in the gate result, and is counted on an `ignored` line of the text report. For a
  release-drift lockfile check the path matched is the lockfile's, since the finding's own path is
  inside the downloaded package. A check that could not run is never ignored.
- `warn_rules`, optional, is a list of rule ids such as `git-surface.hidden`. A finding whose rule is
  listed and whose severity is in `verdict.fail` warns instead of failing; it still counts and is
  annotated as a warning. Use it for a rule that is too noisy to fail on in your repository, and
  remove the rule from the list when it is not. Findings of other rules are unchanged.
- Any other key, a key given twice, or a value of the wrong shape, is refused before anything
  runs (exit 2).

### Which copy of the rules file is used

A branch cannot change the rules that judge it. When `--rules FILE` names a file in the
repository:

| FILE is | Rules used |
| --- | --- |
| in BASE's commit | BASE's copy, whatever REF or the working tree has. If REF changes or deletes the file, the gate says so and the verdict is at least `warn` |
| in REF and not in BASE | the built-in rules (`default`; `ci` in the Action). The gate says so and the verdict is at least `warn` |
| in neither (untracked) | FILE as it is on disk |

A file outside the repository is read as it is. To try new rules before they are on BASE, keep a
copy outside the repository and name that copy.

BASE's copy is the one at the tip of BASE, not at the merge base, so a branch started before the
rules were tightened is judged by the current ones. A symbolic link inside the repository is not
followed to a file REF has. REF also counts as having FILE when it has it under a name that
differs only in case or Unicode form (macOS and Windows open one as the other), or has a
symbolic link or submodule in its place or above it.

Change `name` or `version` when you change the rules: both, and the file's SHA-256, are in every
gate result, so a verdict always says which rules gave it.

## Verdict

From the findings of every check, in this order:

| Verdict | When | Exit |
| --- | --- | --- |
| `fail` | a finding has a severity in `verdict.fail` and its rule is not in `warn_rules` | 1 |
| `error` | otherwise, a check could not run (a tool missing, too old or timed out) or a tool reported an error | 2 |
| `warn` | otherwise, a finding has a severity in `verdict.warn`, or in `verdict.fail` with its rule in `warn_rules`, or REF's copy of the rules file was not used | 0 |
| `pass` | otherwise | 0 |

A `fail` stands even when another check errored: what was found is certain. An error without
such a finding is `error`, never `pass`, because part of the branch was not checked.

If the gate cannot start (a bad rules file, BASE or REF not a commit, an argument that starts
with `-`), it writes one line to standard error and exits 2 without a result.

## JSON

With `--json` the gate prints one object:

| Key | Value |
| --- | --- |
| `format` | `gate-result/1` |
| `rules` | `name`, `version` and `sha256` of the rules file |
| `rules_file` | only when REF's copy of the rules file was not used: its `path`, what was `used` instead (`base` or `built-in`) and the `message` the report shows |
| `base`, `ref` | each `name` as given and the full `commit` it named |
| `merge_base` | the commit the changes are taken from |
| `changed` | the changed paths, sorted |
| `ignored` | each finding above `info` that the rules' `ignore_paths` left out of the verdict: `tool`, `rule`, `severity`, `path` (empty when none) |
| `checks` | one object per check run or skipped, in order: `tool`, `status` (`ran`, `skipped` or `error`), `reason`, `path` for a lockfile, `result` (the tool's audit result object; for trust-path, without the paths already at the merge base) or `error` (why it could not run) |
| `verdict`, `exit` | as above |

## Network

release-drift's lockfile check downloads both versions of each upgraded package from its
registry and asks the registry how each was published. `--lockfile-cache DIR` reads packages
from DIR instead (the layout of `release-drift lockfile --cache`) and asks no registry; the
tests use it. With `fetch_actions`, trust-path requests the `action.yml` of each action of another
repository that a workflow calls from `raw.githubusercontent.com`, without credentials. The other
checks read only the repository.

## MCP

The MCP server's `gate` tool runs the gate with the built-in rules and returns the same object;
see [MCP server](mcp.md).
