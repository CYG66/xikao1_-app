# A1 Final Acceptance Statement

## Claimed status

`A1_INTEGRATED / FOUNDATION_CONTRACTS_CLOSED / A2_AUTHORIZED / MODEL_FROZEN / DEPLOY_NO_GO`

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
| Remote CI | Run `46817889593` on `7e07130`: 9/9 success; `cad-acceptance-gate` collected 61 and passed 61. Merge commit `6b40f76`; details in `08_ci_and_pr.md`. | Met and merged. |
| Model freeze | Zero-model precheck and autouse guard; no live/replay/worker. | Met locally. |

## Known limits

- A1 does not implement the full generation or verification Agent and is not wired into production routing.
- Structured obligations do not prove natural-language completeness.
- The 61 tests are not the whole repository suite.
- The selected legacy regression has one pre-existing failure that is also reproduced on the production-identical A0 baseline; its assertion and tolerance are unchanged.
- Curve distance certification is limited to exact line/circle pairs; arcs and general/composite curves return `unsupported` rather than a sampled approximation.
- Timeout handling detects overrun after the adapter returns and rolls the workspace back; it does not provide hard interruption of a running adapter.
- Remote CI and PR #26 are recorded in `08_ci_and_pr.md` and the merge commit.

## Master decision recorded

1. The 11 available tools are accepted as the minimal A1 set.
2. A1 is accepted and integrated; it remains unwired from production routing.
3. A2 is authorized from the merged `main`.
4. `DEPLOY_NO_GO` remains in force.

No production switch or model call was performed by A1.
