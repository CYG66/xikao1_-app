from __future__ import annotations

from app.scheme_a.contracts import (
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    Subtask,
    TaskContract,
    TaskScope,
)
from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.tools import CadToolPlatform, ToolContext

from .helpers import new_project, new_store, radius_requirement, circle_task


def _platform_and_execution(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    executor = TaskExecutor(platform)
    execution = executor.execute(circle_task(project["id"]))
    return store, project, platform, executor, execution


def test_registry_reports_only_real_available_tools(tmp_path) -> None:
    store = new_store(tmp_path)
    platform = CadToolPlatform(store=store)
    tools = platform.registry.descriptors_json()
    available = {item["tool_id"] for item in tools if item["status"] == "available"}
    unsupported = {item["tool_id"] for item in tools if item["status"] == "unsupported"}
    assert available >= {
        "scene.get",
        "scene.get_object",
        "construct.line",
        "construct.circle",
        "edit.translate",
        "measure.radius",
        "measure.length",
        "measure.distance",
        "version.diff",
        "constraint.capabilities",
        "transaction.persist_candidate",
    }
    assert "edit.trim" in unsupported
    assert len(tools) <= 12
    for descriptor in tools:
        assert descriptor["permission_scope"]
        assert descriptor["error_codes"] or descriptor["status"] == "available"


def test_generator_cannot_write_and_verifier_cannot_construct(tmp_path) -> None:
    store, project, platform, executor, execution = _platform_and_execution(tmp_path)
    context = ToolContext(
        project_id=project["id"],
        scene=execution.workspace.scene(),
        workspace=execution.workspace,
        ledger=execution.ledger,
    )
    blocked = platform.registry.invoke(
        "transaction.persist_candidate",
        {"candidate": execution.candidate.to_json(), "acceptance_summary": {"status": "passed"}},
        context=context,
        role="generator",
    )
    assert blocked.status == "rejected"
    assert blocked.error_code == "PERMISSION_DENIED"

    for role in ("verifier", "transaction"):
        result = platform.registry.invoke(
            "construct.circle",
            {"center": {"x": 0, "y": 0}, "radius_mm": 10.0},
            context=context,
            role=role,
        )
        assert result.status == "rejected"
        assert result.error_code == "PERMISSION_DENIED"

    device = platform.registry.invoke(
        "scene.get", {"project_id": project["id"]}, context=context, role="device"
    )
    assert device.status == "rejected"
    assert device.error_code == "ROLE_SCOPE_MISMATCH"


def test_unsupported_tool_is_explicitly_refused(tmp_path) -> None:
    store, project, platform, executor, execution = _platform_and_execution(tmp_path)
    context = ToolContext(
        project_id=project["id"],
        scene=execution.workspace.scene(),
        workspace=execution.workspace,
    )
    result = platform.registry.invoke(
        "edit.trim",
        {"geometry_ids": [1]},
        context=context,
        role="generator",
    )
    assert result.status == "rejected"
    assert result.error_code == "TOOL_UNSUPPORTED"


def test_transaction_refuses_unverified_summary(tmp_path) -> None:
    store, project, platform, executor, execution = _platform_and_execution(tmp_path)
    context = ToolContext(
        project_id=project["id"],
        scene=execution.workspace.scene(),
        workspace=execution.workspace,
        ledger=execution.ledger,
    )
    result = platform.registry.invoke(
        "transaction.persist_candidate",
        {
            "candidate": execution.candidate.to_json(),
            "acceptance_summary": {"status": "blocked", "review_required": True},
        },
        context=context,
        role="transaction",
    )
    assert result.status == "rejected"
    assert result.error_code == "EXECUTION_REJECTED"


def test_generator_cannot_commit_candidate(tmp_path) -> None:
    store, project, platform, executor, execution = _platform_and_execution(tmp_path)
    plan = executor.verify(execution, requirements=[radius_requirement()])
    try:
        executor.commit(execution, acceptance_plan=plan, role="generator")
    except PermissionError as exc:
        assert "transaction" in str(exc)
    else:
        raise AssertionError("generator role must not commit a candidate")
    assert len(store.get(project["id"])["variants"]) == 0


def test_measurement_evidence_is_bound_to_object_and_version(tmp_path) -> None:
    store, project, platform, executor, execution = _platform_and_execution(tmp_path)
    context = ToolContext(
        project_id=project["id"],
        scene=execution.workspace.scene(),
        workspace=execution.workspace,
        ledger=execution.ledger,
    )
    result = platform.registry.invoke(
        "measure.radius", {"object_id": "1"}, context=context, role="verifier"
    )
    scene = execution.workspace.scene()
    assert result.evidence["object_ids"] == ["1"]
    assert result.evidence["scene_version"] == scene.version_id
    assert result.evidence["geometry_hash"] == scene.geometry_hash


def test_measurement_uses_real_geometry_not_requested_value(tmp_path) -> None:
    store, project, platform, executor, execution = _platform_and_execution(tmp_path)
    context = ToolContext(
        project_id=project["id"],
        scene=execution.workspace.scene(),
        workspace=execution.workspace,
        ledger=execution.ledger,
    )
    result = platform.registry.invoke(
        "measure.radius",
        {"object_id": "1", "tolerance_mm": 99.0},
        context=context,
        role="verifier",
    )
    assert result.status == "ok"
    assert result.result["radius_mm"] == 25.0
    assert result.evidence["actual_value"] == 25.0
    assert result.evidence["property"] == "radius_mm"
    assert result.evidence["geometry_hash"] == execution.workspace.scene().geometry_hash


def test_distance_length_and_constraint_capabilities(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    executor = TaskExecutor(platform)
    task = TaskContract(
        task_id="task:distance",
        source_text="圆与线距离",
        project_id=project["id"],
        scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="circle",
                kind="create",
                source_text="圆",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="circle"),
                operations=[
                    OperationSpec(
                        operation_id="op:c",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0, "y": 15}, "radius_mm": 10.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="line",
                kind="create",
                source_text="线",
                scope=TaskScope(project_id=project["id"]),
                depends_on=["circle"],
                expected=ExpectedResult(summary="line"),
                operations=[
                    OperationSpec(
                        operation_id="op:l",
                        tool_id="construct.line",
                        parameters={"start": {"x": -20, "y": 0}, "end": {"x": 20, "y": 0}},
                    )
                ],
            ),
        ],
    )
    execution = executor.execute(task)
    context = ToolContext(
        project_id=project["id"],
        scene=execution.workspace.scene(),
        workspace=execution.workspace,
        ledger=execution.ledger,
    )
    distance = platform.registry.invoke(
        "measure.distance",
        {"object_a": "1", "object_b": "2"},
        context=context,
        role="verifier",
    )
    assert distance.status == "ok"
    assert abs(distance.result["distance_mm"] - 5.0) < 0.05
    length = platform.registry.invoke(
        "measure.length", {"object_id": "2"}, context=context, role="verifier"
    )
    assert length.status == "ok"
    assert length.result["length_mm"] == 40.0
    constraints = platform.registry.invoke(
        "constraint.capabilities", {}, context=context, role="verifier"
    )
    assert constraints.status == "ok"
    assert constraints.result["native_constraint_kinds"] == [
        "center_distance",
        "concentric",
        "equal_radius",
        "equal_size",
        "parallel",
        "perpendicular",
    ]
