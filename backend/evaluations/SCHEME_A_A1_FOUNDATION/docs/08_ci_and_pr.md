# Branch, Commits, PR and Remote CI

Values in this file are taken from Git and GitHub, not asserted from a plan.

## Branch

- Base: `main` at `8ab7baebb855b9588b7d5d57acfe458e5f34ed50` (tree `e492c16422f5426ebc78cbc28bd39fdbe457acd8`).
- A1 branch: `scheme-a/a1-foundation-contracts-01`.
- A1 was created as an independent worktree from the formal main. It does not include A0, PR #24 or PR #13 changes.

## Commits

| Purpose | Commit | Tree | Notes |
| --- | --- | --- | --- |
| A1 foundation code, tests, evidence and docs | `870eed39351cd0d8c28bc8b84d97a68d63b54ade` | `6ae8ac5d88989a6306bfb2c4189616e084e37f4b` | 36 files, all additive. |
| Delivery record update | recorded in the PR body | recorded in the PR body | Updates evidence HEAD, PR/CI record, sync record and final acceptance. |

The final branch HEAD and tree are recorded in the PR body after the delivery commit. A commit cannot contain its own SHA; the code commit above is the commit that contains all A1 production code.

## Draft PR

- URL: `https://github.com/CYG66/xikao1_-app/pull/26`
- Title: `[Draft] A1: Scheme A foundation contracts and minimal CAD tool platform`
- Base: `main`
- Head: `scheme-a/a1-foundation-contracts-01`
- State: Draft / open, not merged.
- Initial PR head: `870eed39351cd0d8c28bc8b84d97a68d63b54ade`.

## Remote CI

- Workflow run: `46675695282`, `release-test-01-regression`.
- Head SHA: `870eed39351cd0d8c28bc8b84d97a68d63b54ade`.
- Overall conclusion: `success`.

| Job | Result |
| --- | --- |
| `import-check (3.13)` | success |
| `flutter-auth-gate` | success |
| `security-isolation` | success |
| `native-cad-gate` | success |
| `manual-collection` | success |
| `offline-mock-regression` | success |
| `cad-acceptance-gate` | success |
| `collect-audit` | success |
| `report-diff` | success |

9 of 9 jobs succeeded on the code commit. A later docs-only delivery commit will get its own run; if it is still running or has a different result at delivery time, that fact must be stated in the PR body rather than assuming success.

## Production diff

`git diff --stat 8ab7bae -- backend/app backend/tests`:

```text
 backend/app/scheme_a/__init__.py                 |  54 ++
 backend/app/scheme_a/acceptance.py               | 293 +++++++
 backend/app/scheme_a/contracts.py                | 453 +++++++++++
 backend/app/scheme_a/evidence.py                 | 202 +++++
 backend/app/scheme_a/pipeline.py                 | 185 +++++
 backend/app/scheme_a/scene.py                    | 486 ++++++++++
 backend/app/scheme_a/tools.py                    | 957 +++++++++++++++++++++++
 backend/app/scheme_a/workspace.py                | 219 +++++++
 backend/tests/scheme_a/__init__.py               |   1 +
 backend/tests/scheme_a/conftest.py               |  99 +++
 backend/tests/scheme_a/helpers.py                | 125 +++
 backend/tests/scheme_a/test_acceptance.py        | 146 ++++
 backend/tests/scheme_a/test_contracts.py         | 198 +++++
 backend/tests/scheme_a/test_minimal_loop.py      | 315 ++++++++
 backend/tests/scheme_a/test_scene.py             |  94 +++
 backend/tests/scheme_a/test_tools_permissions.py | 247 +++++++
 backend/tests/scheme_a/test_zero_model_guard.py  |  18 +
 17 files changed, 4092 insertions(+)
```

All entries are new files (`A`). No existing production module under `backend/app` or existing test under `backend/tests` is modified. A1 is additive and unwired.
