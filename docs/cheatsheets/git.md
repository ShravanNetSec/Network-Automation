# Git cheat sheet

Workflow guidance: [chapter 10](../00-foundations/10-git-workflow.md).

| Task | Command |
|---|---|
| Status / diff | `git status` · `git diff` · `git diff --staged` |
| New branch | `git switch -c feature/CHG0001-desc` |
| Stage carefully | `git add -p` (hunk by hunk) |
| Commit (signed) | `git commit -S -m "feat(P17): …"` |
| Amend last (unpushed only) | `git commit --amend` |
| Update from main | `git fetch && git rebase origin/main` (or `merge`) |
| Push new branch | `git push -u origin HEAD` |
| History | `git log --oneline --graph --decorate -20` |
| File history / blame | `git log --follow -p file` · `git blame file` |
| What changed between deploys | `git diff deploy-A deploy-B -- policy/` |
| Find which commit broke it | `git bisect start` · `bad` · `good <sha>` |
| Undo a pushed commit | `git revert <sha>` |
| Discard local edits to a file | `git restore file` |
| Unstage | `git restore --staged file` |
| Stash work | `git stash push -m wip` · `git stash pop` |
| Tag a deploy | `git tag -s deploy-2026-11-25 -m "CHG0001001"` · `git push --tags` |
| Identity (per repo) | `git config user.name "…"` · `git config user.email "…"` |
| SSH signing | `git config gpg.format ssh` · `git config user.signingkey ~/.ssh/id_ed25519.pub` |

## Never

- `git push --force` to a shared branch (use `--force-with-lease` on *your own* branch, if you must).
- Commit secrets. If it happens: **rotate first**, then clean history.
- `git add .` without looking at `git status`.
