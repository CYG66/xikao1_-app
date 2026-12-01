from __future__ import annotations

import pytest

from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform
from app.scheme_a.pipeline import TaskExecutor

from .helpers import circle_task, new_project, new_store, radius_requirement


def _committed_circle(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    execution = executor.execute(circle_task(project["id"]))
    plan = executor.verify(execution, requirements=[radius_requirement()])
    commit = executor.commit(execution, acceptance_plan=plan)
    assert commit.status == "ok", commit.message
    return store, service, project, execution, plan


def test_scene_context_covers_all_required_fields(tmp_path) -> None:
    store, service, project, execution, _ = _committed_circle(tmp_path)
    scene = service.get_scene(project["id"], version_id=execution.candidate.candidate_id)
    assert scene.project_id == project["id"]
    assert scene.version_id == execution.candidate.candidate_id
    assert scene.candidate_id == execution.candidate.candidate_id
    assert scene.native_version_id
    assert scene.scene_revision
    assert scene.geometry_hash
    assert scene.logical_object_ids == ["obj_circle_1"]
    assert scene.native_geometry_ids == [1]
    assert scene.selected_object_ids == []
    assert scene.coordinate_system["name"] == "drawing_xy"
    assert scene.units == "mm"
    assert scene.candidate_state == "accepted"
    assert [item["level"] for item in scene.authority_chain] == [
        "raw_geometry",
        "logical_object",
        "exact_member",
        "derived_preview",
    ]


def test_object_identity_and_selection_queries_are_read_only(tmp_path) -> None:
    _, service, project, execution, _ = _committed_circle(tmp_path)
    before = service.get_scene(project["id"], version_id=execution.candidate.candidate_id)
    geometry = service.get_object(project["id"], "1", version_id=execution.candidate.candidate_id)
    logical = service.get_object(
        project["id"], "obj_circle_1", object_type="logical_object",
        version_id=execution.candidate.candidate_id,
    )
    selected = service.query_selection(
        project["id"], ["1"], version_id=execution.candidate.candidate_id
    )
    after = service.get_scene(project["id"], version_id=execution.candidate.candidate_id)
    assert geometry["status"] == "found"
    assert geometry["object"]["geometry_type"] == "circle"
    assert logical["status"] == "found"
    assert logical["object"]["native_geometry_ids"] == [1]
    assert [item.object_id for item in selected] == ["1"]
    assert before.geometry_hash == after.geometry_hash


def test_candidate_isolation_does_not_mutate_formal_version(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    service = SceneContextService(store)
    executor = TaskExecutor(CadToolPlatform(store=store))
    base = service.get_scene(project["id"])
    before_variants = len(store.get(project["id"])["variants"])
    execution = executor.execute(circle_task(project["id"]))
    after_execute = store.get(project["id"])
    assert len(after_execute["variants"]) == before_variants
    assert service.get_scene(project["id"]).geometry_hash == base.geometry_hash
    assert execution.candidate.candidate_id not in {
        item.get("id") for item in after_execute["variants"]
    }
    with pytest.raises(KeyError):
        service.get_scene(project["id"], version_id=execution.candidate.candidate_id)


def test_diff_versions_reports_real_geometry_delta(tmp_path) -> None:
    store, service, project, execution, _ = _committed_circle(tmp_path)
    base_hash = execution.candidate.base_geometry_hash
    diff = service.diff_versions(
        project["id"], "workspace-draft", execution.candidate.candidate_id
    )
    assert diff["same_geometry_hash"] is False
    assert diff["left_geometry_hash"] == base_hash
    assert diff["added_geometry_ids"] == [1]
    assert diff["removed_geometry_ids"] == []
