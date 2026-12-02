# A4 independent acceptance protocol

## 1. Input boundary

`VerificationRequest` carries only:

- `project_id` and `authorized_project_ids`
- `user_text` — the original request, not a generator interpretation
- `candidate_ref` — an opaque `candref:` server registry key
- `history_requirements` — explicit effective requirements
- `selected_object_ids` — the user's selection
- `base_version_id`
- a mandatory `VerificationBudget`

Preflight rejects an unauthorized project, a non-scripted provider, a missing
budget, empty text, an unknown reference, and a stale reference. No model request
is made for any of these.

`TrustedCandidateRegistry.read` re-reads the live candidate and verifies project,
original request, candidate id, revision, scene version and geometry hash.
`ReadOnlyCandidateView` exposes geometry, logical objects, topology and the
construction record, but cannot snapshot or restore.

## 2. Model context

The system message states that the verifier did not generate the candidate and
must not trust a generator claim. The user message is a JSON object with:

```text
original_user_request
effective_history_requirements
user_selected_object_ids
original_project_and_base_version
candidate (read-only envelope: id, revision, version, geometry hash, counts)
```

It contains no `candidate_artifact`, `tool_log`, `completion`, generation plan,
generator diagnostics or generator verdict.

The only model actions are:

| action | effect |
| --- | --- |
| `acceptance_plan` | propose obligations; accepted once |
| `measure` | request read-only measurements for planned obligations |
| `finish` | stop measuring and enter deterministic adjudication |
| `clarify` | return a bounded clarification request |
| `failure` | controlled failure |

Every other action, a non-object response, a duplicate plan, a measurement before
a plan, or a measurement for an unknown obligation enters a controlled failure
path.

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
  effective history requirements.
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

## 4. Tolerance

The plan carries a numeric tolerance. If the original text or inherited history
states a tolerance, that value is applied exactly; the model cannot tighten or
loosen it. Otherwise the model proposal is used.

```text
±X mm / ±X 毫米 / +/-X mm / 正负X mm / 公差X mm / 公差X 毫米
```

If the user states more than one value, the smallest is used. A model cannot
loosen a user tolerance. It also cannot lower it: the user-stated value replaces
the model value. Count and existence use zero.

## 5. Read-only execution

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

## 6. Deterministic adjudication

At finish (or after the last allowed model turn with an explicit finish):

1. Re-read the trusted reference; revision or hash change yields `stale`.
2. Bind only evidence whose property, unit, capability, object identity, error
   bound and scene binding match the obligation.
3. Run `AcceptanceVerifier.verify(role="verifier")`.
4. Compute status precedence: `unsupported` > `failed` > `stale` >
   `verified` (only when every obligation is verified) > `unverified`.
5. Apply the coverage gate: even when all supported obligations are verified,
   an incomplete requirement coverage or uncovered history downgrades the
   overall result to `unverified`.

A supported obligation can fail while another obligation is unsupported; the
failure remains visible in `failed_obligations` even though the overall status is
`unsupported`.

## 7. Result contract

The result schema is `cad.a4-independent-verification.v1` and includes:

- original request reference, candidate ref, revision, geometry hash, scene
  version and candidate id
- the independent acceptance plan
- requirement coverage, unexplained spans and history coverage
- each obligation's status, evidence ids, actual value and rejection reasons
- failed, unverified and unsupported obligations
- real measurement records and rejection records
- token/cost/usage fields, model-request count, measurement attempts/executions
- `generator_context_used=false`, `generator_completion_claimed=false`,
  `model_can_write_verified=false`, `read_only_authority=true`
- `a5_feedback` with `auto_repair=false`, `candidate_mutated=false`,
  `formal_submission=false`

A4 never mutates the candidate and never submits a formal version.

## 8. Budget controls

`VerificationBudget` rejects non-integer, non-finite, non-positive and unbounded
values. Hard limits cover model requests, measurement attempts, input tokens,
output tokens, cost and elapsed time. A loop that exhausts model requests without
a finish action returns `budget_exhausted`; a measurement attempt over budget
raises the same controlled status. Rejected read-only calls count against the
measurement budget.

Scripted providers never claim provider usage: their `last_usage` is ignored and
`usage_available` stays false. A later authorized real provider may populate
`actual_input_tokens`, `actual_output_tokens` and `actual_cost_usd`; estimates
remain separate.
