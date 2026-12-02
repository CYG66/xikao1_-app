# Synchronization Record

## Target ledger

The practical ledger is `xikao-recovery/后端最终同步清单.md`. Sections 76–78 record A0, A1 and the incident archive. This round appends section 79 for the A1-R rework and the new main baseline.

## Required entries

- new formal main after PR #25 → PR #27: `2c4d3dcfeda427e8bde1700bc20ef39332bd052c`, tree `8ed5cb86e8f99a7ff29755ff131fa64be8c8e09f`;
- A0 merge `033c270a568170863a52253ced1161ec14db20a0` and incident merge `2c4d3dc`;
- A1 branch `scheme-a/a1-foundation-contracts-01`, rework code commit `9fb4c1dd113eb1761ca2126506ec2d266ce8548e`, synchronization merge `0287d7d554d3025f5502bd535066ce1a0ad2770c`, tree `da9bcb1177782ed34a82a9b0ba0e4e6e68894d82`;
- Draft PR URL and draft state;
- 57 A1 tests with 57 collected / 57 passed locally and in remote CI;
- zero-model precheck, selected legacy regression and the frozen baseline failure;
- real closed-loop candidate ids, geometry hashes and write receipts;
- A1 status and `DEPLOY_NO_GO`;
- path conflict: the preferred `D:\xikao\xikao1_-app\xikao1_-app\后端最终同步清单.md` does not exist, so the practical recovery ledger is used. This is recorded as `SYNC_LIST_PATH_CONFLICT` and is not disguised as resolved.

## Archive and incident state

- PR #25 was merged as `033c270` with tree `49c07d6`.
- PR #27 was merged after an ordinary branch update as `2c4d3dc` with tree `8ed5cb8`.
- Both merges touched no file under `backend/app`; the A0 production diff stayed zero.
- PR #24 and PR #13 remain Draft/open and untouched.

## No source of truth duplication

The ledger is a human-readable delivery index. Git commits, the PR and `evidence/a1_closed_loop.json` remain the machine-verifiable sources for SHA, tree, hashes and test results.

## A1 final limited check append

The master's 2026-12-02 direction required four checks before conditional merge. The ledger entry must add:

- `scene.get` now defaults to the current candidate scene, reports native geometry, logical object and selected counts separately, and binds count evidence to the exact counted object set;
- the public tool catalog exposes no evidence/context/role issuer and restricts `transaction.persist_candidate` to the trusted `transaction` role;
- the A→B→C dependency test blocks both descendants and keeps an independent branch isolated;
- the A1 suite is 61 tests, `61 passed in 5.86s`, and the full offline regression comparison is recorded in `06_tests_and_regression.md`;
- the two production fixes are committed inside PR #26, CI is rerun after the commit, and A1 remains unwired, `MODEL_FROZEN / DEPLOY_NO_GO`.
