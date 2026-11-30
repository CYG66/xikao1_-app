"""B4-R: constraint semantics, freedom isolation and response protocol."""

from __future__ import annotations

import json
import math
from copy import deepcopy
from types import SimpleNamespace

import pytest

import app.cad_constraint_solver as solver
from app.cad_constraint_solver import (
    CenterDistanceConstraint,
    ConcentricConstraint,
    ConstraintSolveError,
    EqualRadiusConstraint,
    EqualSizeConstraint,
    ParallelConstraint,
    PerpendicularConstraint,
    available_constraint_backends,
)
from app.cad_construction import ConstructionPlanError, execute_construction_plan


def _semantic(label: str) -> dict:
    return {"label": label, "object_type": "b4r_test"}


def _circle(geometry_id: int, x: float, y: float, radius: float = 1.0) -> dict:
    return {
        "id": geometry_id, "type": "circle",
        "center": {"x": x, "y": y}, "radius": radius,
    }


def _line(geometry_id: int, x1: float, y1: float, x2: float, y2: float) -> dict:
    return {
        "id": geometry_id, "type": "line",
        "start": {"x": x1, "y": y1}, "end": {"x": x2, "y": y2},
    }


def _rectangle(geometry_id: int, x: float, y: float, w: float, h: float) -> dict:
    return {
        "id": geometry_id, "type": "rectangle", "closed": True,
        "vertices": [
            {"x": x, "y": y}, {"x": x + w, "y": y},
            {"x": x + w, "y": y + h}, {"x": x, "y": y + h},
            {"x": x, "y": y},
        ],
    }


def _size(geometry: dict) -> tuple[float, float]:
    if geometry.get("type") in {"circle", "arc"}:
        return 2.0 * geometry["radius"], 2.0 * geometry["radius"]
    xs = [point["x"] for point in geometry["vertices"]]
    ys = [point["y"] for point in geometry["vertices"]]
    return max(xs) - min(xs), max(ys) - min(ys)


def _geometry_center(geometry: dict) -> tuple[float, float]:
    if isinstance(geometry.get("center"), dict):
        return float(geometry["center"]["x"]), float(geometry["center"]["y"])
    points = list(geometry.get("vertices") or [])
    points.extend(
        point for key in ("start", "end")
        if isinstance((point := geometry.get(key)), dict)
    )
    xs = [float(point["x"]) for point in points]
    ys = [float(point["y"]) for point in points]
    return (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0


def _distance(a: dict, b: dict) -> float:
    ax, ay = _geometry_center(a)
    bx, by = _geometry_center(b)
    return math.hypot(ax - bx, ay - by)


def _line_angle(geometry: dict) -> float:
    return math.atan2(
        geometry["end"]["y"] - geometry["start"]["y"],
        geometry["end"]["x"] - geometry["start"]["x"],
    )


def _enable_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")


def _require_native() -> None:
    """Native semantics need the real PlaneGCS worker, never a mock."""
    if not available_constraint_backends()["planegcs"]["available"]:
        pytest.skip("planegcs 0.9.6 is not available in this environment")


def _solve(
    geometries: list[dict], refs: dict[str, list[int]], constraints: list,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[dict], dict]:
    _require_native()
    _enable_graph(monkeypatch)
    return solver.solve_geometric_constraints(
        geometries, refs, constraints, unit_scale=1, backend="planegcs",
    )


# ---------------------------------------------------------------------------
# B4-R02: center_distance bearing contract and satisfiability
# ---------------------------------------------------------------------------


def test_center_distance_keeps_rotational_dof(monkeypatch: pytest.MonkeyPatch) -> None:
    geometries = [_circle(1, 0, 0), _circle(2, 10, 0), _circle(3, 40, 0)]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ab",
            target_ref="A", reference_ref="B", distance=5,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="bc",
            target_ref="B", reference_ref="C", distance=20,
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2], "C": [3]}, constraints, monkeypatch,
    )
    assert _distance(solved[0], solved[1]) == pytest.approx(5, abs=1e-6)
    assert _distance(solved[1], solved[2]) == pytest.approx(20, abs=1e-6)
    assert solved[2] == geometries[2]
    assert report["native_result"]["components"][0]["degrees_of_freedom"] >= 2


