"""CORE-E2E-OFFLINE-01: production HTTP chain coverage.

The model's structured response is simulated.  Everything after the model
boundary runs through the real FastAPI route, AgentService, construction
interpreter, geometry executor, independent acceptance, candidate commit and
candidate-visibility gate.  No acceptance verdict or saved geometry is mocked.
"""
from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path

import pytest


def _payload(source: str, plan: dict) -> dict:
    return {
        "schema_version": "cad.construction-interpretation.v1",
        "is_construction_request": True,
        "plan": plan,
        "evidence_text": [source],
        "assumptions": [],
        "confidence": 0.99,
    }


def _circle_plan(radius_m: float = 0.01, center: tuple[float, float] = (0.0, 0.0),
                 diameter_m: float | None = None, steps: int = 1) -> dict:
    steps_payload = []
    assertions = []
    for index in range(steps):
        ref = f"circle-{index + 1}"
        cx = center[0] + index * 0.05
        steps_payload.append({
            "op": "add_circle", "step_id": ref, "output_ref": ref,
            "layer_id": 1, "semantic": {"label": "圆", "object_id": ref},
            "center": {"x": cx, "y": center[1]}, "radius": radius_m,
        })
        assertions.append({
            "kind": "bounds_size", "assertion_id": f"size-{index + 1}",
            "target_ref": ref, "width": diameter_m or radius_m * 2,
            "height": diameter_m or radius_m * 2, "tolerance": 1e-6,
        })
    return {
        "schema_version": "cad.construction-plan.v1", "units": "m",
        "steps": steps_payload, "assertions": assertions,
    }


def _constrained_plan() -> dict:
    return {
        "schema_version": "cad.construction-plan.v1", "units": "mm",
        "constraint_backend": "planegcs",
        "steps": [
            {"op": "add_circle", "step_id": "a", "output_ref": "a",
             "layer_id": 1, "semantic": {"label": "圆A", "object_id": "a"},
             "center": {"x": 0, "y": 0}, "radius": 2},
            {"op": "add_circle", "step_id": "b", "output_ref": "b",
             "layer_id": 1, "semantic": {"label": "圆B", "object_id": "b"},
             "center": {"x": 10, "y": 0}, "radius": 2},
            {"op": "add_circle", "step_id": "c", "output_ref": "c",
             "layer_id": 1, "semantic": {"label": "圆C", "object_id": "c"},
             "center": {"x": 40, "y": 0}, "radius": 2},
        ],
        "constraints": [
            {"kind": "center_distance", "constraint_id": "ab",
             "target_ref": "A", "reference_ref": "B", "distance": 5},
            {"kind": "center_distance", "constraint_id": "bc",
             "target_ref": "B", "reference_ref": "C", "distance": 20},
        ],
    }


class _Harness:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        from fastapi.testclient import TestClient

        from app import agent_http_service, agent_service
        from app.conversation_memory import ConversationMemoryStore
        from app.creative_projects import CreativeProjectStore
        from app.main import app

        self.agent_service = agent_service
        self.agent_http_service = agent_http_service
        self.store_path = Path(tmp_path) / "projects.json"
        self.store = CreativeProjectStore(self.store_path)
        self.memory = ConversationMemoryStore(Path(tmp_path) / "memory.json")
        self.state: dict[str, str | None] = {"phase": "create"}
        self.frozen: dict | None = None
        self.use_real_intent = False
        self._real_resolve_intent = agent_service.robot_agent.resolve_intent

        monkeypatch.setattr(agent_service.robot_agent, "mode", "local")
        monkeypatch.setattr(agent_service.robot_agent, "api_keys", {})
        monkeypatch.setattr(agent_service.robot_agent, "resolve_intent", self.route)
        monkeypatch.setattr(
            agent_service.robot_agent, "_interpret_cad_construction_plan",
            lambda _message, mode=None: deepcopy(self.frozen),
        )
        monkeypatch.setattr(agent_service, "get_creative_project_store", lambda: self.store)
        monkeypatch.setattr(agent_http_service, "get_creative_project_store", lambda: self.store)
        monkeypatch.setattr(agent_service, "conversation_memory", self.memory)
        monkeypatch.setattr(agent_http_service, "conversation_memory", self.memory)
        self.client = TestClient(app)

    def route(self, *args, **kwargs):
        if self.use_real_intent:
            return self._real_resolve_intent(*args, **kwargs)
        if self.state["phase"] == "create":
            return {"name": "drawing_design", "tool_family": "cad",
                    "operation": "create", "decision_source": "core_e2e_create"}
        if self.state["phase"] == "clarify":
            return {"name": "drawing_design", "tool_family": "cad",
                    "operation": "create", "decision_source": "core_e2e_clarify",
                    "clarification_required": True,
                    "clarification_question": "请提供圆的直径。"}
        return {"name": "drawing_design", "tool_family": "cad",
                "operation": "modify", "decision_source": "incremental_cad_edit",
                "selected_project_id": self.state.get("project_id"),
                "selected_variant_id": self.state.get("variant_id"),
                "drawing_selection": {
                    "project_id": self.state.get("project_id"),
                    "variant_id": self.state.get("variant_id"),
                    "scope": "entity", "geometry_ids": [1], "instance_id": 1,
                }}

    def freeze(self, source: str, plan: dict) -> dict:
        from app.cad_construction_interpreter import interpret_construction_request
        self.frozen = interpret_construction_request(
            source, model_callback=lambda *_: _payload(source, plan),
            force_structured_model=True,
        )
        return self.frozen

    def chat(self, message: str, conversation: str, **extra):
        body = {"message": message, "mode": "advanced",
                "conversation_id": conversation, "client_id": "core-e2e"}
        body.update(extra)
        response = self.client.post("/api/agent/chat", json=body)
        assert response.status_code == 200, response.text
        return response.json()


