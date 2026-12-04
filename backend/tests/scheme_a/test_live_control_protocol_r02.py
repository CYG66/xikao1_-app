"""R02 native control protocol rehearsal and negative tests.

Every provider response in the happy-path rehearsal is a native function call.
Generation finish, acceptance plan, measurement request, coverage review and
verification finish therefore pass through the new ``agent.*`` control layer,
not through scripted JSON content.
"""
from __future__ import annotations

import json

import pytest

from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT
from app.scheme_a.a5_orchestrator import DualAgentBudget, DualAgentOrchestrator, DualAgentRequest
from app.scheme_a.agent_control import (
    ControlSchemaError,
    action_mapping,
    provider_name,
    provider_name_map,
    validate_control_call,
)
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
    parse_structured_output,
)
from app.scheme_a.live_runtime import (
    LiveModelAdapter,
    build_role_catalog,
    cad_tool_provider_payload,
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
RUN_ID = "SCHEME-A-L0-R02-REHEARSAL"
CODE_VERSION = "r02-native-control-rehearsal"


def _usage(input_tokens=120, output_tokens=40):
    return {
        "prompt_tokens": input_tokens,
        "completion_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


def _native(calls, *, prefix: str):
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
                            "arguments": json.dumps(arguments, ensure_ascii=False),
                        },
                    }
                    for index, (name, arguments) in enumerate(calls)
                ],
            },
            "finish_reason": "tool_calls",
        }],
        "usage": _usage(),
        "model": "deepseek-flash",
    }


def _text(content: str):
    return {
        "choices": [{
            "message": {"role": "assistant", "content": content, "tool_calls": []},
            "finish_reason": "stop",
        }],
        "usage": _usage(),
        "model": "deepseek-flash",
    }


def _obligations():
    return [
        {
            "requirement_id": "r-start-x", "source": "user", "source_text": S1,
            "property": "start_x_mm", "expected_value": 0.0, "unit": "mm",
            "tolerance": 0.000001, "object_ids": ["1"],
        },
        {
            "requirement_id": "r-start-y", "source": "user", "source_text": S1,
            "property": "start_y_mm", "expected_value": 0.0, "unit": "mm",
            "tolerance": 0.000001, "object_ids": ["1"],
        },
        {
            "requirement_id": "r-end-x", "source": "user", "source_text": S1,
            "property": "end_x_mm", "expected_value": 100.0, "unit": "mm",
            "tolerance": 0.000001, "object_ids": ["1"],
        },
        {
            "requirement_id": "r-end-y", "source": "user", "source_text": S1,
            "property": "end_y_mm", "expected_value": 0.0, "unit": "mm",
            "tolerance": 0.000001, "object_ids": ["1"],
        },
        {
            "requirement_id": "r-length", "source": "user", "source_text": S2,
            "property": "length_mm", "expected_value": 100.0, "unit": "mm",
            "tolerance": 0.000001, "object_ids": ["1"],
        },
        {
            "requirement_id": "r-count", "source": "user", "source_text": S3,
            "property": "geometry_count", "expected_value": 1.0, "unit": "count",
            "tolerance": 0, "object_ids": [],
        },
    ]


def _coverage():
    return {
        "units": [
            {
                "unit_id": "u1", "source": "user", "source_text": S1,
                "obligation_ids": ["r-start-x", "r-start-y", "r-end-x", "r-end-y"],
                "status": "covered",
            },
            {
                "unit_id": "u2", "source": "user", "source_text": S2,
                "obligation_ids": ["r-length"], "status": "covered",
            },
            {
                "unit_id": "u3", "source": "user", "source_text": S3,
                "obligation_ids": ["r-count"], "status": "covered",
                "note": "cardinality is measured; the line type is checked by the external evaluator",
            },
        ],
        "uncovered": [],
    }