def test_center_distance_three_equal_spacing_has_non_collinear_solution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [_circle(1, -10, 0), _circle(2, 10, 0), _circle(3, 0, 0)]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ab",
            target_ref="A", reference_ref="B", distance=10,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="bc",
            target_ref="B", reference_ref="C", distance=10,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ac",
            target_ref="A", reference_ref="C", distance=10,
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2], "C": [3]}, constraints, monkeypatch,
    )
    cross = (
        (solved[0]["center"]["x"] - solved[2]["center"]["x"])
        * (solved[1]["center"]["y"] - solved[2]["center"]["y"])
        - (solved[0]["center"]["y"] - solved[2]["center"]["y"])
        * (solved[1]["center"]["x"] - solved[2]["center"]["x"])
    )
    assert abs(cross) > 1e-6
    assert report["native_result"]["components"][0]["degrees_of_freedom"] >= 1


def test_center_distance_unequal_triangle_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    geometries = [_circle(1, 0, 0), _circle(2, 3, 0), _circle(3, 7, 0)]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ab",
            target_ref="B", reference_ref="A", distance=3,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="bc",
            target_ref="C", reference_ref="B", distance=4,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ac",
            target_ref="C", reference_ref="A", distance=5,
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2], "C": [3]}, constraints, monkeypatch,
    )
    assert _distance(solved[1], solved[0]) == pytest.approx(3, abs=1e-6)
    assert _distance(solved[2], solved[1]) == pytest.approx(4, abs=1e-6)
    assert _distance(solved[2], solved[0]) == pytest.approx(5, abs=1e-6)
    assert report["verified"] is True


def test_center_distance_closed_loop_satisfiable(monkeypatch: pytest.MonkeyPatch) -> None:
    geometries = [_circle(1, 0, 0), _circle(2, 3, 0), _circle(3, 7, 0)]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ab",
            target_ref="B", reference_ref="A", distance=3,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="bc",
            target_ref="C", reference_ref="B", distance=4,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ac",
            target_ref="C", reference_ref="A", distance=5,
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2], "C": [3]}, constraints, monkeypatch,
    )
    assert report["residual_failed_constraint_ids"] == []
    assert all(item["verified"] for item in report["constraints"])


def test_center_distance_impossible_triangle_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [_circle(1, 0, 0), _circle(2, 1, 0), _circle(3, 2, 0)]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ab",
            target_ref="B", reference_ref="A", distance=1,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="bc",
            target_ref="C", reference_ref="B", distance=1,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ac",
            target_ref="C", reference_ref="A", distance=10,
        ),
    ]
    with pytest.raises(ConstraintSolveError):
        _solve(geometries, {"A": [1], "B": [2], "C": [3]}, constraints, monkeypatch)


def test_center_distance_input_order_is_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [_circle(1, 0, 0), _circle(2, 10, 0), _circle(3, 40, 0)]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="ab",
            target_ref="A", reference_ref="B", distance=5,
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="bc",
            target_ref="B", reference_ref="C", distance=20,
        ),
    ]
    forward, _ = _solve(
        deepcopy(geometries), {"A": [1], "B": [2], "C": [3]},
        constraints, monkeypatch,
    )
    backward, _ = _solve(
        deepcopy(geometries), {"A": [1], "B": [2], "C": [3]},
        list(reversed(constraints)), monkeypatch,
    )
    assert all(
        abs(left["x"] - right["x"]) <= 1e-9
        and abs(left["y"] - right["y"]) <= 1e-9
        for left, right in zip(
            [item["center"] for item in forward],
            [item["center"] for item in backward],
        )
    )


