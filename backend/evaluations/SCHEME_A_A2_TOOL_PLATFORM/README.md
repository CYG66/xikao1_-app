# Scheme A / A2 General CAD Tool Platform

Status: `A2_R_CLOSE_CANDIDATE / COMPOSABLE_CAD_OPERATIONS_VERIFIED / NATIVE_SOLVER_TOOL_READY / INDEPENDENT_MEASUREMENT_READY / A3_AUTHORIZED / MODEL_FROZEN / WAIT_MASTER_REVIEW / DEPLOY_NO_GO`

Baseline: formal `main` after A1 merge, `6b40f762251435e4bce6c60201347d274d3a31b8` (tree `4f361e6778d5245c35e316cead16676d2c8b7e41`). A2 works on branch `scheme-a/a2-general-cad-tools-01` in an independent worktree. It does not move `main`, the production route, the default solver, the graph flag or any model path.

## What A2 adds

A2 turns already accepted geometry, edit, measurement, constraint and persistence code into a uniform tool surface that a future generation agent and an independent verification agent can compose. It adds no geometry kernel, no shape-specific generator, no second project-data authority and no LLM call.

The live registry contains **39** tools, of which **27** are A2 additions and 12 are A1/existing capabilities. `tool_catalog.json` is generated from the running registry, not hand-written.

| Family | A2 tools | Existing execution path |
| --- | --- | --- |
| Construct | `construct.polyline`, `construct.rectangle`, `construct.centered_rectangle`, `construct.arc`, `construct.ellipse`, `construct.bezier`, `construct.spline`, `construct.composite_path`, `construct.rotational_path`; `construct.line` and `construct.circle` reuse A1 | `cad_construction.execute_construction_plan` |
| Edit | `edit.rotate`, `edit.scale`, `edit.duplicate`, `edit.mirror`, `edit.delete`, `edit.array`; `edit.translate` is an A2 descriptor with identity mapping over the existing executor | `incremental_cad.edit_candidate_geometries` |
| Measure | `measure.center`, `measure.endpoints`, `measure.diameter`, `measure.width_height`, `measure.height`, `measure.angle`, `measure.center_distance`, `measure.boundary_distance`, `measure.area`, `measure.closure` | `cad_geometric_predicates.measure_geometry` plus exact-composite data |
| Constraint | `constraint.solve`, `constraint.verify`; `constraint.capabilities` reuses A1 | `cad_constraint_solver.solve_geometric_constraints`, native worker |
| Transaction/diff | `transaction.persist_candidate`, `version.diff` reuse A1 | existing project store and version diff |

`construct.bezier` stores the curve in the existing `spline` native representation. The control points are authoritative; a display polyline is never authoritative. No new Bézier type or kernel was introduced.

## Evidence

- `tool_catalog.json` — live tool ids, input/output schema, object types, side effects, roles, precision contract, resource budget, error codes, status, per-tool adapter location, plus the complete A0 → A2 mapping.
- `composition_evidence.json` — a real offline run that constructs eight native objects, performs translate/rotate/duplicate, measures all supported semantics, solves and re-verifies a constraint pair, and proves an untouched object is byte-identical after edits.
- `evidence/a2_pytest.txt` — full `tests/scheme_a` output (`84 passed, 2 skipped`).
- `evidence/a2-full-regression.xml` / `.txt` — latest full offline regression (2663 collected, 2616 passed, 9 failed, 38 skipped). The pre-R baseline is kept as `a2-full-regression-before-r.xml` / `.txt`.
- `evidence/full_regression_comparison.txt` — same-scope comparison with the A1 baseline and the pre-R A2 run: 2569 / 9 failed / 36 skipped, empty failure and node-set differences.
- `docs/05_a2_r_close.md` — R01–R06 semantics, counterexamples and the final regression/CI gate.
- `evidence/a2_zero_model_precheck.json` — zero model keys, zero external calls, socket/model-double guards.
- `native_solver_evidence.json` — downloaded from the successful CI `native-cad-gate` (run `46847489951`): PlaneGCS 0.9.6 actually executed, no builtin fallback, both residuals `0.0` and independently verified.
- `evidence/a2_ci_summary.txt` — the 9/9 CI job matrix and native-job evidence.

Concrete composition values from `composition_evidence.json`:

| Check | Result |
| --- | --- |
| Native construction kinds | line, rectangle/polyline, circle, arc, ellipse, spline (Bézier representation), exact composite |
| Identity after translate/rotate | modified `[3]`, preserved `[1,2,4,5,6,7,8]`; source map empty for a one-to-one move |
| Duplicate | added `[9]`, source map `4 → 9` |
| Centre | `(70, 20)` mm |
| Diameter | `16` mm |
| Width / height after rotate | `43.81341396` / `29.67127832` mm |
| Angle between perpendicular lines | acute `90`, directed `90` deg |
| Centre distance | `30` mm |
| Boundary distance (two circles) | `14` mm, certified minimum boundary distance, method `circle_boundary_min_distance`, signed net also `14`, bound `1e-9` mm |
| Closure (open composite) | `closed=false`, gap `30` mm |
| Constraint solve (builtin) | concentric and equal-radius residual `0.0`, both verified |
| Independent verify | both constraints verified, no solving |
| Non-target object | `non_target_preserved=true`, SHA-256 recorded |

