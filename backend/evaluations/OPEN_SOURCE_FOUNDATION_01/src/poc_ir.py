"""Small, explicit CAD IR and constraint graph used by the open-source POC.

This is deliberately a POC-side contract, not a replacement for the production
Geometry IR.  It keeps stable string entity ids, source requirements, editable
flags and fixed flags so every solver result can be projected back and checked
independently.
"""
from __future__ import annotations

import copy
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable


@dataclass
class Point:
    id: str
    x: float
    y: float
    fixed: bool = False


@dataclass
class Line:
    id: str
    start: str
    end: str
    fixed: bool = False


@dataclass
class Circle:
    id: str
    center: str
    radius: float
    fixed: bool = False


@dataclass
class Arc:
    id: str
    center: str
    radius: float
    start_angle_deg: float
    end_angle_deg: float
    direction: str = "ccw"          # "ccw" | "cw"
    fixed: bool = False


@dataclass
class Ellipse:
    id: str
    center: str
    major_radius: float
    minor_radius: float
    rotation_deg: float = 0.0
    fixed: bool = False


@dataclass
class Bezier:
    id: str
    control_points: list[tuple[float, float]]
    weights: list[float] | None = None
    fixed: bool = False


@dataclass
class BSpline:
    id: str
    control_points: list[tuple[float, float]]
    knots: list[float]
    multiplicities: list[int]
    degree: int
    weights: list[float] | None = None
    periodic: bool = False
    fixed: bool = False


@dataclass
class Constraint:
    id: str
    kind: str
    refs: list[str]
    value: float | None
    source_text: str
    tolerance: float = 1e-6


@dataclass
class Sketch:
    name: str
    points: dict[str, Point] = field(default_factory=dict)
    lines: dict[str, Line] = field(default_factory=dict)
    circles: dict[str, Circle] = field(default_factory=dict)
    arcs: dict[str, Arc] = field(default_factory=dict)
    ellipses: dict[str, Ellipse] = field(default_factory=dict)
    beziers: dict[str, Bezier] = field(default_factory=dict)
    bsplines: dict[str, BSpline] = field(default_factory=dict)
    constraints: list[Constraint] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    # ---- construction helpers -------------------------------------------------
    def add_point(self, entity: Point) -> Point:
        self.points[entity.id] = entity
        return entity

    def add_line(self, entity: Line) -> Line:
        self.lines[entity.id] = entity
        return entity

    def add_circle(self, entity: Circle) -> Circle:
        self.circles[entity.id] = entity
        return entity

    def add_arc(self, entity: Arc) -> Arc:
        self.arcs[entity.id] = entity
        return entity

    def add_ellipse(self, entity: Ellipse) -> Ellipse:
        self.ellipses[entity.id] = entity
        return entity

    def add_bezier(self, entity: Bezier) -> Bezier:
        self.beziers[entity.id] = entity
        return entity

    def add_bspline(self, entity: BSpline) -> BSpline:
        self.bsplines[entity.id] = entity
        return entity

    def add_constraint(self, constraint: Constraint) -> Constraint:
        self.constraints.append(constraint)
        return constraint

    def clone(self) -> "Sketch":
        return copy.deepcopy(self)

    # ---- lookup ---------------------------------------------------------------
    def entity(self, ref: str) -> Any:
        for table in (
            self.points, self.lines, self.circles, self.arcs,
            self.ellipses, self.beziers, self.bsplines,
        ):
            if ref in table:
                return table[ref]
        raise KeyError(f"unknown entity: {ref}")

    def point(self, ref: str) -> Point:
        if ref not in self.points:
            raise KeyError(f"unknown point: {ref}")
        return self.points[ref]

    def center(self, ref: str) -> tuple[float, float]:
        if ref in self.points:
            p = self.points[ref]
            return (p.x, p.y)
        if ref in self.circles:
            return self.center(self.circles[ref].center)
        if ref in self.arcs:
            return self.center(self.arcs[ref].center)
        if ref in self.ellipses:
            return self.center(self.ellipses[ref].center)
        raise KeyError(f"entity has no center: {ref}")

    def radius(self, ref: str) -> float:
        if ref in self.circles:
            return self.circles[ref].radius
        if ref in self.arcs:
            return self.arcs[ref].radius
        raise KeyError(f"entity has no radius: {ref}")

    def line_points(self, ref: str) -> tuple[Point, Point]:
        line = self.lines[ref]
        return self.points[line.start], self.points[line.end]

    def point_on_arc(self, arc: Arc, angle_deg: float) -> tuple[float, float]:
        cx, cy = self.center(arc.center)
        a = math.radians(angle_deg)
        return (cx + arc.radius * math.cos(a), cy + arc.radius * math.sin(a))

    def arc_sweep_deg(self, arc: Arc) -> float:
        if arc.direction == "cw":
            delta = (arc.start_angle_deg - arc.end_angle_deg) % 360.0
        else:
            delta = (arc.end_angle_deg - arc.start_angle_deg) % 360.0
        if abs(delta) < 1e-12:
            delta = 360.0
        return delta

    # ---- serialization --------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "points": [asdict(v) for v in self.points.values()],
            "lines": [asdict(v) for v in self.lines.values()],
            "circles": [asdict(v) for v in self.circles.values()],
            "arcs": [asdict(v) for v in self.arcs.values()],
            "ellipses": [asdict(v) for v in self.ellipses.values()],
            "beziers": [asdict(v) for v in self.beziers.values()],
            "bsplines": [asdict(v) for v in self.bsplines.values()],
            "constraints": [asdict(v) for v in self.constraints],
            "metadata": self.metadata,
        }