def test_center_distance_fixed_reference_is_underconstrained(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [_circle(1, 0, 0), _circle(2, 10, 0)]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="apart",
            target_ref="B", reference_ref="A", distance=3,
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2]}, constraints, monkeypatch,
    )
    assert solved[0] == geometries[0]
    assert _distance(solved[0], solved[1]) == pytest.approx(3, abs=1e-6)
    assert report["native_result"]["components"][0]["degrees_of_freedom"] >= 1


# ---------------------------------------------------------------------------
# B4-R03: centre / direction / radius freedom isolation
# ---------------------------------------------------------------------------


def test_center_free_direction_fixed_keeps_orientation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [
        _line(1, 0, 0, 10, 0),
        _line(2, 0, 10, 10, 10),
        _line(3, 20, 10, 30, 10),
    ]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="place",
            target_ref="A", reference_ref="B", distance=5,
        ),
        ParallelConstraint(
            kind="parallel", constraint_id="direction",
            target_ref="C", reference_ref="A",
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2], "C": [3]}, constraints, monkeypatch,
    )
    assert _distance(solved[0], solved[1]) == pytest.approx(5, abs=1e-6)
    assert _line_angle(solved[0]) == pytest.approx(0, abs=1e-6)
    assert _line_angle(solved[2]) == pytest.approx(0, abs=1e-6)
    assert report["verified"] is True


def test_direction_free_center_fixed_keeps_center(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [
        _line(1, 10, 0, 11, 1),
        _line(2, 0, 0, 5, 0),
    ]
    before_center = _geometry_center(geometries[0])
    constraints = [
        ParallelConstraint(
            kind="parallel", constraint_id="parallel",
            target_ref="A", reference_ref="B",
        ),
    ]
    solved, _ = _solve(
        geometries, {"A": [1], "B": [2]}, constraints, monkeypatch,
    )
    assert _geometry_center(solved[0]) == pytest.approx(
        before_center, abs=1e-9,
    )
    assert _line_angle(solved[0]) == pytest.approx(_line_angle(solved[1]), abs=1e-6)


def test_center_and_direction_can_move_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [
        _line(1, 10, 0, 11, 1),
        _line(2, 0, 0, 5, 0),
    ]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="place",
            target_ref="A", reference_ref="B", distance=8,
        ),
        ParallelConstraint(
            kind="parallel", constraint_id="direction",
            target_ref="A", reference_ref="B",
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2]}, constraints, monkeypatch,
    )
    assert _distance(solved[0], solved[1]) == pytest.approx(8, abs=1e-6)
    assert _line_angle(solved[0]) == pytest.approx(0, abs=1e-6)
    assert report["verified"] is True


def test_radius_free_center_fixed(monkeypatch: pytest.MonkeyPatch) -> None:
    geometries = [_circle(1, 2, 3, 5), _circle(2, 10, 0, 2)]
    constraints = [
        EqualRadiusConstraint(
            kind="equal_radius", constraint_id="same-radius",
            target_ref="A", reference_ref="B",
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2]}, constraints, monkeypatch,
    )
    assert solved[0]["center"] == geometries[0]["center"]
    assert solved[0]["radius"] == pytest.approx(2)
    assert report["verified"] is True


def test_same_entity_as_target_and_reference_preserves_both_roles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [
        _line(1, 0, 0, 10, 0),
        _line(2, 0, 10, 10, 10),
        _line(3, 20, 10, 30, 10),
    ]
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="place",
            target_ref="A", reference_ref="B", distance=5,
        ),
        ParallelConstraint(
            kind="parallel", constraint_id="direction",
            target_ref="C", reference_ref="A",
        ),
    ]
    solved, _ = _solve(
        geometries, {"A": [1], "B": [2], "C": [3]}, constraints, monkeypatch,
    )
    assert _distance(solved[0], solved[1]) == pytest.approx(5, abs=1e-6)
    assert _line_angle(solved[0]) == pytest.approx(0, abs=1e-6)


