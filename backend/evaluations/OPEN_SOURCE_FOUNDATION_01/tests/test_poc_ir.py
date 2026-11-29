"""Independent math checks for the POC IR. No production imports."""
from __future__ import annotations

import math

import pytest

from poc_ir import Constraint, Line, Point, Sketch, all_residuals


def rectangle() -> Sketch:
    s = Sketch("rectangle")
    s.add_point(Point("p0", 0.0, 0.0))
    s.add_point(Point("p1", 10.0, 0.0))
    s.add_point(Point("p2", 10.0, 6.0))
    s.add_point(Point("p3", 0.0, 6.0))
    s.add_line(Line("bottom", "p0", "p1"))
    s.add_line(Line("right", "p1", "p2"))
    s.add_line(Line("top", "p2", "p3"))
    s.add_line(Line("left", "p3", "p0"))
    for c in [
        Constraint("h1", "horizontal", ["bottom"], None, "底边水平"),
        Constraint("v1", "vertical", ["right"], None, "右边竖直"),
        Constraint("h2", "horizontal", ["top"], None, "顶边水平"),
        Constraint("v2", "vertical", ["left"], None, "左边竖直"),
        Constraint("len1", "length", ["bottom"], 10.0, "底边 10"),
        Constraint("len2", "length", ["right"], 6.0, "右边 6"),
    ]:
        s.add_constraint(c)
    return s


def test_rectangle_all_residuals_are_zero() -> None:
    records = all_residuals(rectangle())
    assert len(records) == 6
    assert all(item["verified"] for item in records), records


def test_length_residual_is_actual_error() -> None:
    s = rectangle()
    s.points["p1"].x = 10.5
    records = {item["constraint_id"]: item for item in all_residuals(s)}
    assert records["len1"]["value"] == pytest.approx(0.5)
    assert records["len1"]["verified"] is False


def test_zero_length_line_is_degenerate_not_satisfied() -> None:
    s = Sketch("degenerate")
    s.add_point(Point("p0", 0.0, 0.0))
    s.add_point(Point("p1", 0.0, 0.0))
    s.add_line(Line("l", "p0", "p1"))
    s.add_constraint(Constraint("parallel", "parallel", ["l", "l"], None, "自平行"))
    item = all_residuals(s)[0]
    assert item["metric"] == "degenerate_line"
    assert item["verified"] is False
    assert math.isinf(item["value"])
