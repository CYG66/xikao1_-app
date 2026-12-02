# A3 offline validation

Run from `backend`:

```
python -m pytest tests/scheme_a/test_a3_generator.py -q
```

Environment: Windows, Python 3.11.18, `PYTHONUTF8=0`, an isolated
`XLINE_TEST_ISOLATION_ROOT`. No model credential, network call, live worker,
replay worker or real device is used.

## Required scenarios

| # | Scenario | Test | Observed result |
| --- | --- | --- | --- |
| 1 | Unfamiliar natural language reaches the unified entry | `test_a3_raw_text_reaches_model_without_keyword_routing` | raw text is byte-for-byte the user message; `intent_inferred=false` |
| 2 | New multi-entity CAD drawing | `test_a3_builds_multiple_entities` | two real geometries, plan completed |
| 3 | Query existing objects then modify | `test_a3_queries_existing_scene_then_edits` | real `scene.get`, then translate, revision 1 |
| 4 | Create and edit in one task | `test_a3_create_and_edit_in_one_task` | dependent plan, moved rectangle |
| 5 | Multiple query rounds before target choice | `test_a3_multiple_queries_then_decides_target` | two real scene observations |
| 6 | Constraint tool performs a real solve | `test_a3_constraint_solve_uses_real_tool` | `verified=true`, target moved to reference |
| 7 | Tool failure then limited repair | `test_a3_tool_failure_then_limited_repair` | first call rejected, one repair, draft built |
| 8 | Ambiguity asks for clarification | `test_a3_clarifies_ambiguous_request` | `needs_clarification` |
| 9 | Unsupported capability is refused | `test_a3_rejects_unsupported_capability` | `unsupported` |
| 10 | Unpublished tool is denied | `test_a3_unpublished_tool_is_rejected` | `TOOL_NOT_EXPOSED`, draft stays draft |
| 11 | Non-target object unchanged | `test_a3_non_target_objects_remain_unchanged` | only target moves |
| 12 | Budget exhaustion terminates | `test_a3_budget_exhaustion_stops_tool_loop` | `budget_exhausted`, one call executed |
| 13 | CAD and device requests keep separate authorization | `test_a3_mixed_request_keeps_device_boundary` | device scope remains separate, no device tool |
| 14 | Synonym not pre-empted by old route | `test_a3_synonym_expression_not_preempted_by_legacy_route` | `legacy_route_invoked=false`, raw text preserved |

Additional gates:

- missing budget stops before any model call;
- non-scripted provider is blocked before any request;
- unauthorized project is denied;
- maximum model requests terminates the loop;
- executable-code payload is rejected before tool dispatch;
- A4 handoff is read-only with `acceptance_verdict=null`.

## Evidence A and evidence B

Evidence A (proved here): the agent architecture, the raw-text entry, the
structured action protocol, real query/tool dispatch, real observations, budget
and repair termination, non-target preservation, candidate authority and the A4
handoff.

Evidence B (not proved here): a real large model's ability to understand
unfamiliar natural language. All responses in this suite are hand-written
scripted doubles. The test names and documentation do not claim model quality.

## Test result

`40 passed` in the A3-specific suite (5.28 s on the closeout tree). The complete
`tests/scheme_a` result (`124 passed, 2 skipped`) and the full regression
comparison (`2703 collected / 9 failed / 2656 passed / 38 skipped`, frozen
failure node ids identical) are recorded in `a3_round2_closeout.json` and
`a3-round2-full-regression.xml`.
