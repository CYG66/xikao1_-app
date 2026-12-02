# A3-R01～R06 closeout record

Task: `SCHEME-A / A3-FINAL-CLOSEOUT`
Branch: `scheme-a/a3-llm-first-generator-01`
Base: `af5907edcbd970ba7aee6c5a2949512d55890673`
Scope: the six authorized production fixes only. No new CAD tool, no generator
redesign, no model call, no change to the legacy production entry.

## R01 completion truth

`_finish()` no longer maps "the model emitted `output_candidate`" to
`completed`. `_assess_completion()` derives the result from the real execution
record:

| task kind | required truth |
| --- | --- |
| `modify` | at least one successful workspace mutation and a changed geometry hash |
| `delete_all` | a successful mutation and an empty candidate geometry |
| `query` | no mutation and at least one real read observation |
| `no_change` | no mutation, unchanged geometry hash, at least one read observation |

Any failed subtask, remaining subtask, unresolved tool failure, zero tool
execution, or missing mutation for a modifying request yields
`generation_loop_finished=true` with `candidate_ready=false` and
`status="incomplete"`. The diagnostic `candidate_artifact` remains present but
`candidate_artifact_is_authority=false`; no trusted handoff is issued.

`test_a3_unpublished_tool_is_rejected` now expects `incomplete` because a
rejected authority call is not a successful geometry operation. The
`TOOL_NOT_EXPOSED` assertion is unchanged, so permission rejection is not
weakened. The completion-model change is the only reason for the status edit.

## R02 trusted handoff

`a3_handoff.py` freezes the accepted workspace into a server-side
`CandidateSession`. The reference (`candref:`) is an opaque registry key; it is
not a JSON authority flag. Reads re-check project, original request, candidate
id, revision, scene version, and geometry hash against the live workspace.
Unknown or forged references raise `CandidateReferenceError`; a changed
candidate raises `StaleCandidateReference`. The A4-side view is read-only:
`snapshot()` returns `None`, `restore()` raises `PermissionError`.

Only `candidate_ready=true` registers and returns a handoff. The A4 placeholder
keeps `acceptance_verdict=null` and the artifact remains non-authoritative.

## R03 budget truth

`GenerationBudget` rejects non-integer, non-finite, non-positive and unbounded
values, including `max_repairs != 2`. `_estimate_input()` serializes messages,
tools, scene and budget state, not only messages. Results separate:

- `estimated_input_tokens`, `estimated_output_tokens`
- `actual_input_tokens`, `actual_output_tokens`, `actual_cost_usd`
- `usage_available`

Scripted providers never set `usage_available`; estimated values are not
presented as provider usage. Cost and token caps remain hard stops before the
next model request. Real providers stay blocked.

## R04 failure accounting

The state separates `tool_attempts` (including unexposed tools),
`tool_executions`, `tool_failures`, `repair_rounds` and
`unresolved_failures`. Unexposed calls increment attempts and diagnostics but
not executions. A later successful call closes an unresolved failure with
`resolved_by`/`resolved_revision`; failed subtasks are not erased. More than two
repair rounds returns `repair_budget_exhausted`. Candidate revision, object
identity and existing geometry survive the repair path.

## R05 no-progress detection

Read loops use a stable observation fingerprint (volatile `turn` fields
removed); three identical reads return `no_progress`. Workspace mutation loops
use action, tool arguments, candidate revision and observation; four identical
no-change batches return `no_progress`. Successful mutations reset naturally
through revision and hash changes. Repeated legitimate measurements are not
classified as loops.

## R06 observation/context consistency

Calls execute in order; after the first failure the remaining calls are marked
`status="skipped"`, `executed=false` and bound to the current candidate
revision. The model receives only this turn's real results and skips. Every log
and feedback entry carries `call_id`, `tool_id`, execution status, candidate
revision, scene version and geometry hash. The first turn is labelled
`scene_phase="initial"`; later turns are `current`. Non-dict responses, unknown
actions, JSON failures and tool exceptions enter controlled failure paths.

## Offline tests

`backend/tests/scheme_a/test_a3_generator.py`: 40 passed. The added R01
counterexamples cover bare `output_candidate`, output after a tool failure,
output after a partially failed plan, a real successful repair, legitimate
query, and legitimate no-change. R02–R06 add targeted tests for forged/stale
references, budget rejection and separation, unexposed-tool accounting, repair
exhaustion, repeated reads, skipped calls and per-turn scene versions.

All tests use `XLINE_CONSTRAINT_GRAPH=''`, `PYTHONUTF8=0`, an isolated
`XLINE_TEST_ISOLATION_ROOT`, and no network or model provider.

## Boundaries

`MODEL_FROZEN` and `DEPLOY_NO_GO` remain. No real provider was called. The
legacy route, default solver and graph flag are untouched. A3 does not claim
mathematical acceptance; that is A4's independent job.
