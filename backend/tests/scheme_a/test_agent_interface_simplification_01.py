"""R01-R05 contract replay and interface-simplification regressions.

These are offline tests.  They replay the archived L0-05 failure shapes
without sending a model request and without weakening any security gate.
"""
from __future__ import annotations

from pathlib import Path

from app.scheme_a.a3_generator import (
    GenerationBudget,
    GenerationRequest,
    LLMFirstGenerator,
)
from app.scheme_a.a4_verifier import _ALLOWED_READONLY
from app.scheme_a.a5_orchestrator import (
    DualAgentBudget,
    DualAgentOrchestrator,
    DualAgentRequest,
)
from app.scheme_a.agent_control import (
    provider_function_name,
    resolve_registered_tool_id,
)
from app.scheme_a.live_runtime import tool_provider_payload
from app.scheme_a.scene import SceneContextService
from app.scheme_a.tools import CadToolPlatform
from evaluations.SCHEME_A_LIVE_PILOT_00.run_l0_live_05 import _external_verdict
from tests.scheme_a.helpers import new_project, new_store


class Scripted:
    provider = "scripted"
    cost_per_request = 0.0

    def __init__(self, actions):
        self.actions = list(actions)
        self.calls = []

    def respond(self, **kwargs):
        self.calls.append(kwargs)
        if not self.actions:
            return {"action": "failure", "reason": "script exhausted"}
        return self.actions.pop(0)


