"""Isolated native PlaneGCS/SolveSpace worker.

The worker speaks JSON over stdin/stdout so a native crash, solver assertion,
or ABI mismatch cannot take down the FastAPI process.  It only mutates the
declared target geometry; the caller independently verifies every residual.
"""

from __future__ import annotations

import json
import math
import sys
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

# Keep one authoritative geometry operation layer.  The worker must not grow a
# second, subtly different implementation of exact-composite translation,
# rotation, scaling or arc-angle updates.
from app.cad_constraint_solver import _center, _rotate, _scale, _size, _translate


def _direction(geometry: dict[str, Any]) -> tuple[float, float]:
    exact = geometry.get("exact_composite")
    if isinstance(exact, dict):
        from app.exact_composite import _tangent

        for segment in exact.get("segments") or []:
            if segment.get("kind") == "line":
                start, end = segment["start"], segment["end"]
                return (
                    float(end["x"]) - float(start["x"]),
                    float(end["y"]) - float(start["y"]),
                )
            if segment.get("kind") in {"bezier", "spline", "arc"}:
                return _tangent(segment, 0.0)
        raise ValueError("exact composite has no direction-bearing member")
    if geometry.get("type") == "line":
        start, end = geometry["start"], geometry["end"]
    elif geometry.get("type") == "polyline" and len(geometry.get("vertices") or []) >= 2:
        start, end = geometry["vertices"][0], geometry["vertices"][1]
    elif geometry.get("type") == "ellipse" and isinstance(geometry.get("major_axis"), dict):
        axis = geometry["major_axis"]
        return float(axis["x"]), float(axis["y"])
    else:
        raise ValueError("direction constraint requires a linear geometry")
    return float(end["x"]) - float(start["x"]), float(end["y"]) - float(start["y"])


@dataclass
class _SketchEntity:
    geometry_id: int
    center_id: Any
    old_center: tuple[float, float]
    direction_point_id: Any | None = None
    line_id: Any | None = None
    old_angle: float = 0.0
    radius_param_id: Any | None = None
    circle_id: Any | None = None
    old_radius: float = 0.0


def _add_entity(
    sketch: Any,
    geometry: dict[str, Any],
    *,
    center_free: bool,
    direction_required: bool,
    direction_free: bool,
    radius_required: bool,
    radius_free: bool,
) -> _SketchEntity:
    cx, cy = _center(geometry)
    center_id = (
        sketch.add_point(cx, cy) if center_free
        else sketch.add_fixed_point(cx, cy)
    )
    entity = _SketchEntity(
        geometry_id=int(geometry["id"]),
        center_id=center_id,
        old_center=(cx, cy),
    )
    if direction_required:
        dx, dy = _direction(geometry)
        length = math.hypot(dx, dy)
        if not math.isfinite(length) or length <= 1e-12:
            raise ValueError(f"geometry {entity.geometry_id} has a degenerate direction")
        end_id = (
            sketch.add_point(cx + dx, cy + dy) if direction_free
            else sketch.add_fixed_point(cx + dx, cy + dy)
        )
        if direction_free:
            sketch.set_p2p_distance(center_id, end_id, length)
        entity.direction_point_id = end_id
        entity.line_id = sketch.add_line(center_id, end_id)
        entity.old_angle = math.atan2(dy, dx)
    if radius_required:
        if geometry.get("exact_composite"):
            raise ValueError("equal_radius does not apply to exact composite paths")
        if geometry.get("type") not in {"circle", "arc"}:
            raise ValueError("equal_radius requires circles or arcs")
        radius = float(geometry["radius"])
        radius_param = (
            sketch.add_param(radius) if radius_free
            else sketch.add_fixed_param(radius)
        )
        entity.radius_param_id = radius_param
        entity.circle_id = sketch.add_circle(center_id, radius_param)
        entity.old_radius = radius
    return entity


def _geometry_by_ref(
    geometries: list[dict[str, Any]], symbol_table: dict[str, list[int]], ref: str,
) -> dict[str, Any]:
    ids = symbol_table.get(ref) or []
    if len(ids) != 1:
        raise ValueError(f"native constraint reference {ref!r} is not a single geometry")
    geometry_id = int(ids[0])
    return next(item for item in geometries if int(item.get("id", -1)) == geometry_id)