class _ScriptedTransport:
    def __init__(self, generator_script, verifier_script):
        self.payloads: list[dict] = []
        self._counts = {"generator": 0, "verifier": 0}
        self._scripts = {
            "generator": list(generator_script),
            "verifier": list(verifier_script),
        }

    def open(self, payload):
        self.payloads.append(payload)
        system = str(payload["messages"][0].get("content") or "")
        role = "generator" if system == GENERATOR_SYSTEM_PROMPT else "verifier"
        index = self._counts[role]
        self._counts[role] += 1
        script = self._scripts[role]
        assert index < len(script), f"{role} requested an unscripted turn {index}"
        return object(), script[index]

    @staticmethod
    def unpack(result):
        return result

    @staticmethod
    def read_body(response, connection, deadline):
        return json.dumps(response, ensure_ascii=False)

    @staticmethod
    def close(connection, response):
        return None


def _policy(platform: CadToolPlatform) -> LivePilotPolicy:
    _, _, generator_tools = tool_provider_payload(platform, "generator")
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
        "SCHEME_A_LIVE_REQUEST_LIMIT": "12",
        "SCHEME_A_LIVE_INPUT_TOKENS": "200000",
        "SCHEME_A_LIVE_OUTPUT_TOKENS": "24000",
        "SCHEME_A_LIVE_COST_USD": "0.30",
        "SCHEME_A_LIVE_WALL_SECONDS": "300",
        "SCHEME_A_LIVE_INPUT_USD_PER_MTOK": "0.30",
        "SCHEME_A_LIVE_OUTPUT_USD_PER_MTOK": "1.20",
    }
    return LivePilotPolicy.from_env(env)


def _generation_budget(**overrides):
    from app.scheme_a.a3_generator import GenerationBudget

    values = {
        "max_model_requests": 4,
        "max_tool_calls": 8,
        "max_candidate_operations": 8,
        "max_input_tokens": 100000,
        "max_output_tokens": 20000,
        "max_cost_usd": 0.30,
        "max_elapsed_seconds": 300,
        "max_repairs": 2,
    }
    values.update(overrides)
    return GenerationBudget(**values)


def _digest(result):
    return json.dumps(result, ensure_ascii=False)[:5000]


def test_mixed_control_and_cad_batch_is_rejected_without_side_effects(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    trace = ExecutionTrace(tmp_path / "trace.jsonl", run_id=RUN_ID, case_id=CASE_ID)
    transport = _ScriptedTransport(
        [
            _native([
                ("agent__output_candidate", {"task_kind": "modify"}),
                ("construct__line", {"start": {"x": 0.0, "y": 0.0}, "end": {"x": 100.0, "y": 0.0}}),
            ], prefix="g1"),
            _native([("agent__output_candidate", {"task_kind": "modify"})], prefix="g2"),
        ],
        [],
    )
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True, trace=trace,
    )
    from app.scheme_a.a3_generator import GenerationRequest, LLMFirstGenerator

    result = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service).generate(
        GenerationRequest(
            project_id=project["id"], user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=_generation_budget(max_model_requests=3),
        ),
        generator,
    )
    trace.close()
    summary = trace.summary()
    assert result["candidate_ready"] is False
    assert result["tool_executions"] == 0
    assert any(
        item.startswith("MIXED_CONTROL_AND_CAD")
        for item in result.get("diagnostics", [])
    ), _digest(result)
    assert summary["tool_attempts"] == 0
    assert summary["candidate_operations"] == 0


def test_third_turn_exception_keeps_first_two_turn_events(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    trace = ExecutionTrace(tmp_path / "trace.jsonl", run_id=RUN_ID, case_id=CASE_ID)
    transport = _ScriptedTransport(
        [
            _native([("agent__query_scene", {})], prefix="g1"),
            _native([
                ("construct__line", {"start": {"x": 0.0, "y": 0.0}, "end": {"x": 100.0, "y": 0.0}}),
            ], prefix="g2"),
            _native([("unknown__tool", {})], prefix="g3"),
        ],
        [],
    )
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True, trace=trace,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=_ScriptedTransport([], []), offline=True,
    )
    request = _dual_request(project["id"])
    result = DualAgentOrchestrator(platform=platform).run(request, generator, verifier)
    trace.close()
    summary = trace.summary()
    assert result["status"] == "failed", _digest(result)
    assert result["attempts"][0]["generation"]["status"] == "failed", _digest(result)
    assert result["execution_trace"]["model_requests"] == 3
    assert summary["model_requests"] == 3
    assert summary["tool_executions"] == 2
    draft = result["draft_snapshot"]
    assert draft["candidate_state"] == "draft", _digest(result)
    assert draft["committed"] is False
    assert draft["geometry_count"] == 1
    assert draft["snapshot"]["geometries"]
    events = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(item["event_type"] == "tool_execution" for item in events)
    assert any(item["event_type"] == "model_exception" for item in events)
    assert any(item["event_type"] == "draft_snapshot" for item in events)


