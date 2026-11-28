"""Versioned, trajectory-based curve oracle (cad.curve-oracle.v2).

The frozen oracle compared only stored vertices to the ideal curve.  A triangle
whose three vertices lie on a half-ellipse therefore passed with a near-zero
error even though every chord between them was wrong.  This module keeps the
old oracle intact and adds a separate measurement:

* both the ideal curve and the persisted geometry are treated as segment sets;
* the reported error is the symmetric (bidirectional) segment-set Hausdorff
  distance;
* the ideal curve is sampled densely and the persisted polyline at quarter
  points, so a chord cannot hide between two sampled vertices;
* the half-ellipse domain and optional y-filter are applied to whole segments,
  not only to vertices.

It is intentionally standalone: it imports no production geometry code and can
re-evaluate saved evidence from either historical round.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable

VERSION = "cad.curve-oracle.v2"
DEFAULT_IDEAL_SAMPLES = 6000


def _pt(value: Any) -> tuple[float, float]:
    if isinstance(value, dict):
        return float(value["x"]), float(value["y"])
    return float(value[0]), float(value[1])


def _dist(left: tuple[float, float], right: tuple[float, float]) -> float:
    return math.hypot(left[0] - right[0], left[1] - right[1])


def point_segment_distance(
    point: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
) -> float:
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_sq = dx * dx + dy * dy
    if length_sq <= 1e-18:
        return _dist(point, start)
    projection = (
        (point[0] - start[0]) * dx + (point[1] - start[1]) * dy
    ) / length_sq
    projection = max(0.0, min(1.0, projection))
    return _dist(point, (start[0] + projection * dx, start[1] + projection * dy))


def ideal_curve_points(
    curve: dict[str, Any], samples: int = DEFAULT_IDEAL_SAMPLES,
) -> list[tuple[float, float]]:
    family = str(curve["family"])
    points: list[tuple[float, float]] = []
    if family == "sine":
        amplitude = float(curve["amplitude"])
        period = float(curve["period"])
        phase = float(curve.get("phase", 0))
        for index in range(samples + 1):
            x = period * index / samples
            points.append((x, amplitude * math.sin(2 * math.pi * x / period + phase)))
    elif family == "parabola":
        span = float(curve["span"])
        height = float(curve["height"])
        for index in range(samples + 1):
            x = -span / 2 + span * index / samples
            points.append((x, height * (1 - (2 * x / span) ** 2)))
    elif family == "half_ellipse":
        a = float(curve["a"])
        b = float(curve["b"])
        for index in range(samples + 1):
            theta = math.pi - math.pi * index / samples
            points.append((a * math.cos(theta), b * math.sin(theta)))
    else:
        raise ValueError(f"unsupported curve family: {family}")
    return points


def _arc_points(entity: dict[str, Any], samples: int = 96) -> list[tuple[float, float]]:
    center = _pt(entity["center"])
    radius = float(entity["radius"])
    start = float(entity.get("start_deg", entity.get("start_angle", 0.0)))
    end = float(entity.get("end_deg", entity.get("end_angle", 360.0)))
    direction = str(entity.get("direction", "ccw"))
    raw_sweep = end - start
    if direction == "ccw":
        sweep = raw_sweep % 360.0
        if abs(raw_sweep) >= 360.0 - 1e-9:
            sweep = 360.0
    else:
        sweep = -((-raw_sweep) % 360.0)
        if abs(raw_sweep) >= 360.0 - 1e-9:
            sweep = -360.0
    return [
        (
            center[0] + radius * math.cos(math.radians(start + sweep * index / samples)),
            center[1] + radius * math.sin(math.radians(start + sweep * index / samples)),
        )
        for index in range(samples + 1)
    ]


def _ellipse_points(entity: dict[str, Any], samples: int = 192) -> list[tuple[float, float]]:
    center = _pt(entity["center"])
    axis = entity.get("major_axis") or {}
    major = float(entity.get("major_radius") or math.hypot(
        float(axis.get("x", 0.0)), float(axis.get("y", 0.0))
    ))
    ratio = float(entity.get("ratio", 1.0))
    minor = float(entity.get("minor_radius") or major * ratio)
    rotation = math.atan2(float(axis.get("y", 0.0)), float(axis.get("x", major)))
    start = float(entity.get("start_angle", 0.0))
    end = float(entity.get("end_angle", 360.0))
    sweep = (end - start) % 360.0 or 360.0
    points: list[tuple[float, float]] = []
    for index in range(samples + 1):
        theta = math.radians(start + sweep * index / samples)
        x, y = major * math.cos(theta), minor * math.sin(theta)
        points.append((
            center[0] + x * math.cos(rotation) - y * math.sin(rotation),
            center[1] + x * math.sin(rotation) + y * math.cos(rotation),
        ))
    return points


def entity_segments(entity: dict[str, Any]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    kind = str(entity.get("type", ""))
    if kind == "line":
        return [(_pt(entity["start"]), _pt(entity["end"]))]
    if kind == "polyline":
        points = [_pt(point) for point in entity.get("vertices", [])]
        segments = list(zip(points, points[1:]))
        if entity.get("closed") and len(points) > 2:
            segments.append((points[-1], points[0]))
        return segments
    if kind == "arc":
        points = _arc_points(entity)
        return list(zip(points, points[1:]))
    if kind == "circle":
        points = _arc_points({
            "center": entity["center"], "radius": entity["radius"],
            "start_deg": 0.0, "end_deg": 360.0, "direction": "ccw",
        }, samples=144)
        return list(zip(points, points[1:]))
    if kind == "ellipse":
        points = _ellipse_points(entity)
        return list(zip(points, points[1:]))
    raise ValueError(f"unsupported entity type: {kind}")


def geometry_segments(
    geometry: dict[str, Any],
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    return [
        segment
        for entity in geometry.get("entities", [])
        for segment in entity_segments(entity)
    ]


def _segment_midpoint(segment: tuple[tuple[float, float], tuple[float, float]]) -> tuple[float, float]:
    (x0, y0), (x1, y1) = segment
    return (x0 + x1) / 2.0, (y0 + y1) / 2.0


def _segment_in_domain(
    segment: tuple[tuple[float, float], tuple[float, float]],
    domain: Iterable[float],
    sample_filter: str | None,
) -> bool:
    low, high = float(domain[0]), float(domain[1])
    mx, my = _segment_midpoint(segment)
    if not (low - 1.0 <= mx <= high + 1.0):
        return False
    if sample_filter == "y>1" and my <= 1.0:
        return False
    return True


def directed_hausdorff(
    source: list[tuple[tuple[float, float], tuple[float, float]]],
    target: list[tuple[tuple[float, float], tuple[float, float]]],
    fractions: tuple[float, ...] = (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0),
) -> float:
    if not source or not target:
        return math.inf
    worst = 0.0
    for start, end in source:
        for fraction in fractions:
            point = (
                start[0] + fraction * (end[0] - start[0]),
                start[1] + fraction * (end[1] - start[1]),
            )
            nearest = min(
                point_segment_distance(point, target_start, target_end)
                for target_start, target_end in target
            )
            worst = max(worst, nearest)
    return worst


def measure_curve(
    geometry: dict[str, Any],
    measurement: dict[str, Any],
    ideal_samples: int = DEFAULT_IDEAL_SAMPLES,
) -> dict[str, Any]:
    ideal_points = ideal_curve_points(measurement["curve"], ideal_samples)
    ideal_segments = list(zip(ideal_points, ideal_points[1:]))
    actual_segments = [
        segment for segment in geometry_segments(geometry)
        if _segment_in_domain(
            segment, measurement.get("domain", [-math.inf, math.inf]),
            measurement.get("sample_filter"),
        )
    ]
    ideal_to_actual = directed_hausdorff(ideal_segments, actual_segments)
    actual_to_ideal = directed_hausdorff(actual_segments, ideal_segments)
    worst = max(ideal_to_actual, actual_to_ideal)
    tolerance = float(measurement.get("max_dev_mm", 25.0))
    # Both directions are sampled.  This is an estimate of the segment-set
    # Hausdorff distance, not a proof of the continuous-trace supremum.  Near
    # the tolerance boundary, report an undetermined result instead of
    # promoting a sampling accident to a pass.
    margin = max(1e-9, tolerance * 0.01)
    undetermined = bool(actual_segments) and (
        tolerance - margin < worst < tolerance + margin
    )
    passed = bool(actual_segments) and worst <= tolerance - margin
    return {
        "check": measurement.get("id", "curve"),
        "type": "curve_deviation",
        "passed": passed,
        "status": "undetermined" if undetermined else ("passed" if passed else "failed"),
        "observed": worst,
        "expected": tolerance,
        "tolerance": tolerance,
        "conservative_margin": margin,
        "conclusive": not undetermined,
        "measurement_kind": "finite_sample_segment_hausdorff_estimate",
        "note": (
            f"oracle={VERSION}; ideal_to_actual={ideal_to_actual:.6f}; "
            f"actual_to_ideal={actual_to_ideal:.6f}; "
            f"actual_segments={len(actual_segments)}; "
            f"ideal_samples={ideal_samples}; "
            "finite-sample estimate, not a continuous-trace error bound"
        ),
        "oracle_version": VERSION,
        "ideal_to_actual_mm": ideal_to_actual,
        "actual_to_ideal_mm": actual_to_ideal,
        "actual_segment_count": len(actual_segments),
        "ideal_sample_count": ideal_samples,
    }


def evaluate_v2(
    spec: dict[str, Any],
    geometry: dict[str, Any],
    baseline_evaluate,
) -> dict[str, Any]:
    """Run the frozen evaluator, then replace only curve_deviation checks.

    Keeping the old result beside the new one makes the correction auditable:
    every non-curve check is byte-for-byte the frozen measurement.
    """
    baseline = baseline_evaluate(spec, geometry)
    required_measurements = {
        str(item.get("id")): item
        for item in spec.get("measurement_method", {}).get("measurements", [])
        if item.get("id")
    }
    measurements = {
        measurement_id: item
        for measurement_id, item in required_measurements.items()
        if item.get("type") == "curve_deviation"
    }
    checks = []
    seen: set[str] = set()
    for check in baseline.get("checks", []):
        check_id = str(check.get("check"))
        seen.add(check_id)
        measurement = measurements.get(check_id)
        if measurement is None:
            checks.append(check)
            continue
        corrected = measure_curve(geometry, measurement)
        corrected["frozen"] = check
        checks.append(corrected)
    # Every required measurement, not only curve deviations, must appear in
    # the frozen report.  A missing dimension or topology check is failed
    # evidence, never silently satisfied by the remaining checks.
    missing_measurements = sorted(set(required_measurements) - seen)
    for measurement_id in missing_measurements:
        measurement = required_measurements[measurement_id]
        checks.append({
            "check": measurement_id,
            "type": measurement.get("type"),
            "passed": False,
            "status": "failed",
            "reason": "missing_required_measurement",
            "observed": None,
            "expected": measurement.get("max_dev_mm"),
            "oracle_version": VERSION,
        })
    passed = bool(checks) and not missing_measurements and all(
        item.get("passed") is True for item in checks
    )
    return {
        "case_id": spec.get("case_id"),
        "passed": passed,
        "checks": checks,
        "passed_count": sum(1 for item in checks if item.get("passed") is True),
        "check_count": len(checks),
        "missing_measurement_ids": missing_measurements,
        "full_acceptance": bool(checks) and not missing_measurements,
        "oracle_version": VERSION,
    }


def evaluate_snapshot(
    spec_path: str | Path,
    snapshot_path: str | Path,
    baseline_module_path: str | Path,
) -> dict[str, Any]:
    import importlib.util

    spec_blob = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    specs = spec_blob.get("specs") or []
    spec = next(
        (item for item in specs if item.get("case_id") == Path(snapshot_path).stem),
        None,
    )
    if spec is None:
        raise KeyError(f"no acceptance spec for {snapshot_path}")
    module_spec = importlib.util.spec_from_file_location(
        "frozen_independent_acceptance", baseline_module_path,
    )
    module = importlib.util.module_from_spec(module_spec)
    assert module_spec.loader is not None
    module_spec.loader.exec_module(module)
    geometry = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    return evaluate_v2(spec, geometry, module.evaluate)
