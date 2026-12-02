# A2 tool contracts and trust boundary

The live registry is the authority. `tool_catalog.json` is generated from `CadToolPlatform.registry.descriptors_json()` by `build_catalog.py`; this document explains the conventions behind that JSON.

## Contract fields

Every A2 descriptor declares all of the following:

- stable `tool_id`, `title`, `capability`;
- JSON `input_schema` and `output_schema`;
- `applicable_object_types`;
- `precision` with a representation or grading statement and a unit;
- `side_effects`: `none` for measurement/query, `workspace_only` for construction, edit and solve;
- `permission_scope`: `cad.read` or `cad.write`;
- `allowed_roles`: generator and verifier for model-facing tools;
- `timeout_ms` and `max_output_objects`;
- `error_codes`;
- `status` (`available`, `unsupported`, `not_implemented`) and an optional reason.

A tool is `available` only when its adapter executes the existing production function. No descriptor is registered for a capability that exists only as a proposal.

`tool_catalog.json.adapter_locations` carries the same mapping per registered tool id.

| Tool family | A2 adapter | Production entry point |
| --- | --- | --- |
| `construct.*` | `a2_tools.py::_install_construction`, `_run_construction` | `cad_construction.py::execute_construction_plan` |
| `edit.*` | `a2_tools.py::_install_edits` | `incremental_cad.py::edit_candidate_geometries` |
| `measure.*` | `a2_tools.py::_install_measures` | `cad_geometric_predicates.py::measure_geometry` |
| `constraint.solve` | `a2_tools.py::_install_constraints` | `cad_constraint_solver.py::solve_geometric_constraints` |
| `constraint.verify` | `a2_tools.py::_install_constraints:verify/_residual` | `cad_geometric_predicates.py::measure_geometry` |
| `construct.line`, `construct.circle`, `edit.translate`, `measure.radius`, `measure.length`, `measure.distance` | A1 `tools.py` inherited adapters | existing construction/measurement functions |
| `scene.*`, `version.diff`, `transaction.persist_candidate` | A1 `tools.py` adapters | `scheme_a/scene.py`, project store and version diff |
| `edit.trim` | no adapter | explicit unsupported boundary |

## Units and identity

- Coordinates, lengths, radii and distances are millimetres (`mm`).
- Angles are degrees (`deg`).
- Areas are square millimetres (`mm2`).
- Counts are dimensionless (`count`).
- Geometry ids are integers inside one candidate; string forms may appear at the tool boundary.
- Evidence carries `scene_version`, `scene_revision`, `candidate_revision` and `geometry_hash`. A plan built for one revision cannot be replayed on another.

## Construction

| Tool | Authoritative input | Native representation | Limits |
| --- | --- | --- | --- |
| `construct.line` | start, end | line | zero-length rejected by the existing executor |
| `construct.polyline` | ordered vertices, optional `closed` | vertex polyline | no curve fitting |
| `construct.rectangle` | origin, width, height, optional rotation | closed vertex polyline | axis-aligned when rotation is 0 |
| `construct.centered_rectangle` | centre, width, height, optional rotation | closed vertex polyline | same |
| `construct.circle` | centre, radius | circle | radius must be positive |
| `construct.arc` | centre, radius, start/end angle, optional clockwise | arc | direction follows the existing arc contract |
| `construct.ellipse` | centre, major/minor radius, rotation, angle interval | parametric ellipse | no rational NURBS |
| `construct.bezier` | 3 or 4 control points | spline with explicit control points | stored as `spline`; no separate Bézier kernel |
| `construct.spline` | control points, degree, closed | B-spline | degree is passed through to the existing evaluator |
| `construct.composite_path` | ordered line/arc/Bézier/spline segments, closed, continuity | exact composite plus derived preview | preview is marked non-authoritative |
| `construct.rotational_path` | one sector, count, optional fit width/height | exact composite | closed rotational repetition |

The exact composite keeps member segments, parameter intervals and junction evidence. Its `vertices`/preview are for display and are never promoted to authority.

## Edit

All edits resolve explicit `geometry_ids`; the resolver rejects unknown or duplicate ids. Every result reports `added`, `removed`, `modified`, `preserved` and `source_map`.

| Tool | Parameters | Identity semantics |
| --- | --- | --- |
| `edit.translate` | dx, dy | one-to-one; targets are `modified`, all others `preserved` |
| `edit.rotate` | angle about the combined centre | one-to-one |
| `edit.scale` | positive uniform factor | one-to-one; non-uniform resize is rejected |
| `edit.duplicate` | direction, distance, optional placement | new ids; `source_map` records each source |
| `edit.mirror` | axis and coordinate | new ids for mirrored copies; originals preserved |
| `edit.delete` | ids | targets `removed`; all others `preserved` |
| `edit.array` | rectangular rows/columns/spacing or polar count/angle | new ids; `source_map` records copies |

