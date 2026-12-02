# A2-R01…R06 Minimal Credibility Close-out

Status: `A2_R_CLOSE_GREEN / REMOTE_CI_9_9 / READY_FOR_AUTHORIZED_MERGE`

This close-out changes only the six issues named by the master task. It adds no
tool id, no geometry kernel and no production default change. The live registry
remains 39 tools (27 A2 additions).

## R01 — distance semantics

`measure.boundary_distance` now returns a non-negative minimum boundary
distance. The signed external net distance is retained only in the payload as
`directional diagnostics`; it can never be the boundary value.

| Pair / relation | Boundary minimum | Signed net (diagnostic) | Filled-region distance |
| --- | --- | --- | --- |
| Two disjoint circles, centre distance 20, radii 5/3 | 12 | 12 | 12 |
| Externally tangent circles, centre distance 8 | 0 | 0 | 0 |
| Overlapping circles, centre distance 4 | 0 | -4 | 0 |
| Contained circle, centre distance 1, radii 5/3 | 1 | -7 | 0 |
| Concentric circles, radii 5/3 | 2 | -8 | 0 |
| Segment crossing a circle | 0 | negative | n/a |
| Segment wholly inside a circle | radius − farthest endpoint distance | negative | n/a |
| Segment tangent to a circle | 0 | 0 | n/a |
| Segment outside a circle | nearest distance − radius | positive | n/a |

Circle–circle uses the closed-form `max(0, d-r1-r2, |r1-r2|-d)`. Line–circle
uses the exact nearest/farthest point-to-segment distances. The independent
counterexample
`test_r01_negative_net_distance_is_never_certified_as_boundary_distance`
proves that a negative net distance is not certified as a boundary minimum.

Line–line boundary distance remains diagnostic (`display_boundary_diagnostic`,
`certified=false`) because R01 did not authorize a new line–line certification
path. No negative value is accepted by `measure.boundary_distance`.

## R02 — acceptance error propagation

`AcceptanceVerifier` now evaluates:

```
abs(actual - expected) + error_bound <= tolerance
```

The historical field name `error_bound_mm` is treated numerically in the
evidence/obligation unit (`mm`, `deg`, `mm2`, `count`); it is never converted to
millimetres by name. `error_bound_unit` is emitted in the acceptance summary.

- No usable measurement, or no certified bound: `unverified` (evidence
  insufficient).
- Bound present but larger than tolerance: `unverified` (cannot decide).
- `abs(actual-expected) + bound > tolerance`: `failed`.

The counterexample uses a centre distance of 80 mm and a tolerance of 0.5 mm:
expected 80.5 mm is a raw difference of exactly 0.5, but the certified 1e-9
bound makes the margin exceed the tolerance, so it is rejected. Expected
80.4 mm remains verified.

## R03 — precision evidence inheritance

Every measurement evidence record now carries a bound derived from its
authority:

| Tool | Bound source | Certified scope |
| --- | --- | --- |
| `measure.center` / `measure.endpoints` (scalar axis) | stored primitive or exact outline precision | one scalar component |
| `measure.diameter` | stored radius | exact primitive |
| `measure.width_height` / `measure.height` | authoritative bounds precision | width/height only |
| `measure.area` | circle/composite exact area; closed exact vertices shoelace | exact area only |
| `measure.closure` | exact composite closure or exact point evidence | exact closure only |
| `measure.center_distance` | coordinate math | 1e-9 mm |
| `measure.angle` | coordinate math | 1e-9 deg |
| `measure.boundary_distance` | closed-form geometry | 1e-9 mm |

A closed sampled curve is never certified by shoelace. If the point authority
is not exact, `measure.area` returns `sampled_shoelace_diagnostic`,
`certified=false`, and a non-null diagnostic bound; acceptance rejects it. The
counterexample monkeypatches the measured outline to non-exact precision and
asserts `100.0 / sampled_shoelace_diagnostic / False / 0.75`.

## R04 — constraint evidence binding

`constraint.verify` with an optional `constraint_id` emits one independent
residual evidence record for that exact constraint. The payload carries:

`constraint_id`, `kind`, `target_ref`, `reference_ref`, `target_object_id`,
`reference_object_id`, `target_parameter`, `residual`, `tolerance`, `unit`,
`certified`, and `acceptance_scope=single_constraint`.

`AcceptanceRequirement` accepts `property="constraint_residual"` only with a
`constraint_id` and unit `mm` or `deg`. The verifier rejects evidence whose
payload names another constraint, even when object ids and the number of
constraints are identical. The counterexample verifies `c1` (target distance
50 mm, residual 0), then attempts to consume `c2` (same objects, target distance
40 mm, residual 10) for the `c1` obligation; the second plan is `unverified`.

Calling `constraint.verify` without `constraint_id` still returns a summary, but
its property is `constraint_count` and `acceptance_scope=summary_only`; a count
cannot certify a user constraint.

## R05 — two-dimensional measurement

A full centre or endpoint pair is query/diagnostic only:

- `measure.center` without `axis`: property `center_mm`,
  `acceptance_scope=query_only`, status `unverified`. The X value is not a
  two-dimensional acceptance claim.
- `measure.center` with `axis=x|y`: property `center_x_mm` / `center_y_mm`,
  one scalar obligation.
- `measure.endpoints` without `end`+`axis`: property `endpoints`,
  `acceptance_scope=query_only`, status `unverified`; the count 2 is not a
  position.
- `measure.endpoints` with `end=start|end` and `axis=x|y`: property
  `start_x_mm`, `start_y_mm`, `end_x_mm` or `end_y_mm`.

`AcceptanceRequirement` supports these six scalar properties. No general vector
contract was added.

## R06 — actual B4 path

`constraint.solve` now returns an `execution` object and records it in evidence:

- requested and actual backend;
- graph mode (`constraint_graph` or `pairwise`);
- solve path (`whole_sketch_constraint_graph` or `pairwise_transport`);
- component count and component summaries;
- builtin fallback constraint ids;
- native residuals with units;
- overall verified state.

A synthetic test distinguishes pairwise from whole-sketch execution. A native
offline test constructs two disconnected target/reference pairs and requires
`component_count=2`, `graph_mode=constraint_graph`, zero builtin fallback and
all residuals within tolerance. It skips only when PlaneGCS is absent; the CI
native job runs it with PlaneGCS installed and graph mode on.

`backend=planegcs` alone is not accepted as proof: the evidence requires the
mode, components, path and residuals.

## Verification

- `tests/scheme_a/test_a2_r_close.py`: 11 passed, 1 skipped locally (native
  test skipped because PlaneGCS is not installed in the Windows interpreter).
- `tests/scheme_a`: 84 passed, 2 skipped.
- Full offline regression: 2663 collected, 2616 passed, 9 failed, 38 skipped
  (737.69 s), `PYTHONUTF8=0`, isolated test root.
- Failure node-id diff against the pre-R A2 JUnit: 0 new, 0 fixed, symmetric
  difference empty. The nine failures are the frozen set.
- Remote CI: run `46864404949` at `e7ad1be`, 9/9 jobs success. The native job
  ran both the A2 native tool test and the R06 two-component graph test
  (`2 passed in 2.21s`); its artifact records
  `solve_path=whole_sketch_constraint_graph`, `backend=planegcs`,
  `graph_mode=constraint_graph`, no builtin fallback and `all_verified=true`.

## Remaining limits

No tool count expansion, no general trim/fillet/chamfer, no rational NURBS, no
general curve Boolean, no offset, no non-uniform resize, no
coincident/tangent/symmetric constraint, no curved-line angle, no line–line
certified boundary distance, and no production default activation.