def _entity_state(sketch: Sketch, ref: str) -> list[float]:
    if ref in sketch.points:
        p = sketch.points[ref]
        return [p.x, p.y]
    if ref in sketch.lines:
        a, b = sketch.line_points(ref)
        return [a.x, a.y, b.x, b.y]
    if ref in sketch.circles:
        c = sketch.circles[ref]
        cx, cy = sketch.center(c.center)
        return [cx, cy, c.radius]
    if ref in sketch.arcs:
        a = sketch.arcs[ref]
        cx, cy = sketch.center(a.center)
        return [cx, cy, a.radius, a.start_angle_deg, a.end_angle_deg]
    if ref in sketch.ellipses:
        e = sketch.ellipses[ref]
        cx, cy = sketch.center(e.center)
        return [cx, cy, e.major_radius, e.minor_radius, e.rotation_deg]
    if ref in sketch.beziers:
        b = sketch.beziers[ref]
        return [x for point in b.control_points for x in point]
    if ref in sketch.bsplines:
        b = sketch.bsplines[ref]
        return [x for point in b.control_points for x in point]
    raise KeyError(f"unknown entity: {ref}")


def fixed_entity_deltas(initial: Sketch, final: Sketch) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for ref in (
        list(initial.points) + list(initial.lines) + list(initial.circles) +
        list(initial.arcs) + list(initial.ellipses) + list(initial.beziers) +
        list(initial.bsplines)
    ):
        entity = initial.entity(ref)
        if not getattr(entity, "fixed", False):
            continue
        before = _entity_state(initial, ref)
        after = _entity_state(final, ref)
        delta = max(abs(a - b) for a, b in zip(before, after)) if before else 0.0
        records.append({"entity_id": ref, "kind": type(entity).__name__, "max_delta": delta})
    return records


