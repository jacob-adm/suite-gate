# Other tools

Checked on 1 January 2027 from each project's documentation. None of them was run for this page. They change often, so check their current documentation.

## Which one to use

- **A person should approve changes to certain files:** use GitHub's [CODEOWNERS](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners) or the [required reviewer rule](https://github.blog/changelog/2026-02-17-required-reviewer-rule-is-now-generally-available/). They are built in. They look at which file changed, not at what the change does.
- **You want known vulnerabilities and licenses checked in new dependencies:** use GitHub's [dependency review action](https://github.com/actions/dependency-review-action). suite-gate does not check either.
- **You want your GitHub Actions workflows scanned:** use [zizmor](https://github.com/zizmorcore/zizmor). It checks many more things in a workflow than suite-gate does.
- **You want risky pull requests on GitHub flagged with little setup:** try [MergeWarden](https://github.com/sjh9714/mergewarden) (MIT, earlier named Agent Gate). It is the closest to suite-gate.
- **You want one verdict for a branch, also outside GitHub:** suite-gate.

These work together. suite-gate replaces none of the first three.

## MergeWarden and suite-gate

Both use fixed rules without a model, and both read their rules file from the base commit, so a pull request cannot loosen that file. A pull request can still edit the workflow that runs the check. For suite-gate, see [Rules and pull requests](action.md#rules-and-pull-requests) for how to protect it.

| | MergeWarden | suite-gate |
|:--|:--|:--|
| Workflow permissions, agent instructions, install scripts | yes | yes |
| Unpinned actions | every added one not pinned to a commit | fewer: not those of the `actions` and `github` owners, or already used unpinned |
| Untrusted text that reaches an agent in a workflow | yes, direct or through one `env` step | yes, also across workflows, and to a secret or a write permission |
| What changed inside the packages a lockfile upgrades | not in its documentation | yes, for npm and Python lockfiles |
| Another open branch that changes the same code | not in its documentation | yes |
| Text hidden in Markdown | not in its documentation | yes |
| Runs on a local branch without GitHub | its scan takes a GitHub pull request | yes, on any git repository |
| Needs a checkout | no | yes |
| Exceptions that expire, commit trailer rules, required tests for a path | yes | no |
| Scan in the browser, without installing | yes | no |
| Queue that sorts open pull requests | yes | no |

## What suite-gate does not do

- It does not review the code. A branch with a bug can pass.
- It does not look for known vulnerabilities, licenses or leaked secrets.
- A harmful `run:` command can pass with a warning, for example `curl ... | sh`. It fails when it adds a secret or opens a path from untrusted text to a secret or a write permission.
- It brings no analysis of its own. The findings come from [git-surface](https://github.com/jacob-adm/git-surface), [trust-path](https://github.com/jacob-adm/trust-path), [release-drift](https://github.com/jacob-adm/release-drift) and [git-overlap](https://github.com/jacob-adm/git-overlap), which you can run on their own.
