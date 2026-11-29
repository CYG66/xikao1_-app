"""Real PlaneGCS whole-sketch smoke test. Requires planegcs + Python 3.12."""
from __future__ import annotations

import pytest

pytest.importorskip("planegcs")

from planegcs_backend import rectangle_case, solve_sketch  # noqa: E402


def test_rectangle_solved_in_one_sketch() -> None:
    report = solve_sketch(rectangle_case())
    assert report.solver_success is True
    assert report.all_constraints_satisfied is True, report.residuals
    assert report.dof == 0
    assert all(item["max_delta"] <= 1e-6 for item in report.fixed_entity_deltas)
    geometry = report.geometry
    points = {p["id"]: (p["x"], p["y"]) for p in geometry["points"]}
    assert points["p0"] == pytest.approx((0.0, 0.0))
    assert points["p1"] == pytest.approx((10.0, 0.0), abs=1e-6)
    assert points["p2"] == pytest.approx((10.0, 6.0), abs=1e-6)
    assert points["p3"] == pytest.approx((0.0, 6.0), abs=1e-6)
