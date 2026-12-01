"""Exact composite-path representation, validation, measurement and transforms.

The authoritative persisted form of an ``add_composite_path`` result is an
ordered list of exact sub-members (line, directed arc, Bezier, clamped
B-spline).  The sampled polyline returned by the historical API is retained
only as a preview and is explicitly marked as such by the caller.

No shape-specific generator lives here.  Every function works from the generic
member list produced by :mod:`app.cad_construction`.
"""

from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np
from scipy.integrate import quad
from scipy.interpolate import BSpline, PPoly

from .arc_semantics import (
    arc_bounds,
    composite_arc_spec,
    reflect_arc_spec,
    rotate_arc_spec,
)
from .cad_curve_evaluation import (
    bezier_point,
    clamped_uniform_knots,
)

SCHEMA = "cad.exact-composite.v1"
_JUNCTION_EPS = 1e-9
_FULL_TURN_DEG = 360.0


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


def _finite(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"exact composite {label} is not numeric") from exc
    if not math.isfinite(number):
        raise ValueError(f"exact composite {label} is not finite")
    return number


def _segment_point(segment: dict[str, Any], key: str) -> tuple[float, float]:
    value = segment.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"exact composite {segment.get('kind')} member lacks {key}")
    return _finite(value.get("x"), f"{key}.x"), _finite(value.get("y"), f"{key}.y")


def _spline_parameters(segment: dict[str, Any]) -> tuple[float, float]:
    knots = segment.get("knots")
    degree = int(segment.get("degree", 3))
    if not isinstance(knots, list) or len(knots) < degree + 2:
        raise ValueError("exact composite spline knots are incomplete")
    return _finite(knots[degree], "spline start"), _finite(
        knots[-degree - 1], "spline end"
    )


def _spline_curve(segment: dict[str, Any]) -> BSpline:
    return BSpline(
        np.asarray(segment["knots"], dtype=float),
        np.asarray([[p["x"], p["y"]] for p in segment["control_points"]], dtype=float),
        int(segment["degree"]),
        extrapolate=False,
    )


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
        start, end = _spline_parameters(segment)
        span = end - start
        if span <= 0.0:
            return 0.0, 0.0
        curve = _spline_curve(segment)
        derivative = curve.derivative()
        value = derivative(start + span * parameter)
        # ``derivative`` is d/du; the normalized path parameter is
        # t=(u-start)/span, so d/dt = span * d/du.
        return float(value[0]) * span, float(value[1]) * span
    return 0.0, 0.0


def _endpoint(segment: dict[str, Any], at_end: bool) -> tuple[float, float]:
    kind = segment["kind"]
    if kind == "line":
        point = segment["end" if at_end else "start"]
        return _finite(point["x"], "line x"), _finite(point["y"], "line y")
    if kind == "arc":
        sweep = float(segment["sweep_deg"])
        angle = math.radians(
            float(segment["start_angle"]) + (sweep if at_end else 0.0)
        )
        center = segment["center"]
        return (
            float(center["x"]) + float(segment["radius"]) * math.cos(angle),
            float(center["y"]) + float(segment["radius"]) * math.sin(angle),
        )
    if kind == "bezier":
        point = segment["control_points"][-1 if at_end else 0]
        return _finite(point["x"], "bezier x"), _finite(point["y"], "bezier y")
    if kind == "spline":
        start, end = _spline_parameters(segment)
        curve = _spline_curve(segment)
        value = curve(end if at_end else start)
        return float(value[0]), float(value[1])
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
        start, end = _spline_parameters(segment)

        def integrand(u: float) -> float:
            x, y = curve(u)
            dx, dy = derivative(u)
            return float(x) * float(dy) - float(y) * float(dx)
        return quad(integrand, start, end, epsabs=1e-9, epsrel=1e-9, limit=200)[0]
    raise ValueError(f"unsupported exact segment kind: {kind}")


