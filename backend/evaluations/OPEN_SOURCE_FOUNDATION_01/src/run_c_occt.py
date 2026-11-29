"""C-line: real OCCT/OCP exact-geometry and composite-path experiments."""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any

from poc_ir import Arc, Bezier, BSpline, Circle, Ellipse, Line, Point, Sketch
from occt_backend import (
    annulus_area,
    chamfer_face_edges,
    closed_composite_area,
    composite_continuity,
    composite_wire,
    curve_from_ocp,
    edge_length,
    face_area,
    face_edges,
    face_vertices,
    fillet_face_vertex,
    make_face,
    min_distance,
    offset_wire,
    route_a_report,
    route_b_report,
    section_between,
    shape_bbox,
    shape_self_intersection,
    to_ocp,
    transform_edge,
    trim_edge,
    wire_report,
)


def line_sketch() -> Sketch:
    s = Sketch("line")
    s.add_point(Point("a", 0, 0)); s.add_point(Point("b", 10, 0))
    s.add_line(Line("l", "a", "b"))
    return s


def circle_sketch() -> Sketch:
    s = Sketch("circle")
    s.add_point(Point("c", 0, 0)); s.add_circle(Circle("circle", "c", 5))
    return s


def arc_sketch(direction: str = "ccw") -> Sketch:
    s = Sketch("arc")
    s.add_point(Point("c", 0, 0))
    if direction == "cw":
        s.add_arc(Arc("arc", "c", 4, 90, 0, "cw"))
    else:
        s.add_arc(Arc("arc", "c", 4, 0, 90, "ccw"))
    return s


def ellipse_sketch() -> Sketch:
    s = Sketch("ellipse")
    s.add_point(Point("c", 0, 0)); s.add_ellipse(Ellipse("ellipse", "c", 6, 3))
    return s


def bezier_sketch() -> Sketch:
    s = Sketch("bezier")
    s.add_bezier(Bezier("bez", [(0, 0), (3, 5), (7, -2), (10, 0)]))
    return s


def bspline_sketch() -> Sketch:
    s = Sketch("bspline")
    s.add_bspline(BSpline("spline", [(0, 0), (3, 5), (7, -2), (10, 0)],
                          [0, 1], [4, 4], 3))
    return s


def nurbs_sketch() -> Sketch:
    s = Sketch("nurbs")
    w = 1.0 / math.sqrt(2.0)
    s.add_bspline(BSpline("nurbs", [(10, 0), (10, 10), (0, 10)],
                          [0, 1], [3, 3], 2, weights=[1.0, w, 1.0]))
    return s


def stadium_sketch() -> Sketch:
    s = Sketch("stadium")
    for pid, x, y in [("p0", 0, 0), ("p1", 10, 0), ("p2", 10, 4), ("p3", 0, 4),
                      ("cR", 10, 2), ("cL", 0, 2)]:
        s.add_point(Point(pid, x, y))
    s.add_line(Line("bottom", "p0", "p1"))
    s.add_arc(Arc("right", "cR", 2, -90, 90, "ccw"))
    s.add_line(Line("top", "p2", "p3"))
    s.add_arc(Arc("left", "cL", 2, 90, 270, "ccw"))
    return s


def two_arc_circle() -> Sketch:
    s = Sketch("two_arcs")
    s.add_point(Point("c", 0, 0))
    s.add_arc(Arc("a1", "c", 5, 0, 180, "ccw"))
    s.add_arc(Arc("a2", "c", 5, 180, 360, "ccw"))
    return s


def line_bezier_closed() -> Sketch:
    s = Sketch("line_bezier")
    s.add_point(Point("a", 0, 0)); s.add_point(Point("b", 10, 0))
    s.add_line(Line("l", "a", "b"))
    s.add_bezier(Bezier("bez", [(10, 0), (10, 6), (0, 6), (0, 0)]))
    return s


def self_intersection_sketch() -> Sketch:
    s = Sketch("self_intersection")
    points = [(0, 0), (10, 10), (0, 10), (10, 0)]
    for i, (x, y) in enumerate(points):
        s.add_point(Point(f"p{i}", x, y))
    for i in range(4):
        s.add_line(Line(f"l{i}", f"p{i}", f"p{(i + 1) % 4}"))
    return s


def square_face_sketch() -> Sketch:
    s = Sketch("square")
    pts = [(0, 0), (10, 0), (10, 6), (0, 6)]
    for i, (x, y) in enumerate(pts):
        s.add_point(Point(f"p{i}", x, y))
    for i in range(4):
        s.add_line(Line(f"l{i}", f"p{i}", f"p{(i + 1) % 4}"))
    return s


