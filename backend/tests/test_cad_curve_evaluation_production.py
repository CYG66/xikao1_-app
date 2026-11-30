"""Mathematical and preview-compatibility checks for the unified evaluator."""
from __future__ import annotations

import math

import pytest
from scipy.interpolate import BSpline
import numpy as np

from app.cad_construction import _bezier_point, _bspline_point
from app.cad_curve_evaluation import (
    CurveEvaluationError,
    bezier_point,
    bspline_point,
    clamped_uniform_knots,
    sample_bezier,
    sample_bspline,
)
from app.drawing_store import CURVE_SAMPLES, UNIT_CONVERSION_FACTOR, _sample_spline


def test_cubic_bezier_matches_closed_form_at_midpoint() -> None:
    controls = [(0, 0), (1, 2), (2, -1), (3, 0)]
    expected = ((0 + 3 * 1 + 3 * 2 + 3) / 8, (0 + 3 * 2 + 3 * -1 + 0) / 8)
    assert bezier_point(controls, 0.5) == pytest.approx(expected, abs=1e-15)
    assert bezier_point(controls, 0.0) == pytest.approx((0, 0))
    assert bezier_point(controls, 1.0) == pytest.approx((3, 0))
    wrapped = _bezier_point(controls, 0.5)
    assert (wrapped.x, wrapped.y) == pytest.approx(expected, abs=1e-15)

def test_linear_bspline_has_exact_piecewise_values() -> None:
    controls = [(0, 0), (1, 1), (2, 0)]
    knots = [0.0, 0.0, 0.5, 1.0, 1.0]
    assert bspline_point(controls, 1, 0.25, knots=knots) == pytest.approx((0.5, 0.5))
    assert bspline_point(controls, 1, 0.75, knots=knots) == pytest.approx((1.5, 0.5))
    assert bspline_point(controls, 1, 0.0, knots=knots) == pytest.approx((0, 0))
    assert bspline_point(controls, 1, 1.0, knots=knots) == pytest.approx((2, 0))
    wrapped = _bspline_point(controls, 1, 0.25)
    assert (wrapped.x, wrapped.y) == pytest.approx((0.5, 0.5))


def test_clamped_knot_vector_shape_and_endpoint_interpolation() -> None:
    controls = [(0, 0), (1, 2), (2, 2), (3, 0)]
    knots = clamped_uniform_knots(4, 3)
    assert knots == [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0]
    assert bspline_point(controls, 3, 0.0) == pytest.approx((0, 0), abs=1e-14)
    assert bspline_point(controls, 3, 1.0) == pytest.approx((3, 0), abs=1e-14)
    reference = BSpline(np.asarray(knots), np.asarray(controls, dtype=float), 3)
    for parameter in (0.0, 0.1, 0.5, 0.9, 1.0):
        assert bspline_point(controls, 3, parameter) == pytest.approx(
            tuple(reference(parameter)), abs=1e-14,
        )


def test_periodic_rational_and_malformed_inputs_stay_out_of_certified_path() -> None:
    with pytest.raises(CurveEvaluationError) as non_clamped:
        bspline_point([(0, 0), (1, 1), (2, 0), (3, 1)], 2, 0.5,
                      knots=[0.0, 0.0, 1.0, 1.5, 2.0, 2.0, 2.0])
    assert non_clamped.value.code == "non_clamped_knots"
    with pytest.raises(CurveEvaluationError) as bad_length:
        bspline_point([(0, 0), (1, 1)], 1, 0.5, knots=[0.0, 1.0])
    assert bad_length.value.code == "invalid_knots"
    with pytest.raises(CurveEvaluationError) as non_finite:
        bezier_point([(0, 0), (float("inf"), 1)], 0.5)
    assert non_finite.value.code == "non_finite_control_point"
    with pytest.raises(CurveEvaluationError) as bad_parameter:
        bezier_point([(0, 0), (1, 1)], float("nan"))
    assert bad_parameter.value.code == "invalid_parameter"


def test_sampling_endpoints_and_count() -> None:
    controls = [(0, 0), (1, 2), (2, -1), (3, 0)]
    points = sample_bezier(controls, 8)
    assert len(points) == 9
    assert points[0] == pytest.approx((0, 0))
    assert points[-1] == pytest.approx((3, 0))
    spline = sample_bspline(controls, 3, 8)
    assert len(spline) == 9
    assert spline[0] == pytest.approx((0, 0), abs=1e-14)
    assert spline[-1] == pytest.approx((3, 0), abs=1e-14)


def test_preview_keeps_millimetre_to_metre_conversion() -> None:
    controls = [{"x": 0.0, "y": 0.0}, {"x": 1000.0, "y": 2000.0},
                {"x": 2000.0, "y": 2000.0}, {"x": 3000.0, "y": 0.0}]
    geometry = {
        "type": "spline", "degree": 3, "control_points": controls,
        "closed": False, "periodic": False,
    }
    preview = _sample_spline(geometry)
    # The preview API receives millimetres but its internal spline sampler
    # works in metres, exactly as the historical compatibility path did.
    expected = sample_bspline(
        [(point["x"] / UNIT_CONVERSION_FACTOR, point["y"] / UNIT_CONVERSION_FACTOR)
         for point in controls],
        3, CURVE_SAMPLES,
    )
    assert len(preview) == len(expected) == CURVE_SAMPLES + 1
    for actual, source in zip(preview, expected):
        assert actual == pytest.approx(list(source), abs=1e-15)
    assert preview[0] == pytest.approx([0.0, 0.0])
    assert preview[-1] == pytest.approx([3.0, 0.0])
