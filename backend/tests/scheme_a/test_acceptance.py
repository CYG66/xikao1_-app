from __future__ import annotations

import pytest

from app.scheme_a.acceptance import AcceptancePlanner, AcceptanceVerifier
from app.scheme_a.contracts import AcceptanceObligation, AcceptancePlan, AcceptanceRequirement
from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform

from .helpers import circle_task, edit_task, new_project, new_store, radius_requirement


def _execution(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    execution = executor.execute(circle_task(project["id"]))
    return store, project, executor, execution


def test_independent_plan_becomes_verified_only_with_bound_evidence(tmp_path) -> None:
    _, project, executor, execution = _execution(tmp_path)
    plan = executor.verify(execution, requirements=[radius_requirement()])
    scene = execution.workspace.scene()
    assert plan.status == "verified"
    assert plan.scene_version == scene.version_id
    obligation = plan.obligations[0]
    assert obligation.status == "verified"
    assert obligation.actual_value == 25.0
    assert obligation.verified_by == "verifier"
    assert obligation.evidence_ids
    assert plan.assert_deliverable(
        scene.version_id,
        current_project_id=scene.project_id,
        current_candidate_id=scene.candidate_id,
        current_scene_revision=scene.scene_revision,
        current_geometry_hash=scene.geometry_hash,
        current_candidate_revision=scene.candidate_revision,
    )["allowed"] is True


def test_missing_evidence_is_unverified_not_passed(tmp_path) -> None:
    _, project, executor, execution = _execution(tmp_path)
    planner = AcceptancePlanner()
    plan = planner.build(
        task_id="task:missing",
        scene=execution.workspace.scene(),
        requirements=[radius_requirement()],
    )
    verifier = AcceptanceVerifier()
    verifier.verify(plan=plan, scene=execution.workspace.scene(), ledger=execution.ledger)
    assert plan.obligations[0].status == "unverified"
    assert plan.status == "pending"
    assert plan.assert_deliverable(execution.workspace.scene().version_id)["allowed"] is False


def test_unknown_requirement_cannot_become_passed(tmp_path) -> None:
    _, project, executor, execution = _execution(tmp_path)
    requirement = radius_requirement().model_copy(update={"source_kind": "unknown"})
    plan = executor.verify(execution, requirements=[requirement])
    assert plan.obligations[0].status == "unknown"
    assert plan.status == "pending"
    assert plan.assert_deliverable(execution.workspace.scene().version_id)["allowed"] is False


def test_stale_plan_is_refused(tmp_path) -> None:
    _, project, executor, execution = _execution(tmp_path)
    plan = executor.verify(execution, requirements=[radius_requirement()])
    decision = plan.assert_deliverable("another-version")
    assert decision["allowed"] is False
    assert decision["status"] == "stale"


def test_real_scene_change_invalidates_verified_plan(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    first = executor.execute(circle_task(project["id"]))
    plan = executor.verify(first, requirements=[radius_requirement()])
    assert executor.commit(first, acceptance_plan=plan).status == "ok"
    first_scene = service.get_scene(project["id"], version_id=first.candidate.candidate_id)
    second = executor.execute(edit_task(project["id"], first_scene.version_id))
    second_scene = second.workspace.scene()
    stale = plan.assert_deliverable(second_scene.version_id)
    assert stale["allowed"] is False
    assert stale["status"] == "stale"
    verifier = AcceptanceVerifier()
    verifier.verify(plan=plan, scene=second_scene, ledger=second.ledger)
    assert plan.status == "stale"


def test_unknown_object_is_rejected_at_plan_time(tmp_path) -> None:
    _, project, executor, execution = _execution(tmp_path)
    with pytest.raises(ValueError):
        executor.verify(execution, requirements=[radius_requirement(object_id="999")])


def test_evidence_from_another_version_is_not_usable(tmp_path) -> None:
    store, project, executor, execution = _execution(tmp_path)
    other_store = new_store(tmp_path / "other")
    other_project = new_project(other_store)
    other_execution = TaskExecutor(CadToolPlatform(store=other_store)).execute(
        circle_task(other_project["id"])
    )
    plan = executor.verify(execution, requirements=[radius_requirement()])
    plan.obligations[0].evidence_ids = [
        item.evidence_id for item in other_execution.ledger.to_records()
    ]
    plan.obligations[0].status = "pending"
    plan.status = "pending"
    verifier = AcceptanceVerifier()
    verifier.verify(plan=plan, scene=execution.workspace.scene(), ledger=execution.ledger)
    assert plan.obligations[0].status == "unverified"


def test_verified_obligation_without_evidence_is_rejected_by_contract() -> None:
    with pytest.raises(ValueError):
        AcceptanceObligation(
            requirement_id="req:1",
            source_text="r",
            property="radius_mm",
            expected_value=1.0,
            tolerance_mm=0.5,
            capability="measure.radius",
            status="verified",
            evidence_ids=[],
        )


def test_verifier_role_is_required_to_write_status(tmp_path) -> None:
    _, project, executor, execution = _execution(tmp_path)
    planner = AcceptancePlanner()
    plan = planner.build(
        task_id="task:role",
        scene=execution.workspace.scene(),
        requirements=[radius_requirement()],
    )
    with pytest.raises(PermissionError):
        planner.bind_evidence(
            plan=plan,
            scene=execution.workspace.scene(),
            ledger=execution.ledger,
            role="generator",
        )
    with pytest.raises(PermissionError):
        AcceptanceVerifier().verify(
            plan=plan,
            scene=execution.workspace.scene(),
            ledger=execution.ledger,
            role="generator",
        )
