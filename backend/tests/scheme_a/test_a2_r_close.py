"""A2-R01..R06 close-out counterexamples and evidence-bound checks."""
from __future__ import annotations

import math

import pytest

from app.scheme_a.acceptance import AcceptancePlanner, AcceptanceVerifier
from app.scheme_a.contracts import (
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    Subtask,
    TaskContract,
    TaskScope,
)
from app.scheme_a.evidence import EvidenceLedger
from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform
from app.scheme_a.workspace import CandidateWorkspace

from .helpers import new_project, new_store


def _fixture(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    platform = CadToolPlatform(store=store, scene_service=service)
    base = service.get_scene(project["id"])
    workspace = CandidateWorkspace(
        service=service, project_id=project["id"], base_scene=base,
        candidate_id="cand:a2-r-close",
    )
    ledger = EvidenceLedger()

    def call(tool_id, params, role="generator"):
        context = platform.context(
            project["id"], workspace=workspace, ledger=ledger, role=role
        )
        return platform.registry.invoke(tool_id, params, context=context, role=role)

    return project, platform, workspace, ledger, call


def _ok(invocation):
    assert invocation.status == "ok", (invocation.error_code, invocation.message)
    return invocation.result


def _circle(call, x, y, radius):
    return int(_ok(call("construct.circle", {
        "center": {"x": x, "y": y}, "radius_mm": radius,
    }))["geometry_ids"][0])


def _line(call, x1, y1, x2, y2):
    return int(_ok(call("construct.line", {
        "start": {"x": x1, "y": y1}, "end": {"x": x2, "y": y2},
    }))["geometry_ids"][0])


def _boundary(call, first, second):
    return _ok(call("measure.boundary_distance", {
        "first_geometry_id": first, "second_geometry_id": second,
    }, role="verifier"))


def test_r01_circle_boundary_covers_disjoint_tangent_overlap_containment_concentric(tmp_path) -> None:
    _, _, _, _, call = _fixture(tmp_path)
    center = _circle(call, 0, 0, 5)
    cases = [
        (_circle(call, 20, 0, 3), 12.0, 12.0, "disjoint"),
        (_circle(call, 8, 0, 3), 0.0, 0.0, "externally_tangent"),
        (_circle(call, 4, 0, 3), 0.0, -4.0, "overlap"),
        (_circle(call, 1, 0, 3), 1.0, -7.0, "contained"),
        (_circle(call, 0, 0, 3), 2.0, -8.0, "concentric"),
    ]
    for other, expected, signed, label in cases:
        result = _boundary(call, center, other)
        assert result["certified"] is True, label
        assert math.isclose(result["value"], expected, abs_tol=1e-9), label
        assert math.isclose(result["signed_external_net_mm"], signed, abs_tol=1e-9), label
        assert result["distance_semantics"] == "non_negative_minimum_boundary_distance"
        assert math.isclose(
            result["filled_region_distance_mm"], max(0.0, signed), abs_tol=1e-9
        ), label


def test_r01_line_circle_distinguishes_crossing_inside_tangent_and_outside(tmp_path) -> None:
    _, _, _, _, call = _fixture(tmp_path)
    circle = _circle(call, 0, 0, 5)
    crossing = _line(call, -20, 0, 20, 0)
    inside = _line(call, -2, 0, 2, 0)
    tangent = _line(call, -20, 5, 20, 5)
    outside = _line(call, 10, 0, 20, 0)

    assert _boundary(call, circle, crossing)["value"] == 0.0
    assert math.isclose(_boundary(call, circle, inside)["value"], 3.0, abs_tol=1e-9)
    assert _boundary(call, circle, tangent)["value"] == 0.0
    assert math.isclose(_boundary(call, circle, outside)["value"], 5.0, abs_tol=1e-9)


def test_r01_negative_net_distance_is_never_certified_as_boundary_distance(tmp_path) -> None:
    _, _, _, _, call = _fixture(tmp_path)
    first = _circle(call, 0, 0, 10)
    second = _circle(call, 1, 0, 10)
    result = _boundary(call, first, second)
    assert result["value"] == 0.0
    assert result["signed_external_net_mm"] < 0
    assert result["certified"] is True
    assert result["value"] != result["signed_external_net_mm"]


def _distance_task(project_id: str) -> TaskContract:
    return TaskContract(
        task_id="task:r02-bound", source_text="两个圆，圆心距",
        project_id=project_id, scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="a", kind="create", source_text="圆A",
                scope=TaskScope(project_id=project_id),
                expected=ExpectedResult(summary="circle a"),
                operations=[OperationSpec(
                    operation_id="op:a", tool_id="construct.circle",
                    parameters={"center": {"x": 0, "y": 0}, "radius_mm": 5},
                )],
            ),
            Subtask(
                subtask_id="b", kind="create", source_text="圆B",
                scope=TaskScope(project_id=project_id),
                expected=ExpectedResult(summary="circle b"),
                operations=[OperationSpec(
                    operation_id="op:b", tool_id="construct.circle",
                    parameters={"center": {"x": 80, "y": 0}, "radius_mm": 5},
                )],
            ),
            Subtask(
                subtask_id="m", kind="measure", source_text="圆心距",
                scope=TaskScope(project_id=project_id), depends_on=["a", "b"],
                target_object_ids=["1", "2"], expected=ExpectedResult(summary="distance"),
                operations=[OperationSpec(
                    operation_id="op:m", tool_id="measure.center_distance",
                    parameters={"first_geometry_id": 1, "second_geometry_id": 2},
                )],
            ),
        ],
    )