def _curve_axis_extrema(segment: dict[str, Any], axis: int) -> tuple[float, float, str]:
    """Actual coordinate extrema from derivative roots, or a labelled hull bound."""
    kind = segment["kind"]
    if kind == "bezier":
        control = np.asarray(
            [point["x" if axis == 0 else "y"] for point in segment["control_points"]],
            dtype=float,
        )
        degree = len(control) - 1
        knots = np.asarray([0.0] * (degree + 1) + [1.0] * (degree + 1))
        domain = (0.0, 1.0)
    elif kind == "spline":
        control = np.asarray(
            [point["x" if axis == 0 else "y"] for point in segment["control_points"]],
            dtype=float,
        )
        degree = int(segment["degree"])
        knots = np.asarray(segment["knots"], dtype=float)
        domain = _spline_parameters(segment)
    else:  # pragma: no cover - caller filters kinds
        raise ValueError(kind)

    try:
        curve = BSpline(knots, control, degree, extrapolate=False)
        piecewise = PPoly.from_spline((curve.t, curve.c, curve.k))
        roots = piecewise.derivative().roots(discontinuity=False)
        candidates = [domain[0], domain[1]]
        for root in np.atleast_1d(roots):
            if not np.isreal(root):
                continue
            value = float(np.real(root))
            if domain[0] - 1e-12 <= value <= domain[1] + 1e-12:
                candidates.append(min(domain[1], max(domain[0], value)))
        values = [float(curve(value)) for value in candidates]
        return min(values), max(values), "derivative_roots"
    except Exception:
        # A control polygon is a conservative hull, never a sampled trace.
        return float(np.min(control)), float(np.max(control)), "conservative_control_hull"


def _junction_records(exact: dict[str, Any]) -> list[dict[str, Any]]:
    segments = exact["segments"]
    closed = bool(exact.get("closed"))
    tolerance = float(exact.get("connection_tolerance_mm") or 1e-9)
    tangent_tolerance = float(exact.get("tangent_tolerance_deg") or 0.01)
    pairs = len(segments) if closed else max(0, len(segments) - 1)
    joints: list[dict[str, Any]] = []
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
            g1 = angle <= tangent_tolerance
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
            "closing_joint": bool(closed and index == len(segments) - 1),
        })
    return joints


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
    preview_samples_per_curve: int = 32,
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
    result = {
        "schema": SCHEMA,
        "authority": "exact_subgeometry",
        "geometry_id": geometry_id,
        "logical_object_id": logical_object_id,
        "assembly_id": assembly_id,
        "source_step_id": step.step_id,
        "output_ref": step.output_ref,
        "closed": bool(step.closed),
        "units": "mm",
        "allow_self_intersection": bool(
            getattr(step, "allow_self_intersection", False)
        ),
        "connection_tolerance_mm": tolerance,
        "tangent_tolerance_deg": float(tangent_tolerance_deg),
        "segments": segments,
        "junctions": [],
        "segment_count": len(segments),
        "preview": {
            "representation": "polyline",
            "vertex_count": len(preview_vertices),
            "authoritative": False,
            "derived_from": "exact_segments",
            "samples_per_curve": int(preview_samples_per_curve),
        },
    }
    result["junctions"] = _junction_records(result)
    validate_exact_composite(result)
    return result


