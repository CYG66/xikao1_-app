# A2 composition validation

A2 is validated by executing tool sequences that a future agent would plan. No LLM, replay worker, oracle or reserved case is used. Final geometry, evidence and commit decisions come from the real production functions.

The thirteen A2 tests are in `backend/tests/scheme_a/test_a2_tools.py`. Twelve run locally; the native PlaneGCS case is skipped when the wheel is absent and is mandatory in the CI `native-cad-gate`.

| # | Required scenario | Test | Actual result |
| --- | --- | --- | --- |
| 1 | Multiple native geometry kinds composed | `test_a2_constructs_multiple_native_geometry_kinds`, `test_a2_composite_path_preserves_exact_members`, `test_a2_remaining_construction_tools_execute` | Line/polyline/circle/arc/Bézier/spline/ellipse/centered rectangle execute. A closed line+arc composite keeps `exact_composite.segments`; a four-sector rotational path becomes one closed path with four exact members. |
| 2 | Add and modify objects in an existing project | `test_a2_second_revision_protects_untouched_object_and_rejects_stale_evidence` | Revision 1 is committed and read back; revision 2 is built from that accepted scene and modifies only the rectangle. |
| 3 | Multi-object translate/rotate/duplicate/scale/array with identity protection | `test_a2_edits_preserve_identity_and_non_targets`, `test_a2_scale_and_polar_array_execute` | `preserved` contains every non-target; duplicate records `source_map`; delete removes only the target; uniform scale doubles a 10 mm line to 20 mm; polar array adds three copies around the source. |
| 4 | Actual native constraint solve after construction | `test_a2_native_constraint_solve_and_independent_verify` (builtin), `test_a2_native_planegcs_tool_executes_real_native_path` (native, CI) | Builtin solves a concentric + equal-radius pair to zero residual. The native case asserts `backend=planegcs`, `native_result.mode=constraint_graph`, solved radius 9 and centre (50,20). |
| 5 | Measure geometry against an independent acceptance contract | `test_a2_measurements_distinguish_semantics`, `test_a2_composed_task_commit_and_readback` | Centre, endpoints, diameter, width/height, angle, centre distance, boundary distance, area and closure are separate calls. The composed task binds `center_distance_mm` to 80 mm. |
| 6 | Refuse formal delivery when requirements fail | `test_a2_failed_acceptance_refuses_formal_delivery` | The 50 mm requirement against an actual 80 mm yields obligation `failed`, plan `blocked`, delivery `allowed=false`; commit raises and the project has zero variants. |
| 7 | Commit and read back after acceptance | `test_a2_composed_task_commit_and_readback` | Commit succeeds; the candidate becomes `accepted`; native ids `[1,2]`; one variant exists. |
| 8 | Second revision protects untouched objects | `test_a2_second_revision_protects_untouched_object_and_rejects_stale_evidence` | Only geometry 1 is translated. Geometry 2 is exactly equal before/after. `version.diff` reports shared ids `[1,2]`, no additions/removals, changed hash. |
| 9 | Unsupported tools, invalid parameters and failed dependencies | `test_a2_rejects_invalid_and_unsupported_requests`, `test_a2_failed_dependency_blocks_children_but_not_independent_task` | Unknown geometry, zero scale, wrong object type and unknown tool id are rejected. A→B→C: A fails, B/C blocked, independent D continues, contract failed, no variant. |
| 10 | Evidence reused across revisions or candidates is refused | `test_a2_second_revision_protects_untouched_object_and_rejects_stale_evidence` | Building a plan with the first revision's requirement raises stale/dimension mismatch instead of using the old evidence. |

## Composition evidence file

`composition_evidence.json` is produced by `build_evidence.py` and records a single continuous run:

- eight construction results and their real geometry ids/types;
- translate, rotate and duplicate identity maps;
- all measurement values, including `center_distance=30`, `boundary_distance=14` with `certified=true` and `boundary_distance` method, `angle=90`, `closure gap=30` for an open path;
- builtin constraint solve and an independent verify result;
- `non_target_preserved=true` and the SHA-256 of the untouched line;
- the registry counts (`a2_added=27`, `full_catalog=39`).

The evidence includes only values returned by the tools. No expected value is written into the evidence file.

## Why the boundary cases matter

- A circle pair can be measured by centre distance and boundary distance; the two numbers are different (30 vs 14) and both are kept.
- A Line–Line boundary distance is computed for diagnostics but marked `unverified`, so it cannot satisfy a requirement.
- A Bézier is stored as a spline with control points; the test asserts the real stored type rather than inventing a Bézier type.
- `measure.height` is separate from `measure.width_height` because a height requirement must not bind to a width evidence property.
- A failed acceptance plan and a failed dependency both stop formal delivery even though the candidate may contain valid partial geometry.
