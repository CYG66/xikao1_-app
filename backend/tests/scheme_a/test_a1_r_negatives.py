from __future__ import annotations

import pytest

from app.scheme_a.acceptance import AcceptancePlanner, AcceptanceVerifier
from app.scheme_a.contracts import (
    AcceptanceRequirement,
    ExpectedResult,
    OperationSpec,
    Subtask,
    TaskContract,
    TaskScope,
    utc_now_iso,
)
from app.scheme_a.evidence import make_evidence
from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.tools import CadToolPlatform, ToolContext

from .helpers import circle_task, new_project, new_store, radius_requirement


def _executor(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    return store, project, platform, TaskExecutor(platform)


def _verified(tmp_path):
    store, project, platform, executor = _executor(tmp_path)
    execution = executor.execute(circle_task(project["id"]))
    plan = executor.verify(execution, requirements=[radius_requirement()])
    return store, project, platform, executor, execution, plan


def test_transaction_rejects_old_free_form_summary(tmp_path) -> None:
    store, project, platform, _, execution, _ = _verified(tmp_path)
    context = platform.context(
        project["id"],
        workspace=execution.workspace,
        ledger=execution.ledger,
        role="transaction",
    )
    forged = platform.registry.invoke(
        "transaction.persist_candidate",
        {
            "candidate": execution.candidate.to_json(),
            "acceptance_summary": {"status": "passed", "verified": True},
        },
        context=context,
        role="transaction",
    )
    assert forged.status == "rejected"
    assert forged.error_code == "INVALID_PARAMS"
    assert len(store.get(project["id"])["variants"]) == 0


def test_transaction_rejects_wrong_candidate_and_hash_binding(tmp_path) -> None:
    store, project, platform, executor, execution, plan = _verified(tmp_path)
    scene = execution.workspace.scene()
    context = platform.context(
        project["id"],
        workspace=execution.workspace,
        ledger=execution.ledger,
        role="transaction",
        acceptance_plan=plan,
    )
    for override in (
        {"candidate_id": "cand:forged"},
        {"expected_geometry_hash": "0" * 64},
        {"expected_scene_revision": "0" * 24},
        {"expected_candidate_revision": scene.candidate_revision + 1},
    ):
        params = {
            "candidate_id": execution.workspace.candidate_id,
            "acceptance_plan_id": plan.acceptance_plan_id,
            "expected_geometry_hash": scene.geometry_hash,
            "expected_scene_revision": scene.scene_revision,
            "expected_candidate_revision": scene.candidate_revision,
        }
        params.update(override)
        result = platform.registry.invoke(
            "transaction.persist_candidate", params, context=context, role="transaction"
        )
        assert result.status == "rejected"
        assert result.error_code == "EXECUTION_REJECTED"
    assert len(store.get(project["id"])["variants"]) == 0


def test_transaction_rejects_substituted_plan_snapshot(tmp_path) -> None:
    _, _, _, executor, execution, plan = _verified(tmp_path)
    fake = plan.model_copy(deep=True)
    fake.obligations[0].actual_value = 999.0
    with pytest.raises(PermissionError):
        executor.commit(execution, acceptance_plan=fake)


def test_candidate_change_after_verification_blocks_commit(tmp_path) -> None:
    store, project, platform, executor, execution, plan = _verified(tmp_path)
    context = platform.context(
        project["id"],
        workspace=execution.workspace,
        ledger=execution.ledger,
        role="generator",
    )
    moved = platform.registry.invoke(
        "edit.translate",
        {"geometry_ids": [1], "dx_mm": 10.0, "dy_mm": 0.0},
        context=context,
        role="generator",
    )
    assert moved.status == "ok"
    scene = execution.workspace.scene()
    assert scene.candidate_revision != plan.candidate_revision
    with pytest.raises(PermissionError):
        executor.commit(execution, acceptance_plan=plan)
    assert len(store.get(project["id"])["variants"]) == 0


def test_duplicate_commit_is_refused(tmp_path) -> None:
    store, project, _, executor, execution, plan = _verified(tmp_path)
    first = executor.commit(execution, acceptance_plan=plan)
    assert first.status == "ok"
    count = len(store.get(project["id"])["variants"])
    with pytest.raises(PermissionError):
        executor.commit(execution, acceptance_plan=plan)
    assert len(store.get(project["id"])["variants"]) == count


def test_forged_evidence_record_is_unattested_and_unusable(tmp_path) -> None:
    _, _, _, _, execution, _ = _verified(tmp_path)
    scene = execution.workspace.scene()
    forged = make_evidence(
        evidence_type="measurement",
        tool_id="measure.radius",
        capability="measure.radius",
        object_ids=["1"],
        object_roles=["target"],
        scene=scene,
        property_name="radius_mm",
        actual_value=25.0,
        unit="mm",
        tolerance_mm=0.5,
        error_bound_mm=1e-9,
        semantic="circle_radius",
        payload={"forged": True},
        status="observed",
        executed_at=utc_now_iso(),
    )
    execution.ledger.add(forged)
    assert execution.ledger.get(forged.evidence_id) is None
    isolated = execution.ledger.__class__()
    isolated.add(forged)
    plan = AcceptancePlanner().build(
        task_id="task:forged",
        scene=scene,
        requirements=[radius_requirement()],
    )
    AcceptancePlanner().bind_evidence(plan=plan, scene=scene, ledger=isolated)
    assert not plan.obligations[0].evidence_ids
    AcceptanceVerifier().verify(plan=plan, scene=scene, ledger=isolated)
    assert plan.obligations[0].status == "unverified"


def test_tampered_trusted_record_loses_attestation(tmp_path) -> None:
    _, _, _, _, execution, _ = _verified(tmp_path)
    record = next(item for item in execution.ledger.to_records() if item.property == "radius_mm")
    record.object_ids = ["2"]
    assert execution.ledger.get(record.evidence_id) is None


def test_two_object_obligation_needs_complete_object_set(tmp_path) -> None:
    _, _, _, executor, execution, _ = _verified(tmp_path)
    scene = execution.workspace.scene()
    requirement = AcceptanceRequirement(
        requirement_id="req:distance",
        source_text="距离",
        object_ids=["1"],
        property="distance_mm",
        expected_value=5.0,
        unit="mm",
        tolerance_mm=0.5,
        capability="measure.distance",
    )
    plan = executor.verify(execution, requirements=[requirement])
    assert plan.obligations[0].status == "unverified"


def test_wrong_capability_and_wrong_property_are_unverified(tmp_path) -> None:
    _, _, _, executor, execution, _ = _verified(tmp_path)
    for requirement in (
        radius_requirement().model_copy(update={"capability": "measure.length"}),
        radius_requirement().model_copy(update={"property": "length_mm"}),
    ):
        plan = executor.verify(execution, requirements=[requirement])
        assert plan.obligations[0].status == "unverified"


def test_strict_user_tolerance_is_not_widened(tmp_path) -> None:
    _, project, platform, executor = _executor(tmp_path)
    execution = executor.execute(circle_task(project["id"]))
    context = platform.context(
        project["id"],
        workspace=execution.workspace,
        ledger=execution.ledger,
        role="verifier",
    )
    measured = platform.registry.invoke(
        "measure.radius",
        {"object_id": "1", "tolerance_mm": 0.01},
        context=context,
        role="verifier",
    )
    assert measured.status == "ok"
    assert measured.evidence["tolerance_mm"] == 0.01
    strict = radius_requirement().model_copy(update={"expected_value": 25.4, "tolerance_mm": 0.01})
    plan = executor.verify(execution, requirements=[strict])
    assert plan.obligations[0].status == "failed"


def test_curve_pair_is_not_falsely_certified(tmp_path) -> None:
    _, project, platform, _ = _executor(tmp_path)
    distance, semantic, _ = platform._exact_distance(
        {"type": "polyline", "exact_composite": {"kind": "bezier"}},
        {"type": "line", "start": {"x": 0, "y": 0}, "end": {"x": 1, "y": 0}},
    )
    assert distance is None
    assert semantic == "unsupported_geometry_pair"


def test_dependency_failure_blocks_children_and_delivery(tmp_path) -> None:
    store, project, platform, executor = _executor(tmp_path)
    task = TaskContract(
        task_id="task:failed-parent",
        source_text="失败传播",
        project_id=project["id"],
        scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="bad-circle",
                kind="create",
                source_text="半径0",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="bad"),
                operations=[
                    OperationSpec(
                        operation_id="op:bad",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0, "y": 0}, "radius_mm": 0.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="dependent-line",
                kind="create",
                source_text="依赖线",
                scope=TaskScope(project_id=project["id"]),
                depends_on=["bad-circle"],
                expected=ExpectedResult(summary="line"),
                operations=[
                    OperationSpec(
                        operation_id="op:line",
                        tool_id="construct.line",
                        parameters={"start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0}},
                    )
                ],
            ),
        ],
    )
    execution = executor.execute(task)
    states = {item.subtask_id: item.state for item in execution.contract.subtasks}
    assert states["bad-circle"] == "failed"
    assert states["dependent-line"] == "blocked"
    assert execution.contract.status == "failed"
    assert [item.tool_id for item in execution.tool_results] == ["construct.circle"]
    assert execution.workspace.geometries == []
    with pytest.raises(PermissionError):
        executor.verify(execution, requirements=[radius_requirement()])


