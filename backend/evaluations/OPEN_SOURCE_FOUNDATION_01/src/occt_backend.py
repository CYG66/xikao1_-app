"""OCCT/OCP exact-geometry adapter for the open-source foundation POC.

The adapter owns only the conversion boundary: POC IR -> OCP geometry/topology
-> POC IR or measurement records.  It never treats OCP's ``IsValid`` as proof
that the user's semantic requirements are satisfied.
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Check, BRepAlgoAPI_Common, BRepAlgoAPI_Section
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet2d
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
from OCP.Geom import (
    Geom_BezierCurve,
    Geom_BSplineCurve,
    Geom_Circle,
    Geom_Ellipse,
    Geom_Line,
    Geom_TrimmedCurve,
)
from OCP.GeomAbs import GeomAbs_Arc
from OCP.GeomLProp import GeomLProp_CLProps
from OCP.GProp import GProp_GProps
from OCP.TColgp import TColgp_Array1OfPnt
from OCP.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
from OCP.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

from poc_ir import Arc, Bezier, BSpline, Circle, Ellipse, Line, Sketch


@dataclass
class ConversionRecord:
    source_id: str
    source_kind: str
    ocp_type: str
    exact: bool
    parameter_range: tuple[float, float] | None
    direction: str | None = None
    identity_preserved: bool = True
    curve_type_changed: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class OCPEntity:
    ref: str
    curve: Any
    edge: Any
    record: ConversionRecord

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "record": asdict(self.record),
        }


def _pnt(x: float, y: float) -> gp_Pnt:
    return gp_Pnt(float(x), float(y), 0.0)


def _curve_point(curve: Any, parameter: float) -> tuple[float, float]:
    props = GeomLProp_CLProps(curve, float(parameter), 0, 1e-9)
    value = props.Value()
    return (float(value.X()), float(value.Y()))


def _curve_tangent(curve: Any, parameter: float) -> tuple[float, float]:
    props = GeomLProp_CLProps(curve, float(parameter), 1, 1e-9)
    value = props.D1()
    # OCP returns (point, vector) for D1 in this binding.
    vector = value[1] if isinstance(value, tuple) else value
    return (float(vector.X()), float(vector.Y()))


def _make_edge(curve: Any) -> Any:
    builder = BRepBuilderAPI_MakeEdge(curve)
    if not builder.IsDone():
        raise ValueError("OCP MakeEdge failed")
    return builder.Edge()


def _arc_parameters(arc: Arc) -> tuple[float, float, bool, str]:
    start = math.radians(arc.start_angle_deg)
    end = math.radians(arc.end_angle_deg)
    if arc.direction == "cw":
        # Traverse the same geometric arc in the reverse direction.
        if start <= end:
            start += 2.0 * math.pi
        return (end, start, False, "cw")
    if end <= start:
        end += 2.0 * math.pi
    return (start, end, True, "ccw")


def _bezier_curve(entity: Bezier) -> Any:
    poles = TColgp_Array1OfPnt(1, len(entity.control_points))
    for index, (x, y) in enumerate(entity.control_points, 1):
        poles.SetValue(index, _pnt(x, y))
    if entity.weights:
        weights = TColStd_Array1OfReal(1, len(entity.weights))
        for index, value in enumerate(entity.weights, 1):
            weights.SetValue(index, float(value))
        return Geom_BezierCurve(poles, weights)
    return Geom_BezierCurve(poles)


def _bspline_curve(entity: BSpline) -> Any:
    poles = TColgp_Array1OfPnt(1, len(entity.control_points))
    for index, (x, y) in enumerate(entity.control_points, 1):
        poles.SetValue(index, _pnt(x, y))
    knots = TColStd_Array1OfReal(1, len(entity.knots))
    for index, value in enumerate(entity.knots, 1):
        knots.SetValue(index, float(value))
    mults = TColStd_Array1OfInteger(1, len(entity.multiplicities))
    for index, value in enumerate(entity.multiplicities, 1):
        mults.SetValue(index, int(value))
    if entity.weights:
        weights = TColStd_Array1OfReal(1, len(entity.weights))
        for index, value in enumerate(entity.weights, 1):
            weights.SetValue(index, float(value))
        return Geom_BSplineCurve(poles, weights, knots, mults, entity.degree, entity.periodic)
    return Geom_BSplineCurve(poles, knots, mults, entity.degree, entity.periodic)


def to_ocp_entity(sketch: Sketch, ref: str) -> OCPEntity:
    if ref in sketch.lines:
        line = sketch.lines[ref]
        a, b = sketch.line_points(ref)
        dx, dy = b.x - a.x, b.y - a.y
        length = math.hypot(dx, dy)
        if length <= 1e-12:
            raise ValueError(f"degenerate line: {ref}")
        basis = Geom_Line(_pnt(a.x, a.y), gp_Dir(dx / length, dy / length, 0.0))
        curve = Geom_TrimmedCurve(basis, 0.0, length, True)
        edge = _make_edge(curve)
        return OCPEntity(ref, curve, edge, ConversionRecord(
            ref, "line", "Geom_TrimmedCurve(Geom_Line)", True, (0.0, length),
            direction="forward", notes=["端点顺序保持不变"],
        ))
    if ref in sketch.circles:
        circle = sketch.circles[ref]
        cx, cy = sketch.center(circle.center)
        basis = Geom_Circle(gp_Ax2(_pnt(cx, cy), gp_Dir(0, 0, 1)), float(circle.radius))
        edge = _make_edge(basis)
        return OCPEntity(ref, basis, edge, ConversionRecord(
            ref, "circle", "Geom_Circle", True, (0.0, 2.0 * math.pi),
            direction="ccw", notes=["完整圆"],
        ))
    if ref in sketch.arcs:
        arc = sketch.arcs[ref]
        cx, cy = sketch.center(arc.center)
        basis = Geom_Circle(gp_Ax2(_pnt(cx, cy), gp_Dir(0, 0, 1)), float(arc.radius))
        u1, u2, sense, direction = _arc_parameters(arc)
        curve = Geom_TrimmedCurve(basis, u1, u2, sense)
        edge = _make_edge(curve)
        return OCPEntity(ref, curve, edge, ConversionRecord(
            ref, "arc", "Geom_TrimmedCurve(Geom_Circle)", True, (u1, u2),
            direction=direction, notes=[f"start={arc.start_angle_deg}, end={arc.end_angle_deg}"],
        ))
    if ref in sketch.ellipses:
        ellipse = sketch.ellipses[ref]
        cx, cy = sketch.center(ellipse.center)
        rotation = math.radians(ellipse.rotation_deg)
        basis = Geom_Ellipse(
            gp_Ax2(_pnt(cx, cy), gp_Dir(0, 0, 1), gp_Dir(math.cos(rotation), math.sin(rotation), 0)),
            float(ellipse.major_radius), float(ellipse.minor_radius),
        )
        edge = _make_edge(basis)
        return OCPEntity(ref, basis, edge, ConversionRecord(
            ref, "ellipse", "Geom_Ellipse", True, (0.0, 2.0 * math.pi),
            direction="ccw", notes=["完整椭圆"],
        ))
    if ref in sketch.beziers:
        bezier = sketch.beziers[ref]
        basis = _bezier_curve(bezier)
        edge = _make_edge(basis)
        return OCPEntity(ref, basis, edge, ConversionRecord(
            ref, "bezier", "Geom_BezierCurve", True, (0.0, 1.0),
            direction="forward", notes=[f"poles={len(bezier.control_points)}"],
        ))
    if ref in sketch.bsplines:
        spline = sketch.bsplines[ref]
        basis = _bspline_curve(spline)
        edge = _make_edge(basis)
        return OCPEntity(ref, basis, edge, ConversionRecord(
            ref, "bspline", "Geom_BSplineCurve", True,
            (float(basis.FirstParameter()), float(basis.LastParameter())),
            direction="forward", notes=[f"degree={spline.degree}, periodic={spline.periodic}"],
        ))
    raise KeyError(f"not a curve entity: {ref}")


def to_ocp(sketch: Sketch) -> dict[str, OCPEntity]:
    result: dict[str, OCPEntity] = {}
    for ref in (
        list(sketch.lines) + list(sketch.circles) + list(sketch.arcs) +
        list(sketch.ellipses) + list(sketch.beziers) + list(sketch.bsplines)
    ):
        result[ref] = to_ocp_entity(sketch, ref)
    return result


def _array_value(array: Any, index: int) -> Any:
    values = array.Array1() if hasattr(array, "Array1") else array
    return values.Value(index)


def curve_from_ocp(entity: OCPEntity) -> dict[str, Any]:
    """Read an OCP curve back to a neutral POC record.

    Topology identity is retained separately by the caller; this function only
    certifies the mathematical curve type and parameters.
    """
    curve = entity.curve
    basis = curve
    first = float(curve.FirstParameter())
    last = float(curve.LastParameter())
    if isinstance(curve, Geom_TrimmedCurve):
        basis = curve.BasisCurve()
    type_name = basis.DynamicType().Name()
    record: dict[str, Any] = {
        "source_id": entity.ref,
        "ocp_type": type_name,
        "first": first,
        "last": last,
        "start": _curve_point(curve, first),
        "end": _curve_point(curve, last),
    }
    if isinstance(basis, Geom_Line):
        direction = basis.Lin().Direction()
        record.update({
            "kind": "line",
            "origin": (float(basis.Lin().Location().X()), float(basis.Lin().Location().Y())),
            "direction": (float(direction.X()), float(direction.Y())),
            "length": last - first,
        })
    elif isinstance(basis, Geom_Circle):
        location = basis.Location()
        record.update({
            "kind": "circle" if not isinstance(curve, Geom_TrimmedCurve) else "arc",
            "center": (float(location.X()), float(location.Y())),
            "radius": float(basis.Radius()),
        })
        if isinstance(curve, Geom_TrimmedCurve):
            a0 = math.degrees(math.atan2(record["start"][1] - record["center"][1], record["start"][0] - record["center"][0]))
            a1 = math.degrees(math.atan2(record["end"][1] - record["center"][1], record["end"][0] - record["center"][0]))
            tangent = _curve_tangent(curve, first)
            radial = (record["start"][0] - record["center"][0], record["start"][1] - record["center"][1])
            cross = radial[0] * tangent[1] - radial[1] * tangent[0]
            record.update({
                "start_angle_deg": a0,
                "end_angle_deg": a1,
                "direction": "ccw" if cross > 0 else "cw",
                "sweep_deg": (a1 - a0) % 360.0 if cross > 0 else (a0 - a1) % 360.0,
            })
    elif isinstance(basis, Geom_Ellipse):
        location = basis.Location()
        position = basis.Position()
        xdir = position.XDirection()
        record.update({
            "kind": "ellipse",
            "center": (float(location.X()), float(location.Y())),
            "major_radius": float(basis.MajorRadius()),
            "minor_radius": float(basis.MinorRadius()),
            "rotation_deg": math.degrees(math.atan2(float(xdir.Y()), float(xdir.X()))),
        })
    elif isinstance(basis, Geom_BezierCurve):
        weights = None
        try:
            weights = [float(basis.Weight(i)) for i in range(1, basis.NbPoles() + 1)]
        except Exception:
            pass
        record.update({
            "kind": "bezier",
            "control_points": [(float(basis.Pole(i).X()), float(basis.Pole(i).Y())) for i in range(1, basis.NbPoles() + 1)],
            "weights": weights,
        })
    elif isinstance(basis, Geom_BSplineCurve):
        weights = None
        try:
            weights = [float(basis.Weight(i)) for i in range(1, basis.NbPoles() + 1)]
        except Exception:
            pass
        record.update({
            "kind": "bspline",
            "control_points": [(float(basis.Pole(i).X()), float(basis.Pole(i).Y())) for i in range(1, basis.NbPoles() + 1)],
            "knots": [float(basis.Knot(i)) for i in range(1, basis.NbKnots() + 1)],
            "multiplicities": [int(basis.Multiplicity(i)) for i in range(1, basis.NbKnots() + 1)],
            "degree": int(basis.Degree()),
            "weights": weights,
            "periodic": bool(basis.IsPeriodic()),
        })
    return record


def edge_length(edge: Any) -> float:
    props = GProp_GProps()
    BRepGProp.LinearProperties_s(edge, props, False)
    return float(props.Mass())


def shape_bbox(shape: Any) -> tuple[float, float, float, float] | None:
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box, False)
    try:
        xmin, ymin, _, xmax, ymax, _ = box.Get()
    except Exception:
        return None
    return (float(xmin), float(ymin), float(xmax), float(ymax))


def wire_report(wire: Any) -> dict[str, Any]:
    return {
        "valid": bool(BRepCheck_Analyzer(wire).IsValid()),
        "closed": bool(BRep_Tool.IsClosed_s(wire)),
        "length": sum(edge_length(TopoDS.Edge_s(edge)) for edge in _edges(wire)),
        "bbox": shape_bbox(wire),
    }


def _edges(shape: Any) -> list[Any]:
    explorer = TopExp_Explorer(shape, TopAbs_EDGE)
    edges: list[Any] = []
    while explorer.More():
        edges.append(TopoDS.Edge_s(explorer.Current()))
        explorer.Next()
    return edges


def _vertices(shape: Any) -> list[Any]:
    explorer = TopExp_Explorer(shape, TopAbs_VERTEX)
    vertices: list[Any] = []
    while explorer.More():
        vertices.append(TopoDS.Vertex_s(explorer.Current()))
        explorer.Next()
    return vertices


def make_wire(edges: Iterable[Any], tolerance: float = 1e-6) -> Any:
    iterator = iter(edges)
    try:
        first = next(iterator)
    except StopIteration as exc:
        raise ValueError("cannot build a wire without edges") from exc
    builder = BRepBuilderAPI_MakeWire(first)
    for edge in iterator:
        builder.Add(edge)
    builder.Build()
    if not builder.IsDone():
        raise ValueError(f"OCP MakeWire failed: {builder.Error()}")
    return builder.Wire()


def make_face(wire: Any, inner_wires: Iterable[Any] = ()) -> Any:
    builder = BRepBuilderAPI_MakeFace(wire, True)
    if not builder.IsDone():
        raise ValueError("OCP MakeFace failed for outer wire")
    face = builder.Face()
    for inner in inner_wires:
        hole_builder = BRepBuilderAPI_MakeFace(face, inner)
        if not hole_builder.IsDone():
            raise ValueError("OCP MakeFace failed for inner wire")
        face = hole_builder.Face()
    return face


def face_area(face: Any) -> float:
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    return float(props.Mass())


def section_between(first: Any, second: Any) -> dict[str, Any]:
    """True curve-curve section computed by OCCT, including point contacts."""
    operation = BRepAlgoAPI_Section(first, second, True)
    if not operation.IsDone():
        return {"done": False, "vertices": 0, "edges": 0, "bbox": None}
    shape = operation.Shape()
    return {
        "done": True,
        "vertices": len(_vertices(shape)),
        "edges": len(_edges(shape)),
        "bbox": shape_bbox(shape),
    }


def common_between(first: Any, second: Any) -> dict[str, Any]:
    operation = BRepAlgoAPI_Common(first, second)
    operation.Build()
    if not operation.IsDone():
        return {"done": False, "vertices": 0, "edges": 0, "bbox": None}
    shape = operation.Shape()
    return {
        "done": True,
        "vertices": len(_vertices(shape)),
        "edges": len(_edges(shape)),
        "bbox": shape_bbox(shape),
    }


def min_distance(first: Any, second: Any) -> float:
    operation = BRepExtrema_DistShapeShape(first, second)
    operation.Perform()
    if not operation.IsDone():
        raise ValueError("BRepExtrema_DistShapeShape failed")
    return float(operation.Value())


def offset_wire(wire: Any, distance: float) -> dict[str, Any]:
    operation = BRepOffsetAPI_MakeOffset(wire, GeomAbs_Arc, False)
    operation.Perform(float(distance))
    if not operation.IsDone():
        return {"done": False, "length": None, "valid": False}
    shape = operation.Shape()
    edges = _edges(shape)
    return {
        "done": True,
        "length": sum(edge_length(edge) for edge in edges),
        "valid": bool(BRepCheck_Analyzer(shape).IsValid()),
        "edge_count": len(edges),
        "bbox": shape_bbox(shape),
    }


def shape_check(shape: Any) -> dict[str, Any]:
    """OCCT validity check used only as an extra condition, never as proof."""
    check = BRepAlgoAPI_Check()
    check.SetData(shape)
    check.Perform()
    return {
        "valid": bool(check.IsValid()),
        "has_errors": bool(check.HasErrors()),
        "valid_basic": bool(BRepCheck_Analyzer(shape).IsValid()),
    }


def shape_self_intersection(shape: Any) -> dict[str, Any]:
    """Run the OCCT argument/self-intersection checker on a wire or face."""
    return shape_check(shape)


def trim_edge(edge: Any, first: float, last: float) -> dict[str, Any]:
    curve = BRep_Tool.Curve_s(edge, 0.0, 0.0)
    trimmed = BRepBuilderAPI_MakeEdge(curve, float(first), float(last))
    if not trimmed.IsDone():
        raise ValueError("OCP trim edge failed")
    result = trimmed.Edge()
    return {"edge": result, "length": edge_length(result),
            "valid": bool(BRepCheck_Analyzer(result).IsValid())}


def face_vertices(face: Any) -> list[Any]:
    return _vertices(face)


def face_edges(face: Any) -> list[Any]:
    return _edges(face)


def fillet_face_vertex(face: Any, vertex: Any, radius: float) -> dict[str, Any]:
    operation = BRepFilletAPI_MakeFillet2d(face)
    operation.AddFillet(vertex, float(radius))
    operation.Build()
    if not operation.IsDone():
        return {"done": False, "area": None, "valid": False}
    shape = operation.Shape()
    return {"done": True, "area": face_area(shape),
            "valid": bool(BRepCheck_Analyzer(shape).IsValid())}


def chamfer_face_edges(face: Any, edge_a: Any, edge_b: Any,
                       distance_a: float, distance_b: float) -> dict[str, Any]:
    operation = BRepFilletAPI_MakeFillet2d(face)
    operation.AddChamfer(edge_a, edge_b, float(distance_a), float(distance_b))
    operation.Build()
    if not operation.IsDone():
        return {"done": False, "area": None, "valid": False}
    shape = operation.Shape()
    return {"done": True, "area": face_area(shape),
            "valid": bool(BRepCheck_Analyzer(shape).IsValid())}


def transform_edge(edge: Any, dx: float, dy: float) -> dict[str, Any]:
    transform = gp_Trsf()
    transform.SetTranslation(gp_Vec(float(dx), float(dy), 0.0))
    builder = BRepBuilderAPI_Transform(edge, transform, True)
    if not builder.IsDone():
        return {"done": False}
    shape = builder.Shape()
    return {
        "done": True,
        "length": edge_length(TopoDS.Edge_s(shape)),
        "bbox": shape_bbox(shape),
    }


def composite_wire(sketch: Sketch, refs: list[str]) -> dict[str, Any]:
    entities = [to_ocp_entity(sketch, ref) for ref in refs]
    wire = make_wire(entity.edge for entity in entities)
    report = wire_report(wire)
    report.update({
        "segment_count": len(entities),
        "segment_ids": refs,
        "curve_types": [entity.record.ocp_type for entity in entities],
        "records": [asdict(entity.record) for entity in entities],
    })
    return {"wire": wire, "report": report, "entities": entities}


def _curve_curvature(curve: Any, parameter: float) -> float:
    props = GeomLProp_CLProps(curve, float(parameter), 2, 1e-9)
    return float(props.Curvature())


def composite_continuity(sketch: Sketch, refs: list[str], tolerance: float = 1e-6) -> dict[str, Any]:
    """G0/G1 check at shared junctions using OCP tangents, not sampled chords."""
    result: list[dict[str, Any]] = []
    for index in range(len(refs) - 1):
        left = to_ocp_entity(sketch, refs[index])
        right = to_ocp_entity(sketch, refs[index + 1])
        left_end = _curve_point(left.curve, float(left.curve.LastParameter()))
        right_start = _curve_point(right.curve, float(right.curve.FirstParameter()))
        gap = math.dist(left_end, right_start)
        t_left = _curve_tangent(left.curve, float(left.curve.LastParameter()))
        t_right = _curve_tangent(right.curve, float(right.curve.FirstParameter()))
        n_left = math.hypot(*t_left)
        n_right = math.hypot(*t_right)
        if n_left <= 1e-12 or n_right <= 1e-12:
            angle = float("inf")
        else:
            dot = (t_left[0] * t_right[0] + t_left[1] * t_right[1]) / (n_left * n_right)
            angle = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
        curvature_left = _curve_curvature(left.curve, float(left.curve.LastParameter()))
        curvature_right = _curve_curvature(right.curve, float(right.curve.FirstParameter()))
        result.append({
            "junction": index,
            "left": refs[index],
            "right": refs[index + 1],
            "g0_gap": gap,
            "g0": gap <= tolerance,
            "tangent_angle_deg": angle,
            "g1": gap <= tolerance and angle <= tolerance,
            "curvature_left": curvature_left,
            "curvature_right": curvature_right,
            "curvature_gap": abs(curvature_left - curvature_right),
            "c1": gap <= tolerance and angle <= tolerance and abs(curvature_left - curvature_right) <= tolerance,
        })
    return {"junctions": result, "all_g0": all(item["g0"] for item in result),
            "all_g1": all(item["g1"] for item in result),
            "all_c1": all(item["c1"] for item in result)}


def closed_composite_area(sketch: Sketch, refs: list[str]) -> dict[str, Any]:
    composite = composite_wire(sketch, refs)
    wire = composite["wire"]
    if not BRep_Tool.IsClosed_s(wire):
        return {"closed": False, "area": None, "valid": False}
    face = make_face(wire)
    return {
        "closed": True,
        "area": face_area(face),
        "valid": bool(BRepCheck_Analyzer(face).IsValid()),
        "bbox": shape_bbox(face),
    }


def annulus_area(sketch: Sketch, outer_refs: list[str], inner_refs: list[str]) -> dict[str, Any]:
    outer = composite_wire(sketch, outer_refs)["wire"]
    inner = composite_wire(sketch, inner_refs)["wire"]
    # A hole must run opposite to the outer boundary.  Without reversing the
    # inner wire OCCT treats it as an additional material region.
    inner = TopoDS.Wire_s(inner.Reversed())
    face = make_face(outer, [inner])
    return {
        "area": face_area(face),
        "valid": bool(BRepCheck_Analyzer(face).IsValid()),
        "bbox": shape_bbox(face),
    }


def route_a_report(sketch: Sketch, refs: list[str]) -> dict[str, Any]:
    """Exact sub-entities aggregated as logical objects, without an OCP wire."""
    entities = [to_ocp_entity(sketch, ref) for ref in refs]
    lengths = {entity.ref: edge_length(entity.edge) for entity in entities}
    return {
        "route": "A_exact_subentities_logical_aggregation",
        "segment_count": len(entities),
        "curve_types": [entity.record.ocp_type for entity in entities],
        "exact_types": [entity.record.exact for entity in entities],
        "segment_lengths": lengths,
        "total_length": sum(lengths.values()),
        "identity_preserved": all(entity.record.identity_preserved for entity in entities),
    }


def route_b_report(sketch: Sketch, refs: list[str]) -> dict[str, Any]:
    composite = composite_wire(sketch, refs)
    return {
        "route": "B_exact_subentities_ocp_wire",
        "segment_count": len(refs),
        "wire": composite["report"],
    }


def timing_wrapper(function, *args, **kwargs) -> tuple[Any, float]:
    started = time.perf_counter()
    result = function(*args, **kwargs)
    return result, (time.perf_counter() - started) * 1000.0

