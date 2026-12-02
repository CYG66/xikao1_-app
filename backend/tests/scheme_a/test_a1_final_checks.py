from __future__ import annotations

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


def _five_geometry_workspace(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    platform = CadToolPlatform(store=store, scene_service=service)
    base = service.get_scene(project["id"], version_id="workspace-draft")
    workspace = CandidateWorkspace(
        service=service,
        project_id=project["id"],
        base_scene=base,
        candidate_id="cand:five-objects",
    )
    workspace.geometries = [
        {"id": index, "type": "line", "start": {"x": float(index), "y": 0.0}, "end": {"x": float(index + 1), "y": 0.0}}
        for index in range(1, 6)
    ]
    workspace.logical_objects = [
        {"object_id": "logical:a", "object_type": "line", "geometry_refs": [1, 2]},
        {"object_id": "logical:b", "object_type": "line", "geometry_refs": [3, 4, 5]},
    ]
    workspace.revision = 1
    return project, platform, workspace, EvidenceLedger()


def _count_requirement(object_ids: list[str], expected: float) -> AcceptanceRequirement:
    return AcceptanceRequirement(
        requirement_id="req:count",
        source_text="对象数量",
        source_kind="user",
        object_ids=object_ids,
        property="geometry_count",
        expected_value=expected,
        unit="count",
        tolerance_mm=0.0,
        capability="scene.get",
    )


def _scene_get(platform, project, workspace, ledger, selected=None):
    context = platform.context(
        project["id"], workspace=workspace, ledger=ledger, role="verifier"
    )
    params = {"project_id": project["id"]}
    if selected is not None:
        params["selected_object_ids"] = selected
    return platform.registry.invoke(
        "scene.get", params, context=context, role="verifier"
    )


def test_scene_count_scopes_and_native_logical_distinction(tmp_path) -> None:
    project, platform, workspace, ledger = _five_geometry_workspace(tmp_path)
    scene = workspace.scene()

    full = _scene_get(platform, project, workspace, ledger)
    assert full.status == "ok"
    assert full.result["counts"] == {
        "native_geometry_count": 5,
        "logical_object_count": 2,
        "selected_count": 0,
        "counted_count": 5,
        "count_scope": "scene_native_geometry",
    }
    assert full.evidence["actual_value"] == 5.0
    assert full.evidence["object_ids"] == []
    assert full.evidence["semantic"] == "authoritative_scene_native_geometry_count"

    selected = _scene_get(platform, project, workspace, ledger, ["1", "3"])
    assert selected.status == "ok"
    assert selected.result["counts"]["native_geometry_count"] == 5
    assert selected.result["counts"]["logical_object_count"] == 2
    assert selected.result["counts"]["selected_count"] == 2
    assert selected.result["counted_object_ids"] == ["1", "3"]
    assert selected.evidence["actual_value"] == 2.0
    assert selected.evidence["object_ids"] == ["1", "3"]
    assert selected.evidence["semantic"] == "authoritative_selected_identity_count"

    planner = AcceptancePlanner()
    full_plan = planner.build(
        task_id="task:full-count",
        scene=scene,
        requirements=[_count_requirement([], 5.0)],
    )
    planner.bind_evidence(plan=full_plan, scene=scene, ledger=ledger, role="verifier")
    AcceptanceVerifier().verify(plan=full_plan, scene=scene, ledger=ledger, role="verifier")
    assert full_plan.obligations[0].status == "verified"
    assert full_plan.obligations[0].actual_value == 5.0

    selected_plan = planner.build(
        task_id="task:selected-count",
        scene=scene,
        requirements=[_count_requirement(["1", "3"], 2.0)],
    )
    planner.bind_evidence(plan=selected_plan, scene=scene, ledger=ledger, role="verifier")
    AcceptanceVerifier().verify(
        plan=selected_plan, scene=scene, ledger=ledger, role="verifier"
    )
    assert selected_plan.obligations[0].status == "verified"
    assert selected_plan.obligations[0].actual_value == 2.0

    # A full-scene count has an empty object set and must not satisfy a
    # selected-object obligation, even if the numeric value happens to match.
    cross_ledger = EvidenceLedger()
    _scene_get(platform, project, workspace, cross_ledger)
    cross_plan = planner.build(
        task_id="task:cross-count",
        scene=scene,
        requirements=[_count_requirement(["1", "3"], 2.0)],
    )
    planner.bind_evidence(
        plan=cross_plan, scene=scene, ledger=cross_ledger, role="verifier"
    )
    AcceptanceVerifier().verify(
        plan=cross_plan, scene=scene, ledger=cross_ledger, role="verifier"
    )
    assert cross_plan.obligations[0].status in {"unverified", "failed"}
    assert cross_plan.obligations[0].actual_value is None


def test_scene_count_rejects_unknown_selected_object(tmp_path) -> None:
    project, platform, workspace, ledger = _five_geometry_workspace(tmp_path)
    result = _scene_get(platform, project, workspace, ledger, ["1", "99"])
    assert result.status == "rejected"
    assert result.error_code == "EXECUTION_REJECTED"


def test_three_level_dependency_blocks_descendants_and_keeps_independent_task(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    scope = TaskScope(project_id=project["id"])
    contract = TaskContract(
        task_id="task:three-level",
        source_text="三级依赖",
        project_id=project["id"],
        subtasks=[
            Subtask(
                subtask_id="A",
                kind="edit",
                source_text="A",
                scope=scope,
                expected=ExpectedResult(summary="A"),
                operations=[
                    OperationSpec(
                        operation_id="op:a",
                        tool_id="edit.trim",
                        parameters={"geometry_ids": [1]},
                    )
                ],
            ),
            Subtask(
                subtask_id="B",
                kind="create",
                source_text="B",
                scope=scope,
                depends_on=["A"],
                expected=ExpectedResult(summary="B"),
                operations=[
                    OperationSpec(
                        operation_id="op:b",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 0.0, "y": 0.0}, "radius_mm": 5.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="C",
                kind="create",
                source_text="C",
                scope=scope,
                depends_on=["B"],
                expected=ExpectedResult(summary="C"),
                operations=[
                    OperationSpec(
                        operation_id="op:c",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 10.0, "y": 0.0}, "radius_mm": 5.0},
                    )
                ],
            ),
            Subtask(
                subtask_id="D",
                kind="create",
                source_text="D",
                scope=scope,
                expected=ExpectedResult(summary="D"),
                operations=[
                    OperationSpec(
                        operation_id="op:d",
                        tool_id="construct.circle",
                        parameters={"center": {"x": 20.0, "y": 0.0}, "radius_mm": 5.0},
                    )
                ],
            ),
        ],
    )
    execution = executor.execute(contract)
    states = {item.subtask_id: item.state for item in contract.subtasks}
    assert states == {"A": "failed", "B": "blocked", "C": "blocked", "D": "done"}
    assert contract.status == "failed"
    assert len(execution.workspace.geometries) == 1
    events = {(item["subtask_id"], item["event"]) for item in execution.dependency_events}
    assert ("A", "operation_failed") in events
    assert ("B", "blocked_by_dependency") in events
    assert ("C", "blocked_by_dependency") in events
    assert ("D", "independent_continued_after_failure") in events

    try:
        executor.verify(execution, requirements=[])
    except PermissionError as exc:
        assert "not done" in str(exc)
    else:
        raise AssertionError("failed contract must not be verifiable")


def test_public_tool_catalog_excludes_authority_issuers(tmp_path) -> None:
    project, platform, workspace, ledger = _five_geometry_workspace(tmp_path)
    descriptors = {item["tool_id"]: item for item in platform.registry.descriptors_json()}
    assert "transaction.persist_candidate" in descriptors
    assert not {
        "evidence.issue",
        "ledger.issue",
        "role.issue",
        "context.issue",
        "authorization.issue",
    } & set(descriptors)

    # The transaction capability is descriptor-visible but its only permitted
    # role is the trusted transaction scheduler, not a generator or verifier.
    assert descriptors["transaction.persist_candidate"]["allowed_roles"] == ["transaction"]
    context = platform.context(
        project["id"], workspace=workspace, ledger=ledger, role="transaction"
    )
    params = {
        "candidate_id": workspace.candidate_id,
        "acceptance_plan_id": "plan:absent",
        "expected_geometry_hash": workspace.scene().geometry_hash,
        "expected_scene_revision": workspace.scene().scene_revision,
        "expected_candidate_revision": workspace.scene().candidate_revision,
    }
    for role in ("generator", "verifier"):
        role_context = platform.context(
            project["id"], workspace=workspace, ledger=ledger, role=role
        )
        denied = platform.registry.invoke(
            "transaction.persist_candidate", params, context=role_context, role=role
        )
        assert denied.status == "rejected"
        assert denied.error_code == "PERMISSION_DENIED"

    # Evidence and context issuance are methods on trusted service objects.
    # They have no registry descriptor, so a model can never address them by
    # tool id even when it can read the public catalog.
    assert callable(platform.issue_context)
    assert callable(ledger.issue)
    for tool_id in ("evidence.issue", "ledger.issue", "role.issue", "context.issue"):
        missing = platform.registry.invoke(
            tool_id, {}, context=context, role="transaction"
        )
        assert missing.status == "rejected"
        assert missing.error_code == "TOOL_NOT_FOUND"
