"""Independent regression tests for cad.curve-oracle.v2.

This module deliberately imports no production CAD acceptance code.  It treats
the persisted geometry and the ideal curve as segment sets so a sparse triangle
whose vertices happen to sit on the curve cannot pass.
"""
from __future__ import annotations

import math

from cad_curve_oracle_v2 import VERSION, entity_segments, evaluate_v2, measure_curve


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


def test_full_circle_keeps_a_360_degree_sweep():
    segments = entity_segments({
        "type": "circle", "center": {"x": 0.0, "y": 0.0}, "radius": 100.0,
    })
    assert len(segments) == 144
    points = {segment[0] for segment in segments}
    assert len(points) > 100
    assert all(abs(math.hypot(x, y) - 100.0) < 1e-6 for x, y in points)


def test_empty_acceptance_never_passes_and_missing_measurement_fails():
    geometry = _polyline(_half_ellipse_points())
    spec = {"case_id": "empty", "measurement_method": {"measurements": [_measurement()]}}
    empty = evaluate_v2(spec, geometry, lambda _spec, _geometry: {"checks": []})
    assert empty["passed"] is False
    assert empty["check_count"] == 1
    assert empty["checks"][0]["reason"] == "missing_required_measurement"

    no_checks = evaluate_v2(
        {"case_id": "empty", "measurement_method": {"measurements": []}},
        geometry,
        lambda _spec, _geometry: {"checks": []},
    )
    assert no_checks["passed"] is False
    assert no_checks["full_acceptance"] is False


def test_missing_non_curve_measurement_fails_acceptance():
    """A curve check cannot mask a missing required dimension measurement."""
    geometry = _polyline(_half_ellipse_points())
    spec = {
        "case_id": "missing-dimension",
        "measurement_method": {"measurements": [
            {"id": "overall_width", "type": "dimension", "max_dev_mm": 20.0},
        ]},
    }
    result = evaluate_v2(
        spec, geometry,
        lambda _spec, _geometry: {"checks": [{"check": "curve", "passed": True}]},
    )
    assert result["passed"] is False
    assert result["full_acceptance"] is False
    assert result["missing_measurement_ids"] == ["overall_width"]
    assert result["checks"][-1]["reason"] == "missing_required_measurement"
    assert result["checks"][-1]["type"] == "dimension"


def test_near_boundary_result_is_conservatively_undetermined():
    points = [
        (
            3000.0 * math.cos(math.pi - math.pi * index / 2000),
            2400.0 * math.sin(math.pi - math.pi * index / 2000) + 24.8,
        )
        for index in range(2001)
    ]
    result = measure_curve(_polyline(points), _measurement(), ideal_samples=3000)
    assert result["measurement_kind"] == "finite_sample_segment_hausdorff_estimate"
    assert 24.75 < result["observed"] < 25.25
    assert result["passed"] is False
    assert result["status"] == "undetermined"
    assert result["conclusive"] is False
