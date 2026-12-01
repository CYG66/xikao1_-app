from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.scheme_a.contracts import (
    AcceptanceObligation,
    AcceptancePlan,
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    Subtask,
    TaskContract,
    TaskScope,
)


def _task(subtasks, **overrides):
    base = {
        "task_id": "task:test",
        "source_text": "测试任务",
        "project_id": "project:1",
        "subtasks": subtasks,
    }
    base.update(overrides)
    return TaskContract(**base)


def _subtask(kind="query", **overrides):
    base = {
        "subtask_id": f"sub:{kind}",
        "kind": kind,
        "source_text": "原始要求",
        "scope": TaskScope(project_id="project:1"),
        "expected": ExpectedResult(summary="expected"),
    }
    base.update(overrides)
    return Subtask(**base)


def test_single_create_and_single_edit_are_distinct_contracts() -> None:
    create = _task(
        [
            _subtask(
                "create",
                operations=[
                    OperationSpec(
                        operation_id="op:create",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0, "y": 0}, "radius_mm": 10},
                    )
                ],
            )
        ]
    )
    edit = _task(
        [
            _subtask(
                "edit",
                target_object_ids=["1"],
                operations=[
                    OperationSpec(
                        operation_id="op:edit",
                        tool_id="edit.translate",
                        parameters={"geometry_ids": [1], "dx_mm": 1, "dy_mm": 0},
                    )
                ],
            )
        ]
    )
    assert create.is_mixed is False
    assert edit.is_mixed is False


def test_mixed_task_and_topological_order() -> None:
    task = _task(
        [
            _subtask(
                "edit",
                subtask_id="edit",
                depends_on=["create"],
                target_object_ids=["1"],
                operations=[
                    OperationSpec(
                        operation_id="op:edit",
                        tool_id="edit.translate",
                        parameters={"geometry_ids": [1], "dx_mm": 1, "dy_mm": 0},
                    )
                ],
            ),
            _subtask(
                "create",
                subtask_id="create",
                operations=[
                    OperationSpec(
                        operation_id="op:create",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0, "y": 0}, "radius_mm": 10},
                    )
                ],
            ),
        ]
    )
    assert task.is_mixed is True
    assert [item.subtask_id for item in task.topo_order()] == ["create", "edit"]


def test_dependency_cycle_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _task(
            [
                _subtask(
                    "create",
                    subtask_id="a",
                    depends_on=["b"],
                    operations=[
                        OperationSpec(
                            operation_id="op:a",
                            tool_id="construct.circle",
                            parameters={"center": {"x": 0, "y": 0}, "radius_mm": 10},
                        )
                    ],
                ),
                _subtask(
                    "create",
                    subtask_id="b",
                    depends_on=["a"],
                    operations=[
                        OperationSpec(
                            operation_id="op:b",
                            tool_id="construct.circle",
                            parameters={"center": {"x": 0, "y": 0}, "radius_mm": 10},
                        )
                    ],
                ),
            ]
        )


def test_device_authorization_is_always_rejected() -> None:
    with pytest.raises(ValidationError):
        _task([_subtask("query")], device_authorization=True)
    with pytest.raises(ValidationError):
        OperationSpec(
            operation_id="op:device",
            tool_id="device.move_rover",
            parameters={},
        )


def test_unsupported_and_clarify_need_explicit_reason_or_question() -> None:
    with pytest.raises(ValidationError):
        _subtask("unsupported")
    with pytest.raises(ValidationError):
        _subtask("clarify")
    unsupported = _subtask("unsupported", unsupported_reason="trim is not implemented")
    clarification = _subtask("clarify", clarification_question="移动哪一个对象？")
    assert unsupported.unsupported_reason
    assert clarification.clarification_question


def test_create_edit_measure_need_matching_operation() -> None:
    with pytest.raises(ValidationError):
        _subtask("create")
    with pytest.raises(ValidationError):
        _subtask("edit", target_object_ids=["1"])
    with pytest.raises(ValidationError):
        _subtask("measure", target_object_ids=["1"])


def test_acceptance_requires_source_tolerance_and_expected() -> None:
    stricter = AcceptanceRequirement(
        requirement_id="r1",
        source_text="r",
        property="radius_mm",
        expected_value=10,
        tolerance_mm=0.1,
        capability="measure.radius",
    )
    assert stricter.tolerance_mm == 0.1
    with pytest.raises(ValidationError):
        AcceptanceRequirement(
            requirement_id="r1",
            source_text="r",
            property="radius_mm",
            expected_value=10,
            tolerance_mm=-0.1,
            capability="measure.radius",
        )
    with pytest.raises(ValidationError):
        AcceptanceObligation(
            requirement_id="r1",
            source_text="r",
            property="radius_mm",
            expected_value=10,
            tolerance_mm=0.5,
            capability="measure.radius",
            status="verified",
        )
    plan = AcceptancePlan(
        acceptance_plan_id="ap:1",
        task_id="task:1",
        project_id="project:1",
        candidate_id="candidate:1",
        scene_version="v1",
        scene_revision="revision:1",
        geometry_hash="0" * 16,
        candidate_revision=0,
        obligations=[],
    )
    assert plan.assert_deliverable("v1")["allowed"] is False
    assert plan.assert_deliverable("v2")["status"] == "stale"