def _planegcs_pair(kind: str, target: dict[str, Any], reference: dict[str, Any], distance: float) -> dict[str, Any]:
    from planegcs import Sketch, SolveStatus

    sketch = Sketch()
    if kind in {"concentric", "center_distance"}:
        rx, ry = _center(reference)
        tx, ty = _center(target)
        reference_point = sketch.add_fixed_point(rx, ry)
        target_point = sketch.add_point(tx, ty)
        if kind == "concentric":
            sketch.coincident(target_point, reference_point)
        else:
            sketch.set_p2p_distance(reference_point, target_point, distance)
        status = sketch.solve()
        sx, sy = sketch.get_point(target_point)
        _translate(target, sx - tx, sy - ty)
    elif kind in {"parallel", "perpendicular"}:
        rdx, rdy = _direction(reference)
        tdx, tdy = _direction(target)
        target_length = math.hypot(tdx, tdy)
        origin = sketch.add_fixed_point(0.0, 0.0)
        ref_end = sketch.add_fixed_point(rdx, rdy)
        target_end = sketch.add_point(tdx, tdy)
        ref_line = sketch.add_line(origin, ref_end)
        target_line = sketch.add_line(origin, target_end)
        sketch.set_p2p_distance(origin, target_end, target_length)
        if kind == "parallel":
            sketch.parallel(target_line, ref_line)
        else:
            sketch.perpendicular(target_line, ref_line)
        status = sketch.solve()
        sx, sy = sketch.get_point(target_end)
        old_angle = math.atan2(tdy, tdx)
        _rotate(target, math.atan2(sy, sx) - old_angle)
    elif kind == "equal_radius":
        if target.get("type") not in {"circle", "arc"} or reference.get("type") not in {"circle", "arc"}:
            raise ValueError("equal_radius requires circles or arcs")
        c1 = sketch.add_fixed_point(0.0, 0.0)
        c2 = sketch.add_fixed_point(10.0, 0.0)
        r1 = sketch.add_fixed_param(float(reference["radius"]))
        r2 = sketch.add_param(float(target["radius"]))
        circle1 = sketch.add_circle(c1, r1)
        circle2 = sketch.add_circle(c2, r2)
        sketch.equal_radius_cc(circle2, circle1)
        status = sketch.solve()
        target["radius"] = float(sketch.get_circle(circle2).radius)
    else:
        raise ValueError(f"unsupported PlaneGCS constraint: {kind}")
    diagnosis = sketch.diagnose()
    if status not in {SolveStatus.Success, SolveStatus.Converged}:
        raise RuntimeError(f"PlaneGCS solve failed: {status}")
    return {
        "status": status.name.lower(),
        "degrees_of_freedom": int(diagnosis.dof),
        "conflicting": [int(value) for value in diagnosis.conflicting],
        "redundant": [int(value) for value in diagnosis.redundant],
    }


def _slvs_point(slvs: Any, entity: dict[str, Any]) -> tuple[float, float]:
    return (
        float(slvs.get_param_value(int(entity["param"][0]))),
        float(slvs.get_param_value(int(entity["param"][1]))),
    )