def test_create_delivers_visible_candidate_and_persists(tmp_path, monkeypatch) -> None:
    source = "请画一个直径20毫米的圆，圆心在(0,0)，坐标单位为毫米"
    harness = _Harness(tmp_path, monkeypatch)
    harness.use_real_intent = True
    route = harness._real_resolve_intent(source, "advanced", [])
    assert route.get("decision_source") == "deterministic_generic_cad_creation", route
    frozen = harness.freeze(source, _circle_plan(0.01, (0.0, 0.0), 0.02))
    assert frozen["status"] == "ready", frozen
    body = harness.chat(source, "core-e2e-create")
    assert body["ok"] is True, body.get("message")
    assert body["candidate_visibility"]["status"] == "visible"
    assert body["candidate_binding"]["variant_id"] == str(body["variant"]["id"])
    assert body["variant"]["geometries"][0]["radius"] == pytest.approx(10.0)
    assert body["variant"]["acceptance_summary"]["status"] == "passed"
    assert body["variant"]["acceptance_summary"]["review_required"] is not True
    project = harness.store.get(str(body["project_id"]))
    assert project is not None and project["variants"]
    assert project["variants"][0]["geometries"][0]["radius"] == pytest.approx(10.0)

    harness.state.update(project_id=str(body["project_id"]),
                         variant_id=str(body["variant"]["id"]), phase="edit")
    harness.use_real_intent = False
    edited = harness.chat("把选中的图形向右移动2毫米", "core-e2e-create",
                          project_id=str(body["project_id"]))
    assert edited["ok"] is True, edited.get("message")
    assert edited["candidate_visibility"]["status"] == "visible"
    assert str(edited["variant"]["id"]) != str(body["variant"]["id"])
    assert str(edited["variant"]["parent_variant_id"]) == str(body["variant"]["id"])
    assert edited["variant"]["geometries"][0]["center"]["x"] == pytest.approx(2.0)
    assert body["variant"]["geometries"][0]["center"]["x"] == pytest.approx(0.0)
    assert harness.store.get(str(body["project_id"]))["variants"][0]["geometries"][0]["center"]["x"] == pytest.approx(0.0)
    import json
    print("E2E_CREATE_EVIDENCE=" + json.dumps({
        "http_ok": body["ok"],
        "candidate_visibility": body["candidate_visibility"]["status"],
        "acceptance_status": body["variant"]["acceptance_summary"]["status"],
        "review_required": body["variant"]["acceptance_summary"]["review_required"],
        "radius_mm": body["variant"]["geometries"][0]["radius"],
        "edit_parent_variant_id": edited["variant"]["parent_variant_id"],
        "edited_center_x_mm": edited["variant"]["geometries"][0]["center"]["x"],
        "parent_center_x_mm_after_reload": harness.store.get(str(body["project_id"]))["variants"][0]["geometries"][0]["center"]["x"],
        "delivery_status": edited["candidate_visibility"]["status"],
    }, ensure_ascii=False, sort_keys=True))


