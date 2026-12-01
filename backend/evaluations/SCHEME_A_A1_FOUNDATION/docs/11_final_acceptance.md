# A1 Final Acceptance Statement

## Claimed status

`A1_FOUNDATION_CONTRACTS_READY / TOOL_REGISTRY_MINIMAL_VERIFIED / AUTHORITY_BOUNDARIES_VERIFIED / LEGACY_PRESERVED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

## Evidence by acceptance area

| Area | Evidence | Verdict |
| --- | --- | --- |
| Versioned scene interface | `test_scene.py`; `SceneContext` has project, version, candidate, revision, geometry hash, logical/native ids, source mapping, selection, constraints, requirements, coordinate system and units. Read-only wrapper over `CreativeProjectStore`. | Met at contract/test level. |
| No second drawing authority | `backend/app/scheme_a/scene.py` reads `CreativeProjectStore`; candidate mutations stay in `CandidateWorkspace`; no new database. | Met. |
| Task contract | `test_contracts.py`: single create, single edit, mixed, multi-subtask, dependency order, cycle rejection, device rejection, unsupported/clarify reasons. | Met at contract level. |
| Construction/edit contract | `OperationSpec` carries tool, params, units, refs, order, dependencies, preconditions, expected/protected scope. Adapters call existing construction/edit. | Met for line, circle and translate. |
| Acceptance contract | `test_acceptance.py`: pending → verified only with bound evidence; stale, unknown, missing evidence and cross-version rejected; tolerance floor. | Met at structured-contract level. |
| Tool registry | 11 available tools + 1 explicit unsupported; descriptors and adapters; no unverified bulk wrapping. | Met for the minimal set. |
| Permission boundary | generator cannot commit; verifier cannot construct; device cannot read CAD; transaction only writes. | Met in A1 model. |
| Evidence binding | Evidence carries tool, objects, scene version, geometry hash and payload digest; measurement values come from geometry. | Met. |
| Real minimal loop | Create → measure → verify → commit → readback; edit → verify → commit; two real variants with parent link. | Met. |
| Unsupported refusal | `edit.trim` returns `TOOL_UNSUPPORTED`, no fallback. | Met. |
| CAD/device separation | `device_authorization` rejected; device-prefixed tools rejected. | Met. |
| Legacy preservation | No old route/default/solver/graph/OCP/SQLite change; selected regression run. | Met; one frozen baseline failure. |
| Remote CI | Run `46675695282` on `870eed3`: 9/9 success; guard-fix and final runs recorded in the PR body. | Met for the foundation commit; final values in PR. |
| Model freeze | Zero-model precheck and autouse guard; no live/replay/worker. | Met locally. |

## Known limits

- A1 does not implement the full generation or verification Agent.
- Structured obligations do not prove natural-language completeness.
- The 34 tests are not the whole repository suite.
- The selected legacy regression has one pre-existing failure that is also reproduced on the production-identical A0 baseline.
- Remote CI and the Draft PR are delivery-stage facts; their final values are recorded in `08_ci_and_pr.md` and the PR body.

## Decision requested from master

1. Accept or revise the `cand:*` `version_id` / native variant split.
2. Accept the 11 available tools as the minimal A1 set, or reduce/expand with a new review.
3. Confirm that A1 remains a candidate capability and is not wired into production.
4. Keep `DEPLOY_NO_GO` in force.

No merge, no production switch and no model call is performed by A1.
