"""Exact composite-path representation and measurement.

The authoritative persisted form of an ``add_composite_path`` result is an
ordered list of exact sub-segments (line, directed arc, Bezier, clamped
B-spline).  The sampled polyline that the historical API returned is retained
only as a preview and is explicitly marked as such by the caller.

No shape-specific generator lives here.  Every function works from the generic
segment list produced by :mod:`app.cad_construction`.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Iterable

import numpy as np
from scipy.integrate import quad

from .arc_semantics import composite_arc_spec
from .cad_curve_evaluation import (
    CurveEvaluationError,
    bezier_point,
    bspline_point,
    clamped_uniform_knots,
)

SCHEMA = "cad.exact-composite.v1"
_JUNCTION_EPS = 1e-9


def _point(value: Any, scale: float) -> dict[str, float]:
    x = getattr(value, "x", None)
    y = getattr(value, "y", None)
    if x is None and isinstance(value, dict):
        x, y = value.get("x"), value.get("y")
    return {"x": float(x) * scale, "y": float(y) * scale, "z": 0.0}


def _scaled_points(values: Iterable[Any], scale: float) -> list[dict[str, float]]:
    return [_point(value, scale) for value in values]


def _knots_for(segment: Any, control_count: int, degree: int) -> list[float]:
    raw = getattr(segment, "knots", None)
    if raw:
        return [float(value) for value in raw]
    return clamped_uniform_knots(control_count, degree)


def _tangent(segment: dict[str, Any], parameter: float) -> tuple[float, float]:
    """Derivative with respect to the normalized segment parameter."""
    kind = segment["kind"]
    if kind == "line":
        return (
            segment["end"]["x"] - segment["start"]["x"],
            segment["end"]["y"] - segment["start"]["y"],
        )
    if kind == "arc":
        sweep = math.radians(float(segment["sweep_deg"]))
        angle = math.radians(
            float(segment["start_angle"]) + float(segment["sweep_deg"]) * parameter
        )
        factor = float(segment["radius"]) * sweep
        return -math.sin(angle) * factor, math.cos(angle) * factor
    if kind == "bezier":
        points = segment["control_points"]
        count = len(points) - 1
        if count <= 0:
            return 0.0, 0.0
        # Derivative of a Bezier is n times the Bezier of degree n-1 over the
        # forward differences of its control polygon.
        differences = [
            (
                points[index + 1]["x"] - points[index]["x"],
                points[index + 1]["y"] - points[index]["y"],
            )
            for index in range(count)
        ]
        x, y = bezier_point(differences, parameter)
        return count * x, count * y
    if kind == "spline":
        points = segment["control_points"]
        degree = int(segment["degree"])
        knots = segment["knots"]
        start, end = float(knots[degree]), float(knots[-degree - 1])
        span = end - start
        if span <= 0.0:
            return 0.0, 0.0
        curve = _spline_curve(segment)
        derivative = curve.derivative()
        value = derivative(start + span * parameter)
        return float(value[0]) / span, float(value[1]) / span
    return 0.0, 0.0


def _spline_curve(segment: dict[str, Any]):
    from scipy.interpolate import BSpline
    return BSpline(
        np.asarray(segment["knots"], dtype=float),
        np.asarray([[p["x"], p["y"]] for p in segment["control_points"]], dtype=float),
        int(segment["degree"]),
        extrapolate=False,
    )


def _endpoint(segment: dict[str, Any], at_end: bool) -> tuple[float, float]:
    if segment["kind"] == "line":
        point = segment["end" if at_end else "start"]
        return point["x"], point["y"]
    if segment["kind"] == "arc":
        sweep = float(segment["sweep_deg"])
        angle = math.radians(
            float(segment["start_angle"]) + (sweep if at_end else 0.0)
        )
        center = segment["center"]
        return (
            center["x"] + float(segment["radius"]) * math.cos(angle),
            center["y"] + float(segment["radius"]) * math.sin(angle),
        )
    if segment["kind"] == "bezier":
        point = segment["control_points"][-1 if at_end else 0]
        return point["x"], point["y"]
    if segment["kind"] == "spline":
        point = segment["control_points"][-1 if at_end else 0]
        return point["x"], point["y"]
    raise ValueError(f"unsupported exact segment kind: {segment.get('kind')}")


def _segment_length(segment: dict[str, Any]) -> float:
    kind = segment["kind"]
    if kind == "line":
        return math.dist(
            (segment["start"]["x"], segment["start"]["y"]),
            (segment["end"]["x"], segment["end"]["y"]),
        )
    if kind == "arc":
        return abs(float(segment["radius"]) * math.radians(float(segment["sweep_deg"])))
    if kind == "bezier":
        points = segment["control_points"]
        return quad(
            lambda t: math.hypot(*_tangent({**segment, "control_points": points}, t)),
            0.0, 1.0, epsabs=1e-10, epsrel=1e-10, limit=200,
        )[0]
    if kind == "spline":
        return quad(
            lambda t: math.hypot(*_tangent(segment, t)),
            0.0, 1.0, epsabs=1e-10, epsrel=1e-10, limit=200,
        )[0]
    raise ValueError(f"unsupported exact segment kind: {kind}")


def _green_integral(segment: dict[str, Any]) -> float:
    """Integral of x*dy - y*dx over the segment (twice signed area)."""
    kind = segment["kind"]
    if kind == "line":
        start, end = segment["start"], segment["end"]
        return start["x"] * end["y"] - start["y"] * end["x"]
    if kind == "arc":
        center = segment["center"]
        radius = float(segment["radius"])
        start = math.radians(float(segment["start_angle"]))
        sweep = math.radians(float(segment["sweep_deg"]))
        end = start + sweep
        return (
            radius * center["x"] * (math.sin(end) - math.sin(start))
            - radius * center["y"] * (math.cos(end) - math.cos(start))
            + radius * radius * sweep
        )
    if kind == "bezier":
        def integrand(t: float) -> float:
            x, y = bezier_point(segment["control_points"], t)
            dx, dy = _tangent(segment, t)
            return x * dy - y * dx
        return quad(integrand, 0.0, 1.0, epsabs=1e-9, epsrel=1e-9, limit=200)[0]
    if kind == "spline":
        curve = _spline_curve(segment)
        derivative = curve.derivative()
        knots = segment["knots"]
        degree = int(segment["degree"])
        start, end = float(knots[degree]), float(knots[-degree - 1])

        def integrand(u: float) -> float:
            x, y = curve(u)
            dx, dy = derivative(u)
            return float(x) * float(dy) - float(y) * float(dx)
        return quad(integrand, start, end, epsabs=1e-9, epsrel=1e-9, limit=200)[0]
    raise ValueError(f"unsupported exact segment kind: {kind}")


def build_exact_composite(
    step: Any,
    *,
    scale: float,
    geometry_id: str,
    logical_object_id: str,
    assembly_id: str | None,
    preview_vertices: list[dict[str, float]],
    connection_tolerance: float,
    tangent_tolerance_deg: float,
) -> dict[str, Any]:
    """Build the authoritative exact description for one composite path."""
    segments: list[dict[str, Any]] = []
    for index, source in enumerate(step.segments):
        kind = str(getattr(source, "kind"))
        if kind == "line":
            record = {
                "kind": "line",
                "start": _point(source.start, scale),
                "end": _point(source.end, scale),
            }
        elif kind == "arc":
            spec = composite_arc_spec(source)
            record = {
                "kind": "arc",
                "center": _point(source.center, scale),
                "radius": float(source.radius) * scale,
                "start_angle": float(spec.start_deg),
                "end_angle": float(spec.end_deg),
                "sweep_deg": float(spec.sweep_deg),
                "clockwise": bool(spec.clockwise),
                "full_circle": bool(spec.full_circle),
            }
        elif kind == "bezier":
            record = {
                "kind": "bezier",
                "degree": len(source.control_points) - 1,
                "control_points": _scaled_points(source.control_points, scale),
            }
        elif kind == "spline":
            knots = _knots_for(source, len(source.control_points), int(source.degree))
            record = {
                "kind": "spline",
                "degree": int(source.degree),
                "control_points": _scaled_points(source.control_points, scale),
                "knots": knots,
                "rational": False,
                "periodic": False,
            }
        else:  # pragma: no cover - the pydantic discriminated union guards this
            raise ValueError(f"unsupported composite segment kind: {kind}")
        record.update({
            "member_index": index,
            "parameter_interval": [0.0, 1.0],
            "source_step_id": step.step_id,
            "output_ref": step.output_ref,
        })
        segments.append(record)

    tolerance = float(connection_tolerance) * scale
    joints: list[dict[str, Any]] = []
    pairs = len(segments) if step.closed else max(0, len(segments) - 1)
    for index in range(pairs):
        left = segments[index]
        right = segments[(index + 1) % len(segments)]
        left_end = _endpoint(left, True)
        right_start = _endpoint(right, False)
        left_tangent = _tangent(left, 1.0)
        right_tangent = _tangent(right, 0.0)
        gap = math.dist(left_end, right_start)
        left_norm = math.hypot(*left_tangent)
        right_norm = math.hypot(*right_tangent)
        angle = None
        g1 = False
        c1 = False
        if left_norm > _JUNCTION_EPS and right_norm > _JUNCTION_EPS:
            cosine = (
                left_tangent[0] * right_tangent[0]
                + left_tangent[1] * right_tangent[1]
            ) / (left_norm * right_norm)
            cosine = max(-1.0, min(1.0, cosine))
            angle = math.degrees(math.acos(cosine))
            g1 = angle <= float(tangent_tolerance_deg)
            c1 = g1 and math.dist(left_tangent, right_tangent) <= max(
                1e-6 * max(left_norm, right_norm), 1e-9,
            )
        joints.append({
            "joint_index": index,
            "left_member_index": index,
            "right_member_index": (index + 1) % len(segments),
            "position_mm": [left_end[0], left_end[1]],
            "gap_mm": gap,
            "tangent_angle_deg": None if angle is None else round(angle, 9),
            "g0": gap <= tolerance,
            "g1": g1 and gap <= tolerance,
            "c1": c1 and gap <= tolerance,
            "closing_joint": bool(step.closed and index == len(segments) - 1),
        })

    return {
        "schema": SCHEMA,
        "authority": "exact_subgeometry",
        "geometry_id": geometry_id,
        "logical_object_id": logical_object_id,
        "assembly_id": assembly_id,
        "source_step_id": step.step_id,
        "output_ref": step.output_ref,
        "closed": bool(step.closed),
        "units": "mm",
        "connection_tolerance_mm": tolerance,
        "tangent_tolerance_deg": float(tangent_tolerance_deg),
        "segments": segments,
        "junctions": joints,
        "segment_count": len(segments),
        "preview": {
            "representation": "polyline",
            "vertex_count": len(preview_vertices),
            "authoritative": False,
        },
    }


def measure_exact_composite(exact: dict[str, Any]) -> dict[str, Any]:
    """Measure length and signed area from exact members, not the preview."""
    if not isinstance(exact, dict) or exact.get("schema") != SCHEMA:
        raise ValueError("not a cad.exact-composite.v1 payload")
    segments = exact.get("segments") or []
    lengths = [_segment_length(segment) for segment in segments]
    integrals = [_green_integral(segment) for segment in segments]
    signed_area = 0.5 * sum(integrals)
    closure_gap = None
    if exact.get("closed") and segments:
        closure_gap = math.dist(_endpoint(segments[-1], True), _endpoint(segments[0], False))
    return {
        "schema": "cad.exact-composite-measurement.v1",
        "geometry_id": exact.get("geometry_id"),
        "logical_object_id": exact.get("logical_object_id"),
        "closed": bool(exact.get("closed")),
        "segment_count": len(segments),
        "segment_kinds": [segment.get("kind") for segment in segments],
        "length_mm": sum(lengths),
        "signed_area_mm2": signed_area,
        "area_mm2": abs(signed_area),
        "closure_gap_mm": closure_gap,
        "junction_count": len(exact.get("junctions") or []),
        "g0": all(item.get("g0") for item in exact.get("junctions") or []),
        "g1": all(item.get("g1") for item in exact.get("junctions") or []),
        "c1": all(item.get("c1") for item in exact.get("junctions") or []),
        "source": "exact_segments",
    }


def exact_points(exact: dict[str, Any]) -> list[dict[str, float]]:
    """Every mutable point of an exact composite, for generic transforms."""
    result: list[dict[str, float]] = []
    for segment in exact.get("segments") or []:
        for key in ("start", "end", "center"):
            if isinstance(segment.get(key), dict):
                result.append(segment[key])
        for point in segment.get("control_points") or []:
            if isinstance(point, dict):
                result.append(point)
    return result


def transform_exact(
    exact: dict[str, Any],
    point_transform: Callable[[dict[str, float]], None],
) -> None:
    """Apply a generic point transform and refresh exact measurements."""
    for point in exact_points(exact):
        point_transform(point)
