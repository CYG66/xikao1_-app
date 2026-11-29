"""Real B-line comparison: builtin sequential, old per-constraint PlaneGCS and
whole-sketch PlaneGCS.  Run with the Python 3.12 POC environment and
PYTHONPATH=backend (production app imports) plus this src directory.
"""
from __future__ import annotations

import copy
import json
import os
import statistics
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any

from poc_ir import Arc, Bezier, Circle, Constraint, Line, Point, Sketch, all_residuals, fixed_entity_deltas
from planegcs_backend import solve_sketch

try:
    from app.cad_constraint_solver import (
        CenterDistanceConstraint,
        ConcentricConstraint,
        EqualRadiusConstraint,
        ParallelConstraint,
        PerpendicularConstraint,
        solve_geometric_constraints,
    )
    PRODUCTION_IMPORT = True
except Exception as exc:  # pragma: no cover - recorded in the report
    PRODUCTION_IMPORT = False
    PRODUCTION_IMPORT_ERROR = repr(exc)


def _add_line(s: Sketch, name: str, a: tuple[float, float], b: tuple[float, float]) -> None:
    s.add_point(Point(f"{name}_a", *a))
    s.add_point(Point(f"{name}_b", *b))
    s.add_line(Line(name, f"{name}_a", f"{name}_b"))


def _add_circle(s: Sketch, name: str, center: tuple[float, float], radius: float) -> None:
    s.add_point(Point(f"{name}_c", *center))
    s.add_circle(Circle(name, f"{name}_c", radius))


def _constraint(s: Sketch, cid: str, kind: str, refs: list[str], value: float | None = None,
                text: str = "synthetic requirement", tol: float = 1e-6) -> None:
    s.add_constraint(Constraint(cid, kind, refs, value, text, tol))


def case_coupled() -> Sketch:
    s = Sketch("coupled_lines")
    _add_line(s, "a", (0, 0), (10, 0))
    _add_line(s, "b", (10, 1), (10, 6))
    _add_line(s, "c", (0.2, 6.2), (9, 6))
    _constraint(s, "c1", "parallel", ["a", "b"], text="b 与 a 平行")
    _constraint(s, "c2", "perpendicular", ["b", "c"], text="b 与 c 垂直")
    _constraint(s, "c3", "perpendicular", ["a", "c"], text="a 与 c 垂直")
    return s


def case_conflict() -> Sketch:
    s = Sketch("conflicting_lines")
    _add_line(s, "a", (0, 0), (10, 0))
    _add_line(s, "b", (10, 1), (10, 6))
    _add_line(s, "c", (0.2, 6.2), (9, 6))
    _constraint(s, "c1", "parallel", ["a", "b"], text="b 与 a 平行")
    _constraint(s, "c2", "perpendicular", ["b", "c"], text="b 与 c 垂直")
    _constraint(s, "c3", "parallel", ["a", "c"], text="a 与 c 平行")
    return s


def case_circles() -> Sketch:
    s = Sketch("circles_equal_distance")
    _add_circle(s, "a", (0, 0), 3)
    _add_circle(s, "b", (10, 0), 5)
    _constraint(s, "c1", "equal_radius", ["a", "b"], text="两圆等半径")
    _constraint(s, "c2", "distance", ["a", "b"], 8, text="圆心距 8")
    return s


def case_redundant() -> Sketch:
    s = Sketch("redundant_parallel")
    _add_line(s, "a", (0, 0), (10, 0))
    _add_line(s, "b", (0, 2), (9, 3))
    _constraint(s, "c1", "parallel", ["a", "b"], text="b 与 a 平行")
    _constraint(s, "c2", "parallel", ["a", "b"], text="再次声明 b 与 a 平行")
    return s


def case_degenerate() -> Sketch:
    s = Sketch("degenerate_parallel_perpendicular")
    _add_line(s, "a", (0, 0), (10, 0))
    _add_line(s, "b", (0, 2), (9, 3))
    _constraint(s, "c1", "parallel", ["a", "b"], text="b 与 a 平行")
    _constraint(s, "c2", "perpendicular", ["a", "b"], text="b 与 a 垂直")
    return s


