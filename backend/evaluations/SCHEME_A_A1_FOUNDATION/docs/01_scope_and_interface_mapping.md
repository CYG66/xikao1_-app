# A1 Scope and Interface Mapping

## Scope

A1 builds the smallest verifiable foundation for Scheme A:

- a version-bound, read-only scene context;
- a task contract that can express create, edit, mix, query, measurement, clarification and unsupported work;
- a construction/edit operation contract that delegates to the existing CAD engine;
- an independent acceptance plan and obligation contract;
- a minimal, real tool registry with role boundaries and evidence;
- one real offline closed loop from create through commit and readback.

A1 does not implement the complete generation Agent or verification Agent, does not replace the old router, and does not change production defaults.

## Ownership and authority

| Concern | Existing owner | A1 position |
| --- | --- | --- |
| Project, variant, geometry, logical object, topology | `backend/app/creative_projects.py` (`CreativeProjectStore`) | Reused. A1 adds no second persisted drawing model. |
| Construction primitives | `backend/app/cad_construction.py` (`CadConstructionPlan`, `execute_construction_plan`) | Reused through a one-step adapter. |
| Edit operations | `backend/app/incremental_cad.py` (`edit_candidate_geometries`) | Reused; no second edit engine. |
| Measurement | `backend/app/cad_geometric_predicates.py` (`measure_geometry`, `outline_points`) | Reused; measurement reads geometry, not user text. |
| Constraint capability | `backend/app/cad_constraint_solver.py` | Read-only capability reporting; no new solver. |
| Candidate persistence | `backend/app/cad_candidate_orchestrator.py` (`persist_candidate_variant`) and `CreativeProjectStore.add_variant_with_receipt` | Reused through the transaction tool. |
| Acceptance | Existing `acceptance_summary` consumer and `cad_candidate_state.py` | A1 produces the existing envelope, but constructs obligations independently. |

`backend/app/scheme_a/scene.py` is a read-only wrapper over the store. It does not write variants, mutate geometry, or create a parallel project database.

## Old-to-new mapping

| Old interface or concept | A1 interface | Mapping rule |
| --- | --- | --- |
| `project_id` / variant id | `SceneContext.project_id`, `version_id`, `native_version_id` | `version_id` is the scene identity used by A1. For an accepted A1 candidate it is the `cand:*` id; `native_version_id` remains the underlying store variant id. |
| `CreativeProjectStore.get()` variant geometry | `SceneContextService.load_geometry_bundle()` | Read-only copy of raw geometry, logical objects, topology and construction record. |
| `geometry_evidence_hash()` | `SceneContext.geometry_hash` and every evidence record | Same hash function; evidence checks this value at use time. |
| `CadConstructionPlan` | `OperationSpec(tool_id="construct.*")` → one-step plan | `construct.line` and `construct.circle` build the existing step shape and call `execute_construction_plan`. |
| `incremental_cad.edit_candidate_geometries` | `OperationSpec(tool_id="edit.translate")` | Parameters are converted to the existing `translate` edit with `coordinate_frame="drawing"`. |
| `measure_geometry` | `measure.radius`, `measure.length`, `measure.distance` | Real geometry measurement; requested values are never used as actual values. |
| `available_constraint_backends()` and six native kinds | `constraint.capabilities` | Reports what exists; does not claim angle/coincident/tangent/symmetric support. |
| Single create/modify route string | `TaskContract` + `Subtask[]` | Each subtask has source text, scope, dependencies, target objects, expected result and state. Mixed tasks carry both create and edit subtasks. |
| Existing `acceptance_summary` | `AcceptancePlan` → `AcceptanceVerifier.acceptance_summary()` | A1 builds obligations from source requirements, verifies measurements, then emits the existing acceptance envelope for the existing commit gate. |
| Existing candidate commit | `transaction.persist_candidate` | Calls `persist_candidate_variant` with the existing `construction_record` schema, logical objects and topology. |
| Old CAD routes | Unchanged | A1 is not wired into the router, default intent classification or production HTTP entry. |

## Version semantics

- `workspace-draft` means an empty base scene before the first accepted version.
- A draft candidate is addressed by `cand:*` and is only visible with `include_draft=True`.
- A committed candidate is read back as `candidate_state="accepted"`, with the same `cand:*` `version_id` and the native variant id in `native_version_id`.
- `base_version_id` on a candidate is the native variant id it was derived from, or `None` for an empty project.

The `version_id`/`native_version_id` split is an A1 implementation decision awaiting master review. It preserves the existing store identity while giving Scheme A a stable scene identity.

## Compatibility

- No old route, solver, graph flag, OCP path or SQLite migration is changed.
- All A1 code is additive under `backend/app/scheme_a/`, `backend/tests/scheme_a/` and this evaluation directory.
- The production entry point and default response path are untouched.
