from __future__ import annotations

import math

import pytest

from app.scheme_a.evidence import EvidenceLedger
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform
from app.scheme_a.workspace import CandidateWorkspace
from app.scheme_a.contracts import (
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    Subtask,
    TaskContract,
    TaskScope,
)
from app.scheme_a.pipeline import TaskExecutor

from .helpers import new_project, new_store


def _fixture(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    platform = CadToolPlatform(store=store, scene_service=service)
    base = service.get_scene(project["id"])
    workspace = CandidateWorkspace(
        service=service,
        project_id=project["id"],
        base_scene=base,
        candidate_id="cand:a2-platform",
    )
    ledger = EvidenceLedger()
    context = platform.context(
        project["id"], workspace=workspace, ledger=ledger, role="generator"
    )

    def call(tool_id, params, role="generator"):
        ctx = platform.context(
            project["id"], workspace=workspace, ledger=ledger, role=role
        )
        return platform.registry.invoke(tool_id, params, context=ctx, role=role)

    return project, platform, workspace, ledger, context, call


def _ok(result):
    assert result.status == "ok", (result.error_code, result.message)
    return result.result


def test_a2_constructs_multiple_native_geometry_kinds(tmp_path) -> None:
    _, _, workspace, _, _, call = _fixture(tmp_path)
    calls = [
        ("construct.line", {"start": {"x": 0, "y": 0}, "end": {"x": 40, "y": 0}}),
        ("construct.rectangle", {"origin": {"x": 0, "y": 10}, "width_mm": 40, "height_mm": 20}),
        ("construct.circle", {"center": {"x": 20, "y": 20}, "radius_mm": 8}),
        ("construct.arc", {
            "center": {"x": 20, "y": 20}, "radius_mm": 8,
            "start_angle_deg": 0, "end_angle_deg": 90, "clockwise": False,
        }),
        ("construct.bezier", {"control_points": [
            {"x": 0, "y": 0}, {"x": 10, "y": 20}, {"x": 30, "y": -10}, {"x": 40, "y": 0},
        ]}),
        ("construct.spline", {"control_points": [
            {"x": 0, "y": 0}, {"x": 15, "y": 10}, {"x": 30, "y": -5}, {"x": 45, "y": 5},
        ], "degree": 3}),
    ]
    created = []
    for tool_id, params in calls:
        result = _ok(call(tool_id, params))
        created.extend(result["geometry_ids"])
    assert len(created) == len(set(created)) == 6
    types = {str(item["type"]) for item in workspace.geometries}
    assert {"line", "polyline", "circle", "arc", "spline"} <= types
    assert workspace.revision == 6


def test_a2_composite_path_preserves_exact_members(tmp_path) -> None:
    _, _, workspace, _, _, call = _fixture(tmp_path)
    result = _ok(call("construct.composite_path", {
        "closed": True,
        "segments": [
            {"kind": "line", "start": {"x": 0, "y": 0}, "end": {"x": 40, "y": 0}},
            {"kind": "arc", "center": {"x": 40, "y": 10}, "radius": 10,
             "start_angle": 270, "end_angle": 0, "clockwise": False},
            {"kind": "line", "start": {"x": 50, "y": 10}, "end": {"x": 50, "y": 40}},
            {"kind": "line", "start": {"x": 50, "y": 40}, "end": {"x": 0, "y": 40}},
            {"kind": "line", "start": {"x": 0, "y": 40}, "end": {"x": 0, "y": 0}},
        ],
    }))
    geometry = workspace.geometries[-1]
    assert geometry["type"] == "polyline"
    assert isinstance(geometry.get("exact_composite"), dict)
    assert geometry["exact_composite"]["segments"]
    assert result["geometry_ids"] == [str(geometry["id"])]


def test_a2_remaining_construction_tools_execute(tmp_path) -> None:
    _, _, workspace, _, _, call = _fixture(tmp_path)
    polyline = _ok(call("construct.polyline", {
        "vertices": [{"x": 0, "y": 0}, {"x": 20, "y": 0}, {"x": 20, "y": 10}],
        "closed": True,
    }))
    assert polyline["geometry_ids"] == ["1"]
    assert workspace.geometries[-1]["closed"] is True

    centered = _ok(call("construct.centered_rectangle", {
        "center": {"x": 100, "y": 100}, "width_mm": 20, "height_mm": 10,
    }))
    assert centered["geometry_ids"] == ["2"]

    ellipse = _ok(call("construct.ellipse", {
        "center": {"x": 200, "y": 0}, "major_radius_mm": 20,
        "minor_radius_mm": 10, "rotation_deg": 0,
    }))
    assert ellipse["geometry_ids"] == ["3"]
    assert workspace.geometries[-1]["type"] == "ellipse"

    rotational = _ok(call("construct.rotational_path", {
        "segments": [{
            "kind": "arc", "center": {"x": 0, "y": 0}, "radius": 10,
            "start_angle": 0, "end_angle": 90,
        }],
        "center": {"x": 0, "y": 0}, "count": 4,
    }))
    assert rotational["geometry_ids"] == ["4"]
    built = workspace.geometries[-1]
    assert built["type"] == "polyline"
    assert isinstance(built.get("exact_composite"), dict)
    assert len(built["exact_composite"]["segments"]) == 4
    assert workspace.revision == 4


def test_a2_edits_preserve_identity_and_non_targets(tmp_path) -> None:
    _, _, workspace, _, _, call = _fixture(tmp_path)
    _ok(call("construct.line", {"start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0}}))
    _ok(call("construct.circle", {"center": {"x": 30, "y": 0}, "radius_mm": 5}))
    untouched_before = dict(workspace.geometries[1])

    moved = _ok(call("edit.translate", {
        "geometry_ids": [workspace.geometries[0]["id"]], "dx_mm": 5, "dy_mm": 2,
    }))
    assert moved["identity_changes"]["preserved"] == [workspace.geometries[1]["id"]]
    assert workspace.geometries[1] == untouched_before

    rotated = _ok(call("edit.rotate", {
        "geometry_ids": [workspace.geometries[0]["id"]], "angle_degrees": 90,
    }))
    assert rotated["identity_changes"]["preserved"] == [workspace.geometries[1]["id"]]

    duplicated = _ok(call("edit.duplicate", {
        "geometry_ids": [workspace.geometries[0]["id"]],
        "direction": "up", "distance_mm": 10,
    }))
    assert len(workspace.geometries) == 3
    assert duplicated["identity_changes"]["source_map"]
    source_id = duplicated["identity_changes"]["source_map"][0]["source_geometry_id"]
    assert source_id == workspace.geometries[0]["id"]

    mirrored = _ok(call("edit.mirror", {
        "geometry_ids": [workspace.geometries[1]["id"]], "axis": "vertical",
        "coordinate_mm": 0,
    }))
    assert len(workspace.geometries) == 4
    assert mirrored["identity_changes"]["preserved"]

    arrayed = _ok(call("edit.array", {
        "geometry_ids": [workspace.geometries[0]["id"]], "mode": "rectangular",
        "rows": 2, "columns": 2, "row_spacing_mm": 20, "column_spacing_mm": 20,
    }))
    assert len(workspace.geometries) == 7
    assert len(arrayed["identity_changes"]["added"]) == 3

    deleted = _ok(call("edit.delete", {"geometry_ids": [workspace.geometries[-1]["id"]]}))
    assert deleted["identity_changes"]["removed"]
    assert len(workspace.geometries) == 6


def test_a2_scale_and_polar_array_execute(tmp_path) -> None:
    _, _, workspace, _, _, call = _fixture(tmp_path)
    _ok(call("construct.line", {
        "start": {"x": 10, "y": 0}, "end": {"x": 20, "y": 0},
    }))
    source = workspace.geometries[0]
    scaled = _ok(call("edit.scale", {"geometry_ids": [source["id"]], "factor": 2}))
    assert scaled["identity_changes"]["modified"] == [source["id"]]
    length = _ok(call("measure.length", {"object_id": str(source["id"])}, role="verifier"))
    assert length["length_mm"] == 20.0

    polar = _ok(call("edit.array", {
        "geometry_ids": [source["id"]], "mode": "polar",
        "count": 4, "angle_degrees": 360,
    }))
    assert len(polar["identity_changes"]["added"]) == 3
    assert len(workspace.geometries) == 4


def test_a2_measurements_distinguish_semantics(tmp_path) -> None:
    _, _, workspace, _, _, call = _fixture(tmp_path)
    _ok(call("construct.line", {"start": {"x": 0, "y": 0}, "end": {"x": 40, "y": 0}}))
    _ok(call("construct.line", {"start": {"x": 0, "y": 10}, "end": {"x": 0, "y": 40}}))
    _ok(call("construct.circle", {"center": {"x": 100, "y": 0}, "radius_mm": 10}))
    _ok(call("construct.circle", {"center": {"x": 140, "y": 0}, "radius_mm": 5}))
    line_a, line_b, circle_a, circle_b = [item["id"] for item in workspace.geometries]

    center = _ok(call("measure.center", {"geometry_id": circle_a}, role="verifier"))
    assert center["center_mm"] == [100.0, 0.0]

    endpoints = _ok(call("measure.endpoints", {"geometry_id": line_a}, role="verifier"))
    assert endpoints["start_mm"] == [0.0, 0.0]
    assert endpoints["end_mm"] == [40.0, 0.0]

    diameter = _ok(call("measure.diameter", {"geometry_id": circle_a}, role="verifier"))
    assert diameter["value"] == 20.0

    size = _ok(call("measure.width_height", {"geometry_id": circle_a}, role="verifier"))
    assert size["width_mm"] == 20.0 and size["height_mm"] == 20.0
    height = _ok(call("measure.height", {"geometry_id": circle_a}, role="verifier"))
    assert height["value"] == 20.0

    angle = _ok(call("measure.angle", {
        "first_geometry_id": line_a, "second_geometry_id": line_b,
    }, role="verifier"))
    assert math.isclose(angle["acute_angle_deg"], 90.0, abs_tol=1e-9)
    assert math.isclose(abs(angle["directed_angle_deg"]), 90.0, abs_tol=1e-9)

    center_distance = _ok(call("measure.center_distance", {
        "first_geometry_id": circle_a, "second_geometry_id": circle_b,
    }, role="verifier"))
    assert center_distance["value"] == 40.0

    boundary = _ok(call("measure.boundary_distance", {
        "first_geometry_id": circle_a, "second_geometry_id": circle_b,
    }, role="verifier"))
    assert boundary["value"] == 25.0
    assert boundary["certified"] is True

    area = _ok(call("measure.area", {"geometry_id": circle_a}, role="verifier"))
    assert math.isclose(area["value"], math.pi * 100.0, rel_tol=1e-12)

    opened = _ok(call("construct.polyline", {
        "vertices": [{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 0, "y": 10}],
        "closed": False,
    }))
    closure = _ok(call("measure.closure", {"geometry_id": int(opened["geometry_ids"][0])}, role="verifier"))
    assert closure["closed"] is False
    assert math.isclose(closure["endpoint_gap_mm"], 10.0, abs_tol=1e-9)

    unverified = _ok(call("measure.boundary_distance", {
        "first_geometry_id": line_a, "second_geometry_id": line_b,
    }, role="verifier"))
    assert unverified["certified"] is False
    assert unverified["method"] != "line_line"


def test_a2_native_constraint_solve_and_independent_verify(tmp_path) -> None:
    _, _, workspace, _, _, call = _fixture(tmp_path)
    _ok(call("construct.circle", {"center": {"x": 0, "y": 0}, "radius_mm": 5}))
    _ok(call("construct.circle", {"center": {"x": 50, "y": 20}, "radius_mm": 9}))
    target, reference = [item["id"] for item in workspace.geometries]
    constraints = [
        {"constraint_id": "c1", "kind": "concentric", "target_ref": "target",
         "reference_ref": "reference", "tolerance": 0.001},
        {"constraint_id": "c2", "kind": "equal_radius", "target_ref": "target",
         "reference_ref": "reference", "tolerance": 0.001},
    ]
    result = _ok(call("constraint.solve", {
        "constraints": constraints,
        "symbol_table": {"target": [target], "reference": [reference]},
    }))
    assert result["solve_report"]["verified"] is True
    assert result["solve_report"]["constraint_count"] == 2
    solved_target = next(item for item in workspace.geometries if item["id"] == target)
    assert solved_target["center"] == {"x": 50.0, "y": 20.0, "z": 0.0}
    assert solved_target["radius"] == 9.0

    verified = _ok(call("constraint.verify", {
        "constraints": constraints,
        "symbol_table": {"target": target, "reference": reference},
    }, role="verifier"))
    assert verified["all_verified"] is True
    assert all(item["residual"] <= item["tolerance"] for item in verified["constraints"])


def test_a2_native_planegcs_tool_executes_real_native_path(tmp_path, monkeypatch) -> None:
    from app.cad_constraint_solver import available_constraint_backends
    if not available_constraint_backends()["planegcs"]["available"]:
        pytest.skip("planegcs native backend is not installed in this interpreter")
    monkeypatch.setenv("XLINE_CONSTRAINT_GRAPH", "on")
    _, _, workspace, _, _, call = _fixture(tmp_path)
    _ok(call("construct.circle", {"center": {"x": 0, "y": 0}, "radius_mm": 5}))
    _ok(call("construct.circle", {"center": {"x": 50, "y": 20}, "radius_mm": 9}))
    target, reference = [item["id"] for item in workspace.geometries]
    result = _ok(call("constraint.solve", {
        "constraints": [
            {"constraint_id": "n1", "kind": "concentric", "target_ref": "target",
             "reference_ref": "reference", "tolerance": 0.001},
            {"constraint_id": "n2", "kind": "equal_radius", "target_ref": "target",
             "reference_ref": "reference", "tolerance": 0.001},
        ],
        "symbol_table": {"target": [target], "reference": [reference]},
        "backend": "planegcs",
    }))
    report = result["solve_report"]
    assert report["backend"] == "planegcs"
    assert report["native_result"] is not None
    assert report["native_result"]["mode"] == "constraint_graph"
    assert report["verified"] is True
    solved = next(item for item in workspace.geometries if item["id"] == target)
    assert solved["radius"] == 9.0
    assert solved["center"]["x"] == 50.0 and solved["center"]["y"] == 20.0


def test_a2_rejects_invalid_and_unsupported_requests(tmp_path) -> None:
    _, _, workspace, _, _, call = _fixture(tmp_path)
    _ok(call("construct.line", {"start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0}}))
    line_id = workspace.geometries[0]["id"]

    assert call("edit.translate", {"geometry_ids": [999], "dx_mm": 1, "dy_mm": 0}).status == "rejected"
    assert call("edit.scale", {"geometry_ids": [line_id], "factor": 0}).status == "rejected"
    assert call("measure.diameter", {"geometry_id": line_id}, role="verifier").status == "rejected"
    missing_tool = call("construct.nonexistent", {})
    assert missing_tool.status == "rejected"
    assert missing_tool.error_code == "TOOL_NOT_FOUND"


def _compose_task(project_id: str, scene_version: str = "workspace-draft") -> TaskContract:
    return TaskContract(
        task_id="task:a2-compose",
        source_text="矩形与圆组合测量并交付",
        project_id=project_id,
        scene_version=scene_version,
        subtasks=[
            Subtask(
                subtask_id="rect", kind="create", source_text="矩形",
                scope=TaskScope(project_id=project_id),
                expected=ExpectedResult(summary="rectangle"),
                operations=[OperationSpec(
                    operation_id="op:rect", tool_id="construct.rectangle",
                    parameters={"origin": {"x": 0, "y": 0}, "width_mm": 40, "height_mm": 20},
                )],
            ),
            Subtask(
                subtask_id="circle", kind="create", source_text="圆",
                scope=TaskScope(project_id=project_id), depends_on=["rect"],
                expected=ExpectedResult(summary="circle"),
                operations=[OperationSpec(
                    operation_id="op:circle", tool_id="construct.circle",
                    parameters={"center": {"x": 100, "y": 10}, "radius_mm": 8},
                )],
            ),
            Subtask(
                subtask_id="measure", kind="measure", source_text="圆心距",
                scope=TaskScope(project_id=project_id), depends_on=["circle"],
                target_object_ids=["1", "2"], expected=ExpectedResult(summary="distance"),
                operations=[OperationSpec(
                    operation_id="op:measure", tool_id="measure.center_distance",
                    parameters={"first_geometry_id": 1, "second_geometry_id": 2},
                )],
            ),
        ],
    )


def _center_distance_requirement(expected: float = 80.0) -> AcceptanceRequirement:
    return AcceptanceRequirement(
        requirement_id="req:center-distance",
        source_text="圆心距80毫米",
        source_kind="user",
        object_ids=["1", "2"],
        property="center_distance_mm",
        expected_value=expected,
        unit="mm",
        tolerance_mm=0.5,
        capability="measure.center_distance",
    )


def test_a2_composed_task_commit_and_readback(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    execution = executor.execute(_compose_task(project["id"]))
    assert execution.status == "done"
    assert [item.status for item in execution.tool_results] == ["ok", "ok", "ok"]
    assert len(execution.candidate.geometries) == 2

    plan = executor.verify(execution, requirements=[_center_distance_requirement()])
    assert plan.status == "verified"
    assert plan.obligations[0].actual_value == 80.0
    commit = executor.commit(execution, acceptance_plan=plan)
    assert commit.status == "ok", commit.message
    variant_id = commit.result["variant"]["id"]
    scene = service.get_scene(project["id"], version_id=execution.candidate.candidate_id)
    assert scene.candidate_state == "accepted"
    assert scene.native_version_id == variant_id
    assert scene.native_geometry_ids == [1, 2]
    assert len(store.get(project["id"])["variants"]) == 1


def test_a2_failed_acceptance_refuses_formal_delivery(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    execution = executor.execute(_compose_task(project["id"]))
    plan = executor.verify(execution, requirements=[_center_distance_requirement(50.0)])
    assert plan.obligations[0].status == "failed"
    assert plan.status == "blocked"
    assert plan.assert_deliverable(execution.workspace.scene().version_id)["allowed"] is False
    with pytest.raises(PermissionError):
        executor.commit(execution, acceptance_plan=plan)
    assert store.get(project["id"])["variants"] == []


def test_a2_failed_dependency_blocks_children_but_not_independent_task(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    task = TaskContract(
        task_id="task:a2-dependency", source_text="依赖失败", project_id=project["id"],
        scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="A", kind="create", source_text="非法圆",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="bad circle"),
                operations=[OperationSpec(
                    operation_id="op:A", tool_id="construct.circle",
                    parameters={"center": {"x": 0, "y": 0}, "radius_mm": -1},
                )],
            ),
            Subtask(
                subtask_id="B", kind="create", source_text="依赖A",
                scope=TaskScope(project_id=project["id"]), depends_on=["A"],
                expected=ExpectedResult(summary="blocked"),
                operations=[OperationSpec(
                    operation_id="op:B", tool_id="construct.rectangle",
                    parameters={"origin": {"x": 0, "y": 0}, "width_mm": 10, "height_mm": 5},
                )],
            ),
            Subtask(
                subtask_id="C", kind="create", source_text="依赖B",
                scope=TaskScope(project_id=project["id"]), depends_on=["B"],
                expected=ExpectedResult(summary="blocked"),
                operations=[OperationSpec(
                    operation_id="op:C", tool_id="construct.line",
                    parameters={"start": {"x": 0, "y": 0}, "end": {"x": 1, "y": 1}},
                )],
            ),
            Subtask(
                subtask_id="D", kind="create", source_text="独立任务",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="independent"),
                operations=[OperationSpec(
                    operation_id="op:D", tool_id="construct.arc",
                    parameters={"center": {"x": 0, "y": 0}, "radius_mm": 5,
                                "start_angle_deg": 0, "end_angle_deg": 90},
                )],
            ),
        ],
    )
    execution = executor.execute(task)
    states = {item.subtask_id: item.state for item in task.subtasks}
    assert states["A"] == "failed"
    assert states["B"] == "blocked" and states["C"] == "blocked"
    assert states["D"] == "done"
    assert execution.contract.status == "failed"
    with pytest.raises(PermissionError):
        executor.verify(execution, requirements=[])
    assert store.get(project["id"])["variants"] == []


def test_a2_second_revision_protects_untouched_object_and_rejects_stale_evidence(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    first = executor.execute(_compose_task(project["id"]))
    first_plan = executor.verify(first, requirements=[_center_distance_requirement()])
    first_commit = executor.commit(first, acceptance_plan=first_plan)
    first_variant = first_commit.result["variant"]["id"]
    first_candidate = first.candidate.candidate_id
    first_scene = service.get_scene(project["id"], version_id=first_candidate)
    untouched_before = next(item for item in first.candidate.geometries if item["id"] == 2)

    task = _compose_task(project["id"], scene_version=first_scene.version_id)
    task.task_id = "task:a2-second"
    task.subtasks = [
        Subtask(
            subtask_id="move", kind="edit", source_text="只移动矩形",
            scope=TaskScope(project_id=project["id"]), target_object_ids=["1"],
            expected=ExpectedResult(summary="moved"),
            operations=[OperationSpec(
                operation_id="op:move", tool_id="edit.translate",
                parameters={"geometry_ids": [1], "dx_mm": 10, "dy_mm": 0},
            )],
        ),
        Subtask(
            subtask_id="measure", kind="measure", source_text="圆心距",
            scope=TaskScope(project_id=project["id"]), depends_on=["move"],
            target_object_ids=["1", "2"], expected=ExpectedResult(summary="distance"),
            operations=[OperationSpec(
                operation_id="op:measure", tool_id="measure.center_distance",
                parameters={"first_geometry_id": 1, "second_geometry_id": 2},
            )],
        ),
    ]
    second = executor.execute(task)
    assert second.status == "done"
    second_plan = executor.verify(second, requirements=[_center_distance_requirement(70.0)])
    assert second_plan.status == "verified"
    second_commit = executor.commit(second, acceptance_plan=second_plan)
    assert second_commit.status == "ok", second_commit.message
    second_variant = second_commit.result["variant"]["id"]
    assert second_commit.result["variant"]["parent_version_id"] == first_variant

    untouched_after = next(item for item in second.candidate.geometries if item["id"] == 2)
    assert untouched_after == untouched_before

    diff = platform_diff(service, project["id"], first_variant, second_variant)
    assert diff["shared_geometry_ids"] == [1, 2]
    assert diff["added_geometry_ids"] == []
    assert diff["removed_geometry_ids"] == []
    assert diff["same_geometry_hash"] is False

    stale = AcceptanceRequirement(
        requirement_id="req:stale",
        source_text="旧版本圆心距",
        object_ids=["1", "2"],
        property="center_distance_mm",
        expected_value=80.0,
        unit="mm",
        capability="measure.center_distance",
        scene_version=first_scene.version_id,
    )
    from app.scheme_a.acceptance import AcceptancePlanner
    try:
        AcceptancePlanner().build(
            task_id="task:stale", scene=second.candidate.scene(service), requirements=[stale],
        )
    except ValueError as exc:
        assert "stale" in str(exc)
    else:
        raise AssertionError("evidence from an earlier revision must not bind to a new candidate")


def platform_diff(service, project_id, left, right):
    return service.diff_versions(project_id, left, right)