def test_fixed_and_uninvolved_geometry_are_protected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [_circle(1, 0, 0), _circle(2, 10, 0), _circle(3, 100, 7)]
    protected = deepcopy(geometries[2])
    fixed_reference = deepcopy(geometries[1])
    constraints = [
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="apart",
            target_ref="A", reference_ref="B", distance=5,
        ),
    ]
    solved, _ = _solve(
        geometries, {"A": [1], "B": [2], "C": [3]}, constraints, monkeypatch,
    )
    assert solved[2] == protected
    assert solved[1] == fixed_reference


# ---------------------------------------------------------------------------
# B4-R04: equal_size hybrid boundary
# ---------------------------------------------------------------------------


def test_equal_size_chain_is_order_invariant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [
        _rectangle(1, 0, 0, 8, 4),
        _rectangle(2, 20, 0, 2, 1),
        _rectangle(3, 40, 0, 3, 6),
    ]
    constraints = [
        EqualSizeConstraint(
            kind="equal_size", constraint_id="ab",
            target_ref="A", reference_ref="B",
        ),
        EqualSizeConstraint(
            kind="equal_size", constraint_id="bc",
            target_ref="B", reference_ref="C",
        ),
    ]
    first, report = _solve(
        deepcopy(geometries), {"A": [1], "B": [2], "C": [3]},
        constraints, monkeypatch,
    )
    second, _ = _solve(
        deepcopy(geometries), {"A": [1], "B": [2], "C": [3]},
        list(reversed(constraints)), monkeypatch,
    )
    first_sizes = [_size(item) for item in first]
    second_sizes = [_size(item) for item in second]
    assert [value for size in first_sizes for value in size] == pytest.approx(
        [3, 6, 3, 6, 3, 6], abs=1e-6,
    )
    assert [value for size in second_sizes for value in size] == pytest.approx(
        [value for size in first_sizes for value in size], abs=1e-9,
    )
    assert first[2] == geometries[2]
    assert report["builtin_fallback_constraint_ids"] == ["ab", "bc"]


def test_equal_size_with_center_distance_is_supported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [
        _rectangle(1, 0, 0, 8, 4),
        _rectangle(2, 20, 0, 2, 1),
    ]
    constraints = [
        EqualSizeConstraint(
            kind="equal_size", constraint_id="same-size",
            target_ref="B", reference_ref="A",
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="apart",
            target_ref="B", reference_ref="A", distance=10,
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2]}, constraints, monkeypatch,
    )
    assert _size(solved[1]) == pytest.approx((8, 4), abs=1e-6)
    assert _distance(solved[1], solved[0]) == pytest.approx(10, abs=1e-6)
    assert report["verified"] is True


def test_equal_size_with_equal_radius_inside_circle_closure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [_circle(1, 0, 0, 2), _circle(2, 10, 0, 5)]
    constraints = [
        EqualSizeConstraint(
            kind="equal_size", constraint_id="same-size",
            target_ref="B", reference_ref="A",
        ),
        EqualRadiusConstraint(
            kind="equal_radius", constraint_id="same-radius",
            target_ref="B", reference_ref="A",
        ),
    ]
    solved, report = _solve(
        geometries, {"A": [1], "B": [2]}, constraints, monkeypatch,
    )
    assert solved[0]["radius"] == pytest.approx(2)
    assert solved[1]["radius"] == pytest.approx(2)
    assert report["verified"] is True


