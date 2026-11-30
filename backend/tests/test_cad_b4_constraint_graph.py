"""B4: unified constraint graph and PlaneGCS whole-sketch solving."""

from __future__ import annotations

import math
from copy import deepcopy

import pytest

import app.cad_constraint_solver as solver
from app.cad_constraint_graph import ConstraintGraphEdge, build_constraint_graph
from app.cad_constraint_solver import (
    CenterDistanceConstraint,
    ConcentricConstraint,
    ConstraintSolveError,
    EqualRadiusConstraint,
)
from app.cad_construction import execute_construction_plan


def _semantic(label: str) -> dict:
    return {"label": label, "object_type": "test_object"}


def _circle(step_id: str, x: float, radius: float = 1) -> dict:
    return {
        "op": "add_circle", "step_id": step_id, "output_ref": step_id.upper(),
        "semantic": _semantic(step_id), "center": {"x": x, "y": 0},
        "radius": radius,
    }


def _planegcs_available() -> bool:
    return bool(solver.available_constraint_backends()["planegcs"]["available"])


requires_planegcs = pytest.mark.skipif(
    not _planegcs_available(), reason="planegcs is not installed in a usable worker Python",
)


def _edge(constraint_id: str, target: int, reference: int) -> ConstraintGraphEdge:
    constraint = ConcentricConstraint(
        kind="concentric", constraint_id=constraint_id,
        target_ref=f"g{target}", reference_ref=f"g{reference}",
    )
    return ConstraintGraphEdge(
        constraint_id=constraint_id,
        kind="concentric",
        target_ref=constraint.target_ref,
        reference_ref=constraint.reference_ref,
        target_geometry_id=target,
        reference_geometry_id=reference,
        constraint=constraint,
    )


def test_constraint_graph_is_deterministic_and_keeps_uninvolved_geometry() -> None:
    graph = build_constraint_graph(
        [4, 1, 3, 2],
        [_edge("ab", 1, 2), _edge("bc", 2, 3)],
    )
    assert graph.geometry_ids == (1, 2, 3, 4)
    assert len(graph.components) == 1
    component = graph.components[0]
    assert component.geometry_ids == (1, 2, 3)
    assert component.target_geometry_ids == frozenset({1, 2})
    assert component.constraint_ids == ("ab", "bc")
    summary = graph.summary()
    assert summary["uninvolved_geometry_ids"] == [4]
    assert summary["component_count"] == 1
    assert summary["components"][0]["fixed_geometry_ids"] == [3]


def test_constraint_graph_separates_independent_components() -> None:
    graph = build_constraint_graph(
        [1, 2, 3, 4],
        [_edge("ab", 2, 1), _edge("cd", 4, 3)],
    )
    assert [component.geometry_ids for component in graph.components] == [
        (1, 2), (3, 4),
    ]
    assert [component.component_id for component in graph.components] == [
        "component:1-2", "component:3-4",
    ]


def test_constraint_graph_rejects_geometry_outside_the_declared_set() -> None:
    with pytest.raises(ValueError, match="outside the graph"):
        build_constraint_graph([1, 2], [_edge("bad", 1, 99)])


