"""L1-PILOT-01 closure tests for R01 discovery and R02 correction.

The R02 cases use the real ``LiveModelAdapter`` with a fake provider
transport.  They therefore exercise native function-call parsing, control
schema validation, bounded protocol correction and the A5 handoff rather than
the legacy scripted-action shortcut.
"""
from __future__ import annotations

import json

import pytest

from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT
from app.scheme_a.a5_orchestrator import (
    DualAgentBudget,
    DualAgentOrchestrator,
    DualAgentRequest,
)
from app.scheme_a.agent_control import provider_function_name
from app.scheme_a.execution_trace import ExecutionTrace
from app.scheme_a.live_provider import (
    GENERATOR_PROMPT_SHA_ENV,
    GENERATOR_TOOLS_SHA_ENV,
    LIVE_SEND_ENV,
    MESSAGE_BUILDER_ENV,
    MESSAGE_BUILDER_VERSION,
    VERIFIER_PROMPT_SHA_ENV,
    VERIFIER_TOOLS_SHA_ENV,
    LivePilotPolicy,
    LiveUsageLedger,
    ModelOutputRejected,
    canonical_hash,
)
from app.scheme_a.live_runtime import (
    LiveModelAdapter,
    _role_descriptors,
    tool_provider_payload,
)
from app.scheme_a.tools import CadToolPlatform
from tests.scheme_a.helpers import new_project, new_store

CASE_ID = "L0-01"
CASE_TEXT = (
    "在空白草图中创建一条从原点 (0,0) 到 (100,0) 的水平直线，"
    "长度 100 mm；只创建这一条直线，不要添加其他对象。"
)
S1 = "在空白草图中创建一条从原点 (0,0) 到 (100,0) 的水平直线"
S2 = "长度 100 mm"
S3 = "只创建这一条直线，不要添加其他对象"
RUN_ID = "SCHEME-A-L1-CLOSURE"
CODE_VERSION = "l1-interface-closure"


def _usage():
    return {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}


def _native(calls, prefix):
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": f"{prefix}-{index}",
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    }
                    for index, (name, args) in enumerate(calls)
                ],
            },
            "finish_reason": "tool_calls",
        }],
        "usage": _usage(),
        "model": "deepseek-flash",
    }


class _Transport:
    def __init__(self, generator, verifier):
        self.payloads = []
        self.counts = {"generator": 0, "verifier": 0}
        self.scripts = {"generator": list(generator), "verifier": list(verifier)}

    def open(self, payload):
        self.payloads.append(payload)
        system = str(payload["messages"][0].get("content") or "")
        role = "generator" if system == GENERATOR_SYSTEM_PROMPT else "verifier"
        index = self.counts[role]
        self.counts[role] += 1
        assert index < len(self.scripts[role]), f"unscripted {role} turn {index}"
        return object(), self.scripts[role][index]

    @staticmethod
    def unpack(result):
        return result

    @staticmethod
    def read_body(response, connection, deadline):
        return json.dumps(response, ensure_ascii=False)

    @staticmethod
    def close(connection, response):
        return None


def _policy(platform):
    _, _, generator_tools = tool_provider_payload(
        platform, "generator", structured=True
    )
    _, _, verifier_tools = tool_provider_payload(platform, "verifier")
    env = {
        LIVE_SEND_ENV: "1",
        "SCHEME_A_LIVE_RUN_ID": RUN_ID,
        "SCHEME_A_LIVE_MODEL": "deepseek-flash",
        "SCHEME_A_LIVE_CODE_VERSION": CODE_VERSION,
        "SCHEME_A_LIVE_PROMPT_SHA256": f"{CASE_ID}={canonical_hash(CASE_TEXT)}",
        GENERATOR_PROMPT_SHA_ENV: canonical_hash(GENERATOR_SYSTEM_PROMPT),
        VERIFIER_PROMPT_SHA_ENV: canonical_hash(VERIFIER_SYSTEM_PROMPT),
        GENERATOR_TOOLS_SHA_ENV: generator_tools,
        VERIFIER_TOOLS_SHA_ENV: verifier_tools,
        MESSAGE_BUILDER_ENV: MESSAGE_BUILDER_VERSION,
        "SCHEME_A_LIVE_CASE_IDS": CASE_ID,
        "SCHEME_A_LIVE_REQUEST_LIMIT": "20",
        "SCHEME_A_LIVE_INPUT_TOKENS": "300000",
        "SCHEME_A_LIVE_OUTPUT_TOKENS": "40000",
        "SCHEME_A_LIVE_COST_USD": "0.30",
        "SCHEME_A_LIVE_WALL_SECONDS": "300",
        "SCHEME_A_LIVE_INPUT_USD_PER_MTOK": "0.30",
        "SCHEME_A_LIVE_OUTPUT_USD_PER_MTOK": "1.20",
    }
    return LivePilotPolicy.from_env(env)


