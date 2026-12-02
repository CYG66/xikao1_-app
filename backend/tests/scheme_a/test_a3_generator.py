"""Offline A3 LLM-First loop tests.

These tests prove the dispatch architecture and real CAD tool loop with a
scripted model double.  They do not claim that a real model understands the
language; that remains an unverified capability.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from app.creative_projects import CreativeProjectStore
from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest, LLMFirstGenerator
from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform
from tests.scheme_a.helpers import (
    circle_task,
    new_project,
    new_store,
    radius_requirement,
)


class ScriptedModel:
    provider = "scripted"
    cost_per_request = 0.0

    def __init__(self, actions: list[dict[str, Any]]) -> None:
        self.actions = copy.deepcopy(actions)
        self.calls: list[dict[str, Any]] = []

    def respond(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        if not self.actions:
            return {"action": "failure", "reason": "script exhausted"}
        return self.actions.pop(0)


def _budget(**overrides) -> GenerationBudget:
    values = {
        "max_model_requests": 8,
        "max_tool_calls": 20,
        "max_candidate_operations": 20,
        "max_input_tokens": 200000,
        "max_output_tokens": 200000,
        "max_cost_usd": 1.0,
        "max_elapsed_seconds": 30.0,
        "max_repairs": 2,
    }
    values.update(overrides)
    return GenerationBudget(**values)


def _setup(tmp_path: Path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    service: SceneContextService = platform.scene_service
    return store, project, platform, service


def _request(project_id: str, text: str, **overrides) -> GenerationRequest:
    values = {
        "project_id": project_id,
        "user_text": text,
        "authorized_project_ids": frozenset({project_id}),
        "budget": _budget(),
    }
    values.update(overrides)
    return GenerationRequest(**values)


def _seed_accepted(store, project_id: str, platform) -> None:
    executor = TaskExecutor(platform)
    execution = executor.execute(circle_task(project_id))
    plan = executor.verify(execution, requirements=[radius_requirement()])
    result = executor.commit(execution, acceptance_plan=plan)
    assert result.status == "ok"


def _candidate(result: dict[str, Any]) -> dict[str, Any]:
    assert result["status"] == "completed", result
    return result["candidate_artifact"]


# 1. Unfamiliar natural language enters the unified semantic entry unchanged.
def test_a3_raw_text_reaches_model_without_keyword_routing(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    text = "麻烦弄个方方正正的东西，四十宽二十高，旁边再来个圆滚滚的，半径五"
    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.rectangle", "arguments": {
                "origin": {"x": 0, "y": 0}, "width_mm": 40, "height_mm": 20,
            }},
        ]},
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 60, "y": 10}, "radius_mm": 5,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], text), model
    )
    assert result["status"] == "completed"
    assert result["preflight"]["intent_inferred"] is False
    assert model.calls[0]["messages"][1]["content"] == text
    assert model.calls[0]["messages"][0]["role"] == "system"
    assert len(_candidate(result)["geometries"]) == 2


# 2. Build a multi-entity drawing.
def test_a3_builds_multiple_entities(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "execute_plan", "tasks": [
            {"task_id": "t1", "depends_on": [], "calls": [
                {"tool_id": "construct.rectangle", "arguments": {
                    "origin": {"x": 0, "y": 0}, "width_mm": 40, "height_mm": 20,
                }},
            ]},
            {"task_id": "t2", "depends_on": [], "calls": [
                {"tool_id": "construct.circle", "arguments": {
                    "center": {"x": 70, "y": 10}, "radius_mm": 6,
                }},
            ]},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画一个矩形和一个圆"), model
    )
    assert result["status"] == "completed"
    assert len(_candidate(result)["geometries"]) == 2
    assert result["completed_tasks"] == ["t1", "t2"]


# 3. Query an existing object, then modify it.
def test_a3_queries_existing_scene_then_edits(tmp_path) -> None:
    store, project, platform, service = _setup(tmp_path)
    _seed_accepted(store, project["id"], platform)
    model = ScriptedModel([
        {"action": "query_scene", "selected_object_ids": ["1"]},
        {"action": "tool_calls", "calls": [
            {"tool_id": "edit.translate", "arguments": {
                "geometry_ids": [1], "dx_mm": 10, "dy_mm": 0,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "把刚才那个圆往右挪十毫米"), model
    )
    assert result["status"] == "completed"
    assert result["tool_log"][0]["tool_id"] == "scene.get"
    assert result["tool_log"][0]["status"] == "ok"
    geometry = _candidate(result)["geometries"][0]
    assert geometry["center"]["x"] == pytest.approx(10.0)
    assert result["candidate"]["candidate_revision"] == 1


# 4. Create and edit in one task.
def test_a3_create_and_edit_in_one_task(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "execute_plan", "tasks": [
            {"task_id": "create", "depends_on": [], "calls": [
                {"tool_id": "construct.rectangle", "arguments": {
                    "origin": {"x": 0, "y": 0}, "width_mm": 30, "height_mm": 10,
                }},
            ]},
            {"task_id": "move", "depends_on": ["create"], "calls": [
                {"tool_id": "edit.translate", "arguments": {
                    "geometry_ids": [1], "dx_mm": 5, "dy_mm": 3,
                }},
            ]},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画个方块再挪一下"), model
    )
    assert result["status"] == "completed"
    geometry = _candidate(result)["geometries"][0]
    assert geometry["vertices"][0]["x"] == pytest.approx(5.0)
    assert geometry["vertices"][0]["y"] == pytest.approx(3.0)


# 5. Decide the target after multiple query rounds.
def test_a3_multiple_queries_then_decides_target(tmp_path) -> None:
    store, project, platform, service = _setup(tmp_path)
    _seed_accepted(store, project["id"], platform)
    model = ScriptedModel([
        {"action": "query_scene"},
        {"action": "query_scene", "selected_object_ids": ["1"]},
        {"action": "tool_calls", "calls": [
            {"tool_id": "edit.translate", "arguments": {
                "geometry_ids": [1], "dx_mm": 2, "dy_mm": 0,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "先看看图里有什么，再把它挪两毫米"), model
    )
    assert result["status"] == "completed"
    assert [item["tool_id"] for item in result["tool_log"]].count("scene.get") == 2
    assert len(result["observations"]) == 2


# 6. Use the constraint tool for a real solve.
def test_a3_constraint_solve_uses_real_tool(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 0, "y": 0}, "radius_mm": 5,
            }},
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 50, "y": 20}, "radius_mm": 9,
            }},
        ]},
        {"action": "tool_calls", "calls": [
            {"tool_id": "constraint.solve", "arguments": {
                "constraints": [
                    {"constraint_id": "c1", "kind": "concentric",
                     "target_ref": "a", "reference_ref": "b", "tolerance": 0.001},
                    {"constraint_id": "c2", "kind": "equal_radius",
                     "target_ref": "a", "reference_ref": "b", "tolerance": 0.001},
                ],
                "symbol_table": {"a": [1], "b": [2]},
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "让两个圆同心且一样大"), model
    )
    assert result["status"] == "completed"
    solve_log = next(item for item in result["tool_log"] if item["tool_id"] == "constraint.solve")
    assert solve_log["status"] == "ok"
    assert solve_log["result"]["solve_report"]["verified"] is True
    first, second = _candidate(result)["geometries"]
    assert first["center"]["x"] == pytest.approx(50.0)
    assert first["radius"] == pytest.approx(9.0)
    assert second["center"]["x"] == pytest.approx(50.0)


# 7. A real tool failure is observed, then repaired within the limit.
def test_a3_tool_failure_then_limited_repair(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 0, "y": 0}, "radius_mm": 0,
            }},
        ]},
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 0, "y": 0}, "radius_mm": 5,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画个圆"), model
    )
    assert result["status"] == "completed"
    assert result["repairs"] == 1
    assert result["tool_log"][0]["status"] != "ok"
    assert len(_candidate(result)["geometries"]) == 1


# 8. Ask for clarification rather than guess.
def test_a3_clarifies_ambiguous_request(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "clarify", "message": "请问方块的边长和位置分别是多少？"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画一个合适的方块"), model
    )
    assert result["status"] == "needs_clarification"
    assert "边长" in result["reason"]


# 9. Explicitly reject an unsupported capability.
def test_a3_rejects_unsupported_capability(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "unsupported", "reason": "当前工具未提供通用圆角/倒角"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "给所有角做圆角"), model
    )
    assert result["status"] == "unsupported"
    assert "圆角" in result["reason"]


# 10. An unpublished authority tool is rejected before execution.
def test_a3_unpublished_tool_is_rejected(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "transaction.persist_candidate", "arguments": {
                "candidate_id": "forged", "acceptance_plan_id": "forged",
                "expected_geometry_hash": "x", "expected_scene_revision": 0,
                "expected_candidate_revision": 1,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画一个圆并直接交付"), model
    )
    assert result["status"] == "completed"
    assert result["tool_log"][0]["error_code"] == "TOOL_NOT_EXPOSED"
    assert result["candidate"]["status"] == "draft"


# 11. Non-target objects remain unchanged.
def test_a3_non_target_objects_remain_unchanged(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "execute_plan", "tasks": [
            {"task_id": "a", "depends_on": [], "calls": [
                {"tool_id": "construct.circle", "arguments": {
                    "center": {"x": 0, "y": 0}, "radius_mm": 5, "label": "keep",
                }},
            ]},
            {"task_id": "b", "depends_on": [], "calls": [
                {"tool_id": "construct.circle", "arguments": {
                    "center": {"x": 100, "y": 0}, "radius_mm": 5, "label": "move",
                }},
            ]},
            {"task_id": "c", "depends_on": ["b"], "calls": [
                {"tool_id": "edit.translate", "arguments": {
                    "geometry_ids": [2], "dx_mm": 7, "dy_mm": 0,
                }},
            ]},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "只移动第二个圆七毫米"), model
    )
    geometries = _candidate(result)["geometries"]
    assert geometries[0]["center"]["x"] == pytest.approx(0.0)
    assert geometries[1]["center"]["x"] == pytest.approx(107.0)


# 12. Budget exhaustion stops the loop.
def test_a3_budget_exhaustion_stops_tool_loop(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.line", "arguments": {
                "start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0},
            }},
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 0, "y": 0}, "radius_mm": 5,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画一条线和一个圆", budget=_budget(max_tool_calls=1)), model
    )
    assert result["status"] == "budget_exhausted"
    assert result["tool_calls"] == 1
    assert "max_tool_calls" in result["reason"]


# 13. CAD and physical-device requests remain separately authorized.
def test_a3_mixed_request_keeps_device_boundary(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.line", "arguments": {
                "start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0},
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(
            project["id"], "画一条线，然后让机械臂照着走",
            device_request=True, device_authorized=False,
        ), model
    )
    assert result["status"] == "completed"
    assert result["preflight"]["device_scope"] == "separate_authorization_required"
    assert all(not item["tool_id"].startswith(("device.", "robot.")) for item in result["tool_log"])


# 14. Synonyms are not pre-empted by the legacy route.
def test_a3_synonym_expression_not_preempted_by_legacy_route(tmp_path) -> None:
    store, project, platform, service = _setup(tmp_path)
    _seed_accepted(store, project["id"], platform)
    model = ScriptedModel([
        {"action": "query_scene"},
        {"action": "tool_calls", "calls": [
            {"tool_id": "edit.translate", "arguments": {
                "geometry_ids": [1], "dx_mm": 3, "dy_mm": 0,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    text = "把那个圈圈朝右边稍微微蹭一点点"
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], text), model
    )
    assert result["status"] == "completed"
    assert result["legacy_route_invoked"] is False
    assert model.calls[0]["messages"][1]["content"] == text
    assert _candidate(result)["geometries"][0]["center"]["x"] == pytest.approx(3.0)


# A4 handoff is read-only and carries no acceptance verdict.
def test_a3_a4_interface_is_read_only(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 0, "y": 0}, "radius_mm": 4,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画个半径四的圆"), model
    )
    interface = result["a4_interface"]
    assert interface["read_only"] is True
    assert interface["acceptance_verdict"] is None
    assert interface["candidate"]["geometry_hash"] == result["candidate"]["geometry_hash"]
    assert interface["original_request"]["text"] == "画个半径四的圆"
    assert interface["evidence_ids"]


def test_a3_module_has_no_legacy_route_or_model_sdk_import() -> None:
    import app.scheme_a.a3_generator as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "from .pipeline", "import pipeline", "parse_task", "TaskExecutor",
        "from openai", "from anthropic", "import requests", "import httpx",
    ):
        assert forbidden not in source


def test_a3_missing_budget_blocks_before_model(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([{"action": "output_candidate"}])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画个圆", budget=None), model
    )
    assert result["status"] == "budget_missing"
    assert model.calls == []


def test_a3_real_provider_is_blocked_before_request(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([{"action": "output_candidate"}])
    model.provider = "openai"
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画个圆"), model
    )
    assert result["status"] == "blocked_real_provider"
    assert model.calls == []


def test_a3_unauthorized_project_is_denied(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([{"action": "output_candidate"}])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        GenerationRequest(
            project_id="some-other-project",
            user_text="画个圆",
            authorized_project_ids=frozenset({project["id"]}),
            budget=_budget(),
        ),
        model,
    )
    assert result["status"] == "permission_denied"
    assert model.calls == []


def test_a3_max_model_requests_terminates(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "query_scene"},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "先看看", budget=_budget(max_model_requests=1)), model
    )
    assert result["status"] == "budget_exhausted"
    assert result["model_requests"] == 1


def test_a3_executable_code_payload_is_rejected(tmp_path) -> None:
    _, project, platform, service = _setup(tmp_path)
    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 0, "y": 0}, "radius_mm": 5, "code": "import os",
            }},
        ]},
    ])
    result = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        _request(project["id"], "画个圆"), model
    )
    assert result["status"] == "failed"
    assert "executable-code" in result["reason"]
    assert result["tool_calls"] == 0



