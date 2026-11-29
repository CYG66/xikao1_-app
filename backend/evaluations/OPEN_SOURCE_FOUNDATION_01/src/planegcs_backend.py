"""Real PlaneGCS whole-sketch solver for the POC constraint graph.

The production adapter in ``app.native_constraint_worker`` currently creates a
fresh local sketch for each pair of geometries.  This module instead registers
all entities and all constraints of a connected sketch into one PlaneGCS
``Sketch`` and solves it once.  Every result is read back into the POC IR and
checked by ``poc_ir.constraint_residual`` independently of PlaneGCS status.
"""
from __future__ import annotations

import math
import time
import tracemalloc
from dataclasses import asdict, dataclass, field
from typing import Any

from planegcs import Sketch as PlaneGCSSketch
from planegcs import SolveStatus

from poc_ir import Arc, Circle, Constraint, Line, Point, Sketch, all_residuals, fixed_entity_deltas


@dataclass
class SolveReport:
    case: str
    status: str
    solver_success: bool
    all_constraints_satisfied: bool
    dof: int | None
    conflicting: list[int] = field(default_factory=list)
    redundant: list[int] = field(default_factory=list)
    partially_redundant: list[int] = field(default_factory=list)
    conflicting_constraint_ids: list[str] = field(default_factory=list)
    residual_failed_constraint_ids: list[str] = field(default_factory=list)
    redundant_constraint_ids: list[str] = field(default_factory=list)
    conflicting_info: list[dict[str, Any]] = field(default_factory=list)
    redundant_info: list[dict[str, Any]] = field(default_factory=list)
    partially_redundant_info: list[dict[str, Any]] = field(default_factory=list)
    constraint_errors: dict[str, float | None] = field(default_factory=dict)
    residuals: list[dict[str, Any]] = field(default_factory=list)
    fixed_entity_deltas: list[dict[str, Any]] = field(default_factory=list)
    elapsed_ms: float = 0.0
    peak_memory_kb: float = 0.0
    geometry: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _fixed_point_ids(sketch: Sketch) -> set[str]:
    fixed = {ref for ref, point in sketch.points.items() if point.fixed}
    for line in sketch.lines.values():
        if line.fixed:
            fixed.add(line.start)
            fixed.add(line.end)
    for circle in sketch.circles.values():
        if circle.fixed:
            fixed.add(circle.center)
    for arc in sketch.arcs.values():
        if arc.fixed:
            fixed.add(arc.center)
    return fixed


def _point_id(sketch: Sketch, ref: str) -> str:
    if ref in sketch.points:
        return ref
    if ref in sketch.circles:
        return sketch.circles[ref].center
    if ref in sketch.arcs:
        return sketch.arcs[ref].center
    raise KeyError(f"no point backing entity: {ref}")


def _add_points(sketch: Sketch, plane: PlaneGCSSketch, fixed_ids: set[str]) -> dict[str, Any]:
    ids: dict[str, Any] = {}
    for ref, point in sketch.points.items():
        ids[ref] = (
            plane.add_fixed_point(point.x, point.y)
            if ref in fixed_ids
            else plane.add_point(point.x, point.y)
        )
    return ids


def _add_lines(sketch: Sketch, plane: PlaneGCSSketch, point_ids: dict[str, Any]) -> dict[str, Any]:
    ids: dict[str, Any] = {}
    for ref, line in sketch.lines.items():
        ids[ref] = plane.add_line(point_ids[line.start], point_ids[line.end])
    return ids


def _add_circles(sketch: Sketch, plane: PlaneGCSSketch, point_ids: dict[str, Any]) -> dict[str, Any]:
    ids: dict[str, Any] = {}
    for ref, circle in sketch.circles.items():
        center_id = point_ids[circle.center]
        radius_id = (
            plane.add_fixed_param(float(circle.radius))
            if circle.fixed
            else plane.add_param(float(circle.radius))
        )
        ids[ref] = plane.add_circle(center_id, radius_id)
        # Keep a record of the parameter id for debugging / audit.
        ids[f"{ref}::radius_param"] = radius_id
    return ids