## Math semantics and precision

- **Centre vs boundary vs area.** `measure.center_distance` is centre-to-centre. `measure.boundary_distance` is minimum boundary separation. `measure.area` is filled area. They are separate tools and separate evidence properties; none is derived from another.
- **Boundary distance certification.** Circle–circle and line–circle use a non-negative minimum boundary distance. Signed external net distance is diagnostic only and can never be certified as the boundary minimum; a filled-region distance is reported separately. Line–line remains diagnostic (`certified=false`). Acceptance cannot consume diagnostic records.
- **Angle.** Only two straight lines are certified. Both acute and directed values are returned; acceptance binds the acute value. Curved tangents are not silently approximated.
- **Width/height.** Axis-aligned extents from authoritative bounds. `measure.width_height` reports both values; `measure.height` exists so a height requirement has its own evidence property `height_mm` rather than borrowing `width_mm`.
- **Area.** Circle area is exact from radius; closed exact-vertex outlines use the shoelace formula; exact composites use their member sub-geometry. A sampled closed curve is never certified by shoelace: it is `sampled_shoelace_diagnostic` with `certified=false`. Open outlines are rejected.
- **Closure.** Uses authoritative vertices/endpoints, not display sampling. The gap is the distance between the first and last point; a tolerance can classify closure.
- **Edits.** Coordinate transforms are exact at double precision. `preserved` excludes all targets and means the object hash did not change. `source_map` is required for duplicates; one-to-one moves record the modified source object and an empty map. Non-target objects are never rewritten by the edit executor.
- **Constraints.** `constraint.solve` executes; `constraint.capabilities` only reports. Supported native kinds are `center_distance`, `concentric`, `equal_radius`, `equal_size`, `parallel`, `perpendicular`. `angle`, `coincident`, `tangent` and `symmetric` are explicitly reported unsupported, not approximated. A requested backend that is unavailable is rejected rather than silently replaced by builtin. `constraint.verify` only evaluates residuals against the current candidate.

## Deliberate A2 boundary

Not included and not claimed: general trim/fillet/chamfer, rational NURBS, general curve Boolean, OCP, offset, non-uniform resize, coincident/tangent/symmetric constraints, curved-line angle, Line–Line certified boundary distance, a general two-dimensional vector acceptance contract (centre and endpoint positions are scalar obligations via `axis`), and a public transaction/evidence/role issuer.

The following A0 draft entries stay deferred or unsupported: `construct.parametric_curve`, `construct.template`, `construct.execute_plan`, `edit.resize`, `edit.offset`, `edit.retain`, `edit.align`, `edit.chain`, `edit.plan`, `edit.verify_plan`, `edit.preview`, `edit.validate_preview`, `constraint.graph`, `measure.symmetry`, `measure.path_relations`, `measure.repetition`, `measure.requirement_coverage`, `transaction.bind_acceptance_receipt`, `transaction.verify_revision`. `scene.resolve_target`, `scene.get_requirement_ledger`, `transaction.commit` remain server-side aliases rather than model-visible tools.

## Security boundary

A2 keeps the A1 server-side trust boundary. The public model-facing catalog exposes no `EvidenceLedger.issue`, `CadToolPlatform.issue_context`, role issuance or transaction authorization. `transaction.persist_candidate` is restricted to the `transaction` role and requires a server-owned acceptance plan, candidate id, scene revision and geometry hash. A generator or verifier receives `PERMISSION_DENIED`; a fabricated issuer tool id receives `TOOL_NOT_FOUND`.

This is the enforced precondition for A3: the future generation agent may submit only tool ids and parameters; the verifier may only measure and verify; neither may mint evidence or promote its own role.

## Reading order

1. `tool_catalog.json` — machine-readable contract and A0 mapping.
2. `composition_evidence.json` — actual execution values.
3. `docs/01_tool_contracts.md` — contract and permission details.
4. `docs/02_composition_validation.md` — the ten A2 combination scenarios and results.
5. `docs/03_regression_and_ci.md` — full regression comparison and CI wiring.
6. `docs/04_a3_handoff.md` — A3-consumable catalog and remaining gaps.
7. `docs/05_a2_r_close.md` — R01–R06 close-out and counterexamples.

The status is a review-candidate status, not deployment approval. `MODEL_FROZEN` and `DEPLOY_NO_GO` remain in force.


