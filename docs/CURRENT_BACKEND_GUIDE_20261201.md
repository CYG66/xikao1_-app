# Current backend: source and evidence guide

This branch publishes the local backend frozen on 2026-12-01. It updates
`backend/`; Android/Flutter files inherit the previous source-audit branch and
were not validated or synchronized in this update. This is not a release or a
claim that the entire App matches the current backend.

## Read the current implementation first

1. `backend/README.md`, `backend/app/agent_http_service.py`: HTTP input, current
   project/version context, routing and candidate visibility.
2. `backend/app/agent_service.py`: production creation/edit orchestration,
   model calls, bounded repairs, clarification and delivery.
3. `backend/app/cad_construction_interpreter.py`, `cad_construction.py`,
   `cad_plan_references.py`: structured planning, reference validation,
   deterministic geometry execution and measured acceptance.
4. `backend/app/incremental_cad.py`, `cad_target_resolver.py`,
   `cad_edit_contract.py`, `cad_edit_gate.py`: edit intent, target binding,
   execution contracts and preservation checks.
5. `backend/app/cad_source_acceptance.py`, `cad_requirement_contract.py`,
   `cad_composition_coverage.py`, `cad_coordinate_requirements.py`: source
   ownership and full coverage evidence. Unknown clauses do not establish a pass.
6. `backend/app/cad_candidate_orchestrator.py`, `cad_construction_commit.py`,
   `cad_candidate_state.py`, `creative_projects.py`: candidate persistence,
   acceptance state, history and user selection.
7. `backend/app/cad_curve_kernel.py`, `drawing_store.py`, `cad_precision.py`,
   `cad_constraint_solver.py`: library adapters, previews, precision and solving.

All module names in steps 3-7 are under `backend/app/`. Read call sites before
assuming a module is on the default production path. Historical documents may
describe superseded behavior; they are not proof of current capabilities.

## Current evidence

See `docs/current-backend-evidence/`:

- Full offline regression: 3571 top-level tests collected/completed; 3569 passed,
  2 skipped for missing PlaneGCS; no failures or collection/runtime errors.
  71 passing subtests are separate. Executed by an external AI, independently
  checked against local source, archive members and 41 evidence checksums.
- Current frozen live curve batch: fixed-protocol generation repeats 8/8;
  fresh internal holdouts 4/4; continuous edits 2/2, four steps passed. All used
  DeepSeek Flash. Before the final scope repair, a preceding batch scored 6/8;
  those failures remain historical evidence and are not overwritten.
- These small internal samples do not estimate arbitrary natural-language CAD
  success. Offline tests do not prove real-model quality, mobile export or
  physical execution.

The source freeze contains 811 files. A preceding 815-file curve freeze used a
different scope: it included five temporary root scripts and omitted
`.gitignore`. Common files were byte-identical. Do not equate differing manifest
hash formats/scopes with a production regression.

## Recently repaired boundaries

Explicit line/Bezier coordinate chains and independent rectangle/native-curve
clauses reuse existing measurement and source verification. Native spline
target wording resolves a unique visible entity; multiple curves require
selection/clarification. Origin rotation passes through the existing edit
contract/executor. Unrelated geometry and immutable parent versions are tested.

Unsupported syntax and unknown source requirements remain partial. A backend
accepted candidate is distinct from the user's final selected version.

## Discussion rules

Ground explanations in this branch and a pinned commit. Cite file paths,
functions and verified lines. Separate code observations, recorded test evidence,
inference and proposals. Do not add another generator, solver, verifier or state
machine without checking existing capabilities and callers. DeepSeek defaults
to `deepseek-flash`; optional native solvers and external binaries need separate
availability and qualification evidence.