def _solvespace_pair(kind: str, target: dict[str, Any], reference: dict[str, Any], distance: float) -> dict[str, Any]:
    import slvs

    slvs.clear_sketch()
    workplane = slvs.add_base_2d(1)
    if kind in {"concentric", "center_distance"}:
        rx, ry = _center(reference)
        tx, ty = _center(target)
        reference_point = slvs.add_point_2d(1, rx, ry, workplane)
        target_point = slvs.add_point_2d(2, tx, ty, workplane)
        if kind == "concentric":
            slvs.coincident(2, target_point, reference_point, workplane)
        else:
            slvs.distance(2, reference_point, target_point, distance, workplane)
        result, failed = slvs.solve_sketch(2, True)
        sx, sy = _slvs_point(slvs, target_point)
        _translate(target, sx - tx, sy - ty)
    elif kind in {"parallel", "perpendicular"}:
        rdx, rdy = _direction(reference)
        tdx, tdy = _direction(target)
        length = math.hypot(tdx, tdy)
        ref_start = slvs.add_point_2d(1, 0.0, 0.0, workplane)
        ref_end = slvs.add_point_2d(1, rdx, rdy, workplane)
        target_start = slvs.add_point_2d(1, 0.0, 0.0, workplane)
        target_end = slvs.add_point_2d(2, tdx, tdy, workplane)
        ref_line = slvs.add_line_2d(1, ref_start, ref_end, workplane)
        target_line = slvs.add_line_2d(2, target_start, target_end, workplane)
        slvs.distance(2, target_start, target_end, length, workplane)
        if kind == "parallel":
            slvs.parallel(2, target_line, ref_line, workplane)
        else:
            slvs.perpendicular(2, target_line, ref_line, workplane)
        result, failed = slvs.solve_sketch(2, True)
        sx, sy = _slvs_point(slvs, target_end)
        _rotate(target, math.atan2(sy, sx) - math.atan2(tdy, tdx))
    elif kind == "equal_radius":
        if target.get("type") not in {"circle", "arc"} or reference.get("type") not in {"circle", "arc"}:
            raise ValueError("equal_radius requires circles or arcs")
        ref_start = slvs.add_point_2d(1, 0.0, 0.0, workplane)
        ref_end = slvs.add_point_2d(1, float(reference["radius"]), 0.0, workplane)
        target_start = slvs.add_point_2d(1, 0.0, 10.0, workplane)
        target_end = slvs.add_point_2d(2, float(target["radius"]), 10.0, workplane)
        ref_line = slvs.add_line_2d(1, ref_start, ref_end, workplane)
        target_line = slvs.add_line_2d(2, target_start, target_end, workplane)
        slvs.equal(2, target_line, ref_line, workplane)
        result, failed = slvs.solve_sketch(2, True)
        sx, sy = _slvs_point(slvs, target_end)
        target["radius"] = math.hypot(sx, sy - 10.0)
    else:
        raise ValueError(f"unsupported SolveSpace constraint: {kind}")
    flag = int(result.get("result", -1))
    if flag not in {int(slvs.ResultFlag.OKAY), int(slvs.ResultFlag.REDUNDANT_OKAY)}:
        raise RuntimeError(f"SolveSpace solve failed: flag={flag}, failed={failed}")
    return {
        "status": "solved" if flag == int(slvs.ResultFlag.OKAY) else "redundant_okay",
        "degrees_of_freedom": int(result.get("dof", 0)),
        "failed_constraint_handles": [int(value) for value in failed],
    }


