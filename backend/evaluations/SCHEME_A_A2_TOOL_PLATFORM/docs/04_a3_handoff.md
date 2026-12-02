# A3 handoff

## Consumable catalog

`a3_tool_catalog.json` is the model-facing catalog generated from the live A2 registry. It contains **37** available tools and excludes `transaction.persist_candidate` because the transaction tool is not a model tool.

The A3 generation agent may submit only a `tool_id` and parameters from this catalog. The A3 verifier receives measurement/query tools and cannot mutate geometry. Neither receives `EvidenceLedger.issue`, `CadToolPlatform.issue_context`, role issuance, acceptance-plan issuance or transaction authorization.

Each entry keeps the full A2 contract: input/output schema, object types, precision, units, side effects, permission scope, allowed roles, timeout, budget, error codes and status.

## What A3 can build today

- Compose exact line, polyline, rectangle, circle, arc, ellipse, Bézier-through-spline, B-spline, exact composite and rotational paths.
- Translate, rotate, uniformly scale, duplicate, mirror, delete and array objects with explicit identity maps.
- Measure centre, endpoints, diameter, width, height, line angle, centre distance, certified boundary distance, exact or exact-vertex area, and closure.
- Invoke the real constraint solver for `center_distance`, `concentric`, `equal_radius`, `equal_size`, `parallel`, `perpendicular`; verify residuals independently.
- Build an acceptance plan, refuse failed delivery, persist through the existing project store, read back the accepted scene and compare versions.

## Remaining gaps

| Gap | Consequence for A3 | Status |
| --- | --- | --- |
| Coincident, tangent, symmetric, angle constraints | A3 must reject these or request a different construction; no silent approximation | unsupported |
| General trim, fillet, chamfer, offset | A3 cannot plan these edits yet | deferred |
| Rational NURBS and general curve Boolean | A3 is limited to the existing spline/composite representation | deferred |
| Non-uniform resize | must not be attempted | unsupported |
| Curved-line angle | only line–line is certified | unsupported |
| Line–Line boundary distance | diagnostic only, `unverified` | unsupported |
| Two-dimensional centre/endpoint vector | use scalar `axis` obligations (`center_x_mm`, `start_y_mm`, ...); a full point/count is query-only and cannot certify 2D position | handled as scalars |
| Symmetry/repetition/path-relation predicates | not exposed as tools | deferred |
| Preview/plan/apply as separate tools | A3 plans itself; there is no second preview authority | deferred |
| Standalone acceptance-receipt or revision-verification tool | remains server-side | not exposed |
| Scene project listing and requirement ledger | remain server-side | not exposed |

## A3 entry conditions

A3 may start only with the A2 branch reviewed and the master decision recorded. A3 must keep:

- `MODEL_FROZEN` until an explicit model activation decision;
- `DEPLOY_NO_GO`;
- the production route, default solver and graph flag unchanged;
- no OCP, no SQLite Phase 5, no reserved set, no oracle;
- the trusted issuer boundary intact.

A3 should consume `a3_tool_catalog.json` rather than re-declaring tools. If a tool is missing, A3 should report the gap and use a supported composition instead of inventing a generator or lowering the acceptance boundary.

