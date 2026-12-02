"""Build A3 offline loop evidence from real tool calls with a scripted model."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.creative_projects import CreativeProjectStore
from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest, LLMFirstGenerator
from app.scheme_a.pipeline import TaskExecutor
from app.scheme_a.tools import CadToolPlatform
from app.scheme_a.contracts import SceneContext
from tests.scheme_a.helpers import circle_task, new_project, new_store, radius_requirement


class ScriptedModel:
    provider = "scripted"
    cost_per_request = 0.0

    def __init__(self, actions):
        self.actions = copy.deepcopy(actions)
        self.calls = 0

    def respond(self, **kwargs):
        self.calls += 1
        return self.actions.pop(0)


def budget(**overrides) -> GenerationBudget:
    values = dict(
        max_model_requests=8, max_tool_calls=20, max_candidate_operations=20,
        max_input_tokens=200000, max_output_tokens=200000,
        max_cost_usd=1.0, max_elapsed_seconds=30.0, max_repairs=2,
    )
    values.update(overrides)
    return GenerationBudget(**values)


def request(project_id: str, text: str, **overrides) -> GenerationRequest:
    values = dict(
        project_id=project_id, user_text=text,
        authorized_project_ids=frozenset({project_id}), budget=budget(),
    )
    values.update(overrides)
    return GenerationRequest(**values)


def seed_accepted(store, project_id: str, platform) -> None:
    executor = TaskExecutor(platform)
    execution = executor.execute(circle_task(project_id))
    plan = executor.verify(execution, requirements=[radius_requirement()])
    assert executor.commit(execution, acceptance_plan=plan).status == "ok"


def summarise(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": result["status"],
        "legacy_route_invoked": result["legacy_route_invoked"],
        "preflight": result.get("preflight"),
        "model_requests": result.get("model_requests"),
        "tool_calls": result.get("tool_calls"),
        "candidate_operations": result.get("candidate_operations"),
        "repairs": result.get("repairs"),
        "geometry_count": (result.get("candidate") or {}).get("geometry_count"),
        "geometry_hash": (result.get("candidate") or {}).get("geometry_hash"),
        "tool_log": [
            {
                "tool_id": item.get("tool_id"),
                "status": item.get("status"),
                "error_code": item.get("error_code"),
            }
            for item in result.get("tool_log", [])
        ],
        "a4_read_only": (result.get("a4_interface") or {}).get("read_only"),
        "acceptance_verdict": (result.get("a4_interface") or {}).get("acceptance_verdict"),
        "evidence_count": len(result.get("evidence_ids") or []),
    }


def main() -> None:
    store = new_store(Path(tempfile.mkdtemp()))
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    service = platform.scene_service
    generator = LLMFirstGenerator(platform=platform, scene_service=service)

    scenarios: dict[str, Any] = {}

    model = ScriptedModel([
        {"action": "execute_plan", "tasks": [
            {"task_id": "rect", "depends_on": [], "calls": [
                {"tool_id": "construct.rectangle", "arguments": {
                    "origin": {"x": 0, "y": 0}, "width_mm": 40, "height_mm": 20,
                }},
            ]},
            {"task_id": "circle", "depends_on": [], "calls": [
                {"tool_id": "construct.circle", "arguments": {
                    "center": {"x": 70, "y": 10}, "radius_mm": 6,
                }},
            ]},
        ]},
        {"action": "output_candidate"},
    ])
    scenarios["create_multi_entity"] = summarise(generator.generate(
        request(project["id"], "画一个矩形，再在右边画一个圆"), model
    ))

    seed_accepted(store, project["id"], platform)
    accepted = service.get_scene(project["id"])
    model = ScriptedModel([
        {"action": "query_scene", "selected_object_ids": ["1"]},
        {"action": "tool_calls", "calls": [
            {"tool_id": "edit.translate", "arguments": {
                "geometry_ids": [1], "dx_mm": 10, "dy_mm": 0,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    scenarios["query_then_edit"] = summarise(generator.generate(
        request(project["id"], "把刚才那个圆向右移动十毫米", version_id=accepted.version_id), model
    ))

    project = new_project(store)
    generator = LLMFirstGenerator(platform=platform, scene_service=service)

    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 0, "y": 0}, "radius_mm": 0,
            }},
        ]},
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 100, "y": 0}, "radius_mm": 5,
            }},
        ]},
        {"action": "output_candidate"},
    ])
    scenarios["repair_after_real_failure"] = summarise(generator.generate(
        request(project["id"], "画一个圆"), model
    ))

    model = ScriptedModel([
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.line", "arguments": {
                "start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0},
            }},
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": 0, "y": 0}, "radius_mm": 5,
            }},
        ]},
    ])
    scenarios["budget_exhausted"] = summarise(generator.generate(
        request(project["id"], "画一条线和一个圆", budget=budget(max_tool_calls=1)), model
    ))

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
    scenarios["unpublished_transaction_denied"] = summarise(generator.generate(
        request(project["id"], "画个圆并直接交付"), model
    ))

    model = ScriptedModel([
        {"action": "clarify", "message": "请问方块放在哪里？"},
    ])
    scenarios["clarification"] = summarise(generator.generate(
        request(project["id"], "画一个合适的方块"), model
    ))

    payload = {
        "schema": "scheme_a.a3.offline_loop_evidence.v1",
        "route": "llm_first",
        "model_provider": "scripted",
        "real_model_called": False,
        "live_replay_worker_started": False,
        "device_started": False,
        "scenarios": scenarios,
    }
    assert scenarios["create_multi_entity"]["status"] == "completed"
    assert scenarios["create_multi_entity"]["geometry_count"] == 2
    assert scenarios["query_then_edit"]["status"] == "completed"
    assert scenarios["repair_after_real_failure"]["repairs"] == 1
    assert scenarios["budget_exhausted"]["status"] == "budget_exhausted"
    assert scenarios["unpublished_transaction_denied"]["tool_log"][0]["error_code"] == "TOOL_NOT_EXPOSED"
    assert scenarios["clarification"]["status"] == "needs_clarification"
    assert all(item["legacy_route_invoked"] is False for item in scenarios.values())

    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("evidence") / "a3_offline_loop.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()


