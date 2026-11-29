"""Independent contract tests for CAD arc direction and sweep semantics.

The reference values in this file are computed from the arc definition with
plain trigonometry.  They deliberately do not call any helper from
``arc_semantics`` to obtain an expected sweep, bounds, endpoint, or length.
"""

from __future__ import annotations

import math

import pytest

from app.arc_semantics import ArcSemanticsError, resolve_arc


def _polar(radius: float, degrees: float) -> tuple[float, float]:
    radians = math.radians(degrees)
    return radius * math.cos(radians), radius * math.sin(radians)


def _bounds_from_angles(radius: float, angles: list[float]) -> dict[str, float]:
    points = [_polar(radius, angle) for angle in angles]
    return {
        "min_x": min(x for x, _ in points),
        "min_y": min(y for _, y in points),
        "max_x": max(x for x, _ in points),
        "max_y": max(y for _, y in points),
    }


def test_legacy_arc_keeps_positive_sweep_and_is_not_reinterpreted() -> None:
    spec = resolve_arc(350.0, 10.0, None, source="legacy-test")

    assert spec.legacy is True
    assert spec.clockwise is None
    assert spec.sweep_deg == pytest.approx(20.0)
    assert spec.full_circle is False
    # 350 -> 10 crosses zero and includes 0 degrees but not 90/180/270.
    expected = _bounds_from_angles(1.0, [350.0, 10.0, 0.0])
    assert spec.bounds((0.0, 0.0), 1.0) == pytest.approx(expected)


def test_explicit_direction_selects_the_opposite_branch_for_same_endpoints() -> None:
    ccw = resolve_arc(350.0, 10.0, False)
    cw = resolve_arc(350.0, 10.0, True)

    assert ccw.sweep_deg == pytest.approx(20.0)
    assert cw.sweep_deg == pytest.approx(-340.0)
    assert ccw.endpoint((0.0, 0.0), 1.0, at_end=True) == pytest.approx(
        cw.endpoint((0.0, 0.0), 1.0, at_end=True)
    )
    # The minor arc stays near +x; the major cw arc contains 180 degrees.
    assert ccw.bounds((0.0, 0.0), 1.0)["min_y"] == pytest.approx(
        -math.sin(math.radians(10.0))
    )
    assert cw.bounds((0.0, 0.0), 1.0)["min_y"] == pytest.approx(-1.0)
    assert cw.bounds((0.0, 0.0), 1.0)["min_x"] == pytest.approx(-1.0)


def test_cross_zero_explicit_arcs_take_opposite_branches() -> None:
    clockwise = resolve_arc(10.0, 350.0, True)
    counterclockwise = resolve_arc(10.0, 350.0, False)

    assert clockwise.sweep_deg == pytest.approx(-20.0)
    assert clockwise.bounds((0.0, 0.0), 1.0) == pytest.approx({
        "min_x": math.cos(math.radians(10.0)),
        "min_y": -math.sin(math.radians(10.0)),
        "max_x": 1.0,
        "max_y": math.sin(math.radians(10.0)),
    })
    assert counterclockwise.sweep_deg == pytest.approx(340.0)
    assert counterclockwise.bounds((0.0, 0.0), 1.0) == pytest.approx({
        "min_x": -1.0, "min_y": -1.0,
        "max_x": math.cos(math.radians(10.0)), "max_y": 1.0,
    })


def test_same_endpoints_same_radius_have_different_upper_and_lower_trajectory() -> None:
    upper = resolve_arc(0.0, 180.0, False)
    lower = resolve_arc(0.0, 180.0, True)

    assert upper.sweep_deg == pytest.approx(180.0)
    assert lower.sweep_deg == pytest.approx(-180.0)
    assert upper.bounds((0.0, 0.0), 2.0)["max_y"] == pytest.approx(2.0)
    assert upper.bounds((0.0, 0.0), 2.0)["min_y"] == pytest.approx(0.0)
    assert lower.bounds((0.0, 0.0), 2.0)["min_y"] == pytest.approx(-2.0)
    assert lower.bounds((0.0, 0.0), 2.0)["max_y"] == pytest.approx(0.0)


@pytest.mark.parametrize("clockwise", [True, False])
def test_explicit_zero_sweep_is_rejected(clockwise: bool) -> None:
    with pytest.raises(ArcSemanticsError) as raised:
        resolve_arc(45.0, 45.0, clockwise)

    assert raised.value.code == "arc_zero_sweep"


def test_explicit_full_turn_is_a_circle_and_over_one_turn_is_rejected() -> None:
    full = resolve_arc(0.0, 360.0, False)
    periodic_full = resolve_arc(30.0, 390.0, False)

    assert full.full_circle is True
    assert full.sweep_deg == pytest.approx(360.0)
    assert periodic_full.full_circle is True
    assert periodic_full.sweep_deg == pytest.approx(360.0)

    with pytest.raises(ArcSemanticsError) as raised:
        resolve_arc(0.0, 720.0, True)
    assert raised.value.code == "arc_sweep_exceeds_one_turn"


def test_angle_units_are_degrees_and_length_is_arc_length() -> None:
    quarter = resolve_arc(-90.0, 0.0, False, strict=True)

    assert quarter.sweep_rad == pytest.approx(math.pi / 2.0)
    assert quarter.length(10.0) == pytest.approx(5.0 * math.pi)
    midpoint = quarter.point_at_fraction((1.0, 2.0), 10.0, 0.5)
    assert midpoint == pytest.approx((1.0 + 10.0 * math.cos(math.radians(-45.0)),
                                      2.0 + 10.0 * math.sin(math.radians(-45.0))))


def test_sampling_can_exclude_the_endpoint_without_shifting_the_step() -> None:
    spec = resolve_arc(0.0, 90.0, False)
    including = spec.sample_points((0.0, 0.0), 10.0, count=4, include_end=True)
    excluding = spec.sample_points((0.0, 0.0), 10.0, count=4, include_end=False)

    assert len(including) == 5
    assert len(excluding) == 4
    assert excluding[-1] == pytest.approx(_polar(10.0, 67.5))
    assert excluding[0] == pytest.approx(including[0])
    assert excluding[-1] != pytest.approx(including[-1])


def test_legacy_equal_angles_mean_a_full_circle_but_explicit_zero_is_rejected() -> None:
    legacy = resolve_arc(25.0, 25.0, None)
    assert legacy.full_circle is True
    assert legacy.sweep_deg == pytest.approx(360.0)
    assert legacy.bounds((0.0, 0.0), 2.0) == {
        "min_x": -2.0, "min_y": -2.0, "max_x": 2.0, "max_y": 2.0,
    }


def test_tangent_follows_the_resolved_direction() -> None:
    ccw = resolve_arc(0.0, 90.0, False)
    cw = resolve_arc(0.0, 90.0, True)

    assert ccw.tangent_deg(at_end=False) == pytest.approx(90.0)
    assert ccw.tangent_deg(at_end=True) == pytest.approx(180.0)
    assert cw.tangent_deg(at_end=False) == pytest.approx(-90.0)
    assert cw.tangent_deg(at_end=True) == pytest.approx(0.0)


def test_non_boolean_direction_is_rejected_instead_of_guessed() -> None:
    with pytest.raises(ArcSemanticsError) as raised:
        resolve_arc(0.0, 90.0, "clockwise")  # type: ignore[arg-type]

    assert raised.value.code == "arc_direction_not_boolean"
