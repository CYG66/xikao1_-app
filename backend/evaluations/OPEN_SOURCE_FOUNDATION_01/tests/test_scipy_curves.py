"""Independent SciPy curve checks for the POC curve layer."""
from __future__ import annotations

import math

import pytest

from scipy_curves import (
    adaptive_samples,
    arc_length,
    bezier_bspline,
    curvature,
    evaluate,
    max_chord_error,
)


def test_bezier_endpoints_and_midpoint() -> None:
    curve = bezier_bspline([(0.0, 0.0), (3.0, 4.0), (7.0, -4.0), (10.0, 0.0)])
    assert evaluate(curve, 0.0) == pytest.approx((0.0, 0.0))
    assert evaluate(curve, 1.0) == pytest.approx((10.0, 0.0))
    # Symmetric control polygon -> midpoint x=5, y=0.
    assert evaluate(curve, 0.5) == pytest.approx((5.0, 0.0), abs=1e-12)


def test_nurbs_quarter_circle_radius_and_length() -> None:
    radius = 10.0
    curve = bezier_bspline(
        [(radius, 0.0), (radius, radius), (0.0, radius)],
        [1.0, 1.0 / math.sqrt(2.0), 1.0],
    )
    for i in range(1, 10):
        x, y = evaluate(curve, i / 10.0, rational=True)
        assert math.hypot(x, y) == pytest.approx(radius, abs=1e-9)
        assert curvature(curve, i / 10.0, rational=True) == pytest.approx(1.0 / radius, abs=1e-7)
    assert arc_length(curve, 0.0, 1.0, rational=True) == pytest.approx(
        math.pi * radius / 2.0, abs=1e-7
    )


def test_adaptive_sampling_meets_tolerance() -> None:
    curve = bezier_bspline([(0.0, 0.0), (3.0, 4.0), (7.0, -4.0), (10.0, 0.0)])
    samples = adaptive_samples(curve, tolerance=1e-3)
    error = max_chord_error(curve, samples)
    assert len(samples) > 2
    assert error <= 1e-3
