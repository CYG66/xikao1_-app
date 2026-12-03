# A4 boundaries, A5 interface and non-claims

## Coverage A and coverage B

A4 proves coverage A: each structured obligation in its independent plan either
receives matching deterministic evidence or is reported as failed, unverified,
unsupported or stale.

A4 begins coverage B by recording every original-text span not explained by an
obligation (`requirement_coverage.unexplained_spans`) and every history
requirement not cited. A complete span record is necessary but not sufficient
for semantic completeness:

- `semantic_completeness_proven` is always `false`.
- Two models agreeing on an interpretation is not a mathematical proof of
  semantic completeness.
- No independent reserved set or Oracle is read.
- No per-task natural-language rule is added to raise coverage.
- An unsupported obligation stays in the record; deleting it cannot create a
  pass.

The current external judgment is the development specification in
`docs/01_acceptance_protocol.md`, not a formal semantic oracle.

## What A4 does not do

- It does not modify the candidate, call `edit.*`/`construct.*`, solve
  constraints, persist a version or issue evidence.
- It does not trust generator requirements, plans, logs or completion claims.
- It does not auto-repair. `a5_feedback.auto_repair=false`.
- It does not submit a formal version. `formal_submission=false`.
- It does not prove a real model can extract obligations from unfamiliar
  natural language.
- It does not establish production readiness.

## A5 feedback contract

Every result carries `cad.a4-a5-feedback.v1`:

```text
candidate_ref
revision
geometry_hash
failed_requirement_ids
missing_evidence_requirement_ids
suggested_targets
auto_repair=false
candidate_mutated=false
formal_submission=false
```

A5 may use these ids to plan a repair, but this phase does not establish the
repair loop. A5 must re-enter through the trusted candidate service and a new
independent verification; it may not reuse A4 evidence as proof of a later
revision.

## Real-model boundary

All model responses in this phase are scripted doubles. The suite proves the
acceptance architecture, the read-only authority boundary, real CAD measurement
and deterministic adjudication. It does not prove:

- real-model obligation recall or precision;
- real-model tool-selection quality;
- real-model tolerance extraction outside the covered patterns;
- semantic completeness of a natural-language request;
- latency, token or cost behaviour of a real provider.

`MODEL_FROZEN` and `DEPLOY_NO_GO` remain. A real provider is rejected before any
request with `blocked_real_provider`.

## Unsupported mathematical work

When the existing general registry has no read-only tool for a property, A4
returns `unsupported`; it does not add a task-specific generator or a new
mathematical kernel. The following remain unsupported unless a later authorized
phase adds a general read-only capability:

- general curve curvature, spline continuity and tangent/normal properties;
- constraints outside the A2 `constraint.verify` support set;
- arbitrary geometric predicates not exposed by `measure.*`;
- free-form code evaluation.
