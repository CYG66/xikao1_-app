# Branch, Commits, PR and Remote CI

Values in this file are taken from Git and GitHub, not asserted from a plan.

## Archive main

- Formal main before A0: `8ab7baebb855b9588b7d5d57acfe458e5f34ed50` (tree `e492c16422f5426ebc78cbc28bd39fdbe457acd8`).
- A0 merge commit (PR #25): `033c270a568170863a52253ced1161ec14db20a0`; tree `49c07d6ff75e58ffc522860cc2955cf1ddede844`; parents `8ab7bae` + `6dbda5b`.
- Incident-record merge commit (PR #27): `2c4d3dcfeda427e8bde1700bc20ef39332bd052c`; tree `8ed5cb86e8f99a7ff29755ff131fa64be8c8e09f`; parents `033c270` + `6919844`.
- Both PRs were merged with ordinary merge commits; no squash, rebase or force push.
- The workflow does not auto-listen to `push main`, so neither merge created an automatic run. CI evidence for PR #25 and PR #27 is the 9/9 success recorded on each updated PR head before merge.
- After the A1 merge, `release-test-01-regression` was manually dispatched on `main` at `6b40f762251435e4bce6c60201347d274d3a31b8`: run `46819223859`, conclusion `success` (9/9).

## A1 branch

- Branch: `scheme-a/a1-foundation-contracts-01`.
- Pre-rework head: `544992fd941a777ff102790e56e783f25a240073`.
- Rework code commit: `9fb4c1dd113eb1761ca2126506ec2d266ce8548e` (tree `8b26f47e86ddd4ef63d65b65cfa5a8a9c83786b8`).
- Main synchronization merge: `0287d7d554d3025f5502bd535066ce1a0ad2770c` (tree `da9bcb1177782ed34a82a9b0ba0e4e6e68894d82`); parents `9fb4c1d` + `2c4d3dc`.
- Synchronization used a normal merge of `origin/main`; no force push.
- Rework delivery head (code + main synchronization): `0287d7d554d3025f5502bd535066ce1a0ad2770c`.
- Final limited-check fix commit: `7e07130bd84970172d835d10defe291e85e79f74`; parent `3c27092`. It changes only `backend/app/scheme_a/tools.py`, four new tests, one adjusted query-only assertion, and A1 evidence docs. No existing production route, solver, graph flag or old test is changed.
- A later documentation-only commit updates CI/evidence text; its SHA and tree are recorded in the PR body because a commit cannot contain its own SHA.

## Draft PR

- URL: `https://github.com/CYG66/xikao1_-app/pull/26`
- Base: `main` at `2c4d3dcfeda427e8bde1700bc20ef39332bd052c`.
- Head: `scheme-a/a1-foundation-contracts-01`; final limited-check fix head `7e07130bd84970172d835d10defe291e85e79f74`.
- State at A1 close: merged into `main` as `6b40f762251435e4bce6c60201347d274d3a31b8`; the branch remains unwired.

## Remote CI

- Workflow run: `46817889593`, `release-test-01-regression`.
- Head SHA: `7e07130bd84970172d835d10defe291e85e79f74`.
- Overall conclusion: `success`; jobs succeeded: 9 of 9.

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

The existing `cad-acceptance-gate` job now contains an explicit A1 step, so the job count remains 9. Remote evidence from that job:

```text
61 tests collected in 0.93s
61 passed in 1.18s
A1_COLLECTED=61 tests collected
A1_RESULT=61 passed in 1.18s
```

The raw job log is stored at `evidence/ci_a1_job.txt`.

## Production diff

`git diff --stat 2c4d3dc HEAD -- backend/app backend/tests`:

```text
 backend/app/scheme_a/__init__.py                 |   54 +
 backend/app/scheme_a/acceptance.py               |  464 +
 backend/app/scheme_a/contracts.py                |  533 +
 backend/app/scheme_a/evidence.py                 |  300 +
 backend/app/scheme_a/pipeline.py                 |  324 +
 backend/app/scheme_a/scene.py                    |  507 +
 backend/app/scheme_a/tools.py                    | 1517 +
 backend/app/scheme_a/workspace.py                |  251 +
 backend/tests/scheme_a/__init__.py               |    1 +
 backend/tests/scheme_a/conftest.py               |  104 +
 backend/tests/scheme_a/helpers.py                |  125 +
 backend/tests/scheme_a/test_a1_r_negatives.py    |  530 +
 backend/tests/scheme_a/test_acceptance.py        |  153 +
 backend/tests/scheme_a/test_contracts.py         |  212 +
 backend/tests/scheme_a/test_minimal_loop.py      |  315 +
 backend/tests/scheme_a/test_scene.py             |   94 +
 backend/tests/scheme_a/test_tools_permissions.py |  274 +
 backend/tests/scheme_a/test_zero_model_guard.py  |   18 +
 18 files changed, 5776 insertions(+)
```

Every entry is a new file (`A`). No existing production module or existing test is modified; A1 remains additive and unwired.

## Merge record

- Final code commit `7e07130bd84970172d835d10defe291e85e79f74` (parent `3c27092`), CI `46817889593`, 9/9 success.
- Documentation commit `9dbb0e5a0939b42a28b66505baa74525f45866d4`, tree `4f361e6778d5245c35e316cead16676d2c8b7e41`, CI `46818601724`, 9/9 success.
- PR #26 was marked ready and merged by merge commit `6b40f762251435e4bce6c60201347d274d3a31b8`; parents `2c4d3dc` + `9dbb0e5`.
- Method: merge commit. No squash, rebase, force push or direct main write.
- A1 remains unwired; deployment remains `DEPLOY_NO_GO`.
