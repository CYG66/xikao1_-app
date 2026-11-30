"""Run the legacy (pairwise, graph-flag-off) production path for B4-R01.

The same probe file is executed twice, with ``--backend-root`` pointing at a
fixed-main worktree and at the candidate worktree.  It never imports the other
tree and never touches model providers.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import traceback
from pathlib import Path


def _semantic(label: str) -> dict:
    return {"label": label, "object_type": "b4r_probe"}


def _circle(step_id: str, x: float, y: float, radius: float) -> dict:
    return {
        "op": "add_circle", "step_id": step_id, "output_ref": step_id.upper(),
        "semantic": _semantic(step_id), "center": {"x": x, "y": y},
        "radius": radius,
    }


def _line(step_id: str, x1: float, y1: float, x2: float, y2: float) -> dict:
    return {
        "op": "add_line", "step_id": step_id, "output_ref": step_id.upper(),
        "semantic": _semantic(step_id), "start": {"x": x1, "y": y1},
        "end": {"x": x2, "y": y2},
    }


def _rectangle(step_id: str, x: float, y: float, w: float, h: float) -> dict:
    return {
        "op": "add_rectangle", "step_id": step_id, "output_ref": step_id.upper(),
        "semantic": _semantic(step_id), "origin": {"x": x, "y": y},
        "width": w, "height": h,
    }


def _arc(step_id: str, x: float, y: float, radius: float,
         start: float, end: float) -> dict:
    return {
        "op": "add_arc", "step_id": step_id, "output_ref": step_id.upper(),
        "semantic": _semantic(step_id), "center": {"x": x, "y": y},
        "radius": radius, "start_angle": start, "end_angle": end,
        "clockwise": False,
    }


def _polyline(step_id: str, vertices: list[tuple[float, float]]) -> dict:
    return {
        "op": "add_polyline", "step_id": step_id, "output_ref": step_id.upper(),
        "semantic": _semantic(step_id),
        "vertices": [{"x": x, "y": y} for x, y in vertices],
    }


def _exact_path(step_id: str, segments: list[dict], closed: bool = False) -> dict:
    return {
        "op": "add_composite_path", "step_id": step_id, "output_ref": step_id.upper(),
        "semantic": _semantic(step_id), "segments": segments, "closed": closed,
    }


def _plan(steps: list[dict], constraints: list[dict], units: str = "m") -> dict:
    return {
        "schema_version": "cad.construction-plan.v1",
        "units": units,
        "constraint_backend": "planegcs",
        "steps": steps,
        "constraints": constraints,
    }


def _cases(backend: str = "planegcs") -> dict[str, dict]:
    cases = _case_definitions()
    for plan in cases.values():
        plan["constraint_backend"] = backend
    return cases


def _case_definitions() -> dict[str, dict]:
    exact_line = {"kind": "line", "start": {"x": 0, "y": 0}, "end": {"x": 1, "y": 0}}
    exact_l = [
        {"kind": "line", "start": {"x": 0, "y": 0}, "end": {"x": 1, "y": 0}},
        {"kind": "line", "start": {"x": 1, "y": 0}, "end": {"x": 0, "y": 1}},
    ]
    exact_arc = {
        "kind": "arc", "center": {"x": 0, "y": 0}, "radius": 1,
        "start_angle": 0, "end_angle": 90, "clockwise": False,
    }
    arc_start = {"kind": "line", "start": {"x": 0, "y": 1}, "end": {"x": 1, "y": 0}}
    cases = {
        "concentric_circles": _plan(
            [_circle("a", 4, 6, 2), _circle("b", -1, 3, 0.5)],
            [{"kind": "concentric", "constraint_id": "same-center",
              "target_ref": "B", "reference_ref": "A"}],
        ),
        "center_distance_circles": _plan(
            [_circle("a", 0, 0, 1), _circle("b", 10, 0, 1)],
            [{"kind": "center_distance", "constraint_id": "apart",
              "target_ref": "B", "reference_ref": "A", "distance": 3}],
        ),
        "parallel_lines": _plan(
            [_line("a", 0, 0, 5, 0), _line("b", 10, 0, 11, 1)],
            [{"kind": "parallel", "constraint_id": "parallel",
              "target_ref": "B", "reference_ref": "A"}],
        ),
        "perpendicular_lines": _plan(
            [_line("a", 0, 0, 5, 0), _line("b", 10, 0, 11, 1)],
            [{"kind": "perpendicular", "constraint_id": "perpendicular",
              "target_ref": "B", "reference_ref": "A"}],
        ),
        "equal_radius_circles": _plan(
            [_circle("a", 0, 0, 2), _circle("b", 10, 0, 5)],
            [{"kind": "equal_radius", "constraint_id": "same-radius",
              "target_ref": "B", "reference_ref": "A"}],
        ),
        "equal_radius_arcs": _plan(
            [_arc("a", 0, 0, 2, 0, 90), _arc("b", 10, 0, 5, 0, 90)],
            [{"kind": "equal_radius", "constraint_id": "same-radius",
              "target_ref": "B", "reference_ref": "A"}],
        ),
        "equal_size_rectangles": _plan(
            [_rectangle("a", 0, 0, 8, 4), _rectangle("b", 20, 0, 2, 1)],
            [{"kind": "equal_size", "constraint_id": "same-size",
              "target_ref": "B", "reference_ref": "A"}],
        ),
        "equal_size_rectangles_reordered": _plan(
            [_rectangle("a", 0, 0, 8, 4), _rectangle("b", 20, 0, 2, 1)],
            [{"kind": "equal_size", "constraint_id": "same-size",
              "target_ref": "A", "reference_ref": "B"}],
        ),
        "equal_size_then_center_distance": _plan(
            [_rectangle("a", 0, 0, 8, 4), _rectangle("b", 20, 0, 2, 1)],
            [
                {"kind": "equal_size", "constraint_id": "same-size",
                 "target_ref": "B", "reference_ref": "A"},
                {"kind": "center_distance", "constraint_id": "apart",
                 "target_ref": "B", "reference_ref": "A", "distance": 10},
            ],
        ),
        "center_distance_ellipse": _plan(
            [{"op": "add_ellipse", "step_id": "a", "output_ref": "A",
              "semantic": _semantic("ellipse"), "center": {"x": 0, "y": 0},
              "major_radius": 4, "minor_radius": 2},
             _circle("b", 10, 0, 1)],
            [{"kind": "center_distance", "constraint_id": "apart",
              "target_ref": "B", "reference_ref": "A", "distance": 3}],
        ),
        "parallel_polyline": _plan(
            [_polyline("a", [(0, 0), (5, 0), (8, 0)]),
             _line("b", 20, 10, 30, 10)],
            [{"kind": "parallel", "constraint_id": "parallel",
              "target_ref": "A", "reference_ref": "B"}],
        ),
        "center_distance_exact_line": _plan(
            [_exact_path("path", [exact_line]), _line("ref", 5, 0, 6, 0)],
            [{"kind": "center_distance", "constraint_id": "apart",
              "target_ref": "PATH", "reference_ref": "REF", "distance": 0.01}],
        ),
        "parallel_exact_line": _plan(
            [_exact_path("path", [exact_line]), _line("ref", 5, 0, 6, 0)],
            [{"kind": "parallel", "constraint_id": "parallel",
              "target_ref": "PATH", "reference_ref": "REF"}],
        ),
        "equal_size_exact_line_shape": _plan(
            [_exact_path("path", exact_l), _rectangle("ref", 5, 0, 2, 1)],
            [{"kind": "equal_size", "constraint_id": "same-size",
              "target_ref": "PATH", "reference_ref": "REF"}],
        ),
        "center_distance_fixed_reference": _plan(
            [_circle("a", 0, 0, 1), _circle("b", 10, 0, 1), _circle("c", 100, 0, 1)],
            [{"kind": "center_distance", "constraint_id": "apart",
              "target_ref": "B", "reference_ref": "A", "distance": 3}],
        ),
        "mixed_units_center_distance": _plan(
            [_circle("a", 0, 0, 1), _circle("b", 10, 0, 1)],
            [{"kind": "center_distance", "constraint_id": "apart",
              "target_ref": "B", "reference_ref": "A", "distance": 42}],
            units="mm",
        ),
        "exact_arc_center_distance": _plan(
            [_exact_path("path", [exact_arc, arc_start], closed=True),
             _line("ref", 5, 0, 6, 0)],
            [{"kind": "center_distance", "constraint_id": "apart",
              "target_ref": "PATH", "reference_ref": "REF", "distance": 0.01}],
        ),
    }
    return cases


def _error_payload(exc: BaseException) -> dict:
    return {
        "error": {
            "type": type(exc).__name__,
            "code": getattr(exc, "code", None),
            "category": getattr(exc, "category", None),
            "message": str(exc),
            "traceback_tail": traceback.format_exc().splitlines()[-3:],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend-root", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--backend", default="planegcs", choices=["planegcs", "solvespace"])
    args = parser.parse_args()
    backend_root = str(Path(args.backend_root).resolve())
    sys.path.insert(0, backend_root)
    from app.cad_construction import execute_construction_plan  # noqa: PLC0415

    output: dict[str, object] = {
        "schema": "b4r.legacy-path-probe.v1",
        "backend_root": backend_root,
        "backend": args.backend,
        "python": sys.version,
        "cases": {},
    }
    for name, plan in _cases(args.backend).items():
        try:
            baseline = execute_construction_plan({**plan, "constraints": []})
            result = execute_construction_plan(plan)
            target_ids = sorted({
                int(geometry_id)
                for constraint in plan.get("constraints") or []
                for geometry_id in result.get("symbol_table", {}).get(
                    constraint["target_ref"], []
                )
            })
            output["cases"][name] = {
                "ok": True,
                "geometries": result.get("geometries"),
                "baseline_geometries": baseline.get("geometries"),
                "target_geometry_ids": target_ids,
                "constraint_solve": result.get("constraint_solve"),
                "symbol_table": result.get("symbol_table"),
            }
        except BaseException as exc:  # noqa: BLE001 - probe records every failure
            output["cases"][name] = {"ok": False, **_error_payload(exc)}
    Path(args.output).write_text(
        json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