def test_clarification_cannot_become_delivery(tmp_path) -> None:
    store, project, platform, executor = _executor(tmp_path)
    task = TaskContract(
        task_id="task:clarify",
        source_text="需要澄清",
        project_id=project["id"],
        scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="ask",
                kind="clarify",
                source_text="请确认半径",
                clarification_question="请确认半径是 25 mm 吗？",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="ask"),
            )
        ],
    )
    execution = executor.execute(task)
    assert execution.contract.status == "blocked"
    with pytest.raises(PermissionError):
        executor.verify(execution, requirements=[radius_requirement()])


def test_scene_query_cannot_cross_project_scope(tmp_path) -> None:
    store, project, platform, _ = _executor(tmp_path)
    other = new_project(store, "另一个项目")
    context = platform.context(project["id"], role="generator")
    result = platform.registry.invoke(
        "scene.get", {"project_id": other["id"]}, context=context, role="generator"
    )
    assert result.status == "rejected"
    assert result.error_code == "PERMISSION_DENIED"


def test_unissued_tool_context_is_rejected(tmp_path) -> None:
    _, project, platform, executor = _executor(tmp_path)
    execution = executor.execute(circle_task(project["id"]))
    context = ToolContext(
        project_id=project["id"],
        scene=execution.workspace.scene(),
        workspace=execution.workspace,
        ledger=execution.ledger,
        role="verifier",
    )
    result = platform.registry.invoke(
        "measure.radius", {"object_id": "1"}, context=context, role="verifier"
    )
    assert result.status == "rejected"
    assert result.error_code == "ROLE_NOT_AUTHORIZED"


