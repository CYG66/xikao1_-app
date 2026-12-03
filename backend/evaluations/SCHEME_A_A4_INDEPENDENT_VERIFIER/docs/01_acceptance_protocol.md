# A4 independent acceptance protocol

## 1. Input boundary and authoritative context

`VerificationRequest` carries only:

- `project_id` and `authorized_project_ids`
- `user_text` — the original request, not a generator interpretation
- `candidate_ref` — an opaque `candref:` server registry key
- optional `history_requirements` / `selected_object_ids` / `base_version_id` /
  `base_geometry_hash`, used only as caller claims
- `protected_object_ids`
- a mandatory `VerificationBudget`

The authoritative context is read from the trusted `CandidateSession` and the
server project state, never from the caller:

- effective history requirements;
- user selection;
- original parent version and base geometry hash;
- candidate identity, revision, scene version and geometry hash.

A caller-supplied history entry that is absent from `CandidateSession` is
`invalid_request`. A caller-supplied selection/base version/base hash that does
not equal the trusted session is `invalid_request`. Omitting a caller field does
not remove authority: the verifier still evaluates the server-side history and
selection.

`TrustedCandidateRegistry.read` re-reads the live candidate and verifies project,
original request, candidate id, revision, scene version and geometry hash.
`ReadOnlyCandidateView` exposes geometry, logical objects, topology and the
construction record, but cannot snapshot or restore.

## 2. Model context

The system message states that the verifier did not generate the candidate and
must not trust a generator claim. The user message contains:

```text
original_user_request
authoritative_history_requirements
authoritative_user_selected_object_ids
original_parent_version_and_geometry_hash
candidate (read-only envelope: id, revision, version, geometry hash, counts)
protected_object_ids
authoritative parent/candidate object-level diff summary
```

It contains no `candidate_artifact`, `tool_log`, `completion`, generation plan,
generator diagnostics or generator verdict.

The model actions are:

| action | effect |
| --- | --- |
| `query` | read trusted scene/parent/object/selection/history/tools/diff |
| `acceptance_plan` | propose obligations; accepted once |
| `measure` | request read-only measurements for planned obligations |
| `coverage_review` | decompose the request into semantic units and map obligations |
| `finish` | stop and enter deterministic adjudication |
| `clarify` | return a bounded clarification request |
| `failure` | controlled failure |

Queries and measurements both consume the verification budget. An unsupported
query kind is recorded as `QUERY_KIND_NOT_ALLOWED` and cannot result in a
`verified` outcome.

## 3. Obligation schema

Each supported obligation becomes an `AcceptanceRequirement` with:

- `requirement_id`
- `source` (`user` or `history`)
- `source_text` and, where supplied, a matching `text_span`
- `object_ids`
- `property`
- `expected_value`, `unit`, `tolerance_mm`
- the applicable candidate revision
- the read-only capability required as evidence

Validation rules:

- `source_text` must occur in the original user text or be exactly one of the
  authoritative history requirements.
- A `text_span` must agree with `source_text`; a mismatch is rejected.
- A supplied `candidate_revision` must equal the current revision; otherwise the
  result is `stale`.
- An object id must exist in the current candidate scene.
- A known property with no expected value remains `unsupported`; it is not
  deleted from the obligation record.
- An unknown property remains `unsupported` with its source text.
- Count/existence obligations use zero tolerance.

### Supported mathematical properties

`radius_mm`, `diameter_mm`, `length_mm`, `distance_mm`,
`center_distance_mm`, `boundary_distance_mm`, `angle_deg`, `width_mm`,
`height_mm`, `area_mm2`, `geometry_count`, `geometry_exists`,
`center_x_mm`, `center_y_mm`, `start_x_mm`, `start_y_mm`, `end_x_mm`,
`end_y_mm`, `constraint_residual`.

`geometry_exists` is represented internally as a selected-object count equal to
one, using `scene.get` evidence, so it does not depend on a persisted draft
object lookup.

Properties with no general read-only tool remain `unsupported`. No task-specific
natural-language rule is added to raise coverage.

## 4. Coverage grading (A4-R01)

The result keeps four distinct facts:

1. `text_range_complete` — the semantic review units cover the cited text range.
2. `structured_obligations_complete` — every planned obligation appears in a
   coverage unit and no unit is ambiguous.
3. `extracted_obligations_all_verified` — every extracted obligation passed its
   mathematical check.
4. `full_task_verified` — all of the above, no uncovered history, no tolerance
   ambiguity, and a `coverage_review` whose status is `complete`.

`semantic_completeness_proven` is always `false`. A model-authored decomposition
is an independent protocol check, not a proof that every natural-language
requirement was extracted. Therefore:

- a full-text `source_text` on one obligation is not, by itself, evidence that
  the whole request was verified;