def case_constraint_matrix() -> Sketch:
    """New-only coverage: fixed/coincident/horizontal/vertical/length/radius/
    concentric/equal_radius/tangency, with one arc."""
    s = Sketch("constraint_matrix")
    _add_line(s, "base", (0, 0), (10, 0))
    s.points["base_a"].fixed = True
    s.points["base_b"].fixed = True
    _add_line(s, "side", (0, 0), (0, 6))
    _constraint(s, "c_fixed", "fixed", ["base"], text="底边固定")
    _constraint(s, "c_h", "horizontal", ["base"], text="底边水平")
    _constraint(s, "c_v", "vertical", ["side"], text="侧边竖直")
    _constraint(s, "c_len", "length", ["side"], 6, text="侧边长 6")
    _add_point = s.add_point
    _add_point(Point("side_top", 0, 6))
    _constraint(s, "c_coincident", "coincident", ["side_b", "side_top"], text="侧边端点重合")
    _add_circle(s, "circle", (0, 6), 3)
    _constraint(s, "c_radius", "radius", ["circle"], 3, text="圆半径 3")
    _add_point(Point("arc_center", 0, 6))
    s.add_arc(Arc("arc", "arc_center", 3, 0, 90, "ccw"))
    _constraint(s, "c_concentric", "concentric", ["circle", "arc"], text="圆与圆弧同心")
    _constraint(s, "c_equal_radius", "equal_radius", ["circle", "arc"], text="圆与圆弧等半径")
    _constraint(s, "c_tangent", "tangent_circle_arc", ["circle", "arc"], text="圆与圆弧相切")
    return s


def case_arc_direction() -> Sketch:
    s = Sketch("arc_direction")
    s.add_point(Point("c", 0, 0))
    s.add_arc(Arc("arc", "c", 4, 0, 90, "ccw"))
    _constraint(s, "c_radius", "radius", ["arc"], 4, text="圆弧半径 4")
    return s


def _residuals(sketch: Sketch) -> dict[str, Any]:
    records = all_residuals(sketch)
    failed = [r for r in records if not r["verified"]]
    return {
        "constraint_count": len(records),
        "satisfied_count": len(records) - len(failed),
        "rate": (len(records) - len(failed)) / len(records) if records else 1.0,
        "all_satisfied": not failed,
        "failed": failed,
    }


def _run_new(case: Sketch) -> dict[str, Any]:
    try:
        report = solve_sketch(case.clone())
        solved = case.clone()
        # solve_sketch mutates its own clone; re-solve to get the solved geometry
        # is wasteful, so use the report geometry only for residual verification.
        # The report already carries the independent residual records.
        report_dict = report.to_dict()
        independent = report_dict["residuals"]
        failed = [r for r in independent if not r["verified"]]
        status = report_dict["status"]
        if status in {"success", "converged"} and any(
            str(r.get("metric", "")).startswith("degenerate") for r in failed
        ):
            status = "degenerate_geometry"
        return {
            "backend": "planegcs_whole_sketch",
            "supported": True,
            "status": status,
            "solver_success": report_dict["solver_success"],
            "all_satisfied": not failed,
            "satisfied_count": len(independent) - len(failed),
            "constraint_count": len(independent),
            "rate": (len(independent) - len(failed)) / len(independent) if independent else 1.0,
            "dof": report_dict["dof"],
            "elapsed_ms": report_dict["elapsed_ms"],
            "peak_memory_kb": report_dict["peak_memory_kb"],
            "conflicting_constraint_ids": report_dict["conflicting_constraint_ids"],
            "residual_failed_constraint_ids": report_dict["residual_failed_constraint_ids"],
            "redundant_constraint_ids": report_dict["redundant_constraint_ids"],
            "fixed_entity_deltas": report_dict["fixed_entity_deltas"],
            "failed": failed,
            "report": report_dict,
        }
    except Exception as exc:
        return {"backend": "planegcs_whole_sketch", "supported": True, "status": "exception",
                "solver_success": False, "all_satisfied": False, "error": repr(exc)}


def _subset_for(sketch: Sketch, refs: list[str]) -> Sketch:
    out = Sketch(f"{sketch.name}_single")
    seen_points: set[str] = set()

    def add_point(pid: str) -> None:
        if pid not in seen_points:
            out.points[pid] = copy.deepcopy(sketch.points[pid])
            seen_points.add(pid)

    for ref in refs:
        if ref in sketch.points:
            add_point(ref)
        elif ref in sketch.lines:
            line = copy.deepcopy(sketch.lines[ref])
            out.lines[ref] = line
            add_point(line.start); add_point(line.end)
        elif ref in sketch.circles:
            circle = copy.deepcopy(sketch.circles[ref])
            out.circles[ref] = circle
            add_point(circle.center)
        elif ref in sketch.arcs:
            arc = copy.deepcopy(sketch.arcs[ref])
            out.arcs[ref] = arc
            add_point(arc.center)
    return out


