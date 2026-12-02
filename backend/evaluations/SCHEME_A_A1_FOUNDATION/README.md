# Scheme A / A1 Foundation Contracts

Status: `A1_INTEGRATED / FOUNDATION_CONTRACTS_CLOSED / A2_AUTHORIZED / MODEL_FROZEN / DEPLOY_NO_GO`

Baseline before merge: `main` at `2c4d3dcfeda427e8bde1700bc20ef39332bd052c` (tree `8ed5cb86e8f99a7ff29755ff131fa64be8c8e09f`). A1 final head `9dbb0e5a0939b42a28b66505baa74525f45866d4` (tree `4f361e6778d5245c35e316cead16676d2c8b7e41`) was merged by merge commit `6b40f762251435e4bce6c60201347d274d3a31b8`; parents are `2c4d3dc` and `9dbb0e5`.

This directory is the review entry point for A1. It records what was added, how it maps to the existing production CAD system, which tools are actually executable, which permissions are enforced, and which checks were run offline. A1 is a candidate capability on an independent branch; it does not switch the production default path.

## Reading order

1. [01_scope_and_interface_mapping.md](docs/01_scope_and_interface_mapping.md) — scope and old-to-new interface mapping.
2. [02_contracts.md](docs/02_contracts.md) — scene, task, operation and acceptance contracts.
3. [03_tool_registry.md](docs/03_tool_registry.md) — the 12 registered tools and real adapters.
4. [04_permissions_and_evidence.md](docs/04_permissions_and_evidence.md) — role boundaries and evidence binding.
5. [05_real_closed_loop.md](docs/05_real_closed_loop.md) — real create/edit/verify/commit/readback evidence.
6. [06_tests_and_regression.md](docs/06_tests_and_regression.md) — A1 tests and selected legacy regression.
7. [07_frozen_failures.md](docs/07_frozen_failures.md) — baseline failure comparison.
8. [08_ci_and_pr.md](docs/08_ci_and_pr.md) — branch, commits, PR and remote CI results.
9. [09_gaps_and_a2_dependencies.md](docs/09_gaps_and_a2_dependencies.md) — deliberately unimplemented capabilities.
10. [10_sync_record.md](docs/10_sync_record.md) — synchronization ledger entry.
11. [11_final_acceptance.md](docs/11_final_acceptance.md) — explicit acceptance statement and limits.

## Machine-readable material

- `evidence/a1_closed_loop.json` — actual candidate ids, geometry hashes, tool evidence, acceptance values and write receipts from a local offline run.
- `evidence/a1_pytest.txt` — A1 test output.
- `evidence/a1_zero_model_precheck.json` — zero-model environment precheck.
- `evidence/legacy_regression.txt` — selected legacy regression output.
- `evidence/frozen_failure_baseline.txt` — the same failure reproduced from the production-identical A0 baseline.

## Boundary statement

A1 does **not**:

- call a real model;
- merge `main` or change the production default route;
- activate OCP, the default solver or graph flags;
- start the Phase 5 SQLite migration;
- implement the complete generation/verification dual-agent system;
- implement trim, fillet, chamfer, NURBS rational curves or general Boolean operations;
- authorize physical device execution from a CAD contract.

The accepted A1 status is a review candidate status, not a deployment approval. `DEPLOY_NO_GO` remains in force.
