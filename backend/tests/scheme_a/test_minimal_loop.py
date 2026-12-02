from __future__ import annotations

from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform
from app.cad_candidate_state import geometry_evidence_hash

from .helpers import (
    circle_task,
    edit_task,
    new_project,
    new_store,
    radius_requirement,
)


def _commit(executor, execution, requirements):
    plan = executor.verify(execution, requirements=requirements)
    result = executor.commit(execution, acceptance_plan=plan)
    assert result.status == "ok", result.message
    assert result.evidence is not None
    return plan, result


def test_real_minimal_closed_loop_create_verify_commit_readback(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    executor = TaskExecutor(CadToolPlatform(store=store))

    base = service.get_scene(project["id"])
    assert base.version_id == "workspace-draft"
    assert base.geometry_hash == geometry_evidence_hash([])
    assert store.get(project["id"])["variants"] == []

    execution = executor.execute(circle_task(project["id"]))
    assert execution.status == "done"
    assert [item.status for item in execution.tool_results] == ["ok", "ok"]
    assert execution.candidate.geometries[0]["radius"] == 25.0
    assert execution.candidate.base_geometry_hash == geometry_evidence_hash([])
    assert store.get(project["id"])["variants"] == []

    plan, commit = _commit(executor, execution, [radius_requirement()])
    assert plan.status == "verified"
    assert plan.obligations[0].actual_value == 25.0
    assert commit.result["write_receipt"]["variant_id"]
    assert commit.evidence["payload"]["candidate_id"] == execution.candidate.candidate_id

    stored = store.get(project["id"])
    assert len(stored["variants"]) == 1
    variant = stored["variants"][0]
    assert variant["id"] == commit.result["variant"]["id"]
    assert variant.get("parent_version_id") is None

    scene = service.get_scene(project["id"], version_id=execution.candidate.candidate_id)
    assert scene.candidate_state == "accepted"
    assert scene.version_id == execution.candidate.candidate_id
    assert scene.native_version_id == variant["id"]
    assert scene.geometry_hash == execution.candidate.geometry_hash
    assert scene.native_geometry_ids == [1]
    assert scene.logical_object_ids == ["obj_circle_1"]


def test_edit_base_version_and_second_accepted_version(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    executor = TaskExecutor(CadToolPlatform(store=store))

    first = executor.execute(circle_task(project["id"]))
    _, first_commit = _commit(executor, first, [radius_requirement()])
    first_variant = first_commit.result["variant"]["id"]
    first_scene = service.get_scene(project["id"], version_id=first.candidate.candidate_id)

    second = executor.execute(edit_task(project["id"], first_scene.version_id))
    assert second.status == "done"
    assert second.candidate.base_version_id == first_variant
    assert second.candidate.base_geometry_hash == first_scene.geometry_hash
    assert second.candidate.geometries[0]["center"]["x"] == 10.0
    assert len(store.get(project["id"])["variants"]) == 1

    _, second_commit = _commit(executor, second, [radius_requirement()])
    assert len(store.get(project["id"])["variants"]) == 2
    variant = second_commit.result["variant"]
    assert variant.get("parent_version_id") == first_variant
    scene2 = service.get_scene(project["id"], version_id=second.candidate.candidate_id)
    assert scene2.candidate_state == "accepted"
    assert scene2.native_geometry_ids == [1]

    old_scene = service.get_scene(project["id"], version_id=first.candidate.candidate_id)
    assert old_scene.candidate_state == "accepted"
    assert old_scene.geometry_hash != scene2.geometry_hash


def test_mixed_create_edit_multi_subtask_and_distance(tmp_path) -> None:
    from app.scheme_a.contracts import (
        AcceptanceRequirement,
        ExpectedResult,
        OperationSpec,
        Subtask,
        TaskContract,
        TaskScope,
    )

    store = new_store(tmp_path)
    project = new_project(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    task = TaskContract(
        task_id="task:mixed",
        source_text="画圆和线，移动圆，再量距离",
        project_id=project["id"],
        scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="circle",
                kind="create",
                source_text="画半径10毫米的圆",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="circle"),
                operations=[
                    OperationSpec(
                        operation_id="op:circle",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0, "y": 0}, "radius_mm": 10.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="line",
                kind="create",
                source_text="画长40毫米的线",
                scope=TaskScope(project_id=project["id"]),
                depends_on=["circle"],
                expected=ExpectedResult(summary="line"),
                operations=[
                    OperationSpec(
                        operation_id="op:line",
                        tool_id="construct.line",
                        parameters={"start": {"x": -20, "y": 0}, "end": {"x": 20, "y": 0}},
                    )
                ],
            ),
            Subtask(
                subtask_id="move",
                kind="edit",
                source_text="把圆向上移动15毫米",
                scope=TaskScope(project_id=project["id"]),
                depends_on=["line"],
                target_object_ids=["1"],
                expected=ExpectedResult(summary="moved"),
                operations=[
                    OperationSpec(
                        operation_id="op:move",
                        tool_id="edit.translate",
                        parameters={"geometry_ids": [1], "dx_mm": 0.0, "dy_mm": 15.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="distance",
                kind="measure",
                source_text="圆与线的距离",
                scope=TaskScope(project_id=project["id"]),
                depends_on=["move"],
                target_object_ids=["1", "2"],
                expected=ExpectedResult(summary="distance"),
                operations=[
                    OperationSpec(
                        operation_id="op:distance",
                        tool_id="measure.distance",
                        parameters={"object_a": "1", "object_b": "2"},
                    )
                ],
            ),
            Subtask(
                subtask_id="radius",
                kind="measure",
                source_text="半径10毫米",
                scope=TaskScope(project_id=project["id"]),
                depends_on=["distance"],
                target_object_ids=["1"],
                expected=ExpectedResult(summary="radius"),
                operations=[
                    OperationSpec(
                        operation_id="op:radius",
                        tool_id="measure.radius",
                        parameters={"object_id": "1"},
                    )
                ],
            ),
            Subtask(
                subtask_id="length",
                kind="measure",
                source_text="线长40毫米",
                scope=TaskScope(project_id=project["id"]),
                depends_on=["distance"],
                target_object_ids=["2"],
                expected=ExpectedResult(summary="length"),
                operations=[
                    OperationSpec(
                        operation_id="op:length",
                        tool_id="measure.length",
                        parameters={"object_id": "2"},
                    )
                ],
            ),
        ],
    )
    execution = executor.execute(task)
    assert execution.status == "done"
    assert [item.subtask_id for item in execution.contract.topo_order()][:4] == [
        "circle",
        "line",
        "move",
        "distance",
    ]
    assert set(item.subtask_id for item in execution.contract.topo_order()[4:]) == {
        "radius",
        "length",
    }
    assert len(execution.candidate.geometries) == 2
    distance = next(
        item.result["distance_mm"]
        for item in execution.tool_results
        if item.tool_id == "measure.distance"
    )
    assert abs(distance - 5.0) < 0.05
    plan = executor.verify(
        execution,
        requirements=[
            AcceptanceRequirement(
                requirement_id="req:radius",
                source_text="半径10毫米",
                object_ids=["1"],
                property="radius_mm",
                expected_value=10.0,
                capability="measure.radius",
            ),
            AcceptanceRequirement(
                requirement_id="req:length",
                source_text="长40毫米",
                object_ids=["2"],
                property="length_mm",
                expected_value=40.0,
                capability="measure.length",
            ),
            AcceptanceRequirement(
                requirement_id="req:distance",
                source_text="圆与线距离5毫米",
                object_ids=["1", "2"],
                property="distance_mm",
                expected_value=5.0,
                capability="measure.distance",
            ),
        ],
    )
    assert plan.status == "verified"
    assert [item.status for item in plan.obligations] == ["verified", "verified", "verified"]
    assert executor.commit(execution, acceptance_plan=plan).status == "ok"


def test_query_only_task_does_not_create_candidate_geometry(tmp_path) -> None:
    from app.scheme_a.contracts import (
        ExpectedResult,
        OperationSpec,
        Subtask,
        TaskContract,
        TaskScope,
    )

    store = new_store(tmp_path)
    project = new_project(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    task = TaskContract(
        task_id="task:query",
        source_text="当前场景有哪些对象",
        project_id=project["id"],
        scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="scene",
                kind="query",
                source_text="当前场景",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="scene"),
                operations=[
                    OperationSpec(
                        operation_id="op:scene",
                        tool_id="scene.get",
                        parameters={"project_id": project["id"]},
                    )
                ],
            ),
            Subtask(
                subtask_id="constraints",
                kind="query",
                source_text="约束能力",
                scope=TaskScope(project_id=project["id"]),
                depends_on=["scene"],
                expected=ExpectedResult(summary="constraints"),
                operations=[
                    OperationSpec(
                        operation_id="op:constraints",
                        tool_id="constraint.capabilities",
                        parameters={},
                    )
                ],
            ),
        ],
    )
    execution = executor.execute(task)
    assert execution.status == "done"
    assert execution.candidate.geometries == []
    assert (
        execution.query_results[0]["result"]["scene"]["version_id"]
        == execution.workspace.version_id
    )
    assert len(execution.query_results[1]["result"]["native_constraint_kinds"]) == 6