def test_nested_schema_and_bool_integer_are_rejected(tmp_path) -> None:
    _, project, platform, _ = _executor(tmp_path)
    context = platform.context(project["id"], role="generator")
    cases = [
        ("construct.circle", {"center": {"x": 0, "y": 0}, "radius_mm": True}),
        ("construct.circle", {"center": {"x": 0, "y": 0}, "radius_mm": 5.0, "extra": 1}),
        ("construct.circle", {"center": {"x": "0", "y": 0}, "radius_mm": 5.0}),
        ("construct.line", {"start": {"x": 0, "y": 0}, "end": {"x": 1, "y": 0}, "label": 3}),
        ("edit.translate", {"geometry_ids": [True], "dx_mm": 1.0, "dy_mm": 0.0}),
        ("measure.distance", {"object_a": "1", "object_b": "2", "tolerance_mm": float("nan")}),
    ]
    for tool_id, params in cases:
        result = platform.registry.invoke(tool_id, params, context=context, role="generator")
        assert result.status == "rejected"
        assert result.error_code == "INVALID_PARAMS"


def test_construction_execution_cannot_satisfy_count_measurement(tmp_path) -> None:
    _, project, _, executor = _executor(tmp_path)
    execution = executor.execute(circle_task(project["id"]))
    records = execution.ledger.to_records()
    assert records
    executions = [item for item in records if item.evidence_type == "execution"]
    assert executions
    assert all(item.property is None for item in executions)
    assert not [
        item
        for item in records
        if item.property == "geometry_count" and item.evidence_type == "measurement"
    ]
    requirement = AcceptanceRequirement(
        requirement_id="req:count",
        source_text="对象数量为 1",
        property="geometry_count",
        expected_value=1,
        unit="count",
        tolerance_mm=0.0,
        capability="scene.get",
    )
    plan = executor.verify(execution, requirements=[requirement])
    assert plan.obligations[0].status == "unverified"
    assert not plan.obligations[0].evidence_ids


def test_acceptance_plan_from_another_task_cannot_authorize_commit(tmp_path) -> None:
    store, _, _, executor, execution, plan = _verified(tmp_path)
    forged = plan.model_copy(deep=True)
    forged.task_id = "task:some-other-task"
    with pytest.raises(PermissionError):
        executor.commit(execution, acceptance_plan=forged)
    assert len(store.get(execution.contract.project_id)["variants"]) == 0


