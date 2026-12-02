# A2 Regression and Remote CI

## Full offline regression

A2 was compared against the merged A1 baseline with the same command, Python 3.11.18 and an isolated `XLINE_TEST_ISOLATION_ROOT`:

```text
python -m pytest tests -q -m "not manual_field" --junitxml=<a2-full-regression.xml>
```

| Scope | Collected | Failed | Passed | Skipped |
| --- | ---: | ---: | ---: | ---: |
| Baseline main/A1, same 2569 core nodes | 2569 | 9 | 2524 | 36 |
| A2, same core nodes only | 2569 | 9 | 2524 | 36 |
| A2 full run (includes A1 61, A2 13 and 8 pre-existing manual nodes) | 2651 | 9 | 2605 | 37 |

The core node-set symmetric difference is empty. `new failures=[]`, `fixed failures=[]`. The full run took `745.13 s`.

The 8 `tests/manual` nodes are pre-existing repository tests that were outside the six A1 baseline shards; they are reported separately rather than folded into the core comparison. The remaining 74 nodes are the 61 A1 tests and 13 A2 tests.

`tests/scheme_a` result: `73 passed, 1 skipped`. The single skip is the PlaneGCS native test on a host without the native wheel; the remote `native-cad-gate` installs PlaneGCS and runs that test explicitly.

An intermediate run with `PYTHONUTF8=1` produced two extra `test_auth_token_private_file` failures because `icacls` localized output was decoded as UTF-8. The final run uses the repository baseline locale semantics (`PYTHONUTF8=0`); those two tests pass. No production code, assertion or tolerance was changed.

## Frozen baseline failure

The following nine failures exist before and after A2 with identical node ids:

- `tests.test_c_round8_caller_wiring::test_A1_single_heart_uses_backend_binding_and_heart_channel`
- `tests.test_c_round8_caller_wiring::test_A9_reconstructed_single_heart_fixture_is_not_history_replay`
- `tests.test_c_round9_g1_summary_guard::test_A1_and_A9_heart_fixtures_still_not_accepted`
- `tests.test_cad_construction::test_parametric_sampling_accounts_for_final_layout_amplification`
- `tests.test_cad_final_source_contract::test_upper_bound_not_equality_and_local_size_not_whole_size`
- `tests.test_cad_final_source_contract::test_multi_object_single_subject_size_is_not_measured_as_overall`
- `tests.test_cad_final_source_contract::test_explicit_overall_size_still_measures_all_objects`
- `tests.test_integration_m2m3_defaults::test_missing_environment_variables_default_to_off`
- `tests.test_integration_m2m3_defaults::test_flags_are_independent`

`test_parametric_sampling_accounts_for_final_layout_amplification` remains the separately tracked frozen failure. It was re-executed, not copied from a historical report. No assertion or tolerance was changed.

## Zero-model and network guard

- Model API key count in the test environment: `0`.
- The A1/A2 `tests/scheme_a/conftest.py` guard blocks non-loopback sockets with `OSError('zero-model guard')`.
- A model double raises `RuntimeError('model double invoked')`.
- No live/replay/worker process, real model request, device call, OCP activation or production-route switch occurred.
- Evidence: `evidence/a2_zero_model_precheck.json`.

## Remote CI wiring

The existing nine jobs are unchanged in count. `native-cad-gate` now runs:

1. `test_a2_native_planegcs_tool_executes_real_native_path` with `XLINE_CONSTRAINT_GRAPH=on`;
2. `build_native_evidence.py`, which writes `native_solver_evidence.json`;
3. artifact upload `a2-native-solver-evidence`.

The test and script both fail closed when PlaneGCS is unavailable; they never report a builtin fallback as native execution.

## Remote result

CI run: `46847489951` on head `50fff7db3e78e2aa1c5712fd8779e1543ab35eb6` (PR #28). Result: **9/9 success**.

| Job | Result |
| --- | --- |
| `import-check (3.13)` | success |
| `flutter-auth-gate` | success |
| `native-cad-gate` | success |
| `cad-acceptance-gate` | success |
| `collect-audit` | success |
| `manual-collection` | success |
| `security-isolation` | success |
| `offline-mock-regression` | success |
| `report-diff` | success |

`native-cad-gate` executed the A2 native test (`1 passed in 1.90s`) and uploaded `a2-native-solver-evidence`. The downloaded evidence reports `NATIVE_PLANEGCS_EXECUTED`, requested backend `planegcs`, empty `builtin_fallback_constraint_ids`, residual `0.0` for both constraints and `all_verified=true`. Evidence is stored at `native_solver_evidence.json`; the job summary is in `evidence/a2_ci_summary.txt`.
