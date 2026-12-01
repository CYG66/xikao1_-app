# Branch, Commits, PR and Remote CI

This file is updated after the branch is pushed and the Draft PR exists. Values recorded here are taken from Git and GitHub, not asserted from a plan.

## Branch

- Base: `main` at `8ab7baebb855b9588b7d5d57acfe458e5f34ed50` (tree `e492c16422f5426ebc78cbc28bd39fdbe457acd8`).
- A1 branch: `scheme-a/a1-foundation-contracts-01`.
- A1 is an independent worktree created from the formal main. It does not include A0, PR #24 or PR #13 changes.

## Commits

| Purpose | Commit | Tree | Notes |
| --- | --- | --- | --- |
| A1 foundation code, tests, evidence and docs | `PENDING_FIRST_COMMIT` | `PENDING` | Additive files only. |
| Delivery record update | `PENDING_FINAL_COMMIT` | `PENDING` | Records PR, CI, final HEAD and sync ledger. |

## Draft PR

- URL: `PENDING`
- Base: `main`
- Head: `scheme-a/a1-foundation-contracts-01`
- State: Draft / open, not merged.
- The PR body records the final HEAD and tree separately from the code commit, because a commit cannot contain its own SHA.

## Remote CI

`PENDING_REMOTE_CI`

When available this section must record:

- workflow/run id and head SHA;
- each job name and conclusion;
- any job that did not run and why;
- whether the result applies to the code commit or only to a later docs-only commit.

## Production diff

`git diff --stat 8ab7bae -- backend/app backend/tests` lists only the new A1 paths. Existing production modules are not modified. The exact diff stat and file list are recorded in the PR body after the final push.