def test_candidate_built_but_verifier_exception_does_not_commit(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    trace = ExecutionTrace(tmp_path / "trace.jsonl", run_id=RUN_ID, case_id=CASE_ID)
    generator_transport = _ScriptedTransport(
        [
            _native([
                ("construct__line", {"start": {"x": 0.0, "y": 0.0}, "end": {"x": 100.0, "y": 0.0}}),
            ], prefix="g1"),
            _native([("agent__output_candidate", {"task_kind": "modify"})], prefix="g2"),
        ],
        [],
    )
    verifier_transport = _ScriptedTransport(
        [], [_native([("unknown__tool", {})], prefix="v1")]
    )
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=generator_transport, offline=True, trace=trace,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=verifier_transport, offline=True, trace=trace,
    )
    result = DualAgentOrchestrator(platform=platform).run(_dual_request(project["id"]), generator, verifier)
    trace.close()
    # A verifier-side protocol failure retries acceptance on the same trusted
    # candidate and never regenerates or commits geometry.
    assert result["status"] == "acceptance_protocol_failed", _digest(result)
    assert result["formal_submission"] is False
    assert result["transaction"] in ({}, None)
    projects = json.loads((tmp_path / "projects.json").read_text(encoding="utf-8"))
    project_row = next(item for item in projects["projects"] if item["id"] == project["id"])
    assert project_row.get("variants", []) == []


def test_model_identity_mismatch_is_classified_and_stops(tmp_path):
    from app.scheme_a.live_provider import classify_response

    body = _native([("agent__output_candidate", {"task_kind": "modify"})], prefix="g1")
    body["model"] = "not-deepseek-flash"
    diagnostic = classify_response(
        http_status=200, data=body, expected_model="deepseek-flash",
        body_sha256="test-body",
    )
    assert diagnostic["classification"] == "RESPONSE_MODEL_MISMATCH"
    assert diagnostic["actual_response_model"] == "not-deepseek-flash"


def test_generation_request_budget_is_not_bypassed(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    transport = _ScriptedTransport(
        [
            _native([("agent__query_scene", {})], prefix="g1"),
            _native([("agent__output_candidate", {"task_kind": "modify"})], prefix="g2"),
        ],
        [],
    )
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    from app.scheme_a.a3_generator import GenerationRequest, LLMFirstGenerator

    result = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service).generate(
        GenerationRequest(
            project_id=project["id"], user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=_generation_budget(max_model_requests=1),
        ),
        generator,
    )
    assert result["model_requests"] == 1
    assert result["candidate_ready"] is False
    assert len(transport.payloads) == 1


def _dual_request(project_id: str) -> DualAgentRequest:
    return DualAgentRequest(
        project_id=project_id,
        user_text=CASE_TEXT,
        authorized_project_ids=frozenset({project_id}),
        budget=DualAgentBudget(
            max_model_requests=12,
            max_generation_requests=12,
            max_verification_requests=12,
            max_input_tokens=200000,
            max_output_tokens=24000,
            max_total_tokens=224000,
            max_cost_usd=0.30,
            max_elapsed_seconds=300,
            max_repairs=2,
        ),
    )