def test_invalid_plan_returns_clarification_without_candidate(tmp_path, monkeypatch) -> None:
    source = "新建一个直径20毫米的圆，圆心在(0,0)，坐标单位为毫米"
    harness = _Harness(tmp_path, monkeypatch)
    plan = _circle_plan(0.01, (0.0, 0.0), 0.02)
    plan["assertions"][0]["width"] = 0.05
    frozen = harness.freeze(source, plan)
    assert frozen["status"] == "invalid", frozen
    body = harness.chat(source, "core-e2e-invalid")
    assert body["ok"] is False
    assert "确认是否新建" in body["message"]
    assert body.get("clarification_persisted") is True
    assert harness.store.list() != []


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Production defect: has_compound_primitives clears clarification, but "
        "the persistence branch still calls _persist_clarification_requirements"
        " with None before the explicit-failure guard."
    ),
)
def test_invalid_compound_plan_hits_persistence_boundary_defect(tmp_path, monkeypatch) -> None:
    source = "新建两个圆并排，直径均为20毫米，圆心分别在(0,0)和(50,0)，坐标单位为毫米"
    harness = _Harness(tmp_path, monkeypatch)
    plan = _circle_plan(0.01, (0.0, 0.0), 0.02, steps=2)
    plan["assertions"][0]["width"] = 0.05
    frozen = harness.freeze(source, plan)
    assert frozen["status"] == "invalid", frozen
    body = harness.chat(source, "core-e2e-invalid-compound")
    assert body["ok"] is False
    assert body.get("error_code") == "candidate_generation_failed"


def test_clarification_returns_question_before_any_candidate(tmp_path, monkeypatch) -> None:
    harness = _Harness(tmp_path, monkeypatch)
    harness.state["phase"] = "clarify"
    body = harness.chat("帮我画一个圆", "core-e2e-clarify")
    assert body["ok"] is True
    assert "直径" in body["message"]
    assert harness.store.list() == []


@pytest.mark.skipif(
    os.environ.get("XLINE_CONSTRAINT_GRAPH", "").strip().lower() not in {"1", "true", "on", "yes"},
    reason="B4 candidate native configuration is not enabled",
)
def test_graph_production_path_solves_constraints_and_persists(tmp_path, monkeypatch) -> None:
    source = "新建三个圆，圆心分别在(0,0)、(10,0)、(40,0)，坐标单位为毫米，并约束圆A与圆B中心距5毫米、圆B与圆C中心距20毫米"
    harness = _Harness(tmp_path, monkeypatch)
    frozen = harness.freeze(source, _constrained_plan())
    assert frozen["status"] == "ready", frozen
    body = harness.chat(source, "core-e2e-graph")
    assert body["ok"] is True, body.get("message")
    assert body["candidate_visibility"]["status"] in {"visible", "draft_review"}
    project = harness.store.get(str(body["project_id"]))
    assert project is not None and project["variants"]
    variant = (
        body["variant"] if isinstance(body.get("variant"), dict)
        else project["variants"][-1]
    )
    solve = (
        (variant.get("assessment") or {}).get("construction_validation", {})
        .get("constraint_solve") or {}
    )
    assert solve.get("native_result", {}).get("mode") == "constraint_graph"
    assert solve.get("verified") is True
    centers = [item["center"]["x"] for item in variant["geometries"]]
    assert centers == pytest.approx([15.0, 20.0, 40.0])
    import json
    print("E2E_GRAPH_EVIDENCE=" + json.dumps({
        "http_ok": body["ok"],
        "candidate_visibility": body["candidate_visibility"]["status"],
        "native_mode": solve.get("native_result", {}).get("mode"),
        "verified": solve.get("verified"),
        "center_x_mm": centers,
        "persisted_variants": len(project["variants"]),
    }, ensure_ascii=False, sort_keys=True))


def test_persistence_failure_is_classified_and_not_delivered(tmp_path, monkeypatch) -> None:
    source = "新建一个直径20毫米的圆，圆心在(0,0)，坐标单位为毫米"
    harness = _Harness(tmp_path, monkeypatch)
    harness.freeze(source, _circle_plan(0.01, (0.0, 0.0), 0.02))

    from app.cad_construction_commit import ConstructionCommitError

    def fail(*_args, **_kwargs):
        raise ConstructionCommitError("simulated store write failure")

    monkeypatch.setattr(harness.agent_service, "commit_construction_interpretation", fail)
    body = harness.chat(source, "core-e2e-persist-fail")
    assert body["ok"] is False
    assert body["error_code"] == "candidate_persistence_failed"
    assert body["failure_category"] == "persistence_failure"
    assert body.get("variant") is None
    assert harness.store.list() == []