def validate_exact_composite(exact: dict[str, Any]) -> None:
    """Reject empty, non-finite, disconnected or structurally incomplete exact data."""
    if not isinstance(exact, dict) or exact.get("schema") != SCHEMA:
        raise ValueError("not a cad.exact-composite.v1 payload")
    if exact.get("authority") != "exact_subgeometry":
        raise ValueError("exact composite authority is not exact_subgeometry")
    segments = exact.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("exact composite has no members")
    closed = bool(exact.get("closed"))
    tolerance = float(exact.get("connection_tolerance_mm") or 1e-9)
    for index, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise ValueError("exact composite member is not an object")
        kind = str(segment.get("kind") or "")
        if segment.get("member_index") != index:
            raise ValueError("exact composite member_index is incomplete or out of order")
        interval = segment.get("parameter_interval")
        if not isinstance(interval, list) or len(interval) != 2:
            raise ValueError("exact composite member parameter interval is missing")
        _finite(interval[0], "parameter interval start")
        _finite(interval[1], "parameter interval end")
        if kind == "line":
            _segment_point(segment, "start")
            _segment_point(segment, "end")
        elif kind == "arc":
            _segment_point(segment, "center")
            radius = _finite(segment.get("radius"), "arc radius")
            if radius <= 0.0:
                raise ValueError("exact composite arc radius must be positive")
            spec = composite_arc_spec(segment, strict=True)
            sweep = _finite(segment.get("sweep_deg"), "arc sweep")
            if abs(sweep) < _JUNCTION_EPS:
                raise ValueError("exact composite arc has zero sweep")
            if not math.isclose(sweep, spec.sweep_deg, rel_tol=1e-9, abs_tol=1e-9):
                raise ValueError("exact composite arc sweep disagrees with its angles")
            if bool(segment.get("full_circle")) != bool(spec.full_circle):
                raise ValueError("exact composite arc full_circle flag is inconsistent")
        elif kind == "bezier":
            points = segment.get("control_points")
            if not isinstance(points, list) or len(points) < 2:
                raise ValueError("exact composite bezier lacks control points")
            for point in points:
                _finite(point.get("x"), "bezier x")
                _finite(point.get("y"), "bezier y")
            degree = int(segment.get("degree", len(points) - 1))
            if degree != len(points) - 1:
                raise ValueError("exact composite bezier degree is inconsistent")
        elif kind == "spline":
            points = segment.get("control_points")
            if not isinstance(points, list) or len(points) < 2:
                raise ValueError("exact composite spline lacks control points")
            for point in points:
                _finite(point.get("x"), "spline x")
                _finite(point.get("y"), "spline y")
            degree = int(segment.get("degree", 3))
            if degree < 1 or len(points) <= degree:
                raise ValueError("exact composite spline degree is invalid")
            if segment.get("rational") or segment.get("periodic"):
                raise ValueError("exact composite rational or periodic spline is unsupported")
            knots = segment.get("knots")
            if not isinstance(knots, list) or len(knots) != len(points) + degree + 1:
                raise ValueError("exact composite spline knots are incomplete")
            values = [_finite(value, "spline knot") for value in knots]
            if any(right < left for left, right in zip(values, values[1:])):
                raise ValueError("exact composite spline knots are not non-decreasing")
            if not (math.isclose(values[degree], values[0], abs_tol=1e-12)
                    and math.isclose(values[-degree - 1], values[-1], abs_tol=1e-12)):
                raise ValueError("exact composite spline is not clamped")
            if values[-degree - 1] <= values[degree]:
                raise ValueError("exact composite spline has an empty parameter span")
        else:
            raise ValueError(f"unsupported exact segment kind: {kind or 'unknown'}")

    expected = len(segments) if closed else max(0, len(segments) - 1)
    junctions = exact.get("junctions")
    if not isinstance(junctions, list) or len(junctions) != expected:
        raise ValueError("exact composite junction cache is incomplete")
    if closed:
        gap = math.dist(_endpoint(segments[-1], True), _endpoint(segments[0], False))
        if gap > tolerance:
            raise ValueError("exact composite is marked closed but its first and last members do not meet")


