"""D-line experiment: SciPy curve evaluation versus existing project helpers.

Run with the project Python environment (SciPy/NumPy already installed) so the
legacy functions are imported from the actual production source, not copied.
"""
from __future__ import annotations

import json
import math
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import scipy
from scipy.interpolate import BSpline

from scipy_curves import (
    adaptive_samples,
    arc_length,
    bezier_bspline,
    curvature,
    derivative,
    evaluate,
    max_chord_error,
    tangent,
)

BACKEND = Path(__file__).resolve().parents[3]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.cad_construction import (  # noqa: E402
    ConstructionPoint,
    _bezier_point,
    _bspline_point,
    _clamped_uniform_knots,
)
from app.drawing_store import CURVE_SAMPLES, _sample_spline  # noqa: E402


def _cp(points: list[tuple[float, float]]) -> list[ConstructionPoint]:
    return [ConstructionPoint(x=x, y=y) for x, y in points]


def _legacy_bezier(points: list[tuple[float, float]], t: float) -> tuple[float, float]:
    p = _bezier_point(_cp(points), t)
    return (p.x, p.y)


def _legacy_bspline(points: list[tuple[float, float]], degree: int, t: float) -> tuple[float, float]:
    p = _bspline_point(_cp(points), degree, t)
    return (p.x, p.y)


def _max_point_error(left: list[tuple[float, float]], right: list[tuple[float, float]]) -> float:
    return max(math.dist(a, b) for a, b in zip(left, right))


