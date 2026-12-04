"""L0-01 end-to-end rehearsal through A5 with the real live adapter wiring.

The provider network is replaced by a deterministic offline transport, but
everything else is the production path: A5 -> A3/A4 -> live adapter -> shared
budget reservation -> send gate -> usage settlement -> real CAD tools ->
trusted transaction -> readback.  The independent mathematical answer never
enters either agent's context.
"""
from __future__ import annotations

import copy
import json
import pathlib

import pytest

from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT
from app.scheme_a.a5_orchestrator import DualAgentBudget, DualAgentOrchestrator, DualAgentRequest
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
    canonical_hash,
)
from app.scheme_a.live_runtime import LiveModelAdapter, tool_provider_payload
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
RUN_ID = "SCHEME-A-L0-20261203-01"
CODE_VERSION = "live-runtime-worktree"


def _usage(input_tokens=120, output_tokens=40):
    return {
        "prompt_tokens": input_tokens,
        "completion_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


def _text(content: str) -> dict:
    return {
        "choices": [{
            "message": {"role": "assistant", "content": content, "tool_calls": []},
            "finish_reason": "stop",
        }],
        "usage": _usage(),
        "model": "deepseek-flash",
    }


import itertools

_CALL_SEQ = itertools.count()


def _calls(calls: list[tuple[str, dict]]) -> dict:
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": f"call-{next(_CALL_SEQ)}",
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


def _plan() -> dict:
    obligations = [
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
    return {"action": "acceptance_plan", "obligations": obligations}


def _measurements() -> dict:
    measurements = [
        {"requirement_id": "r-start-x", "tool_id": "measure.endpoints",
         "arguments": {"geometry_id": 1, "end": "start", "axis": "x"}},
        {"requirement_id": "r-start-y", "tool_id": "measure.endpoints",
         "arguments": {"geometry_id": 1, "end": "start", "axis": "y"}},
        {"requirement_id": "r-end-x", "tool_id": "measure.endpoints",
         "arguments": {"geometry_id": 1, "end": "end", "axis": "x"}},
        {"requirement_id": "r-end-y", "tool_id": "measure.endpoints",
         "arguments": {"geometry_id": 1, "end": "end", "axis": "y"}},
        {"requirement_id": "r-length", "tool_id": "measure.length",
         "arguments": {"object_id": "1"}},
        {"requirement_id": "r-count", "tool_id": "scene.get",
         "arguments": {}},
    ]
    return _calls([("agent__measure", {"measurements": measurements})])


def _coverage() -> dict:
    return {
        "action": "coverage_review",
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


GENERATOR_SCRIPT = [
    _text(json.dumps({"action": "query_scene"}, ensure_ascii=False)),
    _text(json.dumps({
        "action": "query_tools",
        "tool_ids": ["construct.line", "measure.endpoints", "measure.length", "scene.get"],
    }, ensure_ascii=False)),
    _calls([(
        "construct__line",
        {"start": {"x": 0.0, "y": 0.0}, "end": {"x": 100.0, "y": 0.0}},
    )]),
    _text(json.dumps({"action": "output_candidate", "task_kind": "modify"}, ensure_ascii=False)),
]
VERIFIER_SCRIPT = [
    _text(json.dumps(_plan(), ensure_ascii=False)),
    _measurements(),
    _text(json.dumps(_coverage(), ensure_ascii=False)),
    _text(json.dumps({"action": "finish"}, ensure_ascii=False)),
]


def _validate_schema(value, schema, path="$"):
    """Small closed-schema validator for the rehearsed provider payloads.

    It intentionally covers the JSON-Schema subset used by the frozen tool
    catalogue.  Unknown object properties are rejected, so a fake model can
    never pass by supplying a field the public schema does not declare.
    """
    if not isinstance(schema, dict):
        return
    if "anyOf" in schema:
        errors = []
        for branch in schema["anyOf"]:
            merged = dict(branch)
            for key in ("type", "properties", "additionalProperties"):
                if key not in merged and key in schema:
                    merged[key] = schema[key]
            try:
                _validate_schema(value, merged, path)
                break
            except AssertionError as error:
                errors.append(str(error))
        else:
            raise AssertionError(f"{path}: no anyOf branch matched: {errors}")
    if "enum" in schema and value not in schema["enum"]:
        raise AssertionError(f"{path}: {value!r} not in enum {schema['enum']!r}")
    kind = schema.get("type")
    if kind is not None:
        kinds = kind if isinstance(kind, list) else [kind]
        matched = False
        for item in kinds:
            if item == "null" and value is None:
                matched = True
            elif item == "object" and isinstance(value, dict):
                matched = True
            elif item == "array" and isinstance(value, list):
                matched = True
            elif item == "string" and isinstance(value, str):
                matched = True
            elif item == "integer" and isinstance(value, int) and not isinstance(value, bool):
                matched = True
            elif item == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
                matched = True
            elif item == "boolean" and isinstance(value, bool):
                matched = True
        if not matched:
            raise AssertionError(f"{path}: expected type {kind!r}, got {type(value).__name__}")
    if isinstance(value, dict):
        properties = schema.get("properties") or {}
        required = schema.get("required") or []
        for key in required:
            if key not in value:
                raise AssertionError(f"{path}: missing required property {key!r}")
        if schema.get("additionalProperties") is not True:
            unknown = sorted(set(value) - set(properties))
            if unknown:
                raise AssertionError(f"{path}: undeclared properties {unknown}")
        for key, item in value.items():
            if key in properties:
                _validate_schema(item, properties[key], f"{path}.{key}")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            _validate_schema(item, schema["items"], f"{path}[{index}]")


class _ScriptedTransport:
    """Offline provider transport producing real provider-format responses.

    Every response is checked against the exact tool schemas sent in that
    request.  This is the rehearsal guard against a fake model succeeding with
    an undeclared parameter such as a direct ``measure__*`` requirement_id.
    """

    def __init__(self, generator_script, verifier_script, *, usage_factory=None):
        self.payloads: list[dict] = []
        self.roles: list[str] = []
        self._counts = {"generator": 0, "verifier": 0}
        self._scripts = {
            "generator": list(generator_script),
            "verifier": list(verifier_script),
        }
        self._usage_factory = usage_factory

    def open(self, payload):
        self.payloads.append(payload)
        system = str(payload["messages"][0].get("content") or "")
        role = "generator" if system == GENERATOR_SYSTEM_PROMPT else "verifier"
        index = self._counts[role]
        self._counts[role] += 1
        self.roles.append(role)
        script = self._scripts[role]
        assert index < len(script), f"{role} requested an unscripted turn {index}"
        body = copy.deepcopy(script[index])
        if self._usage_factory is not None:
            body["usage"] = self._usage_factory(role, index)
        schemas = {
            item["function"]["name"]: item["function"].get("parameters") or {}
            for item in payload.get("tools") or []
        }
        for call in body["choices"][0]["message"].get("tool_calls") or []:
            name = call["function"]["name"]
            assert name in schemas, f"fake model called undeclared function {name!r}"
            arguments = call["function"].get("arguments") or "{}"
            if isinstance(arguments, str):
                arguments = json.loads(arguments)
            _validate_schema(arguments, schemas[name], path=f"$.{name}")
        return (object(), body)

    @staticmethod
    def unpack(result):
        return result

    @staticmethod
    def read_body(response, connection, deadline):
        return json.dumps(response, ensure_ascii=False)

    @staticmethod
    def close(connection, response):
        return None


def _live_policy(platform: CadToolPlatform) -> LivePilotPolicy:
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


def test_l0_01_full_loop_through_a5_with_offline_transport(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _live_policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "live-ledger.jsonl")
    transport = _ScriptedTransport(GENERATOR_SCRIPT, VERIFIER_SCRIPT)

    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    orchestrator = DualAgentOrchestrator(platform=platform)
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

    result = orchestrator.run(request, generator, verifier)
    assert result["status"] == "committed", json.dumps(result, ensure_ascii=False)[:4000]
    assert result["formal_submission"] is True
    assert result["readback"]["ok"] is True
    assert result["readback"]["acceptance_status"] == "passed"
    assert result["provider_route"] == "deepseek"
    assert result["usage_accounted"] is True

    records = ledger.snapshot()["records"]
    assert [item["agent_role"] for item in records] == [
        "generator", "generator", "generator", "generator",
        "verifier", "verifier", "verifier", "verifier",
    ]
    assert len(records) == 8
    for record in records:
        assert record["run_id"] == RUN_ID
        assert record["case_sha256"] == canonical_hash(CASE_TEXT)
        assert record["payload_sha256"]
        assert record["usage_available"] is True
        assert record["status"] == "succeeded"
    # Dynamic messages are hashed per request; they are never frozen as one hash.
    assert len({item["payload_sha256"] for item in records}) == len(records)
    # Generation and verification never share a message history.
    assert all(item["context_id"].startswith("generation:") for item in records[:4])
    assert all(item["context_id"].startswith("verification:") for item in records[4:])
    assert records[4]["prior_observation_source"] == "user_or_system"
    # The verified plan is fed back as a trusted tool observation, never as a
    # shared or replayed assistant history.
    assert records[5]["prior_observation_source"] == "trusted_tool_observation"
    assert records[6]["prior_observation_source"] == "trusted_tool_observation"

    variant = platform.store.get(project["id"])["variants"][0]
    geometries = variant["geometries"]
    assert len(geometries) == 1
    assert geometries[0]["type"] == "line"
    assert (geometries[0]["start"]["x"], geometries[0]["start"]["y"]) == (0.0, 0.0)
    assert (geometries[0]["end"]["x"], geometries[0]["end"]["y"]) == (100.0, 0.0)

    # The ledger survives a process restart with its consumed quota intact.
    reloaded = LiveUsageLedger(policy, tmp_path / "live-ledger.jsonl")
    assert len(reloaded.snapshot()["records"]) == 8


def _run_negative(tmp_path, generator_script, verifier_script):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _live_policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "live-ledger.jsonl")
    transport = _ScriptedTransport(generator_script, verifier_script)
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    result = DualAgentOrchestrator(platform=platform).run(
        DualAgentRequest(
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
        ),
        generator,
        verifier,
    )
    return result, ledger, platform, project


def _generator_with_line(end: dict, extra: tuple | None = None) -> list[dict]:
    construct = [(
        "construct__line",
        {"start": {"x": 0.0, "y": 0.0}, "end": end},
    )]
    if extra == "circle":
        construct.append((
            "construct__circle",
            {"center": {"x": 50.0, "y": 20.0}, "radius_mm": 5.0},
        ))
    return [
        _text(json.dumps({"action": "query_scene"}, ensure_ascii=False)),
        _text(json.dumps({"action": "query_tools"}, ensure_ascii=False)),
        _calls(construct),
        _text(json.dumps({"action": "output_candidate", "task_kind": "modify"}, ensure_ascii=False)),
    ]


def _assert_not_delivered(result, ledger, expected_statuses):
    assert result["status"] != "committed", result
    assert result["formal_submission"] is False
    assert result["readback"] is None
    verification = result["attempts"][0]["verification"]
    assert verification["status"] in expected_statuses
    assert verification["full_task_verified"] is False
    assert len(ledger.snapshot()["records"]) > 0


def test_wrong_position_is_not_delivered(tmp_path):
    result, ledger, _, _ = _run_negative(
        tmp_path, _generator_with_line({"x": 90.0, "y": 0.0}), VERIFIER_SCRIPT,
    )
    _assert_not_delivered(result, ledger, {"failed", "unverified"})


def test_wrong_length_is_not_delivered(tmp_path):
    result, ledger, _, _ = _run_negative(
        tmp_path, _generator_with_line({"x": 100.0, "y": 10.0}), VERIFIER_SCRIPT,
    )
    _assert_not_delivered(result, ledger, {"failed", "unverified"})


def test_extra_object_is_not_delivered(tmp_path):
    result, ledger, _, _ = _run_negative(
        tmp_path, _generator_with_line({"x": 100.0, "y": 0.0}, extra="circle"),
        VERIFIER_SCRIPT,
    )
    _assert_not_delivered(result, ledger, {"failed", "unverified"})
    verification = result["attempts"][0]["verification"]
    count = [
        item for item in verification["acceptance_plan"]["obligations"]
        if item["requirement_id"] == "r-count"
    ][0]
    assert count["actual_value"] == 2.0


def test_forged_pass_without_measurements_is_not_delivered(tmp_path):
    result, ledger, _, _ = _run_negative(
        tmp_path,
        _generator_with_line({"x": 100.0, "y": 0.0}),
        [
            _text(json.dumps(_plan(), ensure_ascii=False)),
            _text(json.dumps({"action": "finish"}, ensure_ascii=False)),
        ],
    )
    _assert_not_delivered(result, ledger, {"failed", "unverified"})
    assert result["attempts"][0]["verification"]["model_can_write_verified"] is False