def measure_exact_composite(exact: dict[str, Any]) -> dict[str, Any]:
    """Measure length, area and continuity from current exact members.

    Historical junction flags are never trusted: they are recomputed from the
    current member parameters and their sum is stored back as a cache.
    """
    validate_exact_composite(exact)
    segments = exact["segments"]
    lengths = [_segment_length(segment) for segment in segments]
    integrals = [_green_integral(segment) for segment in segments]
    signed_area = 0.5 * sum(integrals)
    closure_gap = None
    if exact.get("closed"):
        closure_gap = math.dist(_endpoint(segments[-1], True), _endpoint(segments[0], False))
    joints = _junction_records(exact)
    exact["junctions"] = joints
    exact["segment_count"] = len(segments)
    if not joints:
        g0 = g1 = c1 = None
    else:
        g0 = all(item["g0"] for item in joints)
        g1 = all(item["g1"] for item in joints)
        c1 = all(item["c1"] for item in joints)
    return {
        "schema": "cad.exact-composite-measurement.v1",
        "geometry_id": exact.get("geometry_id"),
        "logical_object_id": exact.get("logical_object_id"),
        "closed": bool(exact.get("closed")),
        "closure_gap_mm": closure_gap,
        "closure_verified": (
            None if not exact.get("closed")
            else closure_gap <= float(exact.get("connection_tolerance_mm") or 1e-9)
        ),
        "segment_count": len(segments),
        "segment_kinds": [segment.get("kind") for segment in segments],
        "length_mm": sum(lengths),
        "signed_area_mm2": signed_area,
        "area_mm2": abs(signed_area),
        "junction_count": len(joints),
        "g0": g0,
        "g1": g1,
        "c1": c1,
        "junction_source": "remeasured_current_segments",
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


def exact_bounds(exact: dict[str, Any]) -> dict[str, Any]:
    """Bounds of the exact member traces, with the source of each method labelled."""
    validate_exact_composite(exact)
    xs: list[float] = []
    ys: list[float] = []
    methods: list[str] = []
    for segment in exact["segments"]:
        kind = segment["kind"]
        if kind == "line":
            start = _segment_point(segment, "start")
            end = _segment_point(segment, "end")
            xs.extend([start[0], end[0]])
            ys.extend([start[1], end[1]])
            methods.append("endpoints")
        elif kind == "arc":
            center = _segment_point(segment, "center")
            spec = composite_arc_spec(segment, strict=True)
            measured = arc_bounds(center, float(segment["radius"]), spec)
            xs.extend([measured["min_x"], measured["max_x"]])
            ys.extend([measured["min_y"], measured["max_y"]])
            methods.append("analytic_arc")
        elif kind in {"bezier", "spline"}:
            x_min, x_max, x_method = _curve_axis_extrema(segment, 0)
            y_min, y_max, y_method = _curve_axis_extrema(segment, 1)
            xs.extend([x_min, x_max])
            ys.extend([y_min, y_max])
            methods.append(x_method if x_method == y_method else f"{x_method}+{y_method}")
        else:  # pragma: no cover - validation guards this
            raise ValueError(f"unsupported exact segment kind: {kind}")
    return {
        "min_x": min(xs),
        "min_y": min(ys),
        "max_x": max(xs),
        "max_y": max(ys),
        "width_mm": max(xs) - min(xs),
        "height_mm": max(ys) - min(ys),
        "method": (
            "actual_exact_members"
            if all(item == "endpoints" or item == "analytic_arc" or item == "derivative_roots"
                   for item in methods)
            else "mixed_actual_and_conservative"
        ),
        "segment_methods": methods,
        "conservative": any("conservative" in item for item in methods),
    }


def exact_centroid(exact: dict[str, Any]) -> tuple[float, float]:
    """Area centroid of a closed exact path, or its exact-bounds centre."""
    bounds = exact_bounds(exact)
    if not exact.get("closed"):
        return ((bounds["min_x"] + bounds["max_x"]) / 2.0,
                (bounds["min_y"] + bounds["max_y"]) / 2.0)
    area = 0.5 * sum(_green_integral(segment) for segment in exact["segments"])
    if abs(area) <= 1e-12:
        return ((bounds["min_x"] + bounds["max_x"]) / 2.0,
                (bounds["min_y"] + bounds["max_y"]) / 2.0)
    integral_x = 0.0
    integral_y = 0.0
    for segment in exact["segments"]:
        kind = segment["kind"]
        if kind == "line":
            start, end = segment["start"], segment["end"]
            integral_x += (end["x"] - start["x"]) * (
                start["y"] ** 2 + start["y"] * end["y"] + end["y"] ** 2
            ) / 3.0
            integral_y += (end["y"] - start["y"]) * (
                start["x"] ** 2 + start["x"] * end["x"] + end["x"] ** 2
            ) / 3.0
        elif kind == "arc":
            center = segment["center"]
            radius = float(segment["radius"])
            start = math.radians(float(segment["start_angle"]))
            sweep = math.radians(float(segment["sweep_deg"]))
            end = start + sweep
            integral_x += center["x"] ** 2 * radius * (math.sin(end) - math.sin(start)) + radius ** 2 * (
                (end - start) / 2.0 + (math.sin(2 * end) - math.sin(2 * start)) / 4.0
            )
            integral_y += center["y"] ** 2 * radius * (math.cos(start) - math.cos(end)) + radius ** 2 * (
                (end - start) / 2.0 - (math.sin(2 * end) - math.sin(2 * start)) / 4.0
            )
        elif kind == "bezier":
            def x_integrand(t: float) -> float:
                x, y = bezier_point(segment["control_points"], t)
                return x * x * _tangent(segment, t)[1]
            def y_integrand(t: float) -> float:
                x, y = bezier_point(segment["control_points"], t)
                return y * y * _tangent(segment, t)[0]
            integral_x += quad(x_integrand, 0.0, 1.0, epsabs=1e-9, epsrel=1e-9)[0]
            integral_y += quad(y_integrand, 0.0, 1.0, epsabs=1e-9, epsrel=1e-9)[0]
        elif kind == "spline":
            curve = _spline_curve(segment)
            derivative = curve.derivative()
            start, end = _spline_parameters(segment)
            def x_integrand(u: float) -> float:
                x, y = curve(u)
                return float(x) * float(x) * float(derivative(u)[1])
            def y_integrand(u: float) -> float:
                x, y = curve(u)
                return float(y) * float(y) * float(derivative(u)[0])
            integral_x += quad(x_integrand, start, end, epsabs=1e-9, epsrel=1e-9)[0]
            integral_y += quad(y_integrand, start, end, epsabs=1e-9, epsrel=1e-9)[0]
    # Green: cx = (1/(2A)) ∮ x² dy, cy = -(1/(2A)) ∮ y² dx.
    return integral_x / (2.0 * area), -integral_y / (2.0 * area)


def sample_exact_segment(segment: dict[str, Any], count: int) -> list[dict[str, float]]:
    """Instrument the exact member itself; these points are a derived preview."""
    count = max(2, int(count))
    kind = segment["kind"]
    if kind == "line":
        return [dict(segment["start"]), dict(segment["end"])]
    if kind == "arc":
        start = float(segment["start_angle"])
        sweep = float(segment["sweep_deg"])
        center = segment["center"]
        radius = float(segment["radius"])
        values = []
        for index in range(count + 1):
            angle = math.radians(start + sweep * index / count)
            values.append({
                "x": center["x"] + radius * math.cos(angle),
                "y": center["y"] + radius * math.sin(angle),
                "z": 0.0,
            })
        return values
    if kind == "bezier":
        values = []
        for index in range(count + 1):
            x, y = bezier_point(segment["control_points"], index / count)
            values.append({"x": x, "y": y, "z": 0.0})
        return values
    if kind == "spline":
        curve = _spline_curve(segment)
        start, end = _spline_parameters(segment)
        values = []
        for index in range(count + 1):
            value = curve(start + (end - start) * index / count)
            values.append({"x": float(value[0]), "y": float(value[1]), "z": 0.0})
        return values
    raise ValueError(f"unsupported exact segment kind: {kind}")


def sample_exact_composite(
    exact: dict[str, Any], samples_per_curve: int | None = None,
) -> list[dict[str, float]]:
    """Derive the compatibility preview from the exact members."""
    validate_exact_composite(exact)
    if samples_per_curve is None:
        samples_per_curve = int(
            (exact.get("preview") or {}).get("samples_per_curve") or 32
        )
    samples_per_curve = max(2, min(500, int(samples_per_curve)))
    tolerance = float(exact.get("connection_tolerance_mm") or 1e-9)
    result: list[dict[str, float]] = []
    for segment in exact["segments"]:
        values = sample_exact_segment(segment, samples_per_curve)
        if result and values:
            values = values[1:]
        result.extend(values)
    if bool(exact.get("closed")) and len(result) > 1:
        if math.dist(
            (result[0]["x"], result[0]["y"]), (result[-1]["x"], result[-1]["y"])
        ) <= max(tolerance, 1e-9):
            result.pop()
    if len(result) < 2:
        raise ValueError("exact composite preview has fewer than two points")
    return result


# ---------------------------------------------------------------------------
# Certified, tolerance-driven member sampling
# ---------------------------------------------------------------------------

CERTIFIED_SAMPLE_PIECE_CAP = 20000


class SamplingBudgetExceeded(ValueError):
    """A requested chord-height bound cannot be met inside the piece budget."""


def _second_derivative_bound(segment: dict[str, Any]) -> float:
    """Upper bound of ``|C''(t)|`` for the normalized member parameter.

    The bound is in millimetres and is derived from the exact member data:

    * line: zero;
    * arc: ``R * sweep_rad^2`` (curvature times speed squared);
    * Bezier: ``n (n-1) max |Delta^2 P_i|`` (convex-hull property);
    * clamped B-spline: maximum norm of the second-derivative control points,
      multiplied by the parameter span squared.
    """
    kind = segment["kind"]
    if kind == "line":
        return 0.0
    if kind == "arc":
        sweep = math.radians(abs(float(segment["sweep_deg"])))
        return float(segment["radius"]) * sweep * sweep
    if kind == "bezier":
        points = [
            (float(point["x"]), float(point["y"]))
            for point in segment["control_points"]
        ]
        degree = len(points) - 1
        if degree < 2:
            return 0.0
        second = []
        for index in range(degree - 1):
            ax = points[index + 1][0] - points[index][0]
            ay = points[index + 1][1] - points[index][1]
            bx = points[index + 2][0] - points[index + 1][0]
            by = points[index + 2][1] - points[index + 1][1]
            second.append(math.hypot(bx - ax, by - ay))
        return degree * (degree - 1) * max(second, default=0.0)
    if kind == "spline":
        curve = _spline_curve(segment)
        degree = int(segment["degree"])
        start, end = _spline_parameters(segment)
        span = end - start
        if degree < 2:
            return 0.0
        second = curve.derivative(2)
        return max(
            (math.hypot(float(point[0]), float(point[1])) for point in second.c),
            default=0.0,
        ) * span * span
    raise ValueError(f"unsupported exact segment kind: {kind}")


def _arc_length_error_bound(radius: float, sweep_deg: float, pieces: int) -> float:
    """Exact upper bound for ``arc length - chord polyline length``.

    Per piece ``e = R (phi - 2 sin(phi/2))`` with ``phi = sweep / pieces``.
    The identity ``x - sin x <= x^3 / 6`` gives the conservative closed form
    ``R * sweep^3 / (24 * pieces^2)``.
    """
    sweep = math.radians(abs(float(sweep_deg)))
    return float(radius) * sweep ** 3 / (24.0 * pieces * pieces)


def _arc_area_error_bound(radius: float, sweep_deg: float, pieces: int) -> float:
    """Exact upper bound for the area between an arc and its chords.

    Per piece the circular-segment area is ``R^2/2 (phi - sin phi)``; using
    ``x - sin x <= x^3/6`` gives ``R^2 * sweep^3 / (12 * pieces^2)``.
    """
    sweep = math.radians(abs(float(sweep_deg)))
    return float(radius) ** 2 * sweep ** 3 / (12.0 * pieces * pieces)


def sample_exact_segment_certified(
    segment: dict[str, Any], max_chord_error_mm: float,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    """Sample one exact member with a proven chord-height upper bound.

    The returned points are derived from exact member evaluation.  The bound
    is a position bound (Hausdorff distance between the member and the
    polyline), not a proof that length, area or every topological predicate is
    exact.  Those claims are reported separately in the evidence mapping.
    """
    if not math.isfinite(max_chord_error_mm) or max_chord_error_mm <= 0.0:
        raise ValueError("max_chord_error_mm must be positive and finite")
    kind = segment["kind"]
    if kind == "line":
        points = sample_exact_segment(segment, 1)
        return points, {
            "kind": "line",
            "method": "exact_endpoints",
            "piece_count": 1,
            "chord_height_bound_mm": 0.0,
            "position_error_bound_mm": 0.0,
            "length_error_bound_mm": 0.0,
            "area_error_bound_mm2": 0.0,
            "certified": True,
            "exact_length": True,
            "exact_area": True,
        }
    if kind == "arc":
        radius = float(segment["radius"])
        sweep_deg = abs(float(segment["sweep_deg"]))
        if sweep_deg <= 0.0:
            raise ValueError("arc sweep must be non-zero")
        if max_chord_error_mm >= radius:
            pieces = 2
        else:
            ratio = max_chord_error_mm / radius
            # acos(1 - x) loses all significant digits for tiny x.  The
            # equivalent 2*asin(sqrt(x/2)) keeps the step positive and finite
            # down to the smallest representable positive ratio.
            step = 4.0 * math.asin(min(1.0, math.sqrt(ratio / 2.0)))
            if step <= 0.0:
                raise SamplingBudgetExceeded(
                    f"arc chord step underflowed for {max_chord_error_mm} mm"
                )
            pieces = max(2, math.ceil(math.radians(sweep_deg) / step))
        if pieces > CERTIFIED_SAMPLE_PIECE_CAP:
            raise SamplingBudgetExceeded(
                f"arc requires {pieces} pieces for {max_chord_error_mm} mm; "
                f"cap={CERTIFIED_SAMPLE_PIECE_CAP}"
            )
        points = sample_exact_segment(segment, pieces)
        actual = radius * (1.0 - math.cos(math.radians(sweep_deg) / (2.0 * pieces)))
        return points, {
            "kind": "arc",
            "method": "analytical_arc_chords",
            "piece_count": pieces,
            "chord_height_bound_mm": actual,
            "position_error_bound_mm": actual,
            "length_error_bound_mm": _arc_length_error_bound(radius, sweep_deg, pieces),
            "area_error_bound_mm2": _arc_area_error_bound(radius, sweep_deg, pieces),
            "certified": actual <= max_chord_error_mm + 1e-12,
            "exact_length": False,
            "exact_area": False,
        }
    if kind in {"bezier", "spline"}:
        bound = _second_derivative_bound(segment)
        if bound <= 1e-15:
            pieces = 2
            actual = 0.0
        else:
            pieces = max(2, math.ceil(math.sqrt(bound / (8.0 * max_chord_error_mm))))
            actual = bound / (8.0 * pieces * pieces)
        if pieces > CERTIFIED_SAMPLE_PIECE_CAP:
            raise SamplingBudgetExceeded(
                f"{kind} requires {pieces} pieces for {max_chord_error_mm} mm; "
                f"cap={CERTIFIED_SAMPLE_PIECE_CAP}"
            )
        points = sample_exact_segment(segment, pieces)
        return points, {
            "kind": kind,
            "method": "second_derivative_chord_bound",
            "piece_count": pieces,
            "chord_height_bound_mm": actual,
            "position_error_bound_mm": actual,
            "length_error_bound_mm": None,
            "area_error_bound_mm2": None,
            "certified": actual <= max_chord_error_mm + 1e-12,
            "exact_length": False,
            "exact_area": False,
        }
    raise ValueError(f"unsupported exact segment kind: {kind}")


def sample_exact_composite_certified(
    exact: dict[str, Any], max_chord_error_mm: float,
) -> tuple[list[dict[str, float]], dict[str, Any]]:
    """Sample every exact member with a shared chord-height upper bound."""
    validate_exact_composite(exact)
    tolerance = float(exact.get("connection_tolerance_mm") or 1e-9)
    result: list[dict[str, float]] = []
    members: list[dict[str, Any]] = []
    for segment in exact["segments"]:
        values, evidence = sample_exact_segment_certified(segment, max_chord_error_mm)
        members.append(evidence)
        if result and values:
            values = values[1:]
        result.extend(values)
    if bool(exact.get("closed")) and len(result) > 1:
        if math.dist(
            (result[0]["x"], result[0]["y"]), (result[-1]["x"], result[-1]["y"])
        ) <= max(tolerance, 1e-9):
            result.pop()
    if len(result) < 2:
        raise ValueError("exact composite certified sample has fewer than two points")
    length_bounds = [item["length_error_bound_mm"] for item in members]
    area_bounds = [item["area_error_bound_mm2"] for item in members]
    aggregate = {
        "method": "certified_exact_member_sampling",
        "source": "exact_members",
        "samples_per_curve": None,
        "requested_chord_height_mm": max_chord_error_mm,
        "chord_height_bound_mm": max(
            item["chord_height_bound_mm"] for item in members
        ),
        "position_error_bound_mm": max(
            item["position_error_bound_mm"] for item in members
        ),
        "length_error_bound_mm": (
            sum(length_bounds) if all(value is not None for value in length_bounds) else None
        ),
        "area_error_bound_mm2": (
            sum(area_bounds) if all(value is not None for value in area_bounds) else None
        ),
        "topology_uncertainty_mm": max(
            item["position_error_bound_mm"] for item in members
        ),
        "certified": all(item["certified"] for item in members),
        "exact_length": all(item["exact_length"] for item in members),
        "exact_area": all(item["exact_area"] for item in members),
        "members": members,
        "scope": (
            "position bound between each exact member and its chords; "
            "length/area exact only where exact_length/exact_area are true; "
            "topological relations closer than topology_uncertainty_mm are not certified"
        ),
    }
    return result, aggregate


def refresh_exact_composite(
    exact: dict[str, Any], *, samples_per_curve: int | None = None,
) -> list[dict[str, float]]:
    """Recompute the junction cache and the derived preview after a transform."""
    validate_exact_composite(exact)
    exact["junctions"] = _junction_records(exact)
    exact["segment_count"] = len(exact["segments"])
    preview = sample_exact_composite(exact, samples_per_curve)
    metadata = exact.setdefault("preview", {})
    metadata.update({
        "representation": "polyline",
        "vertex_count": len(preview),
        "authoritative": False,
        "derived_from": "exact_segments",
    })
    return preview


def refresh_exact_geometry(geometry: dict[str, Any]) -> bool:
    """Refresh an exact-bearing geometry in place.  Return whether it was exact."""
    exact = geometry.get("exact_composite")
    if not isinstance(exact, dict):
        return False
    geometry["vertices"] = refresh_exact_composite(exact)
    geometry["closed"] = bool(exact.get("closed"))
    return True


def translate_exact(exact: dict[str, Any], dx: float, dy: float) -> None:
    for point in exact_points(exact):
        point["x"] = float(point["x"]) + dx
        point["y"] = float(point["y"]) + dy


def rotate_exact(
    exact: dict[str, Any], degrees: float, center: tuple[float, float],
) -> None:
    angle = math.radians(float(degrees))
    cosine, sine = math.cos(angle), math.sin(angle)
    cx, cy = center
    for point in exact_points(exact):
        x, y = float(point["x"]) - cx, float(point["y"]) - cy
        point["x"] = cx + x * cosine - y * sine
        point["y"] = cy + x * sine + y * cosine
    for segment in exact["segments"]:
        if segment.get("kind") != "arc":
            continue
        spec = composite_arc_spec(segment, strict=True)
        start, end = rotate_arc_spec(spec, degrees)
        segment["start_angle"] = start
        segment["end_angle"] = end
        refreshed = composite_arc_spec(segment, strict=True)
        segment["sweep_deg"] = float(refreshed.sweep_deg)
        segment["clockwise"] = bool(refreshed.clockwise)
        segment["full_circle"] = bool(refreshed.full_circle)


def scale_exact(
    exact: dict[str, Any], sx: float, sy: float,
    center: tuple[float, float] | None = None,
) -> None:
    if not math.isfinite(sx) or not math.isfinite(sy) or sx <= 0.0 or sy <= 0.0:
        raise ValueError("exact composite scale factors must be positive and finite")
    curved = any(item.get("kind") in {"arc", "bezier", "spline"} for item in exact["segments"])
    if curved and not math.isclose(sx, sy, rel_tol=1e-12, abs_tol=1e-12):
        raise ValueError("unsupported_non_uniform_exact_scale")
    if center is None:
        center = exact_centroid(exact)
    cx, cy = center
    for point in exact_points(exact):
        point["x"] = cx + (float(point["x"]) - cx) * sx
        point["y"] = cy + (float(point["y"]) - cy) * sy
    if curved:
        for segment in exact["segments"]:
            if segment.get("kind") == "arc":
                segment["radius"] = float(segment["radius"]) * sx


def mirror_exact(
    exact: dict[str, Any], axis: str, coordinate: float | None = None,
) -> None:
    if axis not in {"vertical", "horizontal"}:
        raise ValueError("exact composite mirror axis must be vertical or horizontal")
    bounds = exact_bounds(exact)
    if coordinate is None:
        coordinate = ((bounds["min_x"] + bounds["max_x"]) / 2.0
                      if axis == "vertical" else
                      (bounds["min_y"] + bounds["max_y"]) / 2.0)
    for point in exact_points(exact):
        if axis == "vertical":
            point["x"] = 2.0 * coordinate - float(point["x"])
        else:
            point["y"] = 2.0 * coordinate - float(point["y"])
    for segment in exact["segments"]:
        if segment.get("kind") != "arc":
            continue
        spec = composite_arc_spec(segment, strict=True)
        start, end, clockwise = reflect_arc_spec(spec, axis)
        segment["start_angle"] = start
        segment["end_angle"] = end
        segment["clockwise"] = bool(clockwise)
        refreshed = composite_arc_spec(segment, strict=True)
        segment["sweep_deg"] = float(refreshed.sweep_deg)
        segment["full_circle"] = bool(refreshed.full_circle)


def clone_exact_identity(
    exact: dict[str, Any], *, geometry_id: str, logical_object_id: str,
    assembly_id: str | None = None,
) -> None:
    """Give a copy its own authority identity without sharing the source's."""
    exact["source_geometry_id"] = exact.get("geometry_id")
    exact["source_logical_object_id"] = exact.get("logical_object_id")
    exact["geometry_id"] = geometry_id
    exact["logical_object_id"] = logical_object_id
    exact["assembly_id"] = assembly_id