def _add_arcs(sketch: Sketch, plane: PlaneGCSSketch, point_ids: dict[str, Any]) -> dict[str, Any]:
    ids: dict[str, Any] = {}
    for ref, arc in sketch.arcs.items():
        cx, cy = sketch.center(arc.center)
        a0 = math.radians(arc.start_angle_deg)
        a1 = math.radians(arc.end_angle_deg)
        start = plane.add_point(cx + arc.radius * math.cos(a0), cy + arc.radius * math.sin(a0))
        end = plane.add_point(cx + arc.radius * math.cos(a1), cy + arc.radius * math.sin(a1))
        if arc.fixed:
            radius_id = plane.add_fixed_param(float(arc.radius))
            a0_id = plane.add_fixed_param(float(arc.start_angle_deg))
            a1_id = plane.add_fixed_param(float(arc.end_angle_deg))
        else:
            radius_id = plane.add_param(float(arc.radius))
            a0_id = plane.add_param(float(arc.start_angle_deg))
            a1_id = plane.add_param(float(arc.end_angle_deg))
        ids[ref] = plane.add_arc(
            point_ids[arc.center], start, end, radius_id, a0_id, a1_id,
        )
        ids[f"{ref}::radius_param"] = radius_id
        ids[f"{ref}::start_angle_param"] = a0_id
        ids[f"{ref}::end_angle_param"] = a1_id
    return ids


def _line(sketch: Sketch, ref: str) -> Line:
    if ref not in sketch.lines:
        raise ValueError(f"constraint requires a line: {ref}")
    return sketch.lines[ref]


