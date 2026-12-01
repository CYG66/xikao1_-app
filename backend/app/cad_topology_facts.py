"""Exact-vs-preview topology facts for production CAD acceptance.

The module separates three different kinds of evidence:

* authoritative straight linework (``line`` and ordinary ``polyline`` vertices);
* authoritative exact curves (circle/arc/ellipse parameters and
  ``cad.exact-composite.v1`` members);
* display-only preview samples.

Shapely is used only for the first kind.  A preview polyline is never passed to
Shapely as proof about a curve.  Exact composite paths are delegated to
``cad_topology_safety`` so their arc/Bezier/spline members remain the authority.

This module never edits geometry, never calls ``make_valid``/``buffer(0)`` and
never turns an unresolved topology question into a pass.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any

from .arc_semantics import ArcSemanticsError, arc_spec_from_mapping

LINEAR_TYPES = frozenset({"line", "polyline"})
CURVE_TYPES = frozenset({"circle", "arc", "ellipse", "spline"})
INACTIVE_ROLES = frozenset({"reference", "annotation", "ignored"})
DEFAULT_TOLERANCE_MM = 0.5


class TopologyPrecisionError(ValueError):
    """A topology question cannot be answered at the requested precision."""

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.details = details

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": str(self), **self.details}


@dataclass(frozen=True)
class LineworkOutline:
    geometry_id: Any
    points: tuple[tuple[float, float], ...]
    closed: bool
    closure_gap_mm: float
    zero_length_edges: int
    exactness: str = "exact_vertices"


def _finite_point(value: Any) -> tuple[float, float] | None:
    if not isinstance(value, dict):
        return None
    try:
        x, y = float(value["x"]), float(value["y"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return x, y


def is_active(geometry: Any) -> bool:
    return (
        isinstance(geometry, dict)
        and geometry.get("selected") is not False
        and geometry.get("role") not in INACTIVE_ROLES
    )


def has_exact_composite(geometry: Any) -> bool:
    return isinstance(geometry, dict) and isinstance(
        geometry.get("exact_composite"), dict
    )


def is_exact_linework(geometry: Any) -> bool:
    """True only when vertices are the authoritative geometry.

    An exact composite is stored as a ``polyline`` for preview compatibility.
    Its ``vertices`` are explicitly non-authoritative, so it is not linework.
    """
    if not isinstance(geometry, dict) or has_exact_composite(geometry):
        return False
    return str(geometry.get("type") or "").lower() in LINEAR_TYPES


def require_exact_linework(
    geometry: Any, *, context: str = "topology",
) -> LineworkOutline:
    """Return exact linework or fail closed with the reason.

    This is the guard used before any Shapely polygon/line operation that is
    presented as an exact acceptance result.
    """
    geometry_id = geometry.get("id") if isinstance(geometry, dict) else None
    if has_exact_composite(geometry):
        raise TopologyPrecisionError(
            "exact_composite_not_linework",
            "精确复合路径的预览折线不能作为直线多边形验收依据",
            context=context,
            geometry_id=geometry_id,
        )
    kind = str(geometry.get("type") or "").lower() if isinstance(geometry, dict) else ""
    if kind not in LINEAR_TYPES:
        raise TopologyPrecisionError(
            "exact_curve_not_linework",
            f"{kind or 'unknown'} 是精确曲线，不能转换为折线做多边形验收",
            context=context,
            geometry_id=geometry_id,
            geometry_type=kind,
        )

    if kind == "line":
        points = [_finite_point(geometry.get("start")), _finite_point(geometry.get("end"))]
        if any(point is None for point in points):
            raise TopologyPrecisionError(
                "invalid_line_endpoint", "线段端点缺失或不是有限数值",
                context=context, geometry_id=geometry_id,
            )
        raw = [points[0], points[1]]
        closed = math.dist(raw[0], raw[1]) <= 1e-9
    else:
        vertices = geometry.get("vertices")
        if not isinstance(vertices, list):
            raise TopologyPrecisionError(
                "invalid_polyline_vertices", "多段线缺少顶点数组",
                context=context, geometry_id=geometry_id,
            )
        raw = [_finite_point(item) for item in vertices]
        if any(point is None for point in raw):
            raise TopologyPrecisionError(
                "invalid_polyline_vertex", "多段线顶点缺失或不是有限数值",
                context=context, geometry_id=geometry_id,
            )
        closed = bool(geometry.get("closed") is True)

    assert all(point is not None for point in raw)
    points = [(float(point[0]), float(point[1])) for point in raw if point is not None]
    if len(points) < 2:
        raise TopologyPrecisionError(
            "too_few_vertices", "直线图元少于两个有效顶点",
            context=context, geometry_id=geometry_id,
        )

    closure_gap = 0.0 if closed else (
        math.dist(points[0], points[-1]) if points else 0.0
    )
    zero_length = sum(
        1 for left, right in zip(points, points[1:]) if math.dist(left, right) <= 1e-12
    )
    if closed and len(points) > 1:
        zero_length += 1 if math.dist(points[-1], points[0]) <= 1e-12 else 0
    return LineworkOutline(
        geometry_id=geometry_id,
        points=tuple(points),
        closed=closed,
        closure_gap_mm=closure_gap,
        zero_length_edges=zero_length,
    )


def exact_linework_points(geometry: Any, *, context: str = "topology") -> list[tuple[float, float]]:
    """Exact vertices in millimetres, with the optional closing duplicate removed."""
    outline = require_exact_linework(geometry, context=context)
    points = list(outline.points)
    if outline.closed and len(points) > 1 and math.dist(points[0], points[-1]) <= 1e-9:
        points.pop()
    return points


def _shapely_polygon(points: list[tuple[float, float]]):
    from shapely.geometry import Polygon

    return Polygon(points)


def exact_polygon_facts(
    geometry: Any, *, tolerance_mm: float = DEFAULT_TOLERANCE_MM,
) -> dict[str, Any]:
    """Authoritative Shapely facts for one straight-line closed outline."""
    outline = require_exact_linework(geometry, context="exact_polygon_facts")
    points = list(outline.points)
    if outline.closed and len(points) > 1 and math.dist(points[0], points[-1]) <= 1e-9:
        points.pop()
    unique = {(round(x, 9), round(y, 9)) for x, y in points}
    facts: dict[str, Any] = {
        "schema": "cad.topology-polygon-facts.v1",
        "geometry_id": outline.geometry_id,
        "authority": "shapely_geos_linework",
        "exactness": outline.exactness,
        "closed": outline.closed,
        "closure_gap_mm": outline.closure_gap_mm,
        "vertex_count": len(points),
        "unique_vertex_count": len(unique),
        "zero_length_edge_count": outline.zero_length_edges,
        "tolerance_mm": tolerance_mm,
    }
    if not outline.closed:
        return {**facts, "status": "rejected", "reason": "open_outline"}
    if len(points) < 3 or len(unique) < 3:
        return {**facts, "status": "rejected", "reason": "degenerate_outline"}
    if outline.closure_gap_mm > tolerance_mm:
        return {**facts, "status": "rejected", "reason": "closure_gap_exceeded"}
    if outline.zero_length_edges:
        return {**facts, "status": "rejected", "reason": "zero_length_edge"}

    polygon = _shapely_polygon(points)
    area = float(polygon.area)
    valid = bool(polygon.is_valid)
    reason = None
    if not valid:
        reason = "self_intersection_or_invalid_ring"
    elif area <= 1e-9:
        reason = "zero_area"
    facts.update({
        "status": "accepted" if reason is None else "rejected",
        "reason": reason,
        "valid": valid,
        "area_mm2": area,
        "signed_area_mm2": _shoelace_signed_area(points),
        "interior_ring_count": len(getattr(polygon, "interiors", [])),
        "self_intersection": not valid,
    })
    return facts


def _shoelace_signed_area(points: list[tuple[float, float]]) -> float:
    return 0.5 * sum(
        left[0] * right[1] - right[0] * left[1]
        for left, right in zip(points, points[1:] + points[:1])
    )


def axis_aligned_rectangle_facts(
    width_mm: float, height_mm: float, *, origin: tuple[float, float] = (0.0, 0.0),
) -> dict[str, Any]:
    """Independent rectangle facts used by tests and callers; no geometry is stored."""
    if width_mm <= 0 or height_mm <= 0:
        raise ValueError("rectangle dimensions must be positive")
    x, y = origin
    return {
        "schema": "cad.topology-rectangle-facts.v1",
        "width_mm": width_mm,
        "height_mm": height_mm,
        "area_mm2": width_mm * height_mm,
        "perimeter_mm": 2.0 * (width_mm + height_mm),
        "bounds": [x, y, x + width_mm, y + height_mm],
    }


def _line_string(geometry: Any, *, context: str):
    from shapely.geometry import LineString

    points = exact_linework_points(geometry, context=context)
    if len(points) < 2:
        raise TopologyPrecisionError(
            "too_few_vertices", "直线图元少于两个有效顶点", context=context,
            geometry_id=geometry.get("id") if isinstance(geometry, dict) else None,
        )
    return LineString(points)


def line_relation_facts(
    left: Any, right: Any, *, tolerance_mm: float = DEFAULT_TOLERANCE_MM,
    context: str = "line_relation_facts",
) -> dict[str, Any]:
    """Exact Shapely relation between two authoritative straight lineworks."""
    a = _line_string(left, context=context)
    b = _line_string(right, context=context)
    intersection = a.intersection(b)
    return {
        "schema": "cad.line-relation-facts.v1",
        "authority": "shapely_geos_linework",
        "left_geometry_id": left.get("id"),
        "right_geometry_id": right.get("id"),
        "distance_mm": float(a.distance(b)),
        "intersects": bool(a.intersects(b)),
        "touches": bool(a.touches(b)),
        "crosses": bool(a.crosses(b)),
        "overlaps": bool(a.overlaps(b)),
        "contains": bool(a.contains(b)),
        "within": bool(a.within(b)),
        "intersection_type": intersection.geom_type,
        "intersection_length_mm": float(getattr(intersection, "length", 0.0)),
        "intersection_area_mm2": float(getattr(intersection, "area", 0.0)),
        "tolerance_mm": tolerance_mm,
    }


def polygon_relation_facts(
    left: Any, right: Any, *, context: str = "polygon_relation_facts",
) -> dict[str, Any]:
    """Exact Shapely relation between two accepted straight-line polygons."""
    left_facts = exact_polygon_facts(left)
    right_facts = exact_polygon_facts(right)
    if left_facts["status"] != "accepted" or right_facts["status"] != "accepted":
        raise TopologyPrecisionError(
            "invalid_polygon_relation_input",
            "多边形关系需要两个有效的直线闭合轮廓",
            context=context,
            left=left_facts, right=right_facts,
        )
    a = _shapely_polygon(exact_linework_points(left, context=context))
    b = _shapely_polygon(exact_linework_points(right, context=context))
    intersection = a.intersection(b)
    return {
        "schema": "cad.polygon-relation-facts.v1",
        "authority": "shapely_geos_linework",
        "left_geometry_id": left.get("id"),
        "right_geometry_id": right.get("id"),
        "left_area_mm2": left_facts["area_mm2"],
        "right_area_mm2": right_facts["area_mm2"],
        "intersection_area_mm2": float(intersection.area),
        "intersects": bool(a.intersects(b)),
        "touches": bool(a.touches(b)),
        "overlaps": bool(a.overlaps(b)),
        "contains": bool(a.contains(b)),
        "within": bool(a.within(b)),
        "disjoint": bool(a.disjoint),
        "distance_mm": float(a.distance(b)),
        "left_minus_right_area_mm2": float(a.difference(b).area),
        "right_minus_left_area_mm2": float(b.difference(a).area),
    }


def exact_composite_facts(geometry: Any) -> dict[str, Any]:
    """Exact composite facts from D1/B3 members, never from preview vertices."""
    from .exact_composite import measure_exact_composite, validate_exact_composite
    from .cad_topology_safety import analyze_composite_segments

    exact = geometry.get("exact_composite") if isinstance(geometry, dict) else None
    if not isinstance(exact, dict):
        raise TopologyPrecisionError(
            "missing_exact_composite", "图元没有精确复合数据",
            geometry_id=geometry.get("id") if isinstance(geometry, dict) else None,
        )
    try:
        validate_exact_composite(exact)
        measured = measure_exact_composite(exact)
    except (TypeError, ValueError) as exc:
        raise TopologyPrecisionError(
            "invalid_exact_composite", f"精确复合数据无效：{exc}",
            geometry_id=geometry.get("id"),
        ) from exc
    tolerance = max(float(exact.get("connection_tolerance_mm") or 1e-6), 0.002)
    report = analyze_composite_segments(
        exact.get("segments") or [],
        tolerance=tolerance,
        closed=bool(exact.get("closed")),
    )
    closure_gap = float(measured.get("closure_gap_mm") or 0.0)
    declared_closed = bool(exact.get("closed"))
    closed_within_tolerance = declared_closed and closure_gap <= tolerance
    contacts = [contact.as_dict() for contact in report.contacts]
    # A Bezier self-search splits the curve at its midpoint.  The two halves
    # legitimately share that split point, and a subdivision leaf can report it
    # as a same-segment endpoint even though the curve is simple.  A real
    # self-intersection of one segment is a crossing between two distinct
    # parameter values, so same-segment endpoint reports are not self-intersections.
    blocking_contacts = [
        contact for contact in contacts
        if not (
            contact["segment_indices"][0] == contact["segment_indices"][1]
            and contact["kind"] == "endpoint"
        )
    ]
    authorized = bool(exact.get("allow_self_intersection") is True)
    return {
        "schema": "cad.exact-composite-topology-facts.v1",
        "authority": "exact_segments",
        "geometry_id": geometry.get("id"),
        "closed": closed_within_tolerance,
        "declared_closed": declared_closed,
        "closure_tolerance_mm": tolerance,
        "segment_count": len(exact.get("segments") or []),
        "analysis_tolerance_mm": tolerance,
        "closure_gap_mm": closure_gap,
        "area_mm2": float(measured.get("area_mm2") or 0.0),
        "self_intersection": bool(blocking_contacts),
        "self_intersection_authorized": authorized,
        "unresolved": bool(report.unresolved),
        "contacts": contacts,
        "blocking_contacts": blocking_contacts,
        "status": (
            "rejected" if report.unresolved or (blocking_contacts and not authorized)
            else "accepted"
        ),
        "reason": "closure_gap_exceeded" if declared_closed and not closed_within_tolerance else None,
        "verification": "exact_curve_members",
    }


def exact_shape_points(
    geometry: Any, *, samples_per_curve: int = 64,
) -> list[tuple[float, float]]:
    """Points for product-shape classification from the exact source.

    Exact composites are evaluated member-by-member, never read from the
    display ``vertices`` field.  Straight polylines return their exact
    vertices.  Other geometry types are not shape-classified by this helper.
    """
    points, _ = exact_shape_points_with_evidence(
        geometry, samples_per_curve=samples_per_curve
    )
    return points


def exact_shape_points_with_evidence(
    geometry: Any,
    *,
    samples_per_curve: int = 64,
    max_chord_error_mm: float | None = None,
) -> tuple[list[tuple[float, float]], dict[str, Any]]:
    """Return exact-source points plus the measurement authority.

    ``max_chord_error_mm`` selects the certified adaptive sampler.  Without
    it the historical fixed-count preview sampler is used and is explicitly
    marked as an unproven sampled measurement.
    """
    if has_exact_composite(geometry):
        if max_chord_error_mm is not None:
            from .exact_composite import sample_exact_composite_certified
            records, evidence = sample_exact_composite_certified(
                geometry["exact_composite"], max_chord_error_mm
            )
            return [(float(p["x"]), float(p["y"])) for p in records], {
                **evidence,
                "verification_level": "bounded_measurement" if evidence["certified"] else "unverified",
                "acceptance_scope": "position_only",
            }
        from .exact_composite import sample_exact_composite
        records = sample_exact_composite(
            geometry["exact_composite"], samples_per_curve
        )
        return [(float(p["x"]), float(p["y"])) for p in records], {
            "method": "fixed_parameter_sampling",
            "source": "exact_members",
            "samples_per_curve": min(500, max(2, int(samples_per_curve))),
            "certified": False,
            "position_error_bound_mm": None,
            "length_error_bound_mm": None,
            "area_error_bound_mm2": None,
            "verification_level": "sampled_diagnostic",
            "acceptance_scope": "classification_only",
        }
    if isinstance(geometry, dict) and str(geometry.get("type") or "").lower() == "polyline":
        return exact_linework_points(geometry, context="exact_shape_points"), {
            "method": "exact_vertices",
            "source": "exact_vertices",
            "certified": True,
            "position_error_bound_mm": 0.0,
            "length_error_bound_mm": 0.0,
            "area_error_bound_mm2": 0.0,
            "verification_level": "exact",
            "acceptance_scope": "exact_vertices",
        }
    return [], {
        "method": "unsupported_geometry_type",
        "certified": False,
        "verification_level": "unsupported",
        "acceptance_scope": "none",
    }


def exact_geometry_signature(geometry: Any) -> tuple[Any, ...]:
    """Canonical identity that never depends on display sampling."""
    kind = str(geometry.get("type") or "").lower()
    gid = geometry.get("id")
    if has_exact_composite(geometry):
        exact = geometry["exact_composite"]
        payload = {
            "closed": bool(exact.get("closed")),
            "segments": [
                {key: value for key, value in segment.items()
                 if key not in {"source_step_id", "output_ref", "parameter_interval"}}
                for segment in exact.get("segments") or []
            ],
        }
        return ("exact_composite", hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
        ).hexdigest())
    if kind == "line":
        outline = require_exact_linework(geometry)
        a, b = outline.points[0], outline.points[-1]
        left, right = (a, b) if a <= b else (b, a)
        return ("line", round(left[0], 9), round(left[1], 9),
                round(right[0], 9), round(right[1], 9))
    if kind == "polyline":
        outline = require_exact_linework(geometry)
        points = list(outline.points)
        if outline.closed and len(points) > 1 and math.dist(points[0], points[-1]) <= 1e-9:
            points.pop()
        rounded = [(round(x, 9), round(y, 9)) for x, y in points]
        if outline.closed and rounded:
            smallest = min(rounded)
            candidates = []
            for sequence in (rounded, list(reversed(rounded))):
                starts = [i for i, point in enumerate(sequence) if point == smallest]
                for index in starts:
                    candidates.append(tuple(sequence[index:] + sequence[:index]))
            rounded = list(min(candidates))
        elif rounded and rounded[0] > rounded[-1]:
            rounded.reverse()
        return ("polyline", bool(outline.closed), *rounded)
    if kind == "circle":
        center = _finite_point(geometry.get("center"))
        radius = geometry.get("radius")
        if center is None or not isinstance(radius, (int, float)) or radius <= 0:
            raise TopologyPrecisionError("invalid_circle", "圆参数无效", geometry_id=gid)
        return ("circle", round(center[0], 9), round(center[1], 9), round(float(radius), 9))
    if kind == "arc":
        center = _finite_point(geometry.get("center"))
        radius = geometry.get("radius")
        if center is None or not isinstance(radius, (int, float)) or radius <= 0:
            raise TopologyPrecisionError("invalid_arc", "圆弧参数无效", geometry_id=gid)
        try:
            spec = arc_spec_from_mapping(
                geometry, strict=geometry.get("clockwise") is not None,
                source="cad_topology_facts",
            )
        except (ArcSemanticsError, TypeError, ValueError) as exc:
            raise TopologyPrecisionError("invalid_arc", f"圆弧语义无效：{exc}", geometry_id=gid) from exc
        return ("arc", round(center[0], 9), round(center[1], 9), round(float(radius), 9),
                round(spec.start_deg, 9), round(spec.sweep_deg, 9), bool(spec.clockwise))
    if kind == "ellipse":
        center = _finite_point(geometry.get("center"))
        axis = _finite_point(geometry.get("major_axis") or geometry.get("majorAxis"))
        ratio = geometry.get("ratio", 1.0)
        if center is None or axis is None or not isinstance(ratio, (int, float)) or ratio <= 0:
            raise TopologyPrecisionError("invalid_ellipse", "椭圆参数无效", geometry_id=gid)
        return ("ellipse", round(center[0], 9), round(center[1], 9),
                round(axis[0], 9), round(axis[1], 9), round(float(ratio), 9),
                round(float(geometry.get("rotation", 0.0)), 9),
                round(float(geometry.get("start_angle", 0.0)), 9),
                round(float(geometry.get("end_angle", 360.0)), 9))
    if kind == "spline":
        controls = geometry.get("control_points") or []
        if not controls:
            raise TopologyPrecisionError(
                "unsupported_spline_topology",
                "没有精确控制点的样条不能做精确拓扑判定", geometry_id=gid,
            )
        return ("spline", int(geometry.get("degree", 3)), tuple(
            (round(float(point["x"]), 9), round(float(point["y"]), 9))
            for point in controls
        ))
    raise TopologyPrecisionError(
        "unsupported_geometry_type", f"不支持的图元类型：{kind}", geometry_id=gid,
    )


def exact_signature_status(geometry: Any) -> tuple[tuple[Any, ...] | None, str | None]:
    """Return ``(signature, reason)`` without raising for unsupported geometry."""
    try:
        return exact_geometry_signature(geometry), None
    except (TopologyPrecisionError, KeyError, TypeError, ValueError) as exc:
        reason = getattr(exc, "code", None) or type(exc).__name__
        return None, reason