def _adapter(platform, tmp_path, generator, verifier, role="generator"):
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    trace = ExecutionTrace(tmp_path / "trace.jsonl", run_id=RUN_ID, case_id=CASE_ID)
    transport = _Transport(generator, verifier)
    return LiveModelAdapter(
        role=role, policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True, trace=trace,
    )


def _valid_plan():
    return {
        "tasks": [{
            "task_id": "line",
            "calls": [{
                "tool_id": provider_function_name("construct.line"),
                "arguments": {
                    "start": {"x": 0.0, "y": 0.0},
                    "end": {"x": 100.0, "y": 0.0},
                },
            }],
            "contract": {
                "operation": "create",
                "source_text": S1,
                "quantity": 1,
                "scope": "scene",
            },
        }],
    }


def _obligations():
    def item(rid, prop, expected, unit, objects):
        return {
            "requirement_id": rid, "property": prop, "source": "user",
            "source_text": S1 if rid not in {"r-length", "r-count"} else (
                S2 if rid == "r-length" else S3
            ),
            "expected_value": expected, "unit": unit,
            "tolerance": 0.000001, "object_ids": objects,
        }

    return [
        item("r-start-x", "start_x_mm", 0.0, "mm", ["1"]),
        item("r-start-y", "start_y_mm", 0.0, "mm", ["1"]),
        item("r-end-x", "end_x_mm", 100.0, "mm", ["1"]),
        item("r-end-y", "end_y_mm", 0.0, "mm", ["1"]),
        item("r-length", "length_mm", 100.0, "mm", ["1"]),
        item("r-count", "geometry_count", 1.0, "count", []),
    ]


def _measurements():
    return [
        {"requirement_id": "r-start-x", "tool_id": provider_function_name("measure.endpoints"),
         "arguments": {"geometry_id": 1, "end": "start", "axis": "x"}},
        {"requirement_id": "r-start-y", "tool_id": provider_function_name("measure.endpoints"),
         "arguments": {"geometry_id": 1, "end": "start", "axis": "y"}},
        {"requirement_id": "r-end-x", "tool_id": provider_function_name("measure.endpoints"),
         "arguments": {"geometry_id": 1, "end": "end", "axis": "x"}},
        {"requirement_id": "r-end-y", "tool_id": provider_function_name("measure.endpoints"),
         "arguments": {"geometry_id": 1, "end": "end", "axis": "y"}},
        {"requirement_id": "r-length", "tool_id": provider_function_name("measure.length"),
         "arguments": {"object_id": "1"}},
        {"requirement_id": "r-count", "tool_id": provider_function_name("scene.get"),
         "arguments": {}},
    ]


def _coverage():
    return {
        "units": [
            {"unit_id": "u1", "source": "user", "source_text": S1,
             "obligation_ids": ["r-start-x", "r-start-y", "r-end-x", "r-end-y"],
             "status": "covered"},
            {"unit_id": "u2", "source": "user", "source_text": S2,
             "obligation_ids": ["r-length"], "status": "covered"},
            {"unit_id": "u3", "source": "user", "source_text": S3,
             "obligation_ids": ["r-count"], "status": "covered"},
        ],
        "uncovered": [],
    }


