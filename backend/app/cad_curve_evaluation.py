"""Single production entry point for the certified planar curve subset.

Only two representations are certified here:

* ordinary (non-rational) Bezier curves with 2-100 control points;
* non-periodic, clamped B-splines with an explicit non-decreasing knot vector.

Periodic curves, rational weights, malformed knots and degenerate parameters
are rejected with :class:`CurveEvaluationError`; callers must keep their legacy
path for those inputs.  This module deliberately does not certify approximation
error or topology.  It only evaluates the mathematical curve.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.interpolate import BSpline

PointLike = Sequence[float] | dict[str, Any]
CurvePoint = tuple[float, float]


class CurveEvaluationError(ValueError):
    """Raised when the certified evaluator cannot represent an input."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _xy(value: PointLike) -> CurvePoint:
    if isinstance(value, dict):
        raw = (value.get("x"), value.get("y"))
    elif hasattr(value, "x") and hasattr(value, "y"):
        raw = (getattr(value, "x"), getattr(value, "y"))
    else:
        raw = (value[0], value[1]) if len(value) >= 2 else (None, None)
    try:
        x, y = float(raw[0]), float(raw[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise CurveEvaluationError("invalid_control_point", "控制点必须是有限二维坐标") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise CurveEvaluationError("non_finite_control_point", "控制点必须是有限二维坐标")
    return x, y


def _control_array(control_points: Sequence[PointLike]) -> np.ndarray:
    points = np.asarray([_xy(point) for point in control_points], dtype=float)
    if points.ndim != 2 or points.shape[0] < 2:
        raise CurveEvaluationError("insufficient_control_points", "控制点少于 2 个")
    return points


def _parameter(parameter: float) -> float:
    try:
        value = float(parameter)
    except (TypeError, ValueError) as exc:
        raise CurveEvaluationError("invalid_parameter", "曲线参数必须是有限数") from exc
    if not math.isfinite(value):
        raise CurveEvaluationError("invalid_parameter", "曲线参数必须是有限数")
    return min(1.0, max(0.0, value))


def clamped_uniform_knots(control_point_count: int, degree: int) -> list[float]:
    """Clamped uniform knot vector in the production [0, 1] parameter range."""
    if degree < 1:
        raise CurveEvaluationError("invalid_degree", "次数必须至少为 1")
    if control_point_count <= degree:
        raise CurveEvaluationError("insufficient_control_points", "控制点数量必须大于次数")
    interior_count = control_point_count - degree - 1
    knots = [0.0] * (degree + 1)
    if interior_count > 0:
        knots.extend(index / (interior_count + 1) for index in range(1, interior_count + 1))
    knots.extend([1.0] * (degree + 1))
    return knots


def _validate_knots(
    knots: Sequence[float], control_point_count: int, degree: int,
) -> np.ndarray:
    try:
        values = np.asarray([float(value) for value in knots], dtype=float)
    except (TypeError, ValueError) as exc:
        raise CurveEvaluationError("invalid_knots", "节点向量必须是有限数值") from exc
    if values.ndim != 1 or len(values) != control_point_count + degree + 1:
        raise CurveEvaluationError(
            "invalid_knots",
            f"节点向量长度必须为 {control_point_count + degree + 1}",
        )
    if not np.all(np.isfinite(values)):
        raise CurveEvaluationError("invalid_knots", "节点向量必须是有限数值")
    if np.any(np.diff(values) < 0.0):
        raise CurveEvaluationError("invalid_knots", "节点向量必须非递减")
    start, end = values[degree], values[-degree - 1]
    if not end > start:
        raise CurveEvaluationError("degenerate_knots", "节点参数区间为空")
    if not (
        np.allclose(values[: degree + 1], start)
        and np.allclose(values[-degree - 1 :], end)
    ):
        raise CurveEvaluationError("non_clamped_knots", "仅支持两端重数为次数加一的 clamped 节点向量")
    return values


def bezier_point(control_points: Sequence[PointLike], parameter: float) -> CurvePoint:
    """Evaluate an ordinary Bezier curve by de Casteljau's algorithm."""
    values = _control_array(control_points)
    t = _parameter(parameter)
    while len(values) > 1:
        values = values[:-1] + (values[1:] - values[:-1]) * t
    return float(values[0, 0]), float(values[0, 1])


def bspline_point(
    control_points: Sequence[PointLike],
    degree: int,
    parameter: float,
    *,
    knots: Sequence[float] | None = None,
) -> CurvePoint:
    """Evaluate a non-periodic clamped B-spline at normalized parameter t."""
    values = _control_array(control_points)
    try:
        order = int(degree)
    except (TypeError, ValueError) as exc:
        raise CurveEvaluationError("invalid_degree", "次数必须是整数") from exc
    if order < 1 or order >= len(values):
        raise CurveEvaluationError("invalid_degree", "次数必须在 1 与控制点数减一之间")
    knot_values = (
        np.asarray(clamped_uniform_knots(len(values), order), dtype=float)
        if knots is None
        else _validate_knots(knots, len(values), order)
    )
    t = _parameter(parameter)
    start, end = float(knot_values[order]), float(knot_values[-order - 1])
    curve = BSpline(knot_values, values, order, extrapolate=False)
    point = curve(start + (end - start) * t)
    if not np.all(np.isfinite(point)):
        raise CurveEvaluationError("evaluation_failed", "样条求值产生了非有限坐标")
    return float(point[0]), float(point[1])


def sample_bezier(
    control_points: Sequence[PointLike], count: int,
) -> list[CurvePoint]:
    """Sample a Bezier curve at count+1 equally spaced parameters."""
    return [bezier_point(control_points, index / count) for index in range(count + 1)]


def sample_bspline(
    control_points: Sequence[PointLike],
    degree: int,
    count: int,
    *,
    knots: Sequence[float] | None = None,
) -> list[CurvePoint]:
    """Sample a clamped B-spline at count+1 equally spaced parameters."""
    values = _control_array(control_points)
    order = int(degree)
    knot_values = (
        np.asarray(clamped_uniform_knots(len(values), order), dtype=float)
        if knots is None
        else _validate_knots(knots, len(values), order)
    )
    start, end = float(knot_values[order]), float(knot_values[-order - 1])
    curve = BSpline(knot_values, values, order, extrapolate=False)
    parameters = np.linspace(start, end, count + 1)
    evaluated = curve(parameters)
    if not np.all(np.isfinite(evaluated)):
        raise CurveEvaluationError("evaluation_failed", "样条求值产生了非有限坐标")
    return [(float(point[0]), float(point[1])) for point in evaluated]
