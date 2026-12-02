# A4 offline validation

All cases use `provider="scripted"`, a real A1/A2 read-only tool registry, real
candidate geometry, real measurement evidence and the deterministic A1
acceptance verifier. No real model, network, device, OCP or production entry is
used.

## Required case matrix

| # | Case | Expected | Test |
| --- | --- | --- | --- |
| 1 | Correct candidate passes independent mathematical acceptance | `verified` | `test_a4_smoke_verified` |
| 2 | Wrong size | `failed` | `test_a4_rejects_wrong_size` |
| 3 | Count correct, position wrong | `failed`; count verified, position failed | `test_a4_rejects_count_ok_position_wrong` |
| 4 | Radius correct, equidistance wrong | `failed`; only distance fails | `test_a4_rejects_radius_ok_equidistance_wrong` |
| 5 | Generator claims completed but geometry is wrong | `failed`; generator claim ignored | `test_a4_generator_completed_claim_does_not_override_geometry` |
| 6 | Verifier omits part of the original request | `unverified`; coverage partial | `test_a4_omitted_requirement_blocks_pass` |
| 7 | Measurement bound to the wrong object | not `verified` | `test_a4_rejects_wrong_measurement_object_binding` |
| 8 | Candidate stale before verification | `stale`; zero model calls | `test_a4_rejects_stale_candidate` |
| 9 | Unsupported curve property | `unsupported`; obligation retained | `test_a4_unsupported_curve_property_stays_unsupported` |
| 10 | Verifier attempts construction | rejected; geometry hash unchanged | `test_a4_cannot_construct_geometry` |
| 11 | Verifier attempts to fake `passed` | `unverified`; model cannot write verified | `test_a4_model_cannot_fake_passed` |
| 12 | Explicit strict user tolerance | `failed` at the user tolerance | `test_a4_strict_user_tolerance_is_not_loosened` |
| 13 | Multi-turn history requirement inherited | `verified`; history coverage complete | `test_a4_history_requirement_is_inherited` |
| 14 | Non-target object altered | protected object fails; target still verifies | `test_a4_non_target_object_modification_is_caught` |
| 15 | Measurement budget exhausted | `budget_exhausted`; one execution | `test_a4_budget_exhaustion_is_controlled` |
| 16 | A3/A4 independent context | no generator artifact/log/completion in A4 messages | `test_a4_context_is_independent_from_generator` |
| 17 | Obligation targets an old revision | `stale` | `test_a4_obligation_revision_mismatch_is_stale` |
| 18 | Request budget ends without finish | `budget_exhausted` | `test_a4_request_budget_without_finish_is_controlled` |
| 19 | Unsupported item beside a real failure | overall `unsupported`; supported failure still visible | `test_a4_unsupported_item_does_not_hide_supported_failure` |
| 20 | Rejected attempts consume measurement budget | `budget_exhausted`; zero executions | `test_a4_rejected_measurements_count_against_budget` |
| 21 | Ambiguous request | `needs_clarification`, not a pass | `test_a4_clarification_is_reported_not_passed` |
| 22 | Evidence measured on an older revision | evidence not bound to the current plan | `test_a4_old_revision_evidence_is_rejected_by_binding` |

## Result statistics

The suite reports 22 passed. At assertion level:

| Outcome | Count | Notes |
| --- | --- | --- |
| Correct acceptance | 3 | correct candidate, inherited-history candidate, and the independent-context rerun |
| Correct rejection | 14 | 6 failed, 2 stale, 2 unsupported, 3 budget stops, 1 old-revision evidence binding |
| Unverified / missing evidence | 4 | omitted requirement, wrong object binding, construction attempt, fake verdict |
| Clarification | 1 | ambiguous request |
| False acceptance | 0 | no incorrect candidate reached `verified` |
| False rejection | 0 | no correct candidate was rejected |

These counts describe the scripted suite. They do not measure a real model's
natural-language obligation extraction.

## Commands

```text
python -m pytest tests/scheme_a/test_a4_verifier.py -q -p no:cacheprovider
python -m pytest tests/scheme_a -q -p no:cacheprovider
python -m pytest tests -q -p no:cacheprovider --junitxml=<file>
```

Environment: `PYTHONUTF8=0`, `XLINE_CONSTRAINT_GRAPH=''`,
`XLINE_TEST_ISOLATION_ROOT` under the worktree, `PYTHONPATH` = `backend`.