def _entity_report(sketch: Sketch, ref: str) -> dict[str, Any]:
    entity = to_ocp(sketch)[ref]
    record = curve_from_ocp(entity)
    record["conversion"] = entity.record.__dict__
    record["length"] = edge_length(entity.edge)
    record["identity_preserved"] = entity.record.identity_preserved
    return record


def main() -> int:
    started = time.perf_counter()
    cases: list[dict[str, Any]] = []

    def add(name: str, ok: bool, data: dict[str, Any], expected: Any = None) -> None:
        cases.append({"case": name, "pass": bool(ok), "data": data, "expected": expected})

    line = line_sketch()
    line_rep = _entity_report(line, "l")
    add("line_length", abs(line_rep["length"] - 10.0) <= 1e-9, line_rep, 10.0)

    circle_rep = _entity_report(circle_sketch(), "circle")
    add("circle_circumference", abs(circle_rep["length"] - 2 * math.pi * 5) <= 1e-9, circle_rep, 2 * math.pi * 5)

    for direction in ("ccw", "cw"):
        arc_rep = _entity_report(arc_sketch(direction), "arc")
        add(f"arc_{direction}", abs(arc_rep["length"] - math.pi * 4 / 2) <= 1e-9
            and abs(arc_rep.get("sweep_deg", 0) - 90.0) <= 1e-9, arc_rep, math.pi * 4 / 2)

    ellipse_rep = _entity_report(ellipse_sketch(), "ellipse")
    add("ellipse_readback", ellipse_rep.get("major_radius") == 6.0 and ellipse_rep.get("minor_radius") == 3.0,
        ellipse_rep, (6.0, 3.0))

    bez_rep = _entity_report(bezier_sketch(), "bez")
    add("bezier_readback", len(bez_rep.get("control_points", [])) == 4, bez_rep, 4)

    spline_rep = _entity_report(bspline_sketch(), "spline")
    add("bspline_readback", spline_rep.get("degree") == 3 and spline_rep.get("multiplicities") == [4, 4],
        spline_rep, (3, [4, 4]))

    nurbs_rep = _entity_report(nurbs_sketch(), "nurbs")
    add("nurbs_readback", len(nurbs_rep.get("weights", [])) == 3 and nurbs_rep.get("degree") == 2,
        nurbs_rep, (3, 2))

    stadium = stadium_sketch()
    refs = ["bottom", "right", "top", "left"]
    stadium_comp = composite_wire(stadium, refs)
    stadium_area = closed_composite_area(stadium, refs)
    stadium_cont = composite_continuity(stadium, refs)
    route_a = route_a_report(stadium, refs)
    route_b = route_b_report(stadium, refs)
    add("stadium_exact_wire", stadium_comp["report"]["valid"] and stadium_comp["report"]["closed"]
        and stadium_comp["report"]["segment_count"] == 4, stadium_comp["report"], True)
    add("stadium_area", abs(stadium_area["area"] - (40 + math.pi * 4)) <= 1e-8, stadium_area,
        40 + math.pi * 4)
    add("stadium_continuity", stadium_cont["all_g0"] and stadium_cont["all_g1"], stadium_cont,
        {"all_g0": True, "all_g1": True})
    add("route_comparison", route_b["wire"]["closed"] and route_a["identity_preserved"],
        {"route_a": route_a, "route_b": route_b},
        "A preserves identity; B adds exact wire topology")

    two = two_arc_circle()
    two_comp = composite_wire(two, ["a1", "a2"])
    two_area = closed_composite_area(two, ["a1", "a2"])
    two_cont = composite_continuity(two, ["a1", "a2"])
    add("multi_arc_closed", two_comp["report"]["closed"] and abs(two_area["area"] - math.pi * 25) <= 1e-8,
        {"wire": two_comp["report"], "area": two_area}, math.pi * 25)
    add("multi_arc_c1", two_cont["all_g0"] and two_cont["all_g1"] and two_cont["all_c1"], two_cont, True)

    lb = line_bezier_closed()
    lb_comp = composite_wire(lb, ["l", "bez"])
    lb_area = closed_composite_area(lb, ["l", "bez"])
    lb_cont = composite_continuity(lb, ["l", "bez"])
    add("line_bezier_closed", lb_comp["report"]["closed"] and lb_area["area"] is not None,
        {"wire": lb_comp["report"], "area": lb_area, "continuity": lb_cont}, True)

    ann = Sketch("annulus")
    ann.add_point(Point("c", 0, 0)); ann.add_circle(Circle("outer", "c", 10)); ann.add_circle(Circle("inner", "c", 4))
    ann_report = annulus_area(ann, ["outer"], ["inner"])
    add("annulus_with_hole", abs(ann_report["area"] - math.pi * (100 - 16)) <= 1e-8 and ann_report["valid"],
        ann_report, math.pi * (100 - 16))

    # Open line + arc.
    open_s = Sketch("open_composite")
    open_s.add_point(Point("a", -5, 0)); open_s.add_point(Point("b", 0, 0))
    open_s.add_line(Line("l", "a", "b"))
    open_s.add_point(Point("c", 0, 2)); open_s.add_arc(Arc("arc", "c", 2, 270, 360, "ccw"))
    open_comp = composite_wire(open_s, ["l", "arc"])
    open_cont = composite_continuity(open_s, ["l", "arc"])
    add("open_composite", not open_comp["report"]["closed"] and open_cont["all_g1"],
        {"wire": open_comp["report"], "continuity": open_cont}, True)

    # C3 measurements and operations.
    ec = to_ocp(circle_sketch())["circle"]
    el = to_ocp(line_sketch())["l"]
    long_s = Sketch("long_line")
    long_s.add_point(Point("a", -10, 0)); long_s.add_point(Point("b", 10, 0))
    long_s.add_line(Line("l", "a", "b"))
    long_line = to_ocp(long_s)["l"]
    add("section_line_circle", section_between(long_line.edge, ec.edge)["vertices"] == 2,
        section_between(long_line.edge, ec.edge), 2)
    add("minimum_distance", abs(min_distance(el.edge, ec.edge)) <= 1e-9, min_distance(el.edge, ec.edge), 0.0)

    square = square_face_sketch()
    square_refs = ["l0", "l1", "l2", "l3"]
    square_wire = composite_wire(square, square_refs)
    square_face = make_face(square_wire["wire"])
    offset = offset_wire(square_wire["wire"], 1.0)
    add("offset_wire", offset["done"] and offset["valid"], offset, True)
    add("wire_validity", square_wire["report"]["valid"] and square_wire["report"]["closed"],
        square_wire["report"], True)
    add("exact_bbox", square_wire["report"]["bbox"] is not None, square_wire["report"]["bbox"], True)

    transformed = transform_edge(el.edge, 10.0, 0.0)
    add("transform", abs(transformed["length"] - 10.0) <= 1e-9, transformed, 10.0)
    trimmed = trim_edge(el.edge, 2.0, 6.0)
    add("trim", abs(trimmed["length"] - 4.0) <= 1e-9 and trimmed["valid"], trimmed, 4.0)

    vertices = face_vertices(square_face)
    fillet = fillet_face_vertex(square_face, vertices[0], 1.0)
    add("fillet", fillet["done"] and fillet["valid"] and fillet["area"] < 60.0, fillet, "< 60")
    square_edges = face_edges(square_face)
    chamfer = chamfer_face_edges(square_face, square_edges[0], square_edges[1], 1.0, 1.0)
    add("chamfer", chamfer["done"] and chamfer["valid"] and chamfer["area"] < 60.0, chamfer, "< 60")

    self_s = self_intersection_sketch()
    self_comp = composite_wire(self_s, ["l0", "l1", "l2", "l3"])
    self_check = shape_self_intersection(self_comp["wire"])
    add("self_intersection", self_check["valid"] is False, self_check, False)

    out = {
        "schema": "cad.opensource-foundation.c-occt.v1",
        "environment": {"python": sys.version.split()[0], "platform": sys.platform},
        "cases": cases,
        "summary": {
            "case_count": len(cases),
            "passed": sum(1 for c in cases if c["pass"]),
            "failed": [c["case"] for c in cases if not c["pass"]],
            "elapsed_ms": (time.perf_counter() - started) * 1000.0,
            "limitations": [
                "self-intersection uses BRepAlgoAPI_Check as a topological validity signal, not a semantic requirement proof",
                "fillet/chamfer tested only on straight-line faces; curved-face blends not covered",
                "freeform composite area and G1/C1 are tested on synthetic curves only",
            ],
        },
    }
    results = Path(__file__).resolve().parent.parent / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "c_occt_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False))
    return 0 if not out["summary"]["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

