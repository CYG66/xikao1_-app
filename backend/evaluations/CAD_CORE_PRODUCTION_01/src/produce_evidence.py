"""Generate offline evidence for CAD-CORE-PRODUCTION-01.

No model call, no private oracle, no deployment.  The script exercises the
production construction executor and the unified curve evaluator directly.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BACKEND))

from app.cad_construction import execute_construction_plan  # noqa: E402
from app.cad_curve_evaluation import (  # noqa: E402
    bezier_point,
    bspline_point,
    clamped_uniform_knots,
)
from app.exact_composite import measure_exact_composite  # noqa: E402


def _plan(segments, *, closed: bool):
    return {
        "units": "mm",
        "steps": [{
            "op": "add_composite_path",
            "step_id": "path",
            "output_ref": "path",
            "semantic": {"label": "exact composite", "object_type": "court_part",
                         "object_id": "outline"},
            "segments": segments,
            "closed": closed,
            "allow_self_intersection": True,
        }],
    }


def _arc(center, radius, start, end, clockwise=False):
    return {"kind": "arc", "center": {"x": center[0], "y": center[1]},
            "radius": radius, "start_angle": start, "end_angle": end,
            "clockwise": clockwise}


def _line(start, end):
    return {"kind": "line", "start": {"x": start[0], "y": start[1]},
            "end": {"x": end[0], "y": end[1]}}


def _legacy_bezier(points, t):
    values = [(p.x, p.y) for p in points]
    while len(values) > 1:
        values = [((a[0] + (b[0] - a[0]) * t), (a[1] + (b[1] - a[1]) * t))
                  for a, b in zip(values, values[1:])]
    return values[0]


class Point:
    def __init__(self, x, y):
        self.x, self.y = x, y


def curve_comparison():
    controls = [Point(0.0, 0.0), Point(1.0, 2.0), Point(3.0, -1.0), Point(4.0, 1.5)]
    bezier_rows = []
    for t in (0.0, 0.125, 0.25, 0.5, 0.75, 0.875, 1.0):
        expected = _legacy_bezier(controls, t)
        actual = bezier_point(controls, t)
        bezier_rows.append({
            "parameter": t,
            "legacy": expected,
            "certified": actual,
            "error": math.dist(expected, actual),
        })

    spline_controls = [Point(0.0, 0.0), Point(1.0, 1.0), Point(2.0, 0.0),
                       Point(3.0, 1.0), Point(4.0, 0.0)]
    degree = 3
    knots = clamped_uniform_knots(len(spline_controls), degree)
    spline_rows = []
    for u in (0.0, 0.25, 0.5, 0.75, 1.0):
        certified = bspline_point(spline_controls, degree, u)
        spline_rows.append({"parameter": u, "certified": certified,
                            "endpoint": u in (0.0, 1.0)})
    return {
        "schema": "cad.curve-evaluation-comparison.v1",
        "bezier": {"degree": 3, "rows": bezier_rows,
                   "max_abs_error": max(row["error"] for row in bezier_rows)},
        "bspline": {"degree": degree, "knots": knots, "rows": spline_rows,
                    "endpoint_start": bspline_point(spline_controls, degree, 0.0),
                    "endpoint_end": bspline_point(spline_controls, degree, 1.0)},
    }


def composite_example():
    geometry = execute_construction_plan(_plan([
        _arc((0.0, 0.0), 10.0, 0.0, 180.0, False),
        _line((-10.0, 0.0), (10.0, 0.0)),
    ], closed=True))["geometries"][0]
    exact = geometry["exact_composite"]
    measured = measure_exact_composite(exact)
    return {
        "schema": "cad.exact-composite-evidence.v1",
        "geometry": {
            "id": geometry.get("id"),
            "geometry_id": geometry.get("geometry_id"),
            "precision": geometry.get("precision"),
            "authoritative": exact.get("authority"),
            "preview_vertex_count": len(geometry.get("vertices") or []),
            "preview_is_authoritative": exact["preview"]["authoritative"],
        },
        "exact": exact,
        "measurement": measured,
        "expected": {"length_mm": math.pi * 10.0 + 20.0,
                     "area_mm2": math.pi * 100.0 / 2.0},
    }


if __name__ == "__main__":
    payload = {
        "curve_evaluation": curve_comparison(),
        "exact_composite": composite_example(),
    }
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
    sys.stdout.write("\n")