def main() -> int:
    started = time.perf_counter()
    results: dict[str, Any] = {
        "schema": "cad.opensource-foundation.d-scipy.v1",
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "scipy": scipy.__version__,
            "numpy": np.__version__,
        },
        "cases": [],
    }
    bezier_points = [(0.0, 0.0), (3.0, 4.0), (7.0, -4.0), (10.0, 0.0)]
    ts = [i / 100.0 for i in range(101)]
    scipy_bezier = bezier_bspline(bezier_points)
    legacy_values = [_legacy_bezier(bezier_points, t) for t in ts]
    scipy_values = [evaluate(scipy_bezier, t) for t in ts]
    results["cases"].append({
        "case": "bezier_evaluation",
        "kind": "bezier",
        "degree": 3,
        "samples": len(ts),
        "max_error_mm": _max_point_error(legacy_values, scipy_values),
        "tolerance_mm": 1e-12,
        "pass": _max_point_error(legacy_values, scipy_values) <= 1e-12,
    })

    # Uniform clamped cubic B-spline: the project helper hard-codes this knot
    # vector, so this is the directly comparable production path.
    knots = _clamped_uniform_knots(len(bezier_points), 3)
    scipy_bspline = BSpline(np.asarray(knots), np.asarray(bezier_points), 3, extrapolate=False)
    legacy_bspline_values = [_legacy_bspline(bezier_points, 3, t) for t in ts]
    scipy_bspline_values = [evaluate(scipy_bspline, t) for t in ts]
    results["cases"].append({
        "case": "bspline_evaluation",
        "kind": "bspline",
        "degree": 3,
        "knots": knots,
        "samples": len(ts),
        "max_error_mm": _max_point_error(legacy_bspline_values, scipy_bspline_values),
        "tolerance_mm": 1e-12,
        "pass": _max_point_error(legacy_bspline_values, scipy_bspline_values) <= 1e-12,
    })

    # Drawing preview sampling: compare the existing 64-segment sampler with
    # SciPy at the same parameters.
    geometry = {
        "type": "spline",
        "control_points": [{"x": x, "y": y} for x, y in bezier_points],
        "degree": 3,
    }
    preview = [[float(p[0]) * 1000.0, float(p[1]) * 1000.0] for p in _sample_spline(geometry)]
    preview_scipy = [list(evaluate(scipy_bspline, i / CURVE_SAMPLES)) for i in range(CURVE_SAMPLES + 1)]
    results["cases"].append({
        "case": "drawing_store_spline_preview",
        "kind": "bspline_preview",
        "samples": len(preview),
        "max_error_mm": _max_point_error([tuple(p) for p in preview], [tuple(p) for p in preview_scipy]),
        "tolerance_mm": 1e-12,
        "pass": _max_point_error([tuple(p) for p in preview], [tuple(p) for p in preview_scipy]) <= 1e-12,
    })

    # Independent analytic derivative for a cubic Bezier.
    def bezier_derivative(t: float) -> tuple[float, float]:
        p0, p1, p2, p3 = bezier_points
        mt = 1.0 - t
        return (
            3 * mt * mt * (p1[0] - p0[0]) + 6 * mt * t * (p2[0] - p1[0]) + 3 * t * t * (p3[0] - p2[0]),
            3 * mt * mt * (p1[1] - p0[1]) + 6 * mt * t * (p2[1] - p1[1]) + 3 * t * t * (p3[1] - p2[1]),
        )

    derivative_errors = [
        math.dist(derivative(scipy_bezier, t), bezier_derivative(t)) for t in ts
    ]
    results["cases"].append({
        "case": "bezier_derivative",
        "kind": "derivative",
        "samples": len(ts),
        "max_error": max(derivative_errors),
        "tolerance": 1e-12,
        "pass": max(derivative_errors) <= 1e-12,
    })

    # Rational quadratic NURBS representing an exact quarter circle.
    radius = 10.0
    nurbs_points = [(radius, 0.0), (radius, radius), (0.0, radius)]
    weights = [1.0, 1.0 / math.sqrt(2.0), 1.0]
    nurbs_knots = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
    nurbs = bezier_bspline(nurbs_points, weights)
    # bspline_from_knots gives the same curve with explicit knots.
    radius_errors = []
    curvature_errors = []
    for i in range(1, 10):
        t = i / 10.0
        x, y = evaluate(nurbs, t, rational=True)
        radius_errors.append(abs(math.hypot(x, y) - radius))
        curvature_errors.append(abs(curvature(nurbs, t, rational=True) - 1.0 / radius))
    results["cases"].append({
        "case": "nurbs_quarter_circle",
        "kind": "nurbs",
        "degree": 2,
        "weights": weights,
        "knots": nurbs_knots,
        "max_radius_error_mm": max(radius_errors),
        "max_curvature_error": max(curvature_errors),
        "tolerance_mm": 1e-9,
        "pass": max(radius_errors) <= 1e-9 and max(curvature_errors) <= 1e-7,
    })

    length = arc_length(nurbs, 0.0, 1.0, rational=True)
    expected_length = math.pi * radius / 2.0
    results["cases"].append({
        "case": "nurbs_quarter_circle_length",
        "kind": "arc_length",
        "measured": length,
        "expected": expected_length,
        "error": abs(length - expected_length),
        "tolerance": 1e-7,
        "pass": abs(length - expected_length) <= 1e-7,
    })

    samples = adaptive_samples(scipy_bezier, tolerance=0.01)
    error = max_chord_error(scipy_bezier, samples)
    results["cases"].append({
        "case": "adaptive_sampling",
        "kind": "adaptive_sampling",
        "tolerance_mm": 0.01,
        "sample_count": len(samples),
        "uniform_count": CURVE_SAMPLES + 1,
        "max_chord_error_mm": error,
        "pass": error <= 0.01,
    })

    results["summary"] = {
        "all_pass": all(case.get("pass") for case in results["cases"]),
        "case_count": len(results["cases"]),
        "failed_cases": [case["case"] for case in results["cases"] if not case.get("pass")],
        "limitations": [
            "periodic curve parity was not certified in this first batch",
            "legacy helper was compared only for uniform clamped B-splines",
        ],
    }
    results["elapsed_ms"] = (time.perf_counter() - started) * 1000.0
    output = Path(__file__).resolve().parents[1] / "results" / "d_scipy_results.json"
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if results["summary"]["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
