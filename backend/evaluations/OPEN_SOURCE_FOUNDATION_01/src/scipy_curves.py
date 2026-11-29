"""SciPy-backed curve evaluation for the D-line POC.

Purpose: provide one production-shaped evaluator for Bezier, B-spline and
NURBS so callers do not each re-implement basis functions, derivatives and
adaptive sampling.  Independent mathematical checks live in the runner, not in
this module.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np
from scipy.integrate import quad
from scipy.interpolate import BSpline


Point2 = tuple[float, float]


def _as_array(points: Sequence[Sequence[float]]) -> np.ndarray:
    return np.asarray([[float(p[0]), float(p[1])] for p in points], dtype=float)


def bezier_bspline(control_points: Sequence[Sequence[float]], weights: Sequence[float] | None = None) -> BSpline:
    points = _as_array(control_points)
    degree = len(points) - 1
    knots = np.concatenate([np.zeros(degree + 1), np.ones(degree + 1)])
    if weights is None:
        return BSpline(knots, points, degree, extrapolate=False)
    # Rational Beziers are represented by a homogeneous B-spline and divided
    # by the weight coordinate at evaluation time.
    homogeneous = np.column_stack([points * np.asarray(weights)[:, None], np.asarray(weights)])
    return BSpline(knots, homogeneous, degree, extrapolate=False)


def bspline_from_knots(
    control_points: Sequence[Sequence[float]],
    knots: Sequence[float],
    degree: int,
    weights: Sequence[float] | None = None,
    periodic: bool = False,
) -> BSpline:
    points = _as_array(control_points)
    knot_vector = np.asarray(knots, dtype=float)
    expected = len(points) + degree + 1
    if len(knot_vector) != expected:
        raise ValueError(f"knot vector length {len(knot_vector)} != {expected}")
    if weights is None:
        return BSpline(knot_vector, points, degree, extrapolate=False, axis=0)
    homogeneous = np.column_stack([points * np.asarray(weights)[:, None], np.asarray(weights)])
    return BSpline(knot_vector, homogeneous, degree, extrapolate=False, axis=0)


def evaluate(curve: BSpline, u: float, rational: bool = False) -> Point2:
    value = np.asarray(curve(float(u)), dtype=float)
    if rational:
        w = value[2]
        if abs(w) <= 1e-15:
            raise ZeroDivisionError("rational curve weight is zero")
        return (float(value[0] / w), float(value[1] / w))
    return (float(value[0]), float(value[1]))


def derivative(curve: BSpline, u: float, order: int = 1, rational: bool = False) -> Point2:
    if not rational:
        value = np.asarray(curve.derivative(order)(float(u)), dtype=float)
        return (float(value[0]), float(value[1]))
    # Homogeneous derivatives: A, A', A''; C = A / w.
    a = np.asarray(curve(float(u)), dtype=float)
    d1 = np.asarray(curve.derivative(1)(float(u)), dtype=float)
    if order == 1:
        return (float((d1[0] - d1[2] * a[0] / a[2]) / a[2]),
                float((d1[1] - d1[2] * a[1] / a[2]) / a[2]))
    d2 = np.asarray(curve.derivative(2)(float(u)), dtype=float)
    c = a[:2] / a[2]
    c1 = (d1[:2] - d1[2] * c) / a[2]
    c2 = (d2[:2] - 2.0 * d1[2] * c1 - d2[2] * c) / a[2]
    return (float(c2[0]), float(c2[1]))


def tangent(curve: BSpline, u: float, rational: bool = False, normalize: bool = True) -> Point2:
    d = derivative(curve, u, 1, rational)
    length = math.hypot(*d)
    if length <= 1e-15:
        return (0.0, 0.0)
    return (d[0] / length, d[1] / length) if normalize else d


def curvature(curve: BSpline, u: float, rational: bool = False) -> float:
    d1 = derivative(curve, u, 1, rational)
    d2 = derivative(curve, u, 2, rational) if rational else derivative(curve, u, 2, False)
    if rational:
        # derivative(order=2) above returns C'' only when order==2; redo both
        d1 = derivative(curve, u, 1, True)
        d2 = derivative(curve, u, 2, True)
    numerator = abs(d1[0] * d2[1] - d1[1] * d2[0])
    denominator = (d1[0] ** 2 + d1[1] ** 2) ** 1.5
    if denominator <= 1e-15:
        return float("inf")
    return numerator / denominator


def arc_length(curve: BSpline, a: float = 0.0, b: float = 1.0, rational: bool = False) -> float:
    def speed(u: float) -> float:
        d = derivative(curve, u, 1, rational)
        return math.hypot(*d)
    value, _ = quad(speed, a, b, epsabs=1e-10, epsrel=1e-10, limit=200)
    return float(value)


def _chord_error(curve: BSpline, u0: float, p0: Point2, u1: float, p1: Point2, rational: bool) -> float:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    worst = 0.0
    for fraction in (0.25, 0.5, 0.75):
        u = u0 + (u1 - u0) * fraction
        p = evaluate(curve, u, rational)
        if length <= 1e-15:
            error = math.hypot(p[0] - p0[0], p[1] - p0[1])
        else:
            error = abs(dy * (p0[0] - p[0]) - (p0[1] - p[1]) * dx) / length
        worst = max(worst, error)
    return worst


def adaptive_samples(
    curve: BSpline,
    tolerance: float,
    a: float = 0.0,
    b: float = 1.0,
    rational: bool = False,
    max_depth: int = 24,
) -> list[tuple[float, Point2]]:
    """Adaptive chord sampling with a measured mid/quarter chord error."""
    samples: list[tuple[float, Point2]] = [(a, evaluate(curve, a, rational))]

    def recurse(u0: float, p0: Point2, u1: float, p1: Point2, depth: int) -> None:
        um = 0.5 * (u0 + u1)
        pm = evaluate(curve, um, rational)
        error = _chord_error(curve, u0, p0, u1, p1, rational)
        if depth >= max_depth or error <= tolerance:
            samples.append((u1, p1))
            return
        recurse(u0, p0, um, pm, depth + 1)
        recurse(um, pm, u1, p1, depth + 1)

    recurse(a, samples[0][1], b, evaluate(curve, b, rational), 0)
    return samples


def max_chord_error(curve: BSpline, samples: Sequence[tuple[float, Point2]], rational: bool = False) -> float:
    worst = 0.0
    for (u0, p0), (u1, p1) in zip(samples, samples[1:]):
        worst = max(worst, _chord_error(curve, u0, p0, u1, p1, rational))
    return worst
