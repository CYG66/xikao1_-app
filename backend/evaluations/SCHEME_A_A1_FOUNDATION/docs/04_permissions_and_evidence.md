# A1 Permissions and Evidence Binding

## Role boundary

| Role | May read scene | May construct/edit | May measure | May write candidate | Device |
| --- | --- | --- | --- | --- | --- |
| generator | yes | yes (isolated workspace only) | yes | no | no |
| verifier | yes | no | yes | no | no |
| transaction | yes | no | no | yes, after deterministic gate | no |
| device | no CAD tool at all | no | no | no | separate authorization only |

The role check runs before tool parameter validation. `device` and any non-CAD role receive `ROLE_SCOPE_MISMATCH`; a CAD role that is not on the descriptor allow-list receives `PERMISSION_DENIED`.

`TaskExecutor.execute()` only accepts `generator`; `verify()` only accepts `verifier`; `commit()` only accepts `transaction`. A generator cannot call `transaction.persist_candidate`, and a verifier cannot construct.

## Candidate isolation

`CandidateWorkspace` clones the base variant's geometries, logical objects, topology and construction record into memory. Construction and edit only mutate the clone. `SceneContextService.get_scene()` without `include_draft=True` never returns a draft candidate. The formal project variant count is unchanged until the transaction tool writes.

`CandidateWorkspace.append_construction()` remaps colliding geometry ids and updates logical object `geometry_refs`, so a second construction in the same candidate does not overwrite an existing object.

## Evidence

Every successful execution or measurement returns an `EvidenceRecord`:

- `tool_id`;
- `object_ids`;
- `scene_version`;
- `geometry_hash`;
- `property` and `actual_value` for measurements;
- payload and SHA-256 payload digest;
- status (`observed`, `succeeded`, `failed`, `committed`).

`verify_evidence_binding()` checks the scene version, geometry hash, object existence and payload digest. A record from another version, another project or a changed geometry is rejected.

`AcceptancePlanner.bind_evidence()` filters ledger records by property, object intersection and binding validity. `AcceptanceVerifier.verify()` can only write status as `verifier`. A `verified` obligation without evidence ids is rejected at construction time. A model or test double cannot create a `passed` measurement: the measurement adapter computes the value from geometry and writes the record; the verifier only compares it with the requirement using the recorded tolerance.

## Commit gate

`TaskExecutor.commit()`:

1. checks the transaction role;
2. calls `AcceptancePlan.assert_deliverable(current_scene_version)`;
3. rejects stale or blocked plans;
4. builds the existing acceptance summary;
5. calls `transaction.persist_candidate`.

`persist_candidate` rejects a non-passed summary and a candidate without geometries. It writes the complete `cad.construction-record.v1` envelope, including `plan`, `assertions`, `feasibility`, `constraint_solve`, `geometry_hash` and `result`. The store's `add_variant` hard checks are therefore satisfied without weakening them.

## Commit evidence

A successful commit returns a second evidence record with the candidate id, variant id, write receipt and actual geometry hash. The receipt records `created`, `before_variant_count`, `after_variant_count`, `variant_id` and `authority=creative_project_store.add_variant_with_receipt`.

## Observed permission checks

From the real run:

- generator → `transaction.persist_candidate`: `PERMISSION_DENIED`;
- verifier → `construct.circle`: `PERMISSION_DENIED`;
- device → `scene.get`: `ROLE_SCOPE_MISMATCH`;
- generator → `edit.trim`: `TOOL_UNSUPPORTED`.

These are behavior checks, not a claim that the whole production authorization system has been replaced. The old authentication/authorization code remains untouched.