- an explicit `uncovered` entry keeps the result `unverified`;
- quantity, multi-object-attribute and compound-relation omissions are retained
  as uncovered items and cannot authorize full delivery;
- `verification_scope` is `obligation_subset` unless `full_task_verified` is true.

The offline suite includes the radius-correct/center-wrong case, quantity
omission, second-object attribute omission and compound-relation omission. These
are protocol/gate tests with a scripted provider; they do not prove that a real
model will never omit a semantic unit.

## 5. Tolerance scope (A4-R02)

A tolerance is bound to its unit family and source clause, not applied globally:

- `mm` / `毫米` tolerance applies only to millimetre properties;
- `deg` / `°` / `度` applies only to angular properties;
- `mm2` / `mm²` / `平方毫米` applies only to area properties;
- `geometry_count` and `geometry_exists` always use zero tolerance.

A model cannot tighten or loosen an applicable explicit user tolerance. If the
only applicable explicit tolerance lies outside the obligation's cited
`source_text`, the verifier records a `tolerance_ambiguities` entry and refuses
`full_task_verified`; it does not invent a scope. If the unit family is unknown or
the clause does not establish applicability, the result is `unverified` rather
than a guessed pass.

## 6. Read-only queries and execution

Allowed queries: `scene`, `parent`, `object`, `selection`, `history`, `tools`,
`diff`. Queries are bound to the trusted project and candidate version; a model
cannot name another project or version.

Allowed tools:

```text
scene.get
measure.radius, measure.diameter, measure.length, measure.distance,
measure.center, measure.endpoints, measure.width_height, measure.height,
measure.angle, measure.center_distance, measure.boundary_distance,
measure.area, measure.closure
constraint.verify
```

Rejected tools include every `construct.*`, `edit.*`, `transaction.*`,
`device.*`, `constraint.solve`, and code/execution keys. Rejection is recorded as
`READ_ONLY_SCOPE_VIOLATION` and counts as a measurement attempt. A tool that does
not match the obligation's property is `TOOL_PROPERTY_MISMATCH`.

`scene.get` uses the trusted project id, never a model-supplied project. When an
obligation names object ids and the model omitted `selected_object_ids`, the
verifier binds those obligation objects; this prevents an all-scene count from
being silently attached to a per-object obligation.

Every executed measurement carries its candidate revision and scene geometry
hash. A tool exception becomes `MEASUREMENT_EXCEPTION`, never a pass.

## 7. Deterministic adjudication and trusted handoff

At finish (or after the last allowed model turn with an explicit finish):

1. Re-read the trusted reference; revision or hash change yields `stale`.
2. Bind only evidence whose property, unit, capability, object identity, error
   bound and scene binding match the obligation.
3. Run `AcceptanceVerifier.verify(role="verifier")`.
4. Compute status precedence: `unsupported` > `failed` > `stale` >
   `verified` (only when every obligation is verified) > `unverified`.
5. Apply the coverage gate; a verified subset without complete coverage becomes
   `unverified`.

The result schema is `cad.a4-independent-verification.v1`. It includes the
original request reference, candidate ref/revision/geometry hash/scene version,
acceptance plan, coverage grading, each obligation status, evidence ids, actual
values, measurements, rejected calls, tolerance ambiguities, authoritative query
records, budget usage and:

- `generator_context_used=false`
- `generator_completion_claimed=false`
- `model_can_write_verified=false`
- `read_only_authority=true`
- `semantic_completeness_proven=false`
- `extracted_obligations_all_verified`
- `full_task_verified`
- `verification_scope`

When an `AcceptanceRegistry` is supplied, the result carries an `accref:` that
freezes the project, request, history, selection, base version/hash, candidate
identity/revision/scene version/geometry hash, plan and evidence ledger.
`require_complete` revalidates the candidate through `TrustedCandidateRegistry`
and requires complete coverage plus every obligation verified. A plain JSON
`status=verified`, a model-authored `passed`, or external `evidence_ids` is not a
formal transaction authority. An old acceptance reference cannot authorize a
different candidate revision; stale or changed context raises
`StaleAcceptanceReference`/`AcceptanceReferenceError`.

A4 never mutates the candidate and never submits a formal version.

## 8. Budget controls

`VerificationBudget` rejects non-integer, non-finite, non-positive and unbounded
values. Hard limits cover model requests, measurement attempts, queries, input
tokens, output tokens, cost and elapsed time. A loop that exhausts model requests
without a finish action returns `budget_exhausted`; a measurement or query over
budget raises the same controlled status. Rejected read-only calls and rejected
query kinds count against their respective budgets.

Scripted providers never claim provider usage: their `last_usage` is ignored and
`usage_available` stays false. A later authorized real provider may populate
`actual_input_tokens`, `actual_output_tokens` and `actual_cost_usd`; estimates
remain separate.