def _add_constraints(
    sketch: Sketch,
    plane: PlaneGCSSketch,
    point_ids: dict[str, Any],
    line_ids: dict[str, Any],
    circle_ids: dict[str, Any],
    arc_ids: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    tags: dict[str, Any] = {}
    added: dict[str, str] = {}
    for constraint in sketch.constraints:
        kind = constraint.kind
        refs = constraint.refs
        if kind == "fixed":
            continue
        if kind == "coincident":
            tag = plane.coincident(
                point_ids[_point_id(sketch, refs[0])],
                point_ids[_point_id(sketch, refs[1])],
            )
        elif kind in {"horizontal", "vertical"}:
            line = _line(sketch, refs[0])
            tag = getattr(plane, kind)(line_ids[line.id])
        elif kind in {"parallel", "perpendicular"}:
            l1 = _line(sketch, refs[0])
            l2 = _line(sketch, refs[1])
            tag = getattr(plane, kind)(line_ids[l1.id], line_ids[l2.id])
        elif kind == "length":
            line = _line(sketch, refs[0])
            tag = plane.set_p2p_distance(
                point_ids[line.start], point_ids[line.end], float(constraint.value),
            )
        elif kind == "distance":
            tag = plane.set_p2p_distance(
                point_ids[_point_id(sketch, refs[0])],
                point_ids[_point_id(sketch, refs[1])],
                float(constraint.value),
            )
        elif kind == "radius":
            ref = refs[0]
            if ref in sketch.circles:
                tag = plane.set_circle_radius(circle_ids[ref], float(constraint.value))
            elif ref in sketch.arcs:
                tag = plane.set_arc_radius(arc_ids[ref], float(constraint.value))
            else:
                raise ValueError(f"radius requires circle or arc: {ref}")
        elif kind == "concentric":
            tag = plane.coincident(
                point_ids[_point_id(sketch, refs[0])],
                point_ids[_point_id(sketch, refs[1])],
            )
        elif kind == "equal_radius":
            a, b = refs[:2]
            if a in sketch.circles and b in sketch.circles:
                tag = plane.equal_radius_cc(circle_ids[a], circle_ids[b])
            elif a in sketch.arcs and b in sketch.arcs:
                tag = plane.equal_radius_aa(arc_ids[a], arc_ids[b])
            elif a in sketch.circles and b in sketch.arcs:
                tag = plane.equal_radius_ca(circle_ids[a], arc_ids[b])
            elif a in sketch.arcs and b in sketch.circles:
                tag = plane.equal_radius_ca(circle_ids[b], arc_ids[a])
            else:
                raise ValueError(f"equal_radius refs unsupported: {refs}")
        elif kind in {"tangent_line_circle", "tangent_line_arc"}:
            line_ref = next(ref for ref in refs if ref in sketch.lines)
            curve_ref = next(ref for ref in refs if ref != line_ref)
            if curve_ref in sketch.circles:
                tag = plane.tangent_line_circle(line_ids[line_ref], circle_ids[curve_ref])
            else:
                tag = plane.tangent_line_arc(line_ids[line_ref], arc_ids[curve_ref])
        elif kind == "tangent_circle_arc":
            circle_ref = next(ref for ref in refs if ref in sketch.circles)
            arc_ref = next(ref for ref in refs if ref in sketch.arcs)
            tag = plane.tangent_circle_arc(circle_ids[circle_ref], arc_ids[arc_ref])
        elif kind in {"tangent_arc_arc", "tangent_circle_circle"}:
            a, b = refs[:2]
            if kind == "tangent_arc_arc":
                tag = plane.tangent_arc_arc(arc_ids[a], arc_ids[b])
            else:
                tag = plane.tangent_circle_circle(circle_ids[a], circle_ids[b])
        else:
            raise ValueError(f"unsupported constraint kind: {kind}")
        tags[constraint.id] = tag
        added[constraint.id] = kind
    return tags, added


def _read_back(plane: PlaneGCSSketch, sketch: Sketch, point_ids, line_ids, circle_ids, arc_ids) -> None:
    for ref, point_id in point_ids.items():
        x, y = plane.get_point(point_id)
        sketch.points[ref].x = float(x)
        sketch.points[ref].y = float(y)
    for ref, line_id in line_ids.items():
        info = plane.get_line(line_id)
        sketch.points[sketch.lines[ref].start].x = float(info.p1[0])
        sketch.points[sketch.lines[ref].start].y = float(info.p1[1])
        sketch.points[sketch.lines[ref].end].x = float(info.p2[0])
        sketch.points[sketch.lines[ref].end].y = float(info.p2[1])
    for ref, circle_id in circle_ids.items():
        if ref.endswith("::radius_param"):
            continue
        info = plane.get_circle(circle_id)
        sketch.points[sketch.circles[ref].center].x = float(info.center[0])
        sketch.points[sketch.circles[ref].center].y = float(info.center[1])
        sketch.circles[ref].radius = float(info.radius)
    for ref, arc_id in arc_ids.items():
        if ref.endswith("::radius_param") or ref.endswith("_param"):
            continue
        info = plane.get_arc(arc_id)
        sketch.points[sketch.arcs[ref].center].x = float(info.center[0])
        sketch.points[sketch.arcs[ref].center].y = float(info.center[1])
        sketch.arcs[ref].radius = float(info.radius)
        sketch.arcs[ref].start_angle_deg = float(info.start_angle)
        sketch.arcs[ref].end_angle_deg = float(info.end_angle)


def solve_sketch(sketch: Sketch) -> SolveReport:
    """Solve one complete sketch (or one connected component) in one call."""
    case = sketch.name
    errors: list[str] = []
    tracemalloc.start()
    started = time.perf_counter()
    initial = sketch.clone()
    solved = sketch.clone()
    plane = PlaneGCSSketch()
    point_ids: dict[str, Any] = {}
    line_ids: dict[str, Any] = {}
    circle_ids: dict[str, Any] = {}
    arc_ids: dict[str, Any] = {}
    tags: dict[str, Any] = {}
    status_name = "not_run"
    diagnosis = None
    try:
        fixed_ids = _fixed_point_ids(solved)
        point_ids = _add_points(solved, plane, fixed_ids)
        line_ids = _add_lines(solved, plane, point_ids)
        circle_ids = _add_circles(solved, plane, point_ids)
        arc_ids = _add_arcs(solved, plane, point_ids)
        tags, _ = _add_constraints(solved, plane, point_ids, line_ids, circle_ids, arc_ids)
        status = plane.solve()
        status_name = getattr(status, "name", str(status)).lower()
        try:
            diagnosis = plane.diagnose()
        except Exception as exc:  # diagnosis must never hide the actual solve result
            errors.append(f"diagnose_failed: {exc}")
        _read_back(plane, solved, point_ids, line_ids, circle_ids, arc_ids)
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    solver_success = status_name in {"success", "converged"}
    residuals = all_residuals(solved) if not errors else []
    fixed_deltas = fixed_entity_deltas(initial, solved)
    all_satisfied = (
        not errors and bool(residuals) and all(item["verified"] for item in residuals)
        and all(item["max_delta"] <= 1e-6 for item in fixed_deltas)
    )
    constraint_errors: dict[str, float | None] = {}
    for cid, tag in tags.items():
        try:
            constraint_errors[cid] = abs(float(plane.constraint_error(tag)))
        except Exception:
            constraint_errors[cid] = None

    conflicting = list(getattr(diagnosis, "conflicting", []) or []) if diagnosis else []
    redundant = list(getattr(diagnosis, "redundant", []) or []) if diagnosis else []
    partially_redundant = list(getattr(diagnosis, "partially_redundant", []) or []) if diagnosis else []

    def info_dicts(name: str) -> list[dict[str, Any]]:
        values = getattr(diagnosis, name, []) if diagnosis else []
        result: list[dict[str, Any]] = []
        for item in values or []:
            tag = getattr(item, "tag", None)
            result.append({
                "tag": tag,
                "constraint_id": next((cid for cid, value in tags.items() if value == tag), None),
                "type_name": getattr(item, "type_name", None),
                "entities": list(getattr(item, "entities", []) or []),
                "driving": getattr(item, "driving", None),
            })
        return result

    conflict_info = info_dicts("conflicting_info")
    redundant_info = info_dicts("redundant_info")
    partial_info = info_dicts("partially_redundant_info")
    return SolveReport(
        case=case,
        status=status_name,
        solver_success=solver_success,
        all_constraints_satisfied=all_satisfied,
        dof=int(getattr(diagnosis, "dof")) if diagnosis is not None else None,
        conflicting=conflicting,
        redundant=redundant,
        partially_redundant=partially_redundant,
        conflicting_constraint_ids=[
            item["constraint_id"] for item in conflict_info if item["constraint_id"]
        ],
        residual_failed_constraint_ids=[
            item["constraint_id"] for item in residuals if not item["verified"]
        ],
        redundant_constraint_ids=[
            item["constraint_id"] for item in redundant_info if item["constraint_id"]
        ],
        conflicting_info=conflict_info,
        redundant_info=redundant_info,
        partially_redundant_info=partial_info,
        constraint_errors=constraint_errors,
        residuals=residuals,
        fixed_entity_deltas=fixed_deltas,
        elapsed_ms=elapsed_ms,
        peak_memory_kb=peak / 1024.0,
        geometry=solved.to_dict(),
        error="; ".join(errors) if errors else None,
    )


def rectangle_case() -> Sketch:
    sketch = Sketch("rectangle_simultaneous")
    sketch.add_point(Point("p0", 0.0, 0.0, fixed=True))
    sketch.add_point(Point("p1", 9.7, 0.4))
    sketch.add_point(Point("p2", 10.4, 5.7))
    sketch.add_point(Point("p3", -0.3, 6.2))
    sketch.add_line(Line("bottom", "p0", "p1"))
    sketch.add_line(Line("right", "p1", "p2"))
    sketch.add_line(Line("top", "p2", "p3"))
    sketch.add_line(Line("left", "p3", "p0"))
    for c in [
        Constraint("c_h_bottom", "horizontal", ["bottom"], None, "底边水平"),
        Constraint("c_v_right", "vertical", ["right"], None, "右边竖直"),
        Constraint("c_h_top", "horizontal", ["top"], None, "顶边水平"),
        Constraint("c_v_left", "vertical", ["left"], None, "左边竖直"),
        Constraint("c_len_bottom", "length", ["bottom"], 10.0, "底边长 10 mm"),
        Constraint("c_len_right", "length", ["right"], 6.0, "右边高 6 mm"),
    ]:
        sketch.add_constraint(c)
    return sketch