def _point_line_distance(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length <= 1e-15:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    return abs(dx * (a[1] - p[1]) - (a[0] - p[0]) * dy) / length


def _line_length(sketch: Sketch, ref: str) -> float:
    a, b = sketch.line_points(ref)
    return math.hypot(b.x - a.x, b.y - a.y)


def _direction(sketch: Sketch, ref: str) -> tuple[float, float]:
    a, b = sketch.line_points(ref)
    dx, dy = b.x - a.x, b.y - a.y
    length = math.hypot(dx, dy)
    if length <= 1e-12:
        return (0.0, 0.0)
    return (dx / length, dy / length)


def _centers_for_constraint(sketch: Sketch, refs: list[str]) -> list[tuple[float, float]]:
    values: list[tuple[float, float]] = []
    for ref in refs:
        if ref in sketch.points:
            p = sketch.points[ref]
            values.append((p.x, p.y))
        else:
            values.append(sketch.center(ref))
    return values


def _radii_for_constraint(sketch: Sketch, refs: list[str]) -> list[float]:
    values: list[float] = []
    for ref in refs:
        values.append(sketch.radius(ref))
    return values


def constraint_residual(sketch: Sketch, constraint: Constraint) -> dict[str, Any]:
    """Independent residual, computed from the actual solved IR only."""
    kind = constraint.kind
    refs = constraint.refs
    value = 0.0
    metric = kind
    if kind in {"horizontal", "vertical", "parallel", "perpendicular", "tangent_line_circle", "tangent_line_arc"}:
        line_refs = [ref for ref in refs if ref in sketch.lines]
        if any(_line_length(sketch, ref) <= 1e-9 for ref in line_refs):
            return {
                "value": float("inf"),
                "metric": "degenerate_line",
                "tolerance": float(constraint.tolerance),
                "verified": False,
            }
    if kind == "fixed":
        # Fixed entities are checked separately by fixed_entity_deltas().
        return {"value": 0.0, "metric": "fixed", "tolerance": float(constraint.tolerance),
                "verified": True}
    if kind == "coincident":
        pts = _centers_for_constraint(sketch, refs[:2])
        value = math.dist(pts[0], pts[1])
        metric = "point_distance_mm"
    elif kind == "horizontal":
        a, b = sketch.line_points(refs[0])
        value = abs(b.y - a.y)
        metric = "delta_y_mm"
    elif kind == "vertical":
        a, b = sketch.line_points(refs[0])
        value = abs(b.x - a.x)
        metric = "delta_x_mm"
    elif kind == "parallel":
        d1, d2 = _direction(sketch, refs[0]), _direction(sketch, refs[1])
        value = abs(d1[0] * d2[1] - d1[1] * d2[0])
        metric = "abs_sin_angle"
    elif kind == "perpendicular":
        d1, d2 = _direction(sketch, refs[0]), _direction(sketch, refs[1])
        value = abs(d1[0] * d2[0] + d1[1] * d2[1])
        metric = "abs_cos_angle"
    elif kind == "length":
        a, b = sketch.line_points(refs[0])
        value = abs(math.hypot(b.x - a.x, b.y - a.y) - float(constraint.value))
        metric = "length_error_mm"
    elif kind == "distance":
        pts = _centers_for_constraint(sketch, refs[:2])
        value = abs(math.dist(pts[0], pts[1]) - float(constraint.value))
        metric = "distance_error_mm"
    elif kind == "radius":
        value = abs(sketch.radius(refs[0]) - float(constraint.value))
        metric = "radius_error_mm"
    elif kind == "concentric":
        pts = _centers_for_constraint(sketch, refs[:2])
        value = math.dist(pts[0], pts[1])
        metric = "center_distance_mm"
    elif kind == "equal_radius":
        radii = _radii_for_constraint(sketch, refs[:2])
        value = abs(radii[0] - radii[1])
        metric = "radius_difference_mm"
    elif kind in {"tangent_line_circle", "tangent_line_arc"}:
        line_ref = next(ref for ref in refs if ref in sketch.lines)
        curve_ref = next(ref for ref in refs if ref != line_ref)
        a, b = sketch.line_points(line_ref)
        center = sketch.center(curve_ref)
        value = abs(_point_line_distance(center, (a.x, a.y), (b.x, b.y)) - sketch.radius(curve_ref))
        metric = "line_curve_tangency_mm"
    elif kind in {"tangent_circle_arc", "tangent_arc_arc", "tangent_circle_circle"}:
        pts = _centers_for_constraint(sketch, refs[:2])
        radii = _radii_for_constraint(sketch, refs[:2])
        distance = math.dist(pts[0], pts[1])
        external = abs(distance - (radii[0] + radii[1]))
        internal = abs(distance - abs(radii[0] - radii[1]))
        value = min(external, internal)
        metric = "circle_tangency_mm"
    else:
        raise ValueError(f"unsupported constraint kind: {kind}")
    tolerance = float(constraint.tolerance)
    return {
        "value": value,
        "metric": metric,
        "tolerance": tolerance,
        "verified": math.isfinite(value) and value <= tolerance,
    }


def all_residuals(sketch: Sketch) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for constraint in sketch.constraints:
        record = constraint_residual(sketch, constraint)
        record.update({
            "constraint_id": constraint.id,
            "kind": constraint.kind,
            "refs": constraint.refs,
            "source_text": constraint.source_text,
        })
        records.append(record)
    return records