def test_graph_flag_is_off_by_default_and_uses_legacy_pairwise_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("XLINE_CONSTRAINT_GRAPH", raising=False)
    monkeypatch.setattr(solver, "available_constraint_backends", lambda: {
        "builtin": {"available": True, "executable": None},
        "solvespace": {"available": False, "executable": None},
        "planegcs": {"available": True, "executable": "fake-planegcs"},
    })
    calls: list[str] = []

    def legacy(backend, geometries, symbol_table, constraints, **kwargs):
        calls.append("pairwise")
        output = deepcopy(geometries)
        output[1]["center"] = deepcopy(output[0]["center"])
        return {
            "schema": "cad.native-constraint-result.v1",
            "backend": backend,
            "geometries": output,
            "constraints": [{
                "constraint_id": "same", "status": "success",
            }],
        }

    monkeypatch.setattr(solver, "_run_native_solver", legacy)
    geometries = [
        {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
        {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
    ]
    solved, report = solver.solve_geometric_constraints(
        geometries, {"A": [1], "B": [2]},
        [ConcentricConstraint(kind="concentric", constraint_id="same",
                              target_ref="B", reference_ref="A")],
        unit_scale=1, backend="planegcs",
    )
    assert calls == ["pairwise"]
    assert solved[1]["center"] == solved[0]["center"]
    assert report["native_result"]["mode"] == "pairwise"
    assert report["constraint_graph"] == {"enabled": False}


def test_graph_mode_sends_one_request_with_component_edges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    monkeypatch.setattr(solver, "available_constraint_backends", lambda: {
        "builtin": {"available": True, "executable": None},
        "solvespace": {"available": False, "executable": None},
        "planegcs": {"available": True, "executable": "fake-planegcs"},
    })
    captured: dict = {}

    def fake_worker(backend, payload, *, expected_geometry_count, executable):
        captured.update(payload)
        component = payload["components"][0]
        output = deepcopy(payload["geometries"])
        output[1]["center"] = deepcopy(output[0]["center"])
        report = {
            "constraint_id": "same", "status": "success",
            "component_id": component["component_id"],
            "degrees_of_freedom": 0,
            "solver_conflicting_handles": [],
            "solver_redundant_handles": [],
        }
        return {
            "schema": "cad.native-constraint-result.v1",
            "backend": backend,
            "mode": "constraint_graph",
            "geometries": output,
            "components": [{
                "component_id": component["component_id"],
                "constraints": [report],
                "degrees_of_freedom": 0,
                "solver_conflicting_handles": [],
                "solver_redundant_handles": [],
            }],
            "constraints": [report],
        }

    monkeypatch.setattr(solver, "_invoke_native_worker", fake_worker)
    geometries = [
        {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
        {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
    ]
    solved, report = solver.solve_geometric_constraints(
        geometries, {"A": [1], "B": [2]},
        [ConcentricConstraint(kind="concentric", constraint_id="same",
                              target_ref="B", reference_ref="A")],
        unit_scale=1, backend="planegcs",
    )
    assert captured["mode"] == "constraint_graph"
    assert captured["components"][0]["geometry_ids"] == [1, 2]
    assert captured["components"][0]["edges"] == [{
        "constraint_id": "same",
        "target_geometry_id": 2,
        "reference_geometry_id": 1,
        "constraint": {
            "constraint_id": "same",
            "target_ref": "B",
            "reference_ref": "A",
            "tolerance": 0.001,
            "kind": "concentric",
        },
    }]
    assert solved[1]["center"] == solved[0]["center"]
    assert report["native_result"]["mode"] == "constraint_graph"
    assert report["constraint_graph"]["component_count"] == 1


def test_graph_mode_rejects_incomplete_component_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    monkeypatch.setattr(solver, "available_constraint_backends", lambda: {
        "builtin": {"available": True, "executable": None},
        "solvespace": {"available": False, "executable": None},
        "planegcs": {"available": True, "executable": "fake-planegcs"},
    })
    monkeypatch.setattr(
        solver, "_invoke_native_worker",
        lambda *args, **kwargs: {
            "schema": "cad.native-constraint-result.v1",
            "backend": "planegcs",
            "mode": "constraint_graph",
            "geometries": [
                {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
                {"id": 2, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
            ],
            "components": [],
            "constraints": [],
        },
    )
    with pytest.raises(ConstraintSolveError) as failure:
        solver.solve_geometric_constraints(
            [
                {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
                {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
            ],
            {"A": [1], "B": [2]},
            [ConcentricConstraint(kind="concentric", constraint_id="same",
                                  target_ref="B", reference_ref="A")],
            unit_scale=1, backend="planegcs",
        )
    assert failure.value.code == "constraint_backend_invalid_response"


def test_graph_mode_rejects_solvespace_instead_of_silently_degrading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    monkeypatch.setattr(solver, "available_constraint_backends", lambda: {
        "builtin": {"available": True, "executable": None},
        "solvespace": {"available": True, "executable": "fake-solvespace"},
        "planegcs": {"available": False, "executable": None},
    })
    with pytest.raises(ConstraintSolveError) as failure:
        solver.solve_geometric_constraints(
            [
                {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
                {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
            ],
            {"A": [1], "B": [2]},
            [ConcentricConstraint(kind="concentric", constraint_id="same",
                                  target_ref="B", reference_ref="A")],
            unit_scale=1, backend="solvespace",
        )
    assert failure.value.code == "constraint_graph_backend_unsupported"


def test_graph_mode_reports_independent_residual_failure_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A worker success is not acceptance: the independent residual gate stays."""
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    monkeypatch.setattr(solver, "available_constraint_backends", lambda: {
        "builtin": {"available": True, "executable": None},
        "solvespace": {"available": False, "executable": None},
        "planegcs": {"available": True, "executable": "fake-planegcs"},
    })

    def unsolved_worker(backend, payload, *, expected_geometry_count, executable):
        component = payload["components"][0]
        report = {
            "constraint_id": "same", "status": "success",
            "component_id": component["component_id"],
            "degrees_of_freedom": 0,
            "solver_conflicting_handles": [],
            "solver_redundant_handles": [],
        }
        return {
            "schema": "cad.native-constraint-result.v1",
            "backend": backend,
            "mode": "constraint_graph",
            "geometries": deepcopy(payload["geometries"]),
            "components": [{
                "component_id": component["component_id"],
                "constraints": [report],
                "degrees_of_freedom": 0,
                "solver_conflicting_handles": [],
                "solver_redundant_handles": [],
            }],
            "constraints": [report],
        }

    monkeypatch.setattr(solver, "_invoke_native_worker", unsolved_worker)
    with pytest.raises(ConstraintSolveError) as failure:
        solver.solve_geometric_constraints(
            [
                {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
                {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
            ],
            {"A": [1], "B": [2]},
            [ConcentricConstraint(kind="concentric", constraint_id="same",
                                  target_ref="B", reference_ref="A")],
            unit_scale=1, backend="planegcs",
        )
    assert failure.value.code == "constraint_residual_exceeded"
    assert failure.value.category == "constraint_unsatisfied"
    assert failure.value.residual_failed_constraint_ids == ["same"]
    assert not hasattr(failure.value, "conflicting_constraint_ids")


@requires_planegcs
def test_graph_mode_solves_chain_simultaneously_without_moving_fixed_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    geometry = [
        {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
        {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
        {"id": 3, "type": "circle", "center": {"x": 40, "y": 0}, "radius": 1},
    ]
    fixed_before = deepcopy(geometry[2])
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
    solved, report = solver.solve_geometric_constraints(
        geometry, {"A": [1], "B": [2], "C": [3]}, constraints,
        unit_scale=1, backend="planegcs",
    )
    assert solved[0]["center"]["x"] == pytest.approx(15)
    assert solved[1]["center"]["x"] == pytest.approx(20)
    assert solved[2] == fixed_before
    assert report["native_result"]["mode"] == "constraint_graph"
    assert report["constraint_graph"]["component_count"] == 1
    assert report["constraint_graph"]["components"][0]["fixed_geometry_ids"] == [3]
    assert all(item["verified"] for item in report["constraints"])
    assert report["residual_failed_constraint_ids"] == []


@requires_planegcs
def test_graph_mode_solves_disjoint_components_in_separate_sketches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    geometry = [
        {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
        {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
        {"id": 3, "type": "circle", "center": {"x": 100, "y": 0}, "radius": 1},
        {"id": 4, "type": "circle", "center": {"x": 140, "y": 0}, "radius": 1},
    ]
    constraints = [
        ConcentricConstraint(
            kind="concentric", constraint_id="ab",
            target_ref="B", reference_ref="A",
        ),
        ConcentricConstraint(
            kind="concentric", constraint_id="cd",
            target_ref="D", reference_ref="C",
        ),
    ]
    solved, report = solver.solve_geometric_constraints(
        geometry, {"A": [1], "B": [2], "C": [3], "D": [4]}, constraints,
        unit_scale=1, backend="planegcs",
    )
    assert solved[1]["center"] == solved[0]["center"]
    assert solved[3]["center"] == solved[2]["center"]
    assert solved[2]["center"]["x"] == pytest.approx(100)
    assert report["constraint_graph"]["component_count"] == 2
    assert len(report["native_result"]["components"]) == 2
    assert all(item["verified"] for item in report["constraints"])


@requires_planegcs
def test_graph_mode_solves_equal_radius_and_concentric_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    geometries = [
        {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 2},
        {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 5},
    ]
    solved, report = solver.solve_geometric_constraints(
        geometries, {"A": [1], "B": [2]},
        [
            ConcentricConstraint(
                kind="concentric", constraint_id="same-center",
                target_ref="B", reference_ref="A",
            ),
            EqualRadiusConstraint(
                kind="equal_radius", constraint_id="same-radius",
                target_ref="B", reference_ref="A",
            ),
        ],
        unit_scale=1, backend="planegcs",
    )
    assert report["verified"] is True
    assert solved[0]["radius"] == pytest.approx(2)
    assert solved[1]["radius"] == pytest.approx(2)
    assert solved[1]["center"] == solved[0]["center"]


@requires_planegcs
def test_graph_mode_solves_parallel_and_perpendicular_in_one_component(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    result = execute_construction_plan({
        "schema_version": "cad.construction-plan.v1",
        "units": "mm",
        "constraint_backend": "planegcs",
        "steps": [
            {"op": "add_line", "step_id": "a", "output_ref": "A",
             "semantic": _semantic("基准线"),
             "start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0}},
            {"op": "add_line", "step_id": "b", "output_ref": "B",
             "semantic": _semantic("平行线"),
             "start": {"x": 0, "y": 10}, "end": {"x": 8, "y": 16}},
            {"op": "add_line", "step_id": "c", "output_ref": "C",
             "semantic": _semantic("垂直线"),
             "start": {"x": 20, "y": 0}, "end": {"x": 24, "y": 8}},
        ],
        "constraints": [
            {"kind": "parallel", "constraint_id": "b-parallel",
             "target_ref": "B", "reference_ref": "A"},
            {"kind": "perpendicular", "constraint_id": "c-perpendicular",
             "target_ref": "C", "reference_ref": "A"},
        ],
    })
    assert result["constraint_solve"]["verified"] is True
    a = result["geometries"][0]
    b = result["geometries"][1]
    c = result["geometries"][2]
    assert math.atan2(b["end"]["y"] - b["start"]["y"],
                      b["end"]["x"] - b["start"]["x"]) == pytest.approx(0, abs=1e-6)
    assert abs(math.atan2(c["end"]["y"] - c["start"]["y"],
                          c["end"]["x"] - c["start"]["x"])) == pytest.approx(
        math.pi / 2, abs=1e-6,
    )
    assert a["start"] == {"x": 0, "y": 0, "z": 0}
    assert a["end"] == {"x": 10, "y": 0, "z": 0}


@requires_planegcs
def test_graph_mode_rejects_conflicting_constraints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    geometry = [
        {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1},
        {"id": 2, "type": "circle", "center": {"x": 10, "y": 0}, "radius": 1},
    ]
    constraints = [
        ConcentricConstraint(
            kind="concentric", constraint_id="same",
            target_ref="B", reference_ref="A",
        ),
        CenterDistanceConstraint(
            kind="center_distance", constraint_id="apart",
            target_ref="B", reference_ref="A", distance=10,
        ),
    ]
    with pytest.raises(ConstraintSolveError):
        solver.solve_geometric_constraints(
            geometry, {"A": [1], "B": [2]}, constraints,
            unit_scale=1, backend="planegcs",
        )


@requires_planegcs
def test_production_entry_uses_whole_sketch_and_keeps_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    result = execute_construction_plan({
        "schema_version": "cad.construction-plan.v1",
        "units": "mm",
        "constraint_backend": "planegcs",
        "steps": [_circle("a", 0), _circle("b", 10), _circle("c", 40)],
        "constraints": [
            {"kind": "center_distance", "constraint_id": "ab",
             "target_ref": "A", "reference_ref": "B", "distance": 5},
            {"kind": "center_distance", "constraint_id": "bc",
             "target_ref": "B", "reference_ref": "C", "distance": 20},
        ],
    })
    report = result["constraint_solve"]
    assert report["native_result"]["mode"] == "constraint_graph"
    assert report["constraint_graph"]["component_count"] == 1
    assert report["verified"] is True
    assert [item["residual"] for item in report["constraints"]] == [0.0, 0.0]
    assert result["geometries"][0]["center"]["x"] == pytest.approx(15)
    assert result["geometries"][1]["center"]["x"] == pytest.approx(20)
    assert result["geometries"][2]["center"]["x"] == pytest.approx(40)
    assert [item["id"] for item in result["geometries"]] == [1, 2, 3]


@requires_planegcs
def test_graph_mode_preserves_equal_size_fallback_reporting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    result = execute_construction_plan({
        "schema_version": "cad.construction-plan.v1",
        "units": "mm",
        "constraint_backend": "planegcs",
        "steps": [
            {
                "op": "add_rectangle", "step_id": "ref", "output_ref": "ref",
                "semantic": _semantic("参考矩形"), "origin": {"x": 0, "y": 0},
                "width": 8, "height": 4,
            },
            {
                "op": "add_rectangle", "step_id": "target", "output_ref": "target",
                "semantic": _semantic("目标矩形"), "origin": {"x": 20, "y": 0},
                "width": 2, "height": 1,
            },
        ],
        "constraints": [{
            "kind": "equal_size", "constraint_id": "same-size",
            "target_ref": "target", "reference_ref": "ref",
        }],
    })
    report = result["constraint_solve"]
    assert report["verified"] is True
    assert report["native_result"]["mode"] == "constraint_graph"
    assert report["builtin_fallback_constraint_ids"] == ["same-size"]
    assert report["native_result"]["constraints"][0]["status"] == "builtin_fallback"


@requires_planegcs
def test_graph_mode_moves_exact_members_and_preview_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    result = execute_construction_plan({
        "schema_version": "cad.construction-plan.v1", "units": "m",
        "constraint_backend": "planegcs",
        "steps": [
            {
                "op": "add_composite_path", "step_id": "path", "output_ref": "path",
                "semantic": _semantic("精确轮廓"), "closed": False,
                "segments": [{
                    "kind": "line", "start": {"x": 0, "y": 0},
                    "end": {"x": 1, "y": 0},
                }],
            },
            {
                "op": "add_line", "step_id": "ref", "output_ref": "ref",
                "semantic": _semantic("参考线"),
                "start": {"x": 5, "y": 0}, "end": {"x": 6, "y": 0},
            },
        ],
        "constraints": [{
            "kind": "center_distance", "constraint_id": "distance",
            "target_ref": "path", "reference_ref": "ref", "distance": 0.01,
        }],
    })
    geometry = result["geometries"][0]
    exact = geometry["exact_composite"]
    assert exact["segments"][0]["start"]["x"] == pytest.approx(4990.0)
    assert exact["segments"][0]["end"]["x"] == pytest.approx(5990.0)
    assert geometry["vertices"][0]["x"] == pytest.approx(4990.0)
    assert exact["source_step_id"] == "path"
    assert result["constraint_solve"]["verified"] is True
