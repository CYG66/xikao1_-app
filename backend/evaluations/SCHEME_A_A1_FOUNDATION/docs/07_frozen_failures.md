# Frozen Failure Comparison

## Failure

```text
tests/test_cad_construction.py::test_parametric_sampling_accounts_for_final_layout_amplification
ConstructionPlanError: 保持形状的轮廓无法同时满足给定的宽高
```

A1 regression result: `1 failed, 291 passed, 14 subtests passed in 150.82s`.

## Baseline reproduction

The same test was run in the A0 worktree, which is at the A0 audit commit and has a production diff of zero against `main` for `backend/app` and `backend/tests`.

Result: the same failure, with the same test id and the same `ConstructionPlanError`.

## Classification

`FROZEN_BASELINE_FAILURE / NOT_INTRODUCED_BY_A1`

Evidence:

- `git diff --stat 8ab7bae -- backend/app backend/tests` is empty in the A0 worktree.
- A1 adds only new files under `backend/app/scheme_a/`, `backend/tests/scheme_a/`, `backend/scripts/scheme_a_*` and this evaluation directory.
- No existing assertion, tolerance, solver flag, graph flag or test file was edited.
- The failure is reproduced before A1's new modules are imported.

## Handling rule

A1 does not “fix” this failure, suppress it, lower its tolerance or mark it expected. It remains a baseline failure for the master to dispose of separately. A1's own 34 tests do not depend on it and pass independently.

The selected regression suite therefore reports one pre-existing failure and 291 passes; A1 does not claim a fully green legacy suite.
