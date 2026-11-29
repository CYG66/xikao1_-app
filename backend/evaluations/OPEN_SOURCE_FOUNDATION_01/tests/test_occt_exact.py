"""Real OCCT/OCP exact geometry smoke test. Requires cadquery-ocp."""
from __future__ import annotations

import math

import pytest

pytest.importorskip("OCP")

from occt_backend import (  # noqa: E402
    edge_length,
    face_area,
    make_face,
    make_wire,
    to_ocp_entity,
    wire_report,
)
from poc_ir import Circle, Line, Point, Sketch  # noqa: E402


def _rectangle_sketch() -> Sketch:
    s = Sketch("rect")
    s.add_point(Point("p0", 0.0, 0.0))
    s.add_point(Point("p1", 10.0, 0.0))
    s.add_point(Point("p2", 10.0, 6.0))
    s.add_point(Point("p3", 0.0, 6.0))
    s.add_line(Line("bottom", "p0", "p1"))
    s.add_line(Line("right", "p1", "p2"))
    s.add_line(Line("top", "p2", "p3"))
    s.add_line(Line("left", "p3", "p0"))
    return s


def test_circle_circumference() -> None:
    s = Sketch("circle")
    s.add_point(Point("c", 0.0, 0.0))
    s.add_circle(Circle("circle", "c", 5.0))
    entity = to_ocp_entity(s, "circle")
    assert edge_length(entity.edge) == pytest.approx(2.0 * math.pi * 5.0, abs=1e-9)


def test_rectangle_wire_area_and_length() -> None:
    s = _rectangle_sketch()
    edges = [to_ocp_entity(s, ref).edge for ref in ("bottom", "right", "top", "left")]
    wire = make_wire(edges)
    report = wire_report(wire)
    assert report["valid"] is True
    assert report["closed"] is True
    assert report["length"] == pytest.approx(32.0, abs=1e-6)
    assert face_area(make_face(wire)) == pytest.approx(60.0, abs=1e-6)
