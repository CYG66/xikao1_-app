# A1 Final Acceptance Statement

## Claimed status

`A0_ARCHIVED / INCIDENT_RECORDED / A1_REWORK_READY / AUTHORITY_GATE_VERIFIED / EVIDENCE_BINDING_VERIFIED / LEGACY_PRESERVED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

## Evidence by acceptance area

| Area | Evidence | Verdict |
| --- | --- | --- |
| Versioned scene interface | `test_scene.py`; `SceneContext` has project, version, candidate, revision, geometry hash, logical/native ids, source mapping, selection, constraints, requirements, coordinate system and units. Read-only wrapper over `CreativeProjectStore`. `scene.get` defaults to the current candidate context and never silently re-resolves it through the persisted base. | Met at contract/test level. |
| No second drawing authority | `backend/app/scheme_a/scene.py` reads `CreativeProjectStore`; candidate mutations stay in `CandidateWorkspace`; no new database. | Met. |
| Task contract | `test_contracts.py`: single create, single edit, mixed, multi-subtask, deterministic dependency order, cycle rejection, device rejection, unsupported/clarify reasons. | Met at contract level. |
| Construction/edit contract | `OperationSpec` carries tool, params, units, refs, order, dependencies, preconditions, expected/protected scope. Adapters call existing construction/edit. | Met for line, circle and translate. |
| Acceptance contract | `test_acceptance.py` and `test_a1_r_negatives.py`: pending → verified only with bound evidence; stale, unknown, missing evidence, wrong object/unit/capability and cross-version rejected; user tolerance is not widened. | Met at structured-contract level. |
| Tool registry | 11 available tools + 1 explicit unsupported + transaction; descriptors and adapters; strict parameter/output schema validation. | Met for the minimal set. |
| Permission boundary | generator cannot commit; verifier cannot construct; device cannot read CAD; transaction only writes; HMAC-issued context binds role, project, version, revision and geometry. Evidence/context issuance has no registry descriptor and is reachable only as a trusted service method. | Met in A1 model. |
| Evidence binding | Evidence carries type, tool/version, capability, objects/roles, scene version/revision, candidate revision, geometry hash, unit, property, value, tolerance, error bound and payload digest; only ledger-attested records are usable. | Met. |
| Count semantics | Full-scene count is the native geometry count with an empty evidence object set; selected count is the deduplicated selected identity count bound to those ids. Logical objects are reported separately and never added to native geometry counts. | Met in `test_a1_final_checks.py`. |
| Real minimal loop | Create → measure → verify → commit → readback; edit → verify → commit; two real variants with parent link; post-verification mutation and duplicate commit refused. | Met. |
| Unsupported refusal | `edit.trim` and unsupported curve distance return `TOOL_UNSUPPORTED` / `unsupported`, no fallback certification. | Met. |
| CAD/device separation | `device_authorization` rejected; device-prefixed tools rejected. | Met. |
| Legacy preservation | No old route/default/solver/graph/OCP/SQLite change; selected regression run: `1 failed, 291 passed, 14 subtests passed`; only the known frozen baseline failure. | Met; one frozen baseline failure. |
| Remote CI | Run `46692135061` on `0287d7d`: 9/9 success; `cad-acceptance-gate` collected 57 and passed 57. The final limited-check commit is recorded in `08_ci_and_pr.md`. | Met for the rework commit. |
| Model freeze | Zero-model precheck and autouse guard; no live/replay/worker. | Met locally. |

## Known limits

- A1 does not implement the full generation or verification Agent and is not wired into production routing.
- Structured obligations do not prove natural-language completeness.
- The 57 tests are not the whole repository suite.
- The selected legacy regression has one pre-existing failure that is also reproduced on the production-identical A0 baseline; its assertion and tolerance are unchanged.
- Curve distance certification is limited to exact line/circle pairs; arcs and general/composite curves return `unsupported` rather than a sampled approximation.
- Timeout handling detects overrun after the adapter returns and rolls the workspace back; it does not provide hard interruption of a running adapter.
- Remote CI and the Draft PR are delivery-stage facts; their final values are recorded in `08_ci_and_pr.md` and the PR body.

## Decision requested from master

1. Accept or revise the `cand:*` `version_id` / native variant split with candidate revision.
2. Accept the 11 available tools as the minimal A1 set, or reduce/expand with a new review.
3. Confirm that A1 remains a candidate capability and is not wired into production.
4. Keep `DEPLOY_NO_GO` in force.

No merge, no production switch and no model call is performed by A1.
