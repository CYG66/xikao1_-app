# A5 offline validation

Provider: `scripted` only. CAD tools, math measurements, candidate registry,
acceptance registry, `CreativeProjectStore` and transaction are real. No network,
real model, device, OCP or production entry is used.

## Case matrix

| # | Case | Expected | Test |
| --- | --- | --- | --- |
| 1 | Correct first generation, independent verify, commit, read-back | `committed`; variant present; hash matches | `test_a5_first_generation_commits_and_reads_back` |
| 2 | Initial error, first repair succeeds | `committed`; one repair | `test_a5_first_repair_succeeds` |
| 3 | First repair fails, second succeeds | `committed`; two repairs | `test_a5_second_repair_succeeds` |
| 4 | Two repairs exhausted | `repair_exhausted`; no variant | `test_a5_repair_exhaustion_preserves_failure` |
| 5 | Repair breaks a previously correct property | later failing round blocks; re-verify all before commit | `test_a5_repair_regression_blocks_until_all_obligations_reverified` |
| 6 | Verifier omits a previously verified obligation | `requirement_regression`; no commit | `test_a5_verification_omission_blocks_delivery` |
| 7 | Generator claims completion, geometry wrong | verifier math fails; no commit | `test_a5_generator_completion_claim_does_not_override_math` |
| 8 | Forged acceptance reference | rejected | `test_a5_forged_acceptance_reference_is_rejected` |
| 9 | Old acceptance for new candidate | rejected as plan/candidate mismatch | `test_a5_old_acceptance_cannot_authorize_new_candidate` |
| 10 | Preview only | `preview_ready`; no write | `test_a5_preview_only_does_not_commit` |
| 11 | Edit with protected non-target object | protected change blocked | `test_a5_protected_object_change_is_rejected` |
| 12 | Save, read back, second edit | second variant; parent links first | `test_a5_second_edit_after_commit_readback` |
| 13 | History requirement cannot be ignored | `repair_exhausted`; no commit | `test_a5_history_requirement_cannot_be_ignored` |
| 14 | Unsupported property cannot be deleted | `repair_exhausted`; no commit | `test_a5_unsupported_property_cannot_be_deleted` |
| 15 | Transaction failure | `transaction_failed`; no variant | `test_a5_transaction_failure_is_not_mocked_as_success` |
| 15b | Stale parent after a newer head | `transaction_failed`; no third variant; new head preserved | `test_a5_stale_parent_cannot_overwrite_new_head` |
| 16 | Global budget exhaustion | `budget_exhausted`; no commit | `test_a5_global_budget_exhaustion_is_controlled` |
| 17 | CAD/device authorization separated | `preflight_rejected` | `test_a5_device_authorization_is_separate` |
| 18 | Generator/verifier context isolation | no generator artifact/log/completion in verifier messages | `test_a5_agent_contexts_are_isolated` |
| 19 | Real provider blocked | `preflight_rejected` under MODEL_FROZEN | `test_a5_real_provider_is_blocked` |

## Results

```text
tests/scheme_a/test_a5_orchestrator.py: 20 passed
tests/scheme_a: 178 passed, 2 skipped
full offline: 2757 collected / 9 failed / 2710 passed / 38 skipped / 836.64s
frozen-failure comparison: A4 9 vs A5 9; new 0; fixed 0; symmetric difference empty
```

The nine failures are exactly the frozen A3 baseline node ids recorded in
`evidence/a5-regression-compare.json`; no assertion, tolerance or production
behavior was changed to remove them. The full run used `tests` from `backend/`
with `XLINE_TEST_ISOLATION_ROOT` under the worktree.

The test suite validates the protocol and gate. It does not claim that a real
model will always extract every semantic obligation. `semantic_completeness_proven`
remains false in every A4 result.