def test_transaction_failure_sets_commit_failed_and_persists_nothing(tmp_path) -> None:
    store, _, _, executor, execution, plan = _verified(tmp_path)
    execution.workspace.construction_record["feasibility"] = {
        "ok": False,
        "errors": ["forged"],
    }
    result = executor.commit(execution, acceptance_plan=plan)
    assert result.status != "ok"
    assert execution.status == "commit_failed"
    assert execution.candidate.status == "commit_failed"
    assert len(store.get(execution.contract.project_id)["variants"]) == 0


def test_scene_query_cannot_cross_candidate_version_scope(tmp_path) -> None:
    _, project, platform, executor = _executor(tmp_path)
    execution = executor.execute(circle_task(project["id"]))
    context = platform.context(
        project["id"],
        workspace=execution.workspace,
        ledger=execution.ledger,
        role="generator",
    )
    result = platform.registry.invoke(
        "scene.get",
        {"project_id": project["id"], "version_id": "forbidden-version"},
        context=context,
        role="generator",
    )
    assert result.status == "rejected"
    assert result.error_code == "PERMISSION_DENIED"


def test_independent_subtask_continues_but_contract_stays_failed(tmp_path) -> None:
    _, project, _, executor = _executor(tmp_path)
    task = TaskContract(
        task_id="task:independent",
        source_text="独立分支",
        project_id=project["id"],
        scene_version="workspace-draft",
        subtasks=[
            Subtask(
                subtask_id="bad-circle",
                kind="create",
                source_text="半径0",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="bad"),
                operations=[
                    OperationSpec(
                        operation_id="op:bad",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0, "y": 0}, "radius_mm": 0.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="independent-line",
                kind="create",
                source_text="独立线",
                scope=TaskScope(project_id=project["id"]),
                expected=ExpectedResult(summary="line"),
                operations=[
                    OperationSpec(
                        operation_id="op:independent",
                        tool_id="construct.line",
                        parameters={"start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0}},
                    )
                ],
            ),
        ],
    )
    execution = executor.execute(task)
    states = {item.subtask_id: item.state for item in execution.contract.subtasks}
    assert states["bad-circle"] == "failed"
    assert states["independent-line"] == "done"
    assert execution.contract.status == "failed"
    assert any(
        item["event"] == "independent_continued_after_failure"
        for item in execution.dependency_events
    )
    with pytest.raises(PermissionError):
        executor.verify(execution, requirements=[radius_requirement()])


def test_multi_object_edit_keeps_untargeted_geometry_unchanged(tmp_path) -> None:
    store, project, platform, executor = _executor(tmp_path)
    execution = executor.execute(circle_task(project["id"]))
    workspace = execution.workspace
    context = platform.context(
        project["id"],
        workspace=workspace,
        ledger=execution.ledger,
        role="generator",
    )
    second = platform.registry.invoke(
        "construct.circle",
        {"center": {"x": 100.0, "y": 0.0}, "radius_mm": 10.0},
        context=context,
        role="generator",
    )
    assert second.status == "ok"
    before = {str(item["id"]): dict(item) for item in workspace.geometries}
    assert len(before) == 2
    result = platform.registry.invoke(
        "edit.translate",
        {"geometry_ids": [1], "dx_mm": 10.0, "dy_mm": 0.0},
        context=context,
        role="generator",
    )
    assert result.status == "ok"
    after = {str(item["id"]): dict(item) for item in workspace.geometries}
    assert after["1"] != before["1"]
    assert after["2"] == before["2"]
    assert len(after) == len(before)
    assert len(store.get(project["id"])["variants"]) == 0


def test_timeout_rolls_back_workspace_mutation(tmp_path) -> None:
    _, project, platform, executor = _executor(tmp_path)
    execution = executor.execute(circle_task(project["id"]))
    before_hash = execution.workspace.scene().geometry_hash
    before_revision = execution.workspace.scene().candidate_revision
    context = platform.context(
        project["id"],
        workspace=execution.workspace,
        ledger=execution.ledger,
        role="generator",
    )
    descriptor = platform.registry._descriptors["construct.circle"]
    original_timeout = descriptor.timeout_ms
    descriptor.timeout_ms = 0
    try:
        result = platform.registry.invoke(
            "construct.circle",
            {"center": {"x": 0.0, "y": 0.0}, "radius_mm": 5.0},
            context=context,
            role="generator",
        )
    finally:
        descriptor.timeout_ms = original_timeout
    assert result.status == "error"
    assert result.error_code == "TIMEOUT"
    assert execution.workspace.scene().geometry_hash == before_hash
    assert execution.workspace.scene().candidate_revision == before_revision
    assert len(execution.workspace.geometries) == 1