def _distance_requirement(expected: float) -> AcceptanceRequirement:
    return AcceptanceRequirement(
        requirement_id="req:r02", source_text="圆心距", object_ids=["1", "2"],
        property="center_distance_mm", expected_value=expected, unit="mm",
        tolerance_mm=0.5, capability="measure.center_distance",
    )


def test_r02_acceptance_adds_measurement_error_bound_to_the_margin(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    execution = executor.execute(_distance_task(project["id"]))

    # The raw difference is exactly the tolerance.  Without error propagation
    # this would pass; with the certified 1e-9 bound it must fail.
    blocked = executor.verify(execution, requirements=[_distance_requirement(80.5)])
    assert blocked.obligations[0].status == "failed"
    assert "error bound" in " ".join(blocked.obligations[0].rejection_reasons)

    verified = executor.verify(execution, requirements=[_distance_requirement(80.4)])
    assert verified.obligations[0].status == "verified"


def test_r02_error_bound_above_tolerance_is_unverified_not_failed(
    tmp_path, monkeypatch,
) -> None:
    import app.scheme_a.a2_tools as a2_tools

    original = a2_tools.make_evidence

    def wide_bound(**kwargs):
        if kwargs.get("tool_id") == "measure.center_distance":
            kwargs["error_bound_mm"] = 10.0
        return original(**kwargs)

    monkeypatch.setattr(a2_tools, "make_evidence", wide_bound)
    store = new_store(tmp_path)
    project = new_project(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    execution = executor.execute(_distance_task(project["id"]))
    plan = executor.verify(execution, requirements=[_distance_requirement(80.0)])
    assert plan.obligations[0].status == "unverified"


def test_r02_units_are_not_coerced_to_millimetres() -> None:
    angle = AcceptanceRequirement(
        requirement_id="req:angle", source_text="90度", property="angle_deg",
        expected_value=90.0, unit="deg", tolerance_mm=0.5,
        capability="measure.angle",
    )
    area = AcceptanceRequirement(
        requirement_id="req:area", source_text="面积", property="area_mm2",
        expected_value=100.0, unit="mm2", tolerance_mm=0.5,
        capability="measure.area",
    )
    assert angle.unit == "deg" and area.unit == "mm2"
    with pytest.raises(ValueError):
        AcceptanceRequirement(
            requirement_id="req:bad", source_text="bad", property="angle_deg",
            expected_value=90.0, unit="mm", capability="measure.angle",
        )


def test_r03_certified_measurements_inherit_non_blank_precision(tmp_path) -> None:
    _, _, workspace, _, call = _fixture(tmp_path)
    circle = _circle(call, 0, 0, 10)
    other = _circle(call, 40, 0, 5)
    center_distance = call("measure.center_distance", {
        "first_geometry_id": circle, "second_geometry_id": other,
    }, role="verifier")
    assert center_distance.result["certified"] is True
    assert center_distance.evidence["error_bound_mm"] == 1e-9

    area = call("measure.area", {"geometry_id": circle}, role="verifier")
    assert area.evidence["unit"] == "mm2"
    assert area.evidence["error_bound_mm"] == 0.0

    composite = _ok(call("construct.composite_path", {
        "closed": True,
        "segments": [
            {"kind": "line", "start": {"x": 0, "y": 0}, "end": {"x": 40, "y": 0}},
            {"kind": "line", "start": {"x": 40, "y": 0}, "end": {"x": 40, "y": 20}},
            {"kind": "line", "start": {"x": 40, "y": 20}, "end": {"x": 0, "y": 20}},
            {"kind": "line", "start": {"x": 0, "y": 20}, "end": {"x": 0, "y": 0}},
        ],
    }))
    composite_id = int(composite["geometry_ids"][0])
    composite_area = call("measure.area", {"geometry_id": composite_id}, role="verifier")
    assert composite_area.result["method"] == "exact_composite_area"
    assert composite_area.result["value"] == 800.0
    assert composite_area.evidence["error_bound_mm"] == 0.0
    closure = call("measure.closure", {"geometry_id": composite_id}, role="verifier")
    assert closure.result["method"] == "exact_composite_closure"
    assert closure.evidence["error_bound_mm"] == 0.0
    width = call("measure.width_height", {"geometry_id": composite_id}, role="verifier")
    assert width.result["width_mm"] == 40.0
    assert width.evidence["error_bound_mm"] == 0.0
    assert workspace.geometries


def test_r03_sampled_area_is_diagnostic_not_exact(monkeypatch) -> None:
    from app.scheme_a import a2_tools

    def sampled(_geometry):
        return {
            "kind": "outline", "closed": True,
            "points_mm": [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]],
            "precision": {
                "certified": False,
                "area_error_bound_mm2": 0.75,
                "position_error_bound_mm": 0.05,
            },
        }

    monkeypatch.setattr(a2_tools, "measure_geometry", sampled)
    value, method, certified, bound = a2_tools._area({"type": "polyline", "closed": True})
    assert value == 100.0
    assert method == "sampled_shoelace_diagnostic"
    assert certified is False
    assert bound == 0.75


def test_r04_constraint_evidence_is_bound_to_the_full_normalized_constraint(tmp_path) -> None:
    _, _, workspace, ledger, call = _fixture(tmp_path)
    first = _circle(call, 0, 0, 5)
    second = _circle(call, 50, 0, 5)
    constraints = [
        {"constraint_id": "c1", "kind": "center_distance", "target_ref": "a",
         "reference_ref": "b", "distance": 50.0, "tolerance": 0.001},
        {"constraint_id": "c2", "kind": "center_distance", "target_ref": "a",
         "reference_ref": "b", "distance": 40.0, "tolerance": 0.001},
    ]
    symbols = {"a": [first], "b": [second]}
    good = call("constraint.verify", {
        "constraints": constraints, "symbol_table": symbols, "constraint_id": "c1",
    }, role="verifier")
    assert good.status == "ok", (good.error_code, good.message)
    assert good.result["value"] == 0.0
    assert good.evidence["property"] == "constraint_residual"
    payload = good.evidence["payload"]
    assert payload["constraint_id"] == "c1"
    assert payload["kind"] == "center_distance"
    assert payload["target_parameter"] == {"distance_mm": 50.0, "unit": "mm"}
    assert payload["target_object_id"] == str(first)
    assert payload["reference_object_id"] == str(second)
    assert payload["certified"] is True

    bad = call("constraint.verify", {
        "constraints": constraints, "symbol_table": symbols, "constraint_id": "c2",
    }, role="verifier")
    assert bad.status == "ok", (bad.error_code, bad.message)
    assert bad.result["value"] == 10.0

    requirement = AcceptanceRequirement(
        requirement_id="req:c1", source_text="c1圆心距50", object_ids=[str(first), str(second)],
        property="constraint_residual", expected_value=0.0, unit="mm",
        tolerance_mm=0.01, capability="constraint.verify", constraint_id="c1",
    )
    plan = AcceptancePlanner().build(
        task_id="task:r04", scene=workspace.scene(), requirements=[requirement],
    )
    plan.obligations[0].evidence_ids = [good.evidence["evidence_id"]]
    AcceptanceVerifier().verify(plan=plan, scene=workspace.scene(), ledger=ledger)
    assert plan.obligations[0].status == "verified"

    wrong = plan.model_copy(deep=True)
    wrong.obligations[0].evidence_ids = [bad.evidence["evidence_id"]]
    wrong.obligations[0].status = "pending"
    wrong.status = "pending"
    AcceptanceVerifier().verify(plan=wrong, scene=workspace.scene(), ledger=ledger)
    assert wrong.obligations[0].status == "unverified"
    assert any("constraint_id" in reason for reason in wrong.obligations[0].rejection_reasons)


def test_r05_center_and_endpoints_are_scalar_acceptance_or_query_only(tmp_path) -> None:
    _, _, workspace, ledger, call = _fixture(tmp_path)
    circle = _circle(call, 100, 20, 5)
    line = _line(call, 10, 30, 40, 30)

    point = call("measure.center", {"geometry_id": circle}, role="verifier")
    assert point.evidence["payload"]["acceptance_scope"] == "query_only"
    assert point.evidence["status"] == "unverified"
    assert point.evidence["property"] == "center_mm"

    center_x = call("measure.center", {"geometry_id": circle, "axis": "x"}, role="verifier")
    assert center_x.evidence["property"] == "center_x_mm"
    assert center_x.evidence["status"] == "observed"
    assert center_x.result["value"] == 100.0

    endpoints = call("measure.endpoints", {"geometry_id": line}, role="verifier")
    assert endpoints.evidence["payload"]["acceptance_scope"] == "query_only"
    assert endpoints.evidence["status"] == "unverified"

    start_x = call("measure.endpoints", {
        "geometry_id": line, "end": "start", "axis": "x",
    }, role="verifier")
    assert start_x.evidence["property"] == "start_x_mm"
    assert start_x.evidence["status"] == "observed"
    assert start_x.result["value"] == 10.0

    requirement = AcceptanceRequirement(
        requirement_id="req:center-x", source_text="圆心X为100", object_ids=[str(circle)],
        property="center_x_mm", expected_value=100.0, unit="mm",
        tolerance_mm=0.5, capability="measure.center",
    )
    plan = AcceptancePlanner().build(
        task_id="task:r05", scene=workspace.scene(), requirements=[requirement],
    )
    plan.obligations[0].evidence_ids = [center_x.evidence["evidence_id"]]
    AcceptanceVerifier().verify(plan=plan, scene=workspace.scene(), ledger=ledger)
    assert plan.obligations[0].status == "verified"


def test_r06_execution_distinguishes_pairwise_from_whole_sketch() -> None:
    from app.scheme_a.a2_tools import _solve_execution

    pairwise = _solve_execution({
        "backend": "builtin", "requested_backend": "builtin", "verified": True,
        "constraint_count": 1, "constraints": [], "native_result": {"mode": "pairwise"},
        "constraint_graph": {"enabled": False}, "builtin_fallback_constraint_ids": [],
    })
    assert pairwise["graph_mode"] == "pairwise"
    assert pairwise["solve_path"] == "pairwise_transport"

    graph = _solve_execution({
        "backend": "planegcs", "requested_backend": "planegcs", "verified": True,
        "constraint_count": 2, "constraints": [], "native_result": {"mode": "constraint_graph"},
        "constraint_graph": {"component_count": 2, "components": [
            {"component_id": "component:1-2", "geometry_ids": [1, 2]},
            {"component_id": "component:3-4", "geometry_ids": [3, 4]},
        ]},
        "builtin_fallback_constraint_ids": [],
    })
    assert graph["graph_mode"] == "constraint_graph"
    assert graph["solve_path"] == "whole_sketch_constraint_graph"
    assert graph["component_count"] == 2
    assert len(graph["components"]) == 2


def test_r06_native_graph_records_two_connected_components(tmp_path, monkeypatch) -> None:
    from app.cad_constraint_solver import available_constraint_backends

    if not available_constraint_backends()["planegcs"]["available"]:
        pytest.skip("planegcs native backend is not installed in this interpreter")
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    _, _, workspace, _, call = _fixture(tmp_path)
    ids = [
        _circle(call, 0, 0, 5), _circle(call, 50, 0, 5),
        _circle(call, 200, 0, 5), _circle(call, 260, 0, 5),
    ]
    symbols = {"a": [ids[0]], "b": [ids[1]], "c": [ids[2]], "d": [ids[3]]}
    result = _ok(call("constraint.solve", {
        "constraints": [
            {"constraint_id": "g1", "kind": "center_distance", "target_ref": "a",
             "reference_ref": "b", "distance": 50.0, "tolerance": 0.001},
            {"constraint_id": "g2", "kind": "center_distance", "target_ref": "c",
             "reference_ref": "d", "distance": 60.0, "tolerance": 0.001},
        ],
        "symbol_table": symbols, "backend": "planegcs",
    }))
    execution = result["execution"]
    assert execution["backend"] == "planegcs"
    assert execution["graph_mode"] == "constraint_graph"
    assert execution["solve_path"] == "whole_sketch_constraint_graph"
    assert execution["component_count"] == 2
    assert execution["builtin_fallback_constraint_ids"] == []
    assert execution["all_verified"] is True
    assert all(item["residual"] <= item["tolerance"] for item in execution["native_residuals"])
