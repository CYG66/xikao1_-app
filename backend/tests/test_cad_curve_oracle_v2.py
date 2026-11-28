"""Independent regression tests for cad.curve-oracle.v2.

This module deliberately imports no production CAD acceptance code.  It treats
the persisted geometry and the ideal curve as segment sets so a sparse triangle
whose vertices happen to sit on the curve cannot pass.
"""
from __future__ import annotations

import math

from cad_curve_oracle_v2 import VERSION, measure_curve


TOLERANCE_MM = 25.0


def _polyline(points, closed=False):
    return {
        "entities": [{
            "type": "polyline",
            "vertices": [{"x": x, "y": y} for x, y in points],
            "closed": closed,
        }],
    }


def _half_ellipse_points(a=3000.0, b=2400.0, samples=256, start=math.pi, end=0.0):
    return [
        (
            a * math.cos(start + (end - start) * index / samples),
            b * math.sin(start + (end - start) * index / samples),
        )
        for index in range(samples + 1)
    ]


def _measurement():
    return {
        "id": "curve",
        "type": "curve_deviation",
        "curve": {"family": "half_ellipse", "a": 3000.0, "b": 2400.0},
        "domain": [-3000.0, 3000.0],
        "max_dev_mm": TOLERANCE_MM,
    }


def test_version_is_explicit():
    assert VERSION == "cad.curve-oracle.v2"


def test_correct_dense_half_ellipse_passes():
    result = measure_curve(
        _polyline(_half_ellipse_points()), _measurement(), ideal_samples=600
    )
    assert result["passed"] is True, result
    assert result["observed"] <= TOLERANCE_MM


def test_sparse_triangle_vertices_on_curve_still_fails():
    triangle = _polyline([(-3000.0, 0.0), (3000.0, 0.0), (0.0, 2400.0)], closed=True)
    result = measure_curve(triangle, _measurement(), ideal_samples=600)
    assert result["passed"] is False, result
    # The old vertex-only view sees zero error; the segment view does not.
    assert result["observed"] > 500.0


def test_truncated_curve_fails_from_the_ideal_side():
    quarter = _half_ellipse_points(start=math.pi, end=math.pi / 2.0)
    result = measure_curve(_polyline(quarter), _measurement(), ideal_samples=600)
    assert result["passed"] is False, result
    assert result["ideal_to_actual_mm"] > 100.0


def test_wrong_closing_boundary_fails_from_the_actual_side():
    points = _half_ellipse_points() + [(0.0, 0.0)]
    result = measure_curve(_polyline(points), _measurement(), ideal_samples=600)
    assert result["passed"] is False, result
    assert result["actual_to_ideal_mm"] > 100.0
