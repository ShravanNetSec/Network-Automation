# 10. Git workflow for network teams

## Concept

Once config and policy live in files, **Git becomes your change-management system**. The
history is the audit trail, a pull request is the change request, and a review is the peer check.

```mermaid
gitGraph
    commit id: "baseline"
    branch feature/CHG0001001-db-access
    checkout feature/CHG0001001-db-access
    commit id: "add rule app-01 -> db-01"
    commit id: "fix: zone name"
    checkout main
    merge feature/CHG0001001-db-access id: "PR #42 approved + CI green"
    commit id: "deploy tag: deploy-2026-11-25"
```

### A workflow that fits network teams

| Element | Recommendation |
|---|---|
| Branching | **trunk-based**: short-lived branches off `main`, merged by PR. Avoid long-lived `dev`/`prod` branches, which drift. |
| Branch names | `<type>/<ticket>-<short-desc>`, e.g. `feature/CHG0001001-db-access` |
| Commits | small; [Conventional Commits](https://www.conventionalcommits.org/): `feat(P17): …`, `fix(fw-dc): …` |
| PR = change request | the template asks for ticket ID, risk, rollback plan, maintenance window, test evidence |
| Reviews | at least one reviewer who didn't write it; **CODEOWNERS** routes firewall policy to the security team |
| Protection | `main` protected: PR required, CI green required, no force-push, linear history |
| Signed commits | `git commit -S` (GPG or SSH signing) plus "require signed commits": proves *who* changed policy, which auditors like |
| Deploys | tag what you deploy (`deploy-2026-11-25`), so "what was live on date X" is one command |
| Secrets | never in Git; pre-commit `gitleaks` + `detect-secrets` (already set up in this repo) |

### What goes in the repo, and what doesn't

| ✅ In Git | ❌ Not in Git |
|---|---|
| intent YAML, templates, playbooks, code, tests | passwords, API keys, private keys, `.env` |
| *rendered* configs as artefacts (optional, for review diffs) | live device backups with secrets in them (keep them in a separate, access-controlled repo, P02) |
| docs, runbooks, diagrams | large binaries, OS images |

## Example: everyday commands

```bash
git switch -c feature/CHG0001001-db-access       # new branch from main
# ...edit policy/dc/rules.yml...
git add -p                                       # stage hunk by hunk; review your own diff
git commit -S -m "feat(fw-dc): allow app-01 to db-01 tcp/5432 (CHG0001001)"
git push -u origin feature/CHG0001001-db-access  # open a PR; CI runs lint + Batfish + dry-run
git log --oneline --follow policy/dc/rules.yml   # history of one file
git blame policy/dc/rules.yml                    # who added each line, and in which commit
git diff deploy-2026-11-01 deploy-2026-11-25 -- policy/   # what changed between two deploys
git revert <sha>                                 # undo a change with a new commit (never rewrite main)
```

## Common mistakes

- **Committing a secret, then "deleting" it.** It stays in history. Rotate the secret immediately. Rewriting history is cleanup, not remediation.
- **Huge PRs** ("migrate all of DC1"). Nobody can review them, so they get rubber-stamped.
- **Reviewing the YAML but not the effect.** CI should post the *rendered diff / Batfish result / dry-run plan* on the PR, so reviewers see what changes on the network (P21, P40).
- **Hand-edits on devices** that never get back into Git, which is drift (chapter 8).
- **`git push --force` to main.** Protect the branch.

## Used by

P02 (backups to Git), P21 (change pipeline), P40 (CI/CD), and every project's own history.
