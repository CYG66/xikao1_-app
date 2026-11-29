"""Single source of truth for circular-arc direction and sweep semantics.

The CAD IR stores an arc as ``center``, ``radius``, ``start_angle`` and
``end_angle``.  Those four values do not identify a unique trajectory: two
different arcs can share the same endpoints.  This module resolves that
ambiguity exactly once and exposes the resolved trajectory to construction,
preview, measurement, proof, topology, editing and DXF code.

Two contracts coexist deliberately:

``clockwise is None``
    Legacy arc, written before the direction field existed.  It keeps the
    historical positive sweep expansion: equal angles mean a full circle and a
    negative difference is increased by whole turns until it is positive.  A
    legacy arc must never be silently re-interpreted as clockwise.

``clockwise is True/False``
    Explicit directed arc.  The direction selects which of the two circular
    branches is traversed.  A zero sweep is invalid; more than one full turn is
    invalid; exactly one full turn is a full circle.

Angles are always degrees.  A positive sweep is counter-clockwise.  No caller
may apply its own ``% 360`` rule to an arc.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

FULL_TURN_DEG = 360.0
_ANGLE_EPS = 1e-9
_TURN_EPS = 1e-7


class ArcSemanticsError(ValueError):
    """Stable, machine-readable rejection of an ambiguous arc definition."""

    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True)
class ArcSpec:
    """One authoritative interpretation of an arc's directed trajectory."""

    start_deg: float
    end_deg: float
    clockwise: bool | None
    sweep_deg: float
    full_circle: bool
    legacy: bool

    @property
    def direction_sign(self) -> float:
        """+1 for counter-clockwise, -1 for clockwise, +1 for legacy."""

        return -1.0 if self.clockwise else 1.0

    @property
    def sweep_abs_deg(self) -> float:
        return abs(self.sweep_deg)

    @property
    def sweep_rad(self) -> float:
        return math.radians(self.sweep_deg)

    def endpoint(self, center: Sequence[float], radius: float, *, at_end: bool) -> tuple[float, float]:
        angle = self.end_deg if at_end else self.start_deg
        return _point_at_angle(center, radius, angle)

    def point_at_fraction(
        self, center: Sequence[float], radius: float, fraction: float,
    ) -> tuple[float, float]:
        angle = self.start_deg + self.sweep_deg * float(fraction)
        return _point_at_angle(center, radius, angle)

    def sample_points(
        self, center: Sequence[float], radius: float, *, count: int | None = None,
        include_end: bool = True,
    ) -> list[tuple[float, float]]:
        if count is None:
            count = max(8, int(round(96.0 * self.sweep_abs_deg / FULL_TURN_DEG)))
        count = max(2, int(count))
        denominator = count
        last = count if include_end else count - 1
        return [
            _point_at_angle(
                center, radius,
                self.start_deg + self.sweep_deg * index / denominator,
            )
            for index in range(last + 1)
        ]

    def tangent_deg(self, *, at_end: bool) -> float:
        angle = self.end_deg if at_end else self.start_deg
        return angle + (90.0 if not self.clockwise else -90.0)

    def bounds(self, center: Sequence[float], radius: float) -> dict[str, float]:
        return arc_bounds(center, radius, self)

    def length(self, radius: float) -> float:
        return abs(radius) * abs(self.sweep_rad)


def _point_at_angle(center: Sequence[float], radius: float, angle_deg: float) -> tuple[float, float]:
    angle = math.radians(angle_deg)
    return (float(center[0]) + radius * math.cos(angle),
            float(center[1]) + radius * math.sin(angle))