def _apply_geometry_state(target: Sketch, state: dict[str, Any]) -> None:
    for point in state.get("points", []):
        if point["id"] in target.points:
            target.points[point["id"]].x = float(point["x"])
            target.points[point["id"]].y = float(point["y"])
    for circle in state.get("circles", []):
        if circle["id"] in target.circles:
            target.circles[circle["id"]].radius = float(circle["radius"])
    for arc in state.get("arcs", []):
        if arc["id"] in target.arcs:
            target.arcs[arc["id"]].radius = float(arc["radius"])
            target.arcs[arc["id"]].start_angle_deg = float(arc["start_angle_deg"])
            target.arcs[arc["id"]].end_angle_deg = float(arc["end_angle_deg"])
            target.arcs[arc["id"]].direction = arc.get("direction", target.arcs[arc["id"]].direction)


def _run_old_planegcs(case: Sketch) -> dict[str, Any]:
    current = case.clone()
    runs = []
    start = time.perf_counter()
    for constraint in case.constraints:
        subset = _subset_for(current, constraint.refs)
        subset.constraints = [copy.deepcopy(constraint)]
        try:
            rep = solve_sketch(subset).to_dict()
            runs.append({"constraint_id": constraint.id, "status": rep["status"], "elapsed_ms": rep["elapsed_ms"]})
            if rep["solver_success"]:
                _apply_geometry_state(current, rep["geometry"])
        except Exception as exc:
            runs.append({"constraint_id": constraint.id, "status": "exception", "error": repr(exc)})
    final = _residuals(current)
    return {
        "backend": "planegcs_per_constraint",
        "supported": True,
        "status": "sequential",
        "solver_success": all(r.get("status") == "success" for r in runs),
        "all_satisfied": final["all_satisfied"],
        "satisfied_count": final["satisfied_count"],
        "constraint_count": final["constraint_count"],
        "rate": final["rate"],
        "elapsed_ms": (time.perf_counter() - start) * 1000.0,
        "peak_memory_kb": None,
        "runs": runs,
        "failed": final["failed"],
    }


def _to_production_geometry(sketch: Sketch) -> tuple[list[dict[str, Any]], dict[str, list[int]]]:
    geometries = []
    symbols: dict[str, list[int]] = {}
    for idx, ref in enumerate([*sketch.lines, *sketch.circles, *sketch.arcs], start=1):
        if ref in sketch.lines:
            line = sketch.lines[ref]
            a, b = sketch.line_points(ref)
            geometry = {"id": idx, "type": "line",
                        "start": {"x": a.x, "y": a.y}, "end": {"x": b.x, "y": b.y}}
        elif ref in sketch.circles:
            circle = sketch.circles[ref]
            cx, cy = sketch.center(circle.center)
            geometry = {"id": idx, "type": "circle", "center": {"x": cx, "y": cy},
                        "radius": circle.radius}
        else:
            arc = sketch.arcs[ref]
            cx, cy = sketch.center(arc.center)
            geometry = {"id": idx, "type": "arc", "center": {"x": cx, "y": cy},
                        "radius": arc.radius, "start_angle": arc.start_angle_deg,
                        "end_angle": arc.end_angle_deg, "clockwise": arc.direction == "cw"}
        geometries.append(geometry)
        symbols[ref] = [idx]
    return geometries, symbols


def _production_constraints(case: Sketch):
    result = []
    for c in case.constraints:
        if len(c.refs) < 2:
            return None
        kwargs = {"constraint_id": c.id, "target_ref": c.refs[0],
                  "reference_ref": c.refs[1], "tolerance": 1e-6}
        if c.kind == "parallel":
            result.append(ParallelConstraint(kind="parallel", **kwargs))
        elif c.kind == "perpendicular":
            result.append(PerpendicularConstraint(kind="perpendicular", **kwargs))
        elif c.kind == "concentric":
            result.append(ConcentricConstraint(kind="concentric", **kwargs))
        elif c.kind == "equal_radius":
            result.append(EqualRadiusConstraint(kind="equal_radius", **kwargs))
        elif c.kind == "distance":
            result.append(CenterDistanceConstraint(kind="center_distance", distance=float(c.value), **kwargs))
        else:
            return None
    return result


