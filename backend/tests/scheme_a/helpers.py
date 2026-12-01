"""Small contract builders used by A1 tests and evidence scripts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.creative_projects import CreativeProjectStore
from app.scheme_a.contracts import (
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    Subtask,
    TaskContract,
    TaskScope,
)


def new_store(tmp_path: Path) -> CreativeProjectStore:
    return CreativeProjectStore(tmp_path / "projects.json")


def new_project(store: CreativeProjectStore, name: str = "A1 project") -> dict[str, Any]:
    return store.create(name, "画一个半径25毫米的圆", {}, {}, [])


def _scope(project_id: str) -> TaskScope:
    return TaskScope(project_id=project_id)


def circle_task(project_id: str, scene_version: str = "workspace-draft") -> TaskContract:
    return TaskContract(
        task_id="task:create-circle",
        source_text="画一个半径25毫米的圆",
        project_id=project_id,
        scene_version=scene_version,
        subtasks=[
            Subtask(
                subtask_id="create",
                kind="create",
                source_text="画一个半径25毫米的圆",
                scope=_scope(project_id),
                expected=ExpectedResult(summary="circle"),
                operations=[
                    OperationSpec(
                        operation_id="op:create",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0.0, "y": 0.0}, "radius_mm": 25.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="measure",
                kind="measure",
                source_text="圆半径25毫米",
                scope=_scope(project_id),
                depends_on=["create"],
                target_object_ids=["1"],
                expected=ExpectedResult(summary="radius"),
                operations=[
                    OperationSpec(
                        operation_id="op:measure-radius",
                        tool_id="measure.radius",
                        parameters={"object_id": "1"},
                    )
                ],
            ),
        ],
    )


def edit_task(project_id: str, scene_version: str) -> TaskContract:
    return TaskContract(
        task_id="task:edit-circle",
        source_text="把圆向右移动10毫米",
        project_id=project_id,
        scene_version=scene_version,
        subtasks=[
            Subtask(
                subtask_id="edit",
                kind="edit",
                source_text="把圆向右移动10毫米",
                scope=_scope(project_id),
                target_object_ids=["1"],
                expected=ExpectedResult(summary="moved circle"),
                operations=[
                    OperationSpec(
                        operation_id="op:edit",
                        tool_id="edit.translate",
                        parameters={"geometry_ids": [1], "dx_mm": 10.0, "dy_mm": 0.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="measure",
                kind="measure",
                source_text="圆半径25毫米",
                scope=_scope(project_id),
                depends_on=["edit"],
                target_object_ids=["1"],
                expected=ExpectedResult(summary="radius"),
                operations=[
                    OperationSpec(
                        operation_id="op:measure-radius",
                        tool_id="measure.radius",
                        parameters={"object_id": "1"},
                    )
                ],
            ),
        ],
    )


def radius_requirement(object_id: str = "1", expected: float = 25.0) -> AcceptanceRequirement:
    return AcceptanceRequirement(
        requirement_id="req:radius",
        source_text="圆半径25毫米",
        source_kind="user",
        object_ids=[object_id],
        property="radius_mm",
        expected_value=expected,
        unit="mm",
        tolerance_mm=0.5,
        capability="measure.radius",
    )
