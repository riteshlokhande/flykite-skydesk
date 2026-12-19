# Git workflow

The repository is private (academic project, handbook text limited to the owner). The workflow is GitHub Flow: one long-lived branch, short-lived branches for every change, and a pull request that must pass the CI pipeline before it is merged.

```mermaid
gitGraph
   commit id: "initial import (v0.9.0)"
   branch feature/follow-up-chips
   commit id: "feat: suggested follow-ups"
   commit id: "test: chips"
   checkout main
   merge feature/follow-up-chips id: "PR #1 merged (CI green)"
   branch release/v1.0.0
   commit id: "chore: VERSION 1.0.0, changelog"
   checkout main
   merge release/v1.0.0 id: "PR #2 merged" tag: "v1.0.0"
```

## Branches
| Branch | Purpose | Rule |
|---|---|---|
| `main` | Always deployable. Streamlit Community Cloud deploys from it. | Changes only by pull request. |
| `feature/<topic>` | New behaviour or screen. | Branch from `main`, delete after merge. |
| `fix/<topic>` | Bug fix. | Same. |
| `data/<topic>` | New handbook data or a new model setting (output of the notebook, Section 8). | Needs a new manifest and a passing evaluation gate. |
| `release/vX.Y.Z` | Version bump and changelog. | Merged by pull request, then tagged. |

## Commit messages (conventional commits)
`feat:` new behaviour, `fix:` bug fix, `data:` handbook data or model setting, `test:` tests, `docs:` documentation, `ci:` pipeline, `chore:` housekeeping. Example: `feat: suggest follow-up questions after an answer`.

## One change, step by step
1. `git switch main && git pull` then `git switch -c feature/<topic>`.
2. Change the code. Run `ruff check .` and `python -m pytest` (the same checks as CI).
3. `git add -A && git commit -m "feat: ..."` and `git push -u origin feature/<topic>`.
4. Open a pull request with the template. CI runs on the pull request.
5. When the check named `quality` is green, merge with **Squash and merge** and delete the branch.
6. Streamlit Community Cloud redeploys `main` automatically. Open the app and run the smoke test of `docs/MLOPS.md`.
7. For a release: pull request that raises `VERSION` and adds a `CHANGELOG.md` entry, then `git tag vX.Y.Z && git push origin vX.Y.Z`. The Release workflow checks that the tag equals `VERSION` and publishes the release.

## Protecting `main` (GitHub: Settings > Branches or Rulesets)
- Require a pull request before merging.
- Require the status check **quality** to pass, and the branch to be up to date.
- Block force pushes and deletion.
- Note: private repositories on a free GitHub plan cannot enforce these rules. In that case the same workflow is followed by discipline, and CI still runs and shows its result on every pull request.

## Secrets and private data
API keys and passwords live only in Streamlit secrets and Colab Secrets. The pytest suite scans every tracked file, including `data/`, for keys, tokens, unexpected e-mail addresses and the watermark line of the handbook, so a leak fails CI.