def _run_builtin(case: Sketch) -> dict[str, Any]:
    geometries, symbols = _to_production_geometry(case)
    constraints = _production_constraints(case)
    if constraints is None:
        return {"backend": "builtin", "supported": False,
                "reason": "constraint kind not supported by production builtin backend"}
    start = time.perf_counter()
    try:
        solved_geometries, report = solve_geometric_constraints(
            copy.deepcopy(geometries), copy.deepcopy(symbols), constraints,
            unit_scale=1.0, backend="builtin",
        )
    except Exception as exc:
        return {"backend": "builtin", "supported": True, "status": "exception",
                "solver_success": False, "all_satisfied": False, "error": repr(exc),
                "elapsed_ms": (time.perf_counter() - start) * 1000.0}
    # Apply solved production geometry back to a POC clone and verify with the
    # same independent residual implementation.
    current = case.clone()
    by_id = {int(g["id"]): g for g in solved_geometries}
    for ref, ids in symbols.items():
        g = by_id[ids[0]]
        if g["type"] == "line" and ref in current.lines:
            current.points[current.lines[ref].start].x = float(g["start"]["x"])
            current.points[current.lines[ref].start].y = float(g["start"]["y"])
            current.points[current.lines[ref].end].x = float(g["end"]["x"])
            current.points[current.lines[ref].end].y = float(g["end"]["y"])
        elif g["type"] == "circle" and ref in current.circles:
            current.circles[ref].radius = float(g["radius"])
            current.points[current.circles[ref].center].x = float(g["center"]["x"])
            current.points[current.circles[ref].center].y = float(g["center"]["y"])
        elif g["type"] == "arc" and ref in current.arcs:
            current.arcs[ref].radius = float(g["radius"])
            current.points[current.arcs[ref].center].x = float(g["center"]["x"])
            current.points[current.arcs[ref].center].y = float(g["center"]["y"])
            current.arcs[ref].start_angle_deg = float(g["start_angle"])
            current.arcs[ref].end_angle_deg = float(g["end_angle"])
            current.arcs[ref].direction = "cw" if g["clockwise"] else "ccw"
    final = _residuals(current)
    return {
        "backend": "builtin", "supported": True, "status": "solved",
        "solver_success": True, "all_satisfied": final["all_satisfied"],
        "satisfied_count": final["satisfied_count"],
        "constraint_count": final["constraint_count"], "rate": final["rate"],
        "elapsed_ms": (time.perf_counter() - start) * 1000.0, "peak_memory_kb": None,
        "failed": final["failed"], "solver_report": report,
    }


CASES = {
    "coupled_lines": case_coupled,
    "conflicting_lines": case_conflict,
    "circles_equal_distance": case_circles,
    "redundant_parallel": case_redundant,
    "degenerate_parallel_perpendicular": case_degenerate,
    "constraint_matrix_new_only": case_constraint_matrix,
    "arc_direction_new_only": case_arc_direction,
}


def main() -> int:
    out: dict[str, Any] = {
        "schema": "cad.opensource-foundation.b-planegcs.v1",
        "environment": {"python": sys.version.split()[0], "platform": sys.platform,
                        "production_import": PRODUCTION_IMPORT},
        "cases": [],
    }
    if not PRODUCTION_IMPORT:
        out["production_import_error"] = PRODUCTION_IMPORT_ERROR
    for name, factory in CASES.items():
        case = factory()
        row = {
            "case": name,
            "constraint_count": len(case.constraints),
            "builtin": _run_builtin(case),
            "old_planegcs_per_constraint": _run_old_planegcs(case),
            "new_planegcs_whole_sketch": _run_new(case),
        }
        out["cases"].append(row)
        print(json.dumps(row, ensure_ascii=False, default=str)[:1200])
    out["summary"] = {
        "case_count": len(out["cases"]),
        "new_solver_success_cases": sum(1 for c in out["cases"] if c["new_planegcs_whole_sketch"].get("all_satisfied")),
        "builtin_all_satisfied_cases": sum(1 for c in out["cases"] if c["builtin"].get("all_satisfied")),
        "old_planegcs_all_satisfied_cases": sum(1 for c in out["cases"] if c["old_planegcs_per_constraint"].get("all_satisfied")),
    }
    results = Path(__file__).resolve().parent.parent / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "b_planegcs_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