@pytest.mark.parametrize(
    ("kind", "constraint_type"),
    [
        ("parallel", ParallelConstraint),
        ("perpendicular", PerpendicularConstraint),
    ],
)
def test_equal_size_with_direction_constraint_is_explicitly_rejected(
    monkeypatch: pytest.MonkeyPatch, kind: str, constraint_type: type,
) -> None:
    geometries = [
        _line(1, 0, 0, 10, 0),
        _line(2, 20, 0, 21, 1),
    ]
    constraints = [
        EqualSizeConstraint(
            kind="equal_size", constraint_id="same-size",
            target_ref="B", reference_ref="A",
        ),
        constraint_type(
            kind=kind, constraint_id=kind,
            target_ref="B", reference_ref="A",
        ),
    ]
    with pytest.raises(ConstraintSolveError) as failure:
        _solve(geometries, {"A": [1], "B": [2]}, constraints, monkeypatch)
    assert "unsupported constraint mix" in str(failure.value)


def test_equal_size_with_equal_radius_outside_closure_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geometries = [
        _circle(1, 0, 0, 2),
        _circle(2, 10, 0, 5),
        _circle(3, 20, 0, 3),
    ]
    constraints = [
        EqualSizeConstraint(
            kind="equal_size", constraint_id="same-size",
            target_ref="B", reference_ref="A",
        ),
        EqualRadiusConstraint(
            kind="equal_radius", constraint_id="same-radius",
            target_ref="B", reference_ref="C",
        ),
    ]
    with pytest.raises(ConstraintSolveError) as failure:
        _solve(
            geometries, {"A": [1], "B": [2], "C": [3]},
            constraints, monkeypatch,
        )
    assert "unsupported constraint mix" in str(failure.value)


def _exact_path(step_id: str, segments: list[dict], closed: bool = False) -> dict:
    return {
        "op": "add_composite_path", "step_id": step_id,
        "output_ref": step_id.upper(), "semantic": _semantic(step_id),
        "segments": segments, "closed": closed,
    }


def _scaled_plan(segments: list[dict], width: float, height: float) -> dict:
    return {
        "schema_version": "cad.construction-plan.v1",
        "units": "m",
        "constraint_backend": "planegcs",
        "steps": [
            _exact_path("path", segments, closed=True),
            {
                "op": "add_rectangle", "step_id": "ref", "output_ref": "REF",
                "semantic": _semantic("ref"), "origin": {"x": 5, "y": 0},
                "width": width, "height": height,
            },
        ],
        "constraints": [{
            "kind": "equal_size", "constraint_id": "same-size",
            "target_ref": "PATH", "reference_ref": "REF",
        }],
    }


def test_equal_size_exact_line_only_path_allows_axis_scaling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_native()
    _enable_graph(monkeypatch)
    segments = [
        {"kind": "line", "start": {"x": 0, "y": 0}, "end": {"x": 1, "y": 0}},
        {"kind": "line", "start": {"x": 1, "y": 0}, "end": {"x": 0, "y": 1}},
        {"kind": "line", "start": {"x": 0, "y": 1}, "end": {"x": 0, "y": 0}},
    ]
    result = execute_construction_plan(_scaled_plan(segments, 2, 1))
    geometry = result["geometries"][0]
    xs = [point["x"] for point in geometry["vertices"]]
    ys = [point["y"] for point in geometry["vertices"]]
    assert max(xs) - min(xs) == pytest.approx(2000.0)
    assert max(ys) - min(ys) == pytest.approx(1000.0)
    assert result["constraint_solve"]["verified"] is True


def test_equal_size_exact_arc_path_rejects_non_uniform_scaling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_native()
    _enable_graph(monkeypatch)
    segments = [
        {"kind": "arc", "center": {"x": 0, "y": 0}, "radius": 1,
         "start_angle": 0, "end_angle": 90, "clockwise": False},
        {"kind": "line", "start": {"x": 0, "y": 1}, "end": {"x": 1, "y": 0}},
    ]
    with pytest.raises(ConstructionPlanError) as failure:
        execute_construction_plan(_scaled_plan(segments, 2, 1))
    assert "非等比缩放" in str(failure.value)


# ---------------------------------------------------------------------------
# B4-R05: component response protocol completeness
# ---------------------------------------------------------------------------