def test_structured_discovery_lists_mutating_capability_via_execute_plan(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    _, _, payload = tool_provider_payload(platform, "generator", structured=True)
    tools, names, _ = tool_provider_payload(platform, "generator", structured=True)
    assert "agent__execute_plan" in names
    assert "construct__line" not in names
    assert all(item["function"]["name"] != "construct__line" for item in tools)

    # Directly exercise the A3 discovery method with the same full catalog.
    from app.scheme_a.a3_generator import LLMFirstGenerator
    from app.scheme_a.workspace import CandidateWorkspace
    from app.scheme_a.scene import SceneContextService
    from app.scheme_a.evidence import EvidenceLedger

    service = SceneContextService(store)
    base = service.get_scene(project["id"])
    workspace = CandidateWorkspace(
        service=service, project_id=project["id"], base_scene=base,
        candidate_id="cand:l1-discovery",
    )
    generator = LLMFirstGenerator(platform=platform, scene_service=service)
    view = generator._query_tools({}, {"_require_structured_task_contracts": True})
    by_internal = {item["internal_tool_id"]: item for item in view["tools"]}
    mutation = by_internal["construct.line"]
    assert mutation["invocation"] == "agent__execute_plan"
    assert mutation["direct_mutation_allowed"] is False
    read = by_internal["measure.radius"]
    assert read["invocation"] == "direct_provider_function"
    assert read["direct_mutation_allowed"] is True


def test_live_adapter_returns_structured_rejection_for_missing_contract(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    bad = _native([(
        "agent__execute_plan",
        {"tasks": [{"task_id": "line", "calls": [{
            "tool_id": provider_function_name("construct.line"),
            "arguments": {"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}},
        }]}]},
    )], "g1")
    adapter = _adapter(platform, tmp_path, [bad], [])
    result = adapter.respond(
        messages=[{"role": "system", "content": GENERATOR_SYSTEM_PROMPT},
                  {"role": "user", "content": CASE_TEXT}],
        tools=_role_descriptors(platform, "generator", structured=True),
        stage="initial",
    )
    assert result["action"] == "protocol_error"
    assert result["protocol_code"] == "CONTROL_SCHEMA_INVALID"
    assert result["provider_call_id"] == "g1-0"
    assert result["_live_provider_message"]["tool_calls"][0]["id"] == "g1-0"


def test_live_adapter_rejects_unknown_control_action(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    bad = _native([("agent__not_a_tool", {})], "g1")
    adapter = _adapter(platform, tmp_path, [bad], [])
    with pytest.raises(ModelOutputRejected, match="tool_not_allowlisted"):
        adapter.respond(
            messages=[{"role": "system", "content": GENERATOR_SYSTEM_PROMPT},
                      {"role": "user", "content": CASE_TEXT}],
            tools=_role_descriptors(platform, "generator", structured=True),
            stage="initial",
        )


def test_native_correction_then_commit_does_not_consume_geometry_repair(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    generator_script = [
        _native([("agent__query_scene", {"unexpected": True})], "g1"),
        _native([("agent__execute_plan", {"tasks": [{"task_id": "line", "calls": [{
            "tool_id": provider_function_name("construct.line"),
            "arguments": {"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}},
        }]}]})], "g2"),
        _native([("agent__execute_plan", _valid_plan())], "g3"),
        _native([("agent__output_candidate", {"task_kind": "modify"})], "g4"),
    ]
    verifier_script = [
        _native([("agent__acceptance_plan", {"obligations": _obligations()})], "v1"),
        _native([("agent__measure", {"measurements": _measurements()})], "v2"),
        _native([("agent__coverage_review", _coverage())], "v3"),
        _native([("agent__finish", {})], "v4"),
    ]
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    trace = ExecutionTrace(tmp_path / "trace.jsonl", run_id=RUN_ID, case_id=CASE_ID)
    transport = _Transport(generator_script, verifier_script)
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True, trace=trace,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True, trace=trace,
    )
    result = DualAgentOrchestrator(platform=platform).run(
        DualAgentRequest(
            project_id=project["id"],
            user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=DualAgentBudget(
                max_model_requests=20,
                max_generation_requests=20,
                max_verification_requests=20,
                max_tool_calls=80,
                max_candidate_operations=80,
                max_input_tokens=300000,
                max_output_tokens=40000,
                max_total_tokens=340000,
                max_cost_usd=0.30,
                max_elapsed_seconds=300,
                max_repairs=2,
                max_initial_generation_requests=8,
                max_initial_verification_requests=8,
                max_repair_requests=4,
            ),
            require_structured_task_contracts=True,
        ),
        generator,
        verifier,
    )
    assert result["status"] == "committed", json.dumps(result, ensure_ascii=False)[:4000]
    assert result["repair_rounds"] == 0
    assert result["global_usage"]["repairs"] == 0
    assert result["readback"]["ok"] is True
    assert result["readback"]["acceptance_status"] == "passed"
    generation = result["attempts"][0]["generation"]
    assert generation["protocol_corrections"] == 2
    records = [
        json.loads(line) for line in trace.path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rejection_ids = [
        item.get("provider_tool_call_id") for item in records
        if item.get("event_type") == "control_rejection"
    ]
    assert rejection_ids == ["g1-0", "g2-0"]


def test_unknown_inner_cad_identifier_is_not_executed_and_can_be_corrected(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    unknown_inner = {
        "tasks": [{
            "task_id": "line",
            "calls": [{
                "tool_id": "construct__does_not_exist",
                "arguments": {"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}},
            }],
            "contract": {
                "operation": "create", "source_text": S1,
                "quantity": 1, "scope": "scene",
            },
        }],
    }
    generator_script = [
        _native([("agent__execute_plan", unknown_inner)], "g1"),
        _native([("agent__execute_plan", _valid_plan())], "g2"),
        _native([("agent__output_candidate", {"task_kind": "modify"})], "g3"),
    ]
    verifier_script = [
        _native([("agent__acceptance_plan", {"obligations": _obligations()})], "v1"),
        _native([("agent__measure", {"measurements": _measurements()})], "v2"),
        _native([("agent__coverage_review", _coverage())], "v3"),
        _native([("agent__finish", {})], "v4"),
    ]
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    trace = ExecutionTrace(tmp_path / "trace.jsonl", run_id=RUN_ID, case_id=CASE_ID)
    transport = _Transport(generator_script, verifier_script)
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True, trace=trace,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True, trace=trace,
    )
    result = DualAgentOrchestrator(platform=platform).run(
        DualAgentRequest(
            project_id=project["id"], user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=DualAgentBudget(
                max_model_requests=20, max_generation_requests=20,
                max_verification_requests=20, max_tool_calls=80,
                max_candidate_operations=80, max_input_tokens=300000,
                max_output_tokens=40000, max_total_tokens=340000,
                max_cost_usd=0.30, max_elapsed_seconds=300, max_repairs=2,
                max_initial_generation_requests=8,
                max_initial_verification_requests=8, max_repair_requests=4,
            ),
            require_structured_task_contracts=True,
        ),
        generator,
        verifier,
    )
    assert result["status"] == "committed", json.dumps(result, ensure_ascii=False)[:4000]
    assert result["repair_rounds"] == 0
    records = [
        json.loads(line) for line in trace.path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(
        item.get("event_type") == "tool_attempt"
        and item.get("provider_tool_call_id") == "call:1"
        for item in records
    )
    assert any(
        item.get("event_type") == "tool_execution"
        and item.get("tool_id") == "construct.line"
        and item.get("provider_tool_call_id") == "call:1"
        for item in records
    )


def test_role_illegal_control_tool_still_stops(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    bad = _native([("agent__acceptance_plan", {"obligations": []})], "g1")
    adapter = _adapter(platform, tmp_path, [bad], [])
    with pytest.raises(
        ModelOutputRejected, match="tool_not_allowlisted|control_action_not_allowed",
    ):
        adapter.respond(
            messages=[{"role": "system", "content": GENERATOR_SYSTEM_PROMPT},
                      {"role": "user", "content": CASE_TEXT}],
            tools=_role_descriptors(platform, "generator", structured=True),
            stage="initial",
        )