`preserved` is computed by hashing every non-target object before and after execution. An object listed as preserved is byte-identical, not merely “not intentionally changed”.

## Measurement

| Tool | Semantics | Certified when |
| --- | --- | --- |
| `measure.center` | authoritative centre; returns `center_mm` as a pair | source geometry has a centre |
| `measure.endpoints` | start/end of a line or open outline | source is a line or outline |
| `measure.diameter` | circle/arc diameter | source has a radius |
| `measure.width_height` | axis-aligned width and height from bounds | bounds exist |
| `measure.height` | axis-aligned height only, property `height_mm` | bounds exist |
| `measure.angle` | acute and directed angle between two **lines** | both are straight lines |
| `measure.center_distance` | centre-to-centre distance | both centres exist |
| `measure.boundary_distance` | minimum boundary separation | exact certified pair only |
| `measure.area` | filled area | closed exact-vertex outline, circle, or exact composite |
| `measure.closure` | first/last gap and closed state | authoritative vertices exist |

`measure.width_height` exposes both numbers but its evidence property is `width_mm`; `measure.height` exists so a height requirement binds to `height_mm` with its own evidence. `measure.center` is informational: a centre point is not currently an `AcceptanceRequirement.property`, so A3 cannot bind a two-dimensional point through the current requirement schema. That is a declared gap, not a silently accepted x-only comparison.

`measure.boundary_distance` rejects Line–Line certification even though a lower-bound number can be computed. It returns `certified=false` with a null error bound for unsupported pairs; `AcceptanceVerifier` will not consume `unverified` evidence.

## Constraints

`constraint.capabilities` reports backends and supported kinds but never claims an execution. `constraint.solve` calls the selected backend and returns a full solve report. `constraint.verify` evaluates residuals against the current candidate and does not solve.

Supported native kinds: `center_distance`, `concentric`, `equal_radius`, `equal_size`, `parallel`, `perpendicular`.

Unsupported kinds are returned explicitly: `angle`, `coincident`, `tangent`, `symmetric`.

A requested backend is honored or rejected. If `planegcs`/`solvespace` is unavailable, the request fails; A2 does not silently substitute builtin. The default production backend and the graph flag are unchanged. The only place A2 asks for the native graph path is the isolated CI native gate.

## Trust boundary

`EvidenceLedger.issue()`, `CadToolPlatform.issue_context()` and transaction authorization are server-owned. They are not registered descriptors, so they do not appear in the model-facing catalog.

- A generator may call construct/edit/measure/constraint tools.
- A verifier may call read/measure/verify tools and cannot mutate geometry.
- Only the `transaction` role may call `transaction.persist_candidate`.
- The transaction tool requires the server-owned candidate workspace and the exact verified acceptance plan (task, project, candidate, scene revision, geometry hash, candidate revision).
- A submitted role cannot promote itself. A forged issuer tool id is `TOOL_NOT_FOUND`.
- No public tool returns the HMAC key or lets a caller mint a trusted mathematical evidence record.

These checks are covered by `test_tools_permissions.py` and `test_a1_final_checks.py`; they are a precondition for A3, not a replacement for a future authentication system.

## Execution coverage for available A2 tools

Every tool marked `available` has a direct call in `backend/tests/scheme_a/test_a2_tools.py` unless it is an inherited A1 tool already covered by the A1 suite. No tool is marked available from a descriptor alone.

| Family | Tool ids | Direct test |
| --- | --- | --- |
| Construct | `construct.polyline`, `construct.rectangle`, `construct.arc`, `construct.bezier`, `construct.spline` | `test_a2_constructs_multiple_native_geometry_kinds` |
| Construct | `construct.composite_path` | `test_a2_composite_path_preserves_exact_members` |
| Construct | `construct.centered_rectangle`, `construct.ellipse`, `construct.rotational_path` | `test_a2_remaining_construction_tools_execute` |
| Edit | `edit.translate`, `edit.rotate`, `edit.duplicate`, `edit.mirror`, `edit.delete`, `edit.array` (rectangular) | `test_a2_edits_preserve_identity_and_non_targets` |
| Edit | `edit.scale`, `edit.array` (polar) | `test_a2_scale_and_polar_array_execute` |
| Measure | `measure.center`, `measure.endpoints`, `measure.diameter`, `measure.width_height`, `measure.height`, `measure.angle`, `measure.center_distance`, `measure.boundary_distance`, `measure.area`, `measure.closure` | `test_a2_measurements_distinguish_semantics` |
| Constraint | `constraint.solve`, `constraint.verify` (builtin) | `test_a2_native_constraint_solve_and_independent_verify` |
| Constraint | `constraint.solve` (PlaneGCS) | `test_a2_native_planegcs_tool_executes_real_native_path` |
