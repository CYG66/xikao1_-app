# Synchronization Record

## Target ledger

The practical ledger is `xikao-recovery/后端最终同步清单.md`. Section 76 already records the A0 audit; A1 is appended as a new section after the A1 branch, PR and final state exist.

## Required entries

- A1 branch, base SHA, code commit and final HEAD/tree;
- Draft PR URL and draft state;
- 34 A1 tests, zero-model precheck, selected legacy regression and the frozen baseline failure;
- real closed-loop candidate ids, geometry hashes and write receipts;
- A1 status and `DEPLOY_NO_GO`;
- path conflict: the preferred `D:\xikao\xikao1_-app\xikao1_-app\后端最终同步清单.md` does not exist, so the practical recovery ledger is used. This is recorded as `SYNC_LIST_PATH_CONFLICT` and is not disguised as resolved.

## A0 follow-up

Section 76 also needs the A0 final PR and archive facts that were created after the original entry:

- Draft PR #25;
- A0 final HEAD `364cbe69aebe1e27da6823954513e22ad94e0ddb`, tree `3049b5a3761c2b649a6d588874d874f23bc60729`;
- final archive SHA-256 `C3036DD5249D93BFAA751B68038D441EFBFF72F5FA0276DAF4D81BB0350A2BFF`;
- archive excludes `backend/app`, 32 entries, 212,192 bytes;
- production diff remains zero.

The ledger update is performed outside the A1 branch and does not affect A1's production diff.

## No source of truth duplication

The ledger is a human-readable delivery index. Git commits, the PR and `evidence/a1_closed_loop.json` remain the machine-verifiable sources for SHA, tree, hashes and test results.