def _two_circle_problem(
    monkeypatch: pytest.MonkeyPatch, response: dict,
    geometries: list[dict] | None = None,
):
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    monkeypatch.setattr(solver, "available_constraint_backends", lambda: {
        "builtin": {"available": True, "executable": None},
        "solvespace": {"available": False, "executable": None},
        "planegcs": {"available": True, "executable": "fake-planegcs"},
    })
    monkeypatch.setattr(solver, "_invoke_native_worker", lambda *args, **kwargs: response)
    return solver.solve_geometric_constraints(
        geometries or [_circle(1, 0, 0), _circle(2, 10, 0)],
        {"A": [1], "B": [2]},
        [ConcentricConstraint(
            kind="concentric", constraint_id="same",
            target_ref="B", reference_ref="A",
        )],
        unit_scale=1, backend="planegcs",
    )


def _two_circle_response(*, component_id: str = "component:1-2",
                         constraint_id: str = "same") -> dict:
    report = {
        "constraint_id": constraint_id, "status": "success",
        "component_id": component_id, "degrees_of_freedom": 0,
        "solver_conflicting_handles": [], "solver_redundant_handles": [],
    }
    return {
        "schema": "cad.native-constraint-result.v1",
        "backend": "planegcs",
        "mode": "constraint_graph",
        "geometries": [
            _circle(1, 0, 0), _circle(2, 0, 0),
        ],
        "components": [{
            "component_id": component_id,
            "constraints": [report],
            "degrees_of_freedom": 0,
            "solver_conflicting_handles": [],
            "solver_redundant_handles": [],
        }],
        "constraints": [report],
    }


@pytest.mark.parametrize("mutation", [
    "missing_component", "duplicate_component", "unknown_component",
    "non_dict_component", "missing_constraint", "duplicate_constraint",
    "unknown_constraint", "non_dict_constraint", "geometry_identity",
])
def test_component_protocol_rejects_incomplete_or_misattributed_response(
    monkeypatch: pytest.MonkeyPatch, mutation: str,
) -> None:
    response = _two_circle_response()
    component = response["components"][0]
    report = component["constraints"][0]
    input_geometries = None
    if mutation == "missing_component":
        response["components"] = []
    elif mutation == "duplicate_component":
        response["components"] = [component, deepcopy(component)]
    elif mutation == "unknown_component":
        component["component_id"] = "component:9-9"
        report["component_id"] = "component:9-9"
    elif mutation == "non_dict_component":
        response["components"] = [["not-a-dict"]]
    elif mutation == "missing_constraint":
        component["constraints"] = []
        response["constraints"] = []
    elif mutation == "duplicate_constraint":
        component["constraints"] = [report, deepcopy(report)]
        response["constraints"] = [report, deepcopy(report)]
    elif mutation == "unknown_constraint":
        component["constraints"] = [{**report, "constraint_id": "other"}]
        response["constraints"] = [{**report, "constraint_id": "other"}]
    elif mutation == "non_dict_constraint":
        component["constraints"] = ["not-a-dict"]
        response["constraints"] = ["not-a-dict"]
    elif mutation == "geometry_identity":
        response["geometries"][0]["source_step_id"] = "forged"
        input_geometries = [
            {**_circle(1, 0, 0), "source_step_id": "a"},
            {**_circle(2, 10, 0), "source_step_id": "b"},
        ]
    else:
        input_geometries = None
    with pytest.raises(ConstraintSolveError) as failure:
        _two_circle_problem(monkeypatch, response, input_geometries)
    assert failure.value.code == "constraint_backend_invalid_response"