def _setup(tmp_path: Path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    service: SceneContextService = platform.scene_service
    return project, platform, service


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


def _contract(task_id="t-line-1") -> dict:
    return {
        "task_id": task_id,
        "operation": "create",
        "source_text": "画一条从 (0,0) 到 (100,0) 的水平直线",
        "quantity": 1,
        "scope": "objects",
    }


def _plan(tool_id="construct.line", contract=True):
    task = {
        "task_id": "t-line-1",
        "depends_on": [],
        "calls": [{
            "tool_id": tool_id,
            "arguments": {
                "start": {"x": 0.0, "y": 0.0},
                "end": {"x": 100.0, "y": 0.0},
            },
        }],
    }
    if contract:
        task["contract"] = _contract()
    return {"action": "execute_plan", "tasks": [task]}


def _request(project_id: str, **overrides) -> GenerationRequest:
    values = {
        "project_id": project_id,
        "user_text": "画一条从 (0,0) 到 (100,0) 的水平直线",
        "authorized_project_ids": frozenset({project_id}),
        "budget": _budget(),
        "require_structured_task_contracts": True,
    }
    values.update(overrides)
    return GenerationRequest(**values)


def _a5_request(project, **overrides) -> DualAgentRequest:
    values = {
        "project_id": project["id"],
        "user_text": "画一个半径五毫米的圆",
        "authorized_project_ids": frozenset({project["id"]}),
        "budget": DualAgentBudget(
            max_model_requests=24,
            max_generation_requests=24,
            max_verification_requests=24,
        ),
    }
    values.update(overrides)
    return DualAgentRequest(**values)


def test_r01_structured_catalog_hides_bare_mutators_but_keeps_capability(tmp_path) -> None:
    store = new_store(tmp_path)
    platform = CadToolPlatform(store=store)
    tools, names, _ = tool_provider_payload(platform, "generator", structured=True)
    exposed = {item["function"]["name"] for item in tools}
    assert "agent__execute_plan" in exposed
    assert "construct__line" not in exposed
    assert "edit__translate" not in exposed
    # The capability remains in the registry and is reachable by exact inner id.
    internal_ids = {
        item["tool_id"] for item in platform.registry.descriptors_json()
    }
    assert "construct.line" in internal_ids


def test_r02_one_naming_authority_and_exact_only_resolution() -> None:
    assert provider_function_name("construct.line") == "construct__line"
    assert provider_function_name("measure.length") == "measure__length"
    assert provider_function_name("agent.execute_plan") == "agent__execute_plan"
    known = {"construct.line", "edit.translate", "measure.length"}
    assert resolve_registered_tool_id("construct.line", known) == "construct.line"
    assert resolve_registered_tool_id("construct__line", known) == "construct.line"
    assert resolve_registered_tool_id("measure__length", known) == "measure.length"
    # No suffix, fuzzy or case-insensitive guessing.
    assert resolve_registered_tool_id("line", known) is None
    assert resolve_registered_tool_id("construct__lin", known) is None
    assert resolve_registered_tool_id("Construct.Line", known) is None


def test_r02_verifier_measure_accepts_only_exact_provider_or_internal_id() -> None:
    assert resolve_registered_tool_id("measure.length", _ALLOWED_READONLY) == "measure.length"
    assert resolve_registered_tool_id("measure__length", _ALLOWED_READONLY) == "measure.length"
    assert resolve_registered_tool_id("measure__len", _ALLOWED_READONLY) is None
    assert resolve_registered_tool_id("construct.line", _ALLOWED_READONLY) is None


def test_r01_archived_direct_construct_is_corrected_in_phase_then_plan_commits(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    generator = LLMFirstGenerator(
        platform=platform, scene_service=platform.scene_service,
    )
    model = Scripted([
        {"action": "tool_calls", "calls": [{
            "tool_id": "construct.line",
            "arguments": {"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}},
        }]},
        _plan(tool_id="construct__line"),
        {"action": "output_candidate"},
    ])
    result = generator.generate(_request(project["id"]), model)

    assert result["status"] == "completed", result
    assert result["protocol_corrections"] == 1
    assert any(
        item.startswith("protocol_error:DIRECT_MUTATION_NOT_EXPOSED")
        for item in result["diagnostics"]
    )
    assert result["candidate_artifact"]["geometries"][0]["end"]["x"] == 100.0


def test_r03_missing_contract_is_correctable_without_losing_workspace(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    generator = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service)
    model = Scripted([
        _plan(contract=False),
        _plan(contract=True),
        {"action": "output_candidate"},
    ])
    result = generator.generate(_request(project["id"]), model)

    assert result["status"] == "completed", result
    assert result["protocol_corrections"] == 1
    assert any(
        item.startswith("protocol_error:STRUCTURED_TASK_CONTRACT_REQUIRED")
        for item in result["diagnostics"]
    )
    assert len(result["candidate_artifact"]["geometries"]) == 1


def test_r03_bad_arguments_are_correctable_and_do_not_execute(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    generator = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service)
    bad = _plan()
    bad["tasks"][0]["calls"][0]["arguments"] = "not-an-object"
    model = Scripted([
        bad,
        _plan(),
        {"action": "output_candidate"},
    ])
    result = generator.generate(_request(project["id"]), model)

    assert result["status"] == "completed", result
    assert result["protocol_corrections"] == 1
    assert any(
        item.startswith("protocol_error:CALL_ARGUMENTS_INVALID")
        for item in result["diagnostics"]
    )
    assert result["candidate_artifact"]["geometries"][0]["type"] == "line"


def test_r03_dependency_cycle_is_rejected_before_any_mutation(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    generator = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service)
    cycle = {
        "action": "execute_plan",
        "tasks": [
            {
                "task_id": "a", "depends_on": ["b"], "calls": [{
                    "tool_id": "construct.line",
                    "arguments": {"start": {"x": 0, "y": 0}, "end": {"x": 10, "y": 0}},
                }], "contract": _contract("a"),
            },
            {
                "task_id": "b", "depends_on": ["a"], "calls": [{
                    "tool_id": "construct.line",
                    "arguments": {"start": {"x": 0, "y": 10}, "end": {"x": 10, "y": 10}},
                }], "contract": _contract("b"),
            },
        ],
    }
    model = Scripted([cycle, _plan(), {"action": "output_candidate"}])
    result = generator.generate(_request(project["id"]), model)

    assert result["status"] == "completed", result
    assert any(
        item.startswith("protocol_error:PLAN_DEPENDENCY_CYCLE")
        for item in result["diagnostics"]
    )
    # Only the second, valid task created geometry.
    assert len(result["candidate_artifact"]["geometries"]) == 1


def test_r02_query_tools_returns_canonical_provider_name_and_entrypoint(tmp_path) -> None:
    store = new_store(tmp_path)
    platform = CadToolPlatform(store=store)
    generator = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service)
    view = generator._query_tools(
        {"tool_ids": ["construct.line"]},
        {"_require_structured_task_contracts": True},
    )
    item = view["tools"][0]
    assert item["tool_id"] == "construct__line"
    assert item["internal_tool_id"] == "construct.line"
    assert item["invocation"] == "agent__execute_plan"
    assert item["direct_mutation_allowed"] is False


def test_r04_failed_initial_generation_does_not_consume_geometry_repair(tmp_path) -> None:
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    orchestrator = DualAgentOrchestrator(platform=platform)
    result = orchestrator.run(
        _a5_request(project),
        Scripted([{"action": "failure", "reason": "no candidate"}]),
        Scripted([]),
    )

    assert result["status"] == "generation_failed", result
    assert result["global_usage"]["repairs"] == 0
    assert result["global_usage"]["repair_generation_requests"] == 0
    assert len(result["attempts"]) == 1
    assert platform.store.get(project["id"])["variants"] == []


def test_r05_draft_geometry_is_not_a_full_task_pass() -> None:
    evaluation = _external_verdict(
        {"geometries": [{
            "type": "line",
            "start": {"x": 0, "y": 0},
            "end": {"x": 100, "y": 0},
        }]},
        "draft_candidate_artifact",
    )
    assert evaluation["draft_geometry_verified"] is True
    assert evaluation["acceptance_verified"] is False
    assert evaluation["submission_verified"] is False
    assert evaluation["readback_verified"] is False
    assert evaluation["full_task_verified"] is False
    assert evaluation["verified"] is False
