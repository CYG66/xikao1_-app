# A3 delivery record

Task: `SCHEME-A / A3-LLM-FIRST-GENERATOR-01`
Branch: `scheme-a/a3-llm-first-generator-01`
Draft PR: #29
Implementation head: `80df080f65fcc37ebbf116d0865af211b86efa28`
Implementation tree: `99bf15105c76c477bc30800223beb68b833a712c`
The documentation/evidence commit sits on top of this implementation head; its
own remote CI result is reported in the PR checks and in the final delivery
message. `evidence/a3_ci_summary.txt` records the implementation-head run.
Parent / formal-main baseline:
`af5907edcbd970ba7aee6c5a2949512d55890673` (A2 merge commit)
Production default diff: none. The commit adds the generator module, tests,
evaluation documents and a CI step only; no production entry imports it.

## Final closeout (R01–R06)

The main-controller-authorized closeout is recorded in
`docs/05_r01_r06_closeout.md` and `evidence/a3_round2_closeout.json`. It adds
truthful completion, a server-side trusted candidate reference, full-input
budget estimation, separated failure/repair accounting, no-progress detection,
and per-turn versioned observations. No CAD tool, solver, legacy route or
production entry changed.

Closeout verification:

- A3 targeted suite: `40 passed`.
- Complete `tests/scheme_a`: `124 passed, 2 skipped`.
- Full offline regression: `2703 collected / 9 failed / 2656 passed / 38 skipped`
  in 1280.49 s; failure node-id comparison against the A2 JUnit is 9 vs 9 with
  `new=[]`, `fixed=[]`, `symmetric_difference=[]`.
- No real provider call; the frozen failure set is unchanged.

## Required deliverables

| # | Deliverable | Location / evidence |
| --- | --- | --- |
| 1 | Actual LLM-first call chain | `backend/app/scheme_a/a3_generator.py`; `docs/01_loop_protocol.md` |
| 2 | Isolation from the old rule route | the module imports no legacy pipeline/executor; `test_a3_module_has_no_legacy_route_or_model_sdk_import`; every result records `legacy_route_invoked=false` |
| 3 | Model adapter and tool dispatch protocol | `ModelAdapter` protocol plus `_action`/`_normalise_calls`/`_execute_plan`; `docs/01_loop_protocol.md` |
| 4 | Active query and real tool execution log | `_query_scene`, `_query_tools`; `evidence/a3_offline_loop.json`; test tool logs |
| 5 | Permission and budget gates | deterministic preflight, `GenerationBudget`, `blocked_real_provider`, `budget_missing`, `permission_denied`, candidate/tool/token/cost/time caps |
| 6 | Limited repair and termination evidence | `repair_budget_exhausted`, `budget_exhausted`, `needs_clarification`, `unsupported`, `failed`; repair scenario in the evidence JSON |
| 7 | Multi-turn text-to-CAD and text-edit CAD offline validation | 14 required scenarios in `docs/02_offline_validation.md`, all passing in `test_a3_generator.py` |
| 8 | A4 independent acceptance interface | `cad.a4-generator-handoff.v1` with `read_only=true` and `acceptance_verdict=null`; `test_a3_a4_interface_is_read_only` |
| 9 | Tests and legacy production regression | A3 `40 passed`; full `tests/scheme_a` `124 passed, 2 skipped`; full offline `2703 collected / 9 failed / 2656 passed / 38 skipped` |
| 10 | Remote CI | final closeout head: 9/9 success in PR #29 checks; A3 step `40 passed` |
| 11 | Head, tree, production diff | recorded above; the implementation commit `80df080` is 11 files / +1849 against main, with no production import. The documentation commit only adds evaluation records |
| 12 | Unverified real-model capability | `docs/03_model_experiments.md`, explicit evidence-B non-claim |
| 13 | Controlled model experiment proposal and budget | `docs/03_model_experiments.md`: 30 held-out requests, max 240 requests / USD 9.50 per run, not executed |
| 14 | Sync-list record | `C:\Users\29924\Codes\xikao-recovery\后端最终同步清单.md` sections 79.4 and 79.5 |

## Verification detail

- A3-specific: `40 passed` on the closeout tree; remote CI runs the same file.
- `tests/scheme_a`: `124 passed, 2 skipped`; the two skips are native PlaneGCS
  tests on a host without the wheel.
- Full offline regression: 2703 collected, 2656 passed, 9 failed, 38 skipped
  (1280.49 s, `PYTHONUTF8=0`, isolated test root).
- Failure node-id comparison against the merged A2 JUnit: 9 versus 9, new
  failures `[]`, fixed failures `[]`, symmetric difference `[]`.
- No assertion or tolerance was changed; the frozen failure set is unchanged.

## Claim boundary

The passing suite proves evidence A: the agent dispatch architecture and a real
CAD tool loop. It does not prove evidence B: that a real provider understands
unfamiliar natural language. The only model double is `provider="scripted"`,
and a non-scripted provider is blocked before any request.

`MODEL_FROZEN` and `DEPLOY_NO_GO` remain in force. The A3 PR stays Draft and is
not merged by this task.