def test_constraint_id_attribution_to_wrong_component_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    monkeypatch.setattr(solver, "available_constraint_backends", lambda: {
        "builtin": {"available": True, "executable": None},
        "solvespace": {"available": False, "executable": None},
        "planegcs": {"available": True, "executable": "fake-planegcs"},
    })

    def fake_worker(backend, payload, **kwargs):
        first, second = payload["components"]
        reports = []
        for component, wrong_id in ((first, "cd"), (second, "ab")):
            report = {
                "constraint_id": wrong_id, "status": "success",
                "component_id": component["component_id"],
                "degrees_of_freedom": 0,
                "solver_conflicting_handles": [],
                "solver_redundant_handles": [],
            }
            reports.append((component["component_id"], report))
        return {
            "schema": "cad.native-constraint-result.v1",
            "backend": backend,
            "mode": "constraint_graph",
            "geometries": deepcopy(payload["geometries"]),
            "components": [{
                "component_id": component_id,
                "constraints": [report],
                "degrees_of_freedom": 0,
                "solver_conflicting_handles": [],
                "solver_redundant_handles": [],
            } for component_id, report in reports],
            "constraints": [report for _, report in reports],
        }

    monkeypatch.setattr(solver, "_invoke_native_worker", fake_worker)
    with pytest.raises(ConstraintSolveError) as failure:
        solver.solve_geometric_constraints(
            [_circle(1, 0, 0), _circle(2, 10, 0),
             _circle(3, 20, 0), _circle(4, 30, 0)],
            {"A": [1], "B": [2], "C": [3], "D": [4]},
            [
                ConcentricConstraint(
                    kind="concentric", constraint_id="ab",
                    target_ref="B", reference_ref="A",
                ),
                ConcentricConstraint(
                    kind="concentric", constraint_id="cd",
                    target_ref="D", reference_ref="C",
                ),
            ],
            unit_scale=1, backend="planegcs",
        )
    assert failure.value.code == "constraint_backend_invalid_response"


def test_invoke_worker_rejects_timeout_exit_and_incomplete_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def timeout(*args, **kwargs):
        raise solver.subprocess.TimeoutExpired("worker", 1)

    monkeypatch.setattr(solver.subprocess, "run", timeout)
    with pytest.raises(ConstraintSolveError) as timeout_failure:
        solver._invoke_native_worker(
            "planegcs", {"schema": "x"}, expected_geometry_count=0,
            executable="python",
        )
    assert timeout_failure.value.code == "constraint_backend_timeout"

    monkeypatch.setattr(
        solver.subprocess, "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout='{"schema":"cad.native-constraint-error.v1","message":"crash"}',
            stderr="", returncode=2,
        ),
    )
    with pytest.raises(ConstraintSolveError) as exit_failure:
        solver._invoke_native_worker(
            "planegcs", {"schema": "x"}, expected_geometry_count=0,
            executable="python",
        )
    assert exit_failure.value.code == "constraint_backend_failed"

    monkeypatch.setattr(
        solver.subprocess, "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout="{", stderr="", returncode=0,
        ),
    )
    with pytest.raises(ConstraintSolveError) as json_failure:
        solver._invoke_native_worker(
            "planegcs", {"schema": "x"}, expected_geometry_count=0,
            executable="python",
        )
    assert json_failure.value.code == "constraint_backend_invalid_response"

    monkeypatch.setattr(
        solver.subprocess, "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout=json.dumps(["not-an-object"]), stderr="", returncode=0,
        ),
    )
    with pytest.raises(ConstraintSolveError) as shape_failure:
        solver._invoke_native_worker(
            "planegcs", {"schema": "x"}, expected_geometry_count=0,
            executable="python",
        )
    assert shape_failure.value.code == "constraint_backend_invalid_response"


def test_residual_failure_does_not_expose_solver_handles_as_constraint_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = _two_circle_response()
    response["geometries"][1] = _circle(2, 10, 0)
    with pytest.raises(ConstraintSolveError) as failure:
        _two_circle_problem(monkeypatch, response)
    assert failure.value.code == "constraint_residual_exceeded"
    assert failure.value.residual_failed_constraint_ids == ["same"]
    assert not hasattr(failure.value, "conflicting_constraint_ids")
