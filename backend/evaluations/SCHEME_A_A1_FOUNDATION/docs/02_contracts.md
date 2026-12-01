# A1 Contracts

All contracts live in `backend/app/scheme_a/contracts.py`. They are versioned and reject unknown extra fields.

| Schema | Purpose | Key invariants |
| --- | --- | --- |
| `cad.scene-context.v1` | Read-only, version-bound scene view | `units="mm"`, explicit `geometry_hash`, `scene_revision`, identity lists, authority chain, candidate state. |
| `cad.task-contract.v1` | User task envelope | One or more subtasks; unique ids; acyclic dependencies; project-consistent scope; device authorization always false. |
| `cad.operation.v1` | One deterministic CAD operation | Tool id, parameters, units, input/output refs, operation dependencies, preconditions, expected/protected scope; device-prefixed tools rejected. |
| `cad.acceptance-plan.v1` | Independent verification plan | Unique requirement ids, bound scene version, eligibility gate; no empty plan passes; stale plan cannot pass. |
| `cad.evidence.v1` | Execution, measurement or commit evidence | Tool id, object ids, scene version, geometry hash, payload digest, status. |
| `cad.candidate-artifact.v1` | Isolated candidate | Candidate id, base version/hash, geometries, logical objects, topology, operations, evidence, acceptance plan, status. |
| `cad.tool-result.v1` | Tool invocation result | Tool id, status, error code, scene version, geometry hash, evidence, timing, permission scope, side effects. |

## Scene Context

Required fields: `project_id`, `version_id`, `candidate_id`, `native_version_id`, `scene_revision`, `geometry_hash`, `logical_object_ids`, `native_geometry_ids`, `source_mapping`, `selected_object_ids`, `active_constraints`, `effective_requirements`, `coordinate_system`, `units`.

The authority chain is explicit:

1. `raw_geometry` — native geometry owned by the store;
2. `logical_object` — semantic object and its geometry refs;
3. `exact_member` — exact composite membership when present;
4. `derived_preview` — non-authoritative display sampling.

Query surfaces: `get_scene`, `get_object(project_id, object_id, object_type)`, `query_selection`, `load_geometry_bundle`, `diff_versions`.

## Task Contract

`Subtask.kind` is one of `create`, `edit`, `query`, `measure`, `clarify`, `unsupported`.

Every subtask carries:

- `source_text` and `scope`;
- `target_object_ids`;
- `depends_on`;
- `expected` (`ExpectedResult`, explicitly not proof);
- `evidence_required`;
- `state`;
- `operations`;
- `acceptance_plan_id`;
- `unsupported_reason` or `clarification_question` when applicable.

Create subtasks must contain at least one `construct.*` operation; edit subtasks at least one `edit.*`; measure subtasks at least one `measure.*`. Unsupported and clarify subtasks must state why or ask a concrete question.

`TaskContract.is_mixed` is true only when both create and edit appear. `topo_order()` is deterministic and refuses cycles. `device_authorization=True` is rejected at validation time. `OperationSpec` also rejects `device.`, `robot.`, `rover.` and `motion.` tool prefixes.

## Operation Contract

Fields: `operation_id`, `tool_id`, `parameters`, `units`, `input_refs`, `output_ref`, `depends_on`, `preconditions`, `expected_change_scope`, `protected_object_ids`.

The operation contract is a reviewable request, not a second geometry implementation. The adapter decides whether the tool exists and delegates to the existing engine.

## Acceptance Contract

`AcceptanceRequirement` carries `requirement_id`, `source_text`, `source_kind`, `object_ids`, `property`, `expected_value`, `unit`, `tolerance_mm`, `capability` and optional `scene_version`.

`AcceptanceObligation` adds `status`, `actual_value`, `evidence_ids`, `rejection_reasons` and `verified_by`.

`AcceptancePlan.assert_deliverable(current_scene_version)`:

- returns `stale` when the plan scene differs from the current scene;
- returns `blocked` when any obligation is not `verified`, or when there are no obligations;
- returns `verified` only when all obligations are `verified`.

The minimum tolerance is frozen at `0.5 mm`; construction cannot lower it through a request. A `verified` obligation cannot be constructed without evidence ids. `unknown` source requirements start as `unknown`, never as passed.

## Explicit limit

A structured contract proves that the recorded requirement was measured and bound to a version. It does **not** prove that a natural-language request was fully understood. `acceptance_summary()` therefore records `requirement_coverage="structured_contract_only"` and does not claim semantic completeness.