def test_native_control_happy_path_rehearsal(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "live-ledger.jsonl")
    trace = ExecutionTrace(tmp_path / "trace.jsonl", run_id=RUN_ID, case_id=CASE_ID)

    generator_script = [
        _native([("agent__query_scene", {})], prefix="g1"),
        _native([(
            "construct__line",
            {"start": {"x": 0.0, "y": 0.0}, "end": {"x": 100.0, "y": 0.0}},
        )], prefix="g2"),
        _native([("agent__output_candidate", {"task_kind": "modify"})], prefix="g3"),
    ]
    verifier_script = [
        _native([("agent__acceptance_plan", {"obligations": _obligations()})], prefix="v1"),
        _native([("agent__measure", {"measurements": [
            {
                "requirement_id": "r-start-x", "tool_id": "measure.endpoints",
                "arguments": {"geometry_id": 1, "end": "start", "axis": "x"},
            },
            {
                "requirement_id": "r-start-y", "tool_id": "measure.endpoints",
                "arguments": {"geometry_id": 1, "end": "start", "axis": "y"},
            },
        ]})], prefix="v2"),
        _native([("agent__measure", {"measurements": [
            {
                "requirement_id": "r-end-x", "tool_id": "measure.endpoints",
                "arguments": {"geometry_id": 1, "end": "end", "axis": "x"},
            },
            {
                "requirement_id": "r-end-y", "tool_id": "measure.endpoints",
                "arguments": {"geometry_id": 1, "end": "end", "axis": "y"},
            },
            {
                "requirement_id": "r-length", "tool_id": "measure.length",
                "arguments": {"object_id": "1"},
            },
            {
                "requirement_id": "r-count", "tool_id": "scene.get",
                "arguments": {},
            },
        ]})], prefix="v3"),
        _native([("agent__coverage_review", _coverage())], prefix="v4"),
        _native([("agent__finish", {})], prefix="v5"),
    ]
    transport = _ScriptedTransport(generator_script, verifier_script)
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
    request = DualAgentRequest(
        project_id=project["id"],
        user_text=CASE_TEXT,
        authorized_project_ids=frozenset({project["id"]}),
        budget=DualAgentBudget(
            max_model_requests=12,
            max_generation_requests=12,
            max_verification_requests=12,
            max_input_tokens=200000,
            max_output_tokens=24000,
            max_total_tokens=224000,
            max_cost_usd=0.30,
            max_elapsed_seconds=300,
            max_repairs=2,
        ),
    )
    result = DualAgentOrchestrator(platform=platform).run(request, generator, verifier)
    trace.close()
    summary = trace.summary()

    assert result["status"] == "committed", _digest(result)
    assert result["formal_submission"] is True
    assert result["execution_trace"]["model_requests"] == 8
    assert summary["model_requests"] == 8
    assert summary["control_attempts"] == 7
    assert summary["control_executions"] == 7
    assert summary["tool_attempts"] == 8
    assert summary["tool_executions"] == 8
    pairs = summary["provider_tool_call_pairs"]
    assert len(pairs) == 8
    assert all(item["attempted"] for item in pairs)
    assert all(item["executed"] for item in pairs)
    assert all(item["observation_event_seq"] is not None for item in pairs)
    assert len({item["provider_tool_call_id"] for item in pairs}) == 8


def test_no_geometry_output_candidate_is_rejected_as_incomplete(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    transport = _ScriptedTransport(
        [_native([("agent__output_candidate", {"task_kind": "modify"})], prefix="g1")],
        [],
    )
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest, LLMFirstGenerator

    result = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service).generate(
        GenerationRequest(
            project_id=project["id"], user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=_generation_budget(max_model_requests=2, max_tool_calls=2),
        ),
        generator,
    )
    assert result["status"] == "incomplete", _digest(result)
    assert result["candidate_ready"] is False
    assert result["candidate_handoff"] is None


def test_failed_tool_then_output_candidate_remains_incomplete(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    transport = _ScriptedTransport(
        [
            _native([("construct__line", {})], prefix="g1"),
            _native([("agent__output_candidate", {"task_kind": "modify"})], prefix="g2"),
        ],
        [],
    )
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest, LLMFirstGenerator

    result = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service).generate(
        GenerationRequest(
            project_id=project["id"], user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=_generation_budget(max_model_requests=3, max_tool_calls=3, max_repairs=2),
        ),
        generator,
    )
    assert result["candidate_ready"] is False, _digest(result)
    assert result["status"] in {"incomplete", "failed"}
    assert result["unresolved_failures"] or result["tool_failures"] >= 1