def _finite(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ArcSemanticsError(
            "arc_angle_not_numeric", f"{name} must be a finite number of degrees.",
            details={"field": name, "value": value},
        ) from exc
    if not math.isfinite(number):
        raise ArcSemanticsError(
            "arc_angle_not_finite", f"{name} must be finite.",
            details={"field": name, "value": value},
        )
    return number


def resolve_arc(
    start_deg: Any,
    end_deg: Any,
    clockwise: bool | None = None,
    *,
    strict: bool = True,
    source: str = "arc",
) -> ArcSpec:
    """Resolve an arc definition into the only supported trajectory.

    ``strict=True`` rejects explicit zero sweeps and explicit sweeps longer than
    one turn.  ``strict=False`` preserves the historical modulo expansion used
    by the composite-path validator; callers that need that compatibility must
    opt in explicitly and must still reject a zero-sweep segment before use.
    """

    start = _finite(start_deg, "start_angle")
    end = _finite(end_deg, "end_angle")
    if clockwise is None:
        return _resolve_legacy(start, end)
    if not isinstance(clockwise, bool):
        raise ArcSemanticsError(
            "arc_direction_not_boolean", "clockwise must be true or false when present.",
            details={"field": "clockwise", "value": clockwise, "source": source},
        )
    return _resolve_explicit(start, end, clockwise, strict=strict, source=source)


def _resolve_legacy(start: float, end: float) -> ArcSpec:
    raw = end - start
    if abs(raw) < _ANGLE_EPS:
        return ArcSpec(start, end, None, FULL_TURN_DEG, True, True)
    if raw < -_ANGLE_EPS:
        # Equivalent to adding whole turns until the sweep is non-negative,
        # but constant-time even for pathological angles.
        sweep = raw % FULL_TURN_DEG
        if abs(sweep) < _ANGLE_EPS:
            sweep = 0.0
    else:
        sweep = raw
    return ArcSpec(start, end, None, sweep, abs(sweep) >= FULL_TURN_DEG - _TURN_EPS, True)


def _resolve_explicit(
    start: float, end: float, clockwise: bool, *, strict: bool, source: str,
) -> ArcSpec:
    raw = end - start
    if abs(raw) < _ANGLE_EPS:
        if strict:
            raise ArcSemanticsError(
                "arc_zero_sweep",
                "A directed arc with identical start and end angles has zero length; "
                "use a full 360-degree turn for a whole circle.",
                details={"start_angle": start, "end_angle": end, "source": source},
            )
        return ArcSpec(start, end, clockwise, 0.0, False, False)

    magnitude = (start - end) % FULL_TURN_DEG if clockwise else (end - start) % FULL_TURN_DEG
    if abs(raw) >= FULL_TURN_DEG - _TURN_EPS:
        if abs(raw) > FULL_TURN_DEG + _TURN_EPS and strict:
            raise ArcSemanticsError(
                "arc_sweep_exceeds_one_turn",
                "A directed arc may not span more than one full turn.",
                details={"start_angle": start, "end_angle": end, "delta_deg": raw,
                         "clockwise": clockwise, "source": source},
            )
        magnitude = FULL_TURN_DEG
    elif magnitude < _ANGLE_EPS and abs(raw) > _ANGLE_EPS:
        # A different angle separated by whole turns is one full turn.
        magnitude = FULL_TURN_DEG

    sweep = -magnitude if clockwise else magnitude
    return ArcSpec(
        start, end, clockwise, sweep,
        abs(magnitude - FULL_TURN_DEG) <= _TURN_EPS,
        False,
    )


def _arc_field(item: Any, name: str) -> Any:
    if isinstance(item, Mapping):
        return item.get(name)
    return getattr(item, name, None)


def arc_spec_from_mapping(geometry: Any, *, strict: bool = True,
                          source: str = "geometry") -> ArcSpec:
    """Resolve a CAD geometry mapping/model, honouring optional direction."""
    start = _arc_field(geometry, "start_angle")
    end = _arc_field(geometry, "end_angle")
    if start is None or end is None:
        raise ArcSemanticsError(
            "arc_angles_missing", "Arc geometry requires start_angle and end_angle.",
            details={"source": source},
        )
    return resolve_arc(
        start, end, _arc_field(geometry, "clockwise"), strict=strict, source=source,
    )


def composite_arc_spec(segment: Any, *, strict: bool = False) -> ArcSpec:
    """Resolve a CompositeArcSegment (mapping or pydantic model).

    The composite schema has always declared ``clockwise: bool = False``, so an
    omitted field is an explicit counter-clockwise arc rather than a legacy
    arc.  ``strict=False`` keeps the pre-existing modulo branch for zero and
    over-one-turn inputs; the composite sampler still rejects zero sweep with
    its established error code.
    """
    direction = _arc_field(segment, "clockwise")
    return resolve_arc(
        _arc_field(segment, "start_angle"), _arc_field(segment, "end_angle"),
        False if direction is None else direction,
        strict=strict, source="composite_arc",
    )


def arc_bounds(center: Sequence[float], radius: float, spec: ArcSpec) -> dict[str, float]:
    """Exact axis-aligned bounds of the directed arc, including cardinal points."""

    cx, cy = float(center[0]), float(center[1])
    radius = abs(float(radius))
    if spec.full_circle or spec.sweep_abs_deg >= FULL_TURN_DEG - _TURN_EPS:
        return {
            "min_x": cx - radius, "min_y": cy - radius,
            "max_x": cx + radius, "max_y": cy + radius,
        }

    angles = [spec.start_deg, spec.end_deg]
    for candidate in (0.0, 90.0, 180.0, 270.0):
        if angle_on_arc(candidate, spec):
            angles.append(candidate)
    points = [_point_at_angle((cx, cy), radius, angle) for angle in angles]
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return {"min_x": min(xs), "min_y": min(ys), "max_x": max(xs), "max_y": max(ys)}


def angle_on_arc(angle_deg: float, spec: ArcSpec) -> bool:
    """Whether ``angle_deg`` lies on the directed arc, endpoints included."""

    if spec.full_circle or spec.sweep_abs_deg >= FULL_TURN_DEG - _TURN_EPS:
        return True
    if abs(spec.sweep_deg) < _ANGLE_EPS:
        return math.isclose(angle_deg % FULL_TURN_DEG, spec.start_deg % FULL_TURN_DEG,
                            abs_tol=_ANGLE_EPS)
    if spec.clockwise:
        delta = (spec.start_deg - angle_deg) % FULL_TURN_DEG
    else:
        delta = (angle_deg - spec.start_deg) % FULL_TURN_DEG
    return delta <= spec.sweep_abs_deg + _ANGLE_EPS


def arc_direction_label(spec: ArcSpec) -> str:
    if spec.clockwise is None:
        return "legacy-positive-sweep"
    return "clockwise" if spec.clockwise else "counterclockwise"


def rotate_arc_spec(spec: ArcSpec, degrees: float) -> tuple[float, float]:
    """Rotate both defining angles without collapsing a full turn.

    Adding the same offset to both raw angles preserves every signed sweep,
    including legacy multi-turn arcs and an explicit ``0 -> 360`` full circle.
    Applying ``% 360`` independently would turn ``40 -> 400`` into ``40 -> 40``
    and destroy the trajectory.  The returned pair only applies a single common
    shift so the start stays in ``[0, 360)`` for historical consumers while the
    exact angular difference, including a legacy zero-span ``0 -> -360`` arc,
    is retained.
    """

    offset = float(degrees)
    start = spec.start_deg + offset
    end = spec.end_deg + offset
    common_shift = (start % 360.0) - start
    return start + common_shift, end + common_shift


def reflect_arc_spec(spec: ArcSpec, axis: str) -> tuple[float, float, bool | None]:
    """Reflect an arc across a vertical or horizontal axis.

    Explicit directed arcs keep their endpoint identity and flip direction.
    Legacy arcs have no direction field, so exchanging the reflected endpoints
    preserves the historical positive-sweep locus.
    """

    if axis == "vertical":
        def reflect(angle: float) -> float:
            return 180.0 - angle
    elif axis == "horizontal":
        def reflect(angle: float) -> float:
            return -angle
    else:
        raise ArcSemanticsError(
            "arc_reflection_axis_invalid",
            "Arc reflection requires axis 'vertical' or 'horizontal'.",
            details={"axis": axis},
        )
    reflected_start = reflect(spec.start_deg)
    reflected_end = reflect(spec.end_deg)
    if spec.clockwise is None:
        return reflected_end, reflected_start, None
    return reflected_start, reflected_end, not spec.clockwise


def arc_sweep_for_topology(segment: Mapping[str, Any]) -> tuple[float, float]:
    """Compatibility helper for topology consumers: (absolute sweep, sign)."""

    spec = composite_arc_spec(segment)
    return spec.sweep_abs_deg, spec.direction_sign