def _planegcs_whole_component(
    geometries: list[dict[str, Any]], component: dict[str, Any], unit_scale: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Register every entity and constraint of one component in one sketch."""
    from planegcs import Sketch, SolveStatus

    by_id = {int(item.get("id", -1)): item for item in geometries}
    edge_rows = list(component.get("edges") or [])
    native_edges: list[dict[str, Any]] = []
    reports: dict[str, dict[str, Any]] = {}
    for edge in edge_rows:
        constraint = edge["constraint"]
        if str(constraint["kind"]) == "equal_size":
            target = by_id[int(edge["target_geometry_id"])]
            reference = by_id[int(edge["reference_geometry_id"])]
            target_width, target_height = _size(target)
            reference_width, reference_height = _size(reference)
            if target_width <= 0 or target_height <= 0:
                raise ValueError("equal-size target is degenerate")
            _scale(
                target,
                reference_width / target_width,
                reference_height / target_height,
            )
            reports[str(edge["constraint_id"])] = {
                "constraint_id": edge["constraint_id"],
                "status": "builtin_fallback",
                "reason": "native backends do not expose a generic bounding-box equal-size primitive",
            }
            continue
        native_edges.append(edge)

    if not native_edges:
        ordered = [reports[str(edge["constraint_id"])] for edge in edge_rows]
        return ordered, {
            "component_id": component["component_id"],
            "constraints": ordered,
            "degrees_of_freedom": None,
            "solver_conflicting_handles": [],
            "solver_redundant_handles": [],
        }

    target_ids = {int(value) for value in component.get("target_geometry_ids") or []}
    center_free: set[int] = set()
    direction_required: set[int] = set()
    direction_free: set[int] = set()
    radius_required: set[int] = set()
    radius_free: set[int] = set()
    for edge in native_edges:
        kind = str(edge["constraint"]["kind"])
        target_id = int(edge["target_geometry_id"])
        reference_id = int(edge["reference_geometry_id"])
        if kind in {"concentric", "center_distance"}:
            center_free.add(target_id)
        elif kind in {"parallel", "perpendicular"}:
            direction_required.update({target_id, reference_id})
            direction_free.add(target_id)
        elif kind == "equal_radius":
            radius_required.update({target_id, reference_id})
            radius_free.add(target_id)
        else:
            raise ValueError(f"unsupported PlaneGCS constraint: {kind}")

    sketch = Sketch()
    entities: dict[int, _SketchEntity] = {}
    for geometry_id in component.get("geometry_ids") or []:
        geometry_id = int(geometry_id)
        entities[geometry_id] = _add_entity(
            sketch,
            by_id[geometry_id],
            center_free=geometry_id in center_free,
            direction_required=geometry_id in direction_required,
            direction_free=geometry_id in direction_free,
            radius_required=geometry_id in radius_required,
            radius_free=geometry_id in radius_free,
        )

    for edge in native_edges:
        constraint = edge["constraint"]
        kind = str(constraint["kind"])
        target = entities[int(edge["target_geometry_id"])]
        reference = entities[int(edge["reference_geometry_id"])]
        if kind == "concentric":
            sketch.coincident(target.center_id, reference.center_id)
        elif kind == "center_distance":
            distance = float(constraint.get("distance", 0.0)) * float(unit_scale)
            tx, ty = target.old_center
            rx, ry = reference.old_center
            angle = math.atan2(ty - ry, tx - rx) if math.hypot(tx - rx, ty - ry) > 1e-12 else 0.0
            sketch.p2p_distance(
                reference.center_id, target.center_id, sketch.add_fixed_param(distance),
            )
            # The CAD constraint preserves the current centre-to-centre bearing;
            # without this the solver is free to rotate an underconstrained
            # distance around the reference.
            sketch.set_p2p_angle(reference.center_id, target.center_id, angle)
        elif kind in {"parallel", "perpendicular"}:
            if target.line_id is None or reference.line_id is None:
                raise ValueError("parallel/perpendicular requires a direction-bearing entity")
            if kind == "parallel":
                sketch.parallel(target.line_id, reference.line_id)
            else:
                sketch.perpendicular(target.line_id, reference.line_id)
        elif kind == "equal_radius":
            sketch.equal_radius_cc(target.circle_id, reference.circle_id)
        else:
            raise ValueError(f"unsupported PlaneGCS constraint: {kind}")

    status = sketch.solve()
    diagnosis = sketch.diagnose()
    if status not in {SolveStatus.Success, SolveStatus.Converged}:
        raise RuntimeError(
            "PlaneGCS whole-sketch solve failed: "
            f"{status}; dof={int(diagnosis.dof)}; "
            f"conflicting={list(diagnosis.conflicting)}; "
            f"redundant={list(diagnosis.redundant)}"
        )

    updates: dict[int, tuple[tuple[float, float], float | None, float | None]] = {}
    for geometry_id in target_ids:
        entity = entities.get(geometry_id)
        if entity is None:
            continue
        center_x, center_y = sketch.get_point(entity.center_id)
        new_angle = None
        if entity.direction_point_id is not None:
            direction_x, direction_y = sketch.get_point(entity.direction_point_id)
            new_angle = math.atan2(
                float(direction_y) - float(center_y),
                float(direction_x) - float(center_x),
            )
        new_radius = None
        if entity.circle_id is not None:
            new_radius = float(sketch.get_circle(entity.circle_id).radius)
        updates[geometry_id] = ((center_x, center_y), new_angle, new_radius)

    for geometry_id, (center, new_angle, new_radius) in updates.items():
        geometry = by_id[geometry_id]
        entity = entities[geometry_id]
        dx = float(center[0]) - entity.old_center[0]
        dy = float(center[1]) - entity.old_center[1]
        if abs(dx) > 1e-12 or abs(dy) > 1e-12:
            _translate(geometry, dx, dy)
        if new_angle is not None:
            delta = math.atan2(
                math.sin(new_angle - entity.old_angle),
                math.cos(new_angle - entity.old_angle),
            )
            if abs(delta) > 1e-12:
                _rotate(geometry, delta)
        if new_radius is not None:
            geometry["radius"] = new_radius

    for edge in native_edges:
        reports[str(edge["constraint_id"])] = {
            "constraint_id": edge["constraint_id"],
            "status": status.name.lower(),
            "component_id": component["component_id"],
            "degrees_of_freedom": int(diagnosis.dof),
            "solver_conflicting_handles": [int(value) for value in diagnosis.conflicting],
            "solver_redundant_handles": [int(value) for value in diagnosis.redundant],
        }
    ordered = [reports[str(edge["constraint_id"])] for edge in edge_rows]
    return ordered, {
        "component_id": component["component_id"],
        "constraints": ordered,
        "degrees_of_freedom": int(diagnosis.dof),
        "solver_conflicting_handles": [int(value) for value in diagnosis.conflicting],
        "solver_redundant_handles": [int(value) for value in diagnosis.redundant],
    }


def _run_constraint_graph(payload: dict[str, Any]) -> dict[str, Any]:
    backend = str(payload["backend"])
    if backend != "planegcs":
        raise ValueError("whole-sketch solving currently supports only PlaneGCS")
    geometries = deepcopy(payload["geometries"])
    component_reports: list[dict[str, Any]] = []
    flat_reports: list[dict[str, Any]] = []
    for component in payload.get("components") or []:
        reports, component_report = _planegcs_whole_component(
            geometries, component, float(payload["unit_scale"]),
        )
        component_reports.append(component_report)
        flat_reports.extend(reports)
    return {
        "schema": "cad.native-constraint-result.v1",
        "backend": backend,
        "mode": "constraint_graph",
        "geometries": geometries,
        "components": component_reports,
        "constraints": flat_reports,
    }


def run(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("mode") == "constraint_graph":
        return _run_constraint_graph(payload)
    backend = str(payload["backend"])
    geometries = deepcopy(payload["geometries"])
    symbol_table = payload["symbol_table"]
    reports: list[dict[str, Any]] = []
    for constraint in payload["constraints"]:
        kind = str(constraint["kind"])
        if kind == "equal_size":
            target = _geometry_by_ref(
                geometries, symbol_table, str(constraint["target_ref"]),
            )
            reference = _geometry_by_ref(
                geometries, symbol_table, str(constraint["reference_ref"]),
            )
            target_width, target_height = _size(target)
            reference_width, reference_height = _size(reference)
            if target_width <= 0 or target_height <= 0:
                raise ValueError("equal-size target is degenerate")
            _scale(
                target,
                reference_width / target_width,
                reference_height / target_height,
            )
            reports.append({
                "constraint_id": constraint["constraint_id"],
                "status": "builtin_fallback",
                "reason": "native backends do not expose a generic bounding-box equal-size primitive",
            })
            continue
        target = _geometry_by_ref(geometries, symbol_table, str(constraint["target_ref"]))
        reference = _geometry_by_ref(geometries, symbol_table, str(constraint["reference_ref"]))
        distance = float(constraint.get("distance", 0.0)) * float(payload["unit_scale"])
        if backend == "planegcs":
            report = _planegcs_pair(kind, target, reference, distance)
        elif backend == "solvespace":
            report = _solvespace_pair(kind, target, reference, distance)
        else:
            raise ValueError(f"unknown native backend: {backend}")
        reports.append({"constraint_id": constraint["constraint_id"], **report})
    return {
        "schema": "cad.native-constraint-result.v1",
        "backend": backend,
        "geometries": geometries,
        "constraints": reports,
    }


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        json.dump(run(payload), sys.stdout, ensure_ascii=False, separators=(",", ":"))
        return 0
    except Exception as exc:
        json.dump({
            "schema": "cad.native-constraint-error.v1",
            "error_type": type(exc).__name__,
            "message": str(exc),
        }, sys.stdout, ensure_ascii=False, separators=(",", ":"))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