def test_generator_clarify_via_native_control(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    transport = _ScriptedTransport(
        [_native([("agent__clarify", {"message": "请确认草图层"})], prefix="g1")],
        [],
    )
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest, LLMFirstGenerator

    result = LLMFirstGenerator(platform=platform, scene_service=platform.scene_service).generate(
        GenerationRequest(
            project_id=project["id"], user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=_generation_budget(max_model_requests=2),
        ),
        generator,
    )
    assert result["status"] == "needs_clarification"
    assert "草图层" in result["reason"]


def test_verifier_role_cannot_call_generator_control(tmp_path):
    store = new_store(tmp_path)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    adapter = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=object(), offline=True,
    )
    structured = {
        "actions": [{
            "type": "tool_call",
            "tool_id": "agent.output_candidate",
            "arguments": {"task_kind": "modify"},
            "provider_call_id": "v1",
            "provider_function_name": "agent__output_candidate",
        }],
        "assistant_message": {},
    }
    with pytest.raises(ModelOutputRejected, match="control_action_not_allowed"):
        adapter._to_action(structured)


def test_unknown_and_bare_control_names_are_not_allowlisted():
    tool = {
        "type": "function",
        "function": {"name": "unknown__tool", "arguments": "{}"},
    }
    response = {
        "choices": [{
            "message": {
                "role": "assistant", "content": "",
                "tool_calls": [{
                    "id": "x1", "type": "function",
                    "function": {"name": "unknown__tool", "arguments": "{}"},
                }],
            },
        }],
    }
    with pytest.raises(ModelOutputRejected, match="tool_not_allowlisted"):
        parse_structured_output(
            response,
            allowed_tools=frozenset({"agent.output_candidate"}),
            tool_names=provider_name_map("generator"),
        )


def test_control_schema_is_closed_and_role_scoped():
    with pytest.raises(ControlSchemaError, match="unknown_argument"):
        validate_control_call("generator", "output_candidate", {"task_kind": "modify", "extra": 1})
    with pytest.raises(ControlSchemaError, match="control_action_not_allowed_for_role"):
        validate_control_call("verifier", "output_candidate", {"task_kind": "modify"})
    with pytest.raises(ControlSchemaError, match="required_missing"):
        validate_control_call("generator", "clarify", {})
    assert provider_name("finish") == "agent__finish"
    assert all(item["provider_function_name"].startswith("agent__") for item in action_mapping())


def test_catalogs_separate_cad_and_control_layers(tmp_path):
    store = new_store(tmp_path)
    platform = CadToolPlatform(store=store)
    cad_tools, cad_names, cad_sha = cad_tool_provider_payload(platform, "generator")
    full_tools, full_names, full_sha = tool_provider_payload(platform, "generator")
    assert cad_sha != full_sha
    assert all(not name.startswith("agent__") for name in cad_names)
    assert any(name.startswith("agent__") for name in full_names)
    assert len(full_tools) > len(cad_tools)
    control_names = {name for name in full_names if name.startswith("agent__")}
    assert control_names == {provider_name(action) for action in (
        "query_scene", "query_tools", "execute_plan", "output_candidate",
        "regenerate_candidate", "clarify", "unsupported", "failure",
    )}
    verifier_cad, verifier_cad_names, _ = cad_tool_provider_payload(
        platform, "verifier"
    )
    verifier_full, verifier_names, _ = tool_provider_payload(platform, "verifier")
    assert verifier_cad == []
    assert verifier_cad_names == {}
    assert len(verifier_full) == 7
    assert set(verifier_names) == {provider_name(action) for action in (
        "query", "acceptance_plan", "measure", "coverage_review",
        "finish", "clarify", "failure",
    )}
    assert all(name.startswith("agent__") for name in verifier_names)
    build_role_catalog([], "verifier")


