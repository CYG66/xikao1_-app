"""R01 response-protocol and response-diagnostic regression tests.

No real provider call is made.  Every response below is synthetic and is
validated against the message-ordering rules of the OpenAI-compatible chat
completion API used by DeepSeek.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.scheme_a.a3_generator import (
    GENERATOR_SYSTEM_PROMPT,
    GenerationBudget,
    GenerationRequest,
    LLMFirstGenerator,
)
from app.scheme_a.a5_budget import BudgetLimits, SharedBudgetLedger
from app.scheme_a.live_provider import (
    DeepSeekLiveAdapter,
    LivePilotPolicy,
    LiveSendBlocked,
    LiveUsageError,
    LiveUsageLedger,
    ModelOutputRejected,
    classify_response,
    parse_structured_output,
)
from app.scheme_a.live_runtime import LiveModelAdapter
from app.scheme_a.tools import CadToolPlatform
from tests.scheme_a.helpers import new_project, new_store
from tests.scheme_a.test_live_l0_e2e import (
    CASE_ID,
    CASE_TEXT,
    CODE_VERSION,
    GENERATOR_SCRIPT,
    RUN_ID,
    VERIFIER_SCRIPT,
    _ScriptedTransport,
    _calls,
    _live_policy,
    _text,
    _usage,
)
from tests.scheme_a.test_live_pilot_gate import (
    _FakeTransport,
    _adapter,
    _env,
    _send,
    _success_response,
)


def _base_response(**overrides):
    response = _success_response()
    response.update(overrides)
    return response


def _provider_error(message="bad request", usage=None):
    body = {
        "error": {
            "code": "invalid_request_error",
            "type": "invalid_request_error",
            "message": message,
        }
    }
    if usage is not None:
        body["usage"] = usage
    return body


def _valid_choice():
    return {
        "choices": [{
            "message": {"role": "assistant", "content": '{"action":"query_scene"}'},
            "finish_reason": "stop",
        }],
        "model": "deepseek-flash",
        "usage": _usage(),
    }


@pytest.mark.parametrize(
    ("http_status", "body", "expected"),
    [
        (400, _provider_error(), "HTTP_ERROR"),
        (200, _provider_error(), "PROVIDER_API_ERROR"),
        (200, {"model": "deepseek-flash"}, "RESPONSE_SCHEMA_INVALID"),
        (200, {**_valid_choice(), "model": None}, "RESPONSE_MODEL_MISSING"),
        (200, {**_valid_choice(), "model": ""}, "RESPONSE_MODEL_MISSING"),
        (200, {**_valid_choice(), "model": "deepseek-chat"}, "RESPONSE_MODEL_MISMATCH"),
        (200, {k: v for k, v in _valid_choice().items() if k != "usage"}, "USAGE_MISSING"),
        (
            200,
            {**_valid_choice(), "usage": {"prompt_tokens": 10}},
            "USAGE_INVALID",
        ),
        (200, _valid_choice(), "VALID_RESPONSE"),
    ],
)
def test_response_classification_matrix(http_status, body, expected):
    diagnostic = classify_response(
        http_status=http_status,
        data=body,
        expected_model="deepseek-flash",
        body_sha256="a" * 64,
    )
    assert diagnostic["classification"] == expected
    assert diagnostic["response_body_sha256"] == "a" * 64
    assert "messages" not in json.dumps(diagnostic)
    assert diagnostic["usage_trusted"] is (expected == "VALID_RESPONSE")


class _StatusTransport:
    def __init__(self, body, *, status=200):
        self.body = body
        self.status = status
        self.calls = 0

    def open(self, payload):
        self.calls += 1
        return (object(), SimpleNamespace(status=self.status))

    @staticmethod
    def unpack(result):
        return result

    def read_body(self, response, connection, deadline):
        return json.dumps(self.body)

    @staticmethod
    def close(connection, response):
        return None


def test_http_error_keeps_risk_and_redacts_message(tmp_path):
    transport = _StatusTransport(
        _provider_error("bad key sk-supersecret123456 and bearer abc"),
        status=400,
    )
    adapter, ledger = _adapter(tmp_path, transport)
    budget = SharedBudgetLedger(limits=BudgetLimits(
        max_model_requests=8, max_input_tokens=100000,
        max_output_tokens=20000, max_total_tokens=120000, max_cost_usd=0.30,
    ))
    with pytest.raises(LiveUsageError, match="http_error"):
        _send(adapter, budget=budget)
    record = ledger.snapshot()["records"][0]
    assert record["response_classification"] == "HTTP_ERROR"
    assert record["usage_available"] is False
    assert record["cost_usd"] is None
    assert "sk-supersecret" not in json.dumps(record)
    assert "abc" not in (record["response_diagnostic"]["error_message"] or "")
    assert record["response_diagnostic"]["http_status"] == 400
    assert record["response_diagnostic"]["response_body_sha256"]
    assert record["response_diagnostic"]["top_level_keys"] == ["error"]
    assert budget.model_requests == 1
    assert budget.model_send_attempts == 1
    assert budget.generator_model_requests == 1
    assert budget.usage_unknown_requests == 1
    assert budget.snapshot()["retained_risk_exposure"] > 0


@pytest.mark.parametrize(
    ("body", "reason", "classification"),
    [
        (
            {k: v for k, v in _base_response().items() if k != "model"},
            "response_model_missing",
            "RESPONSE_MODEL_MISSING",
        ),
        (
            {**_base_response(), "model": "deepseek-unknown"},
            "response_model_mismatch",
            "RESPONSE_MODEL_MISMATCH",
        ),
    ],
)
def test_model_identity_failures_are_distinct(tmp_path, body, reason, classification):
    adapter, ledger = _adapter(tmp_path, _StatusTransport(body))
    with pytest.raises(LiveUsageError, match=reason):
        _send(adapter)
    record = ledger.snapshot()["records"][0]
    assert record["response_classification"] == classification
    assert record["usage_available"] is False
    assert ledger.stopped is True


def test_error_body_with_usage_records_observed_but_untrusted(tmp_path):
    body = _provider_error(usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
    adapter, ledger = _adapter(tmp_path, _StatusTransport(body))
    with pytest.raises(LiveUsageError, match="provider_api_error"):
        _send(adapter)
    record = ledger.snapshot()["records"][0]
    assert record["response_classification"] == "PROVIDER_API_ERROR"
    assert record["usage_available"] is False
    assert record["usage_trusted"] is False
    assert record["response_diagnostic"]["usage_observed"]["prompt_tokens"] == 100
    assert record["cost_usd"] is None


def test_output_rejected_uses_known_usage_and_stops(tmp_path):
    response = _success_response(name="not__allowed")
    adapter, ledger = _adapter(tmp_path, _StatusTransport(response))
    budget = SharedBudgetLedger(limits=BudgetLimits(
        max_model_requests=8, max_input_tokens=100000,
        max_output_tokens=20000, max_total_tokens=120000, max_cost_usd=0.30,
    ))
    with pytest.raises(ModelOutputRejected, match="tool_not_allowlisted"):
        _send(adapter, budget=budget)
    record = ledger.snapshot()["records"][0]
    assert record["status"] == "output_rejected"
    assert record["response_classification"] == "OUTPUT_REJECTED"
    assert record["usage_available"] is True
    assert ledger.stopped is True
    assert budget.usage_known_requests == 1
    assert budget.failed_responses == 1
    assert budget.snapshot()["retained_risk_exposure"] == 0


def test_second_failure_keeps_two_sends_and_blocks_third(tmp_path):
    class _TwoStepTransport:
        def __init__(self):
            self.calls = 0

        def open(self, payload):
            self.calls += 1
            if self.calls == 1:
                return (object(), SimpleNamespace(status=200))
            return (object(), SimpleNamespace(status=400))

        @staticmethod
        def unpack(result):
            return result

        def read_body(self, response, connection, deadline):
            if self.calls == 1:
                return json.dumps(_success_response())
            return json.dumps(_provider_error("bad message order"))

        @staticmethod
        def close(connection, response):
            return None

    transport = _TwoStepTransport()
    adapter, ledger = _adapter(tmp_path, transport)
    budget = SharedBudgetLedger(limits=BudgetLimits(
        max_model_requests=8, max_input_tokens=100000,
        max_output_tokens=20000, max_total_tokens=120000, max_cost_usd=0.30,
    ))
    _send(adapter, budget=budget, turn=1)
    with pytest.raises(LiveUsageError, match="http_error"):
        _send(adapter, budget=budget, turn=2)
    assert transport.calls == 2
    assert budget.model_requests == 2
    assert budget.model_send_attempts == 2
    assert budget.generator_model_requests == 2
    assert budget.usage_known_requests == 1
    assert budget.usage_unknown_requests == 1
    assert budget.failed_responses == 1
    before = transport.calls
    with pytest.raises(LiveSendBlocked, match="ledger_stopped"):
        _send(adapter, budget=budget, turn=3)
    assert transport.calls == before == 2
    snapshot = budget.snapshot()
    assert snapshot["reserved_requests"] == 1
    assert snapshot["retained_risk_exposure"] > 0
    assert snapshot["all_usage_available"] is False
    assert snapshot["actual_send_attempts"] == 2
    assert snapshot["settled_requests"] == 1
    assert snapshot["successful_responses"] == 1
    assert snapshot["failed_responses"] == 1
    assert snapshot["generator_requests"] == 2
    assert snapshot["verifier_requests"] == 0
    assert snapshot["usage_known_requests"] == 1
    assert snapshot["usage_unknown_requests"] == 1
    assert snapshot["confirmed_token_usage"] == 160
    assert snapshot["confirmed_cost_estimate"] > 0


def test_parse_preserves_native_message_and_provider_call_id():
    response = _calls([
        ("construct__line", {"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}}),
    ])
    parsed = parse_structured_output(
        response,
        allowed_tools={"construct.line"},
        tool_names={"construct__line": "construct.line"},
    )
    action = parsed["actions"][0]
    native_call_id = response["choices"][0]["message"]["tool_calls"][0]["id"]
    assert action["provider_call_id"] == native_call_id
    assert action["provider_function_name"] == "construct__line"
    assistant = parsed["assistant_message"]
    assert assistant["role"] == "assistant"
    assert assistant["tool_calls"][0]["id"] == native_call_id
    assert assistant["tool_calls"][0]["function"]["name"] == "construct__line"
    assert json.loads(assistant["tool_calls"][0]["function"]["arguments"]) == {
        "start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0},
    }


class _ProtocolTransport(_ScriptedTransport):
    """Reject any payload that violates the provider chat message protocol."""

    def open(self, payload):
        self._validate(payload["messages"])
        return super().open(payload)

    @staticmethod
    def _validate(messages):
        pending: list[str] = []
        for message in messages:
            role = message.get("role")
            assert role in {"system", "user", "assistant", "tool"}
            if role == "tool":
                assert isinstance(message.get("content"), str)
                assert message.get("tool_call_id"), "tool message lacks tool_call_id"
                assert pending, "tool message without an open assistant tool_call"
                assert message["tool_call_id"] == pending[0], "tool_call_id order mismatch"
                pending.pop(0)
                continue
            assert not pending, "assistant tool_calls were not fully answered"
            if role != "assistant":
                continue
            calls = message.get("tool_calls") or []
            if not calls:
                continue
            ids = []
            for call in calls:
                assert isinstance(call.get("id"), str) and call["id"]
                assert call.get("type") == "function"
                function = call.get("function") or {}
                assert isinstance(function.get("name"), str) and function["name"]
                assert isinstance(function.get("arguments"), str)
                json.loads(function["arguments"])
                ids.append(call["id"])
            pending = ids
        assert not pending, "payload ended with unanswered tool_calls"


def test_strict_validator_rejects_legacy_protocol_shapes():
    """The rehearsal must have teeth: the pre-R01 history is invalid."""
    legacy_payloads = [
        [
            {"role": "assistant", "content": '{"action":"tool_calls"}'},
            {"role": "tool", "content": '{"observation":"ok"}'},
        ],
        [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "construct__line", "arguments": "{}"},
                }],
            },
            {"role": "user", "content": "observation without tool role"},
        ],
        [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "construct__line", "arguments": "{}"},
                    },
                    {
                        "id": "call-2",
                        "type": "function",
                        "function": {"name": "construct__line", "arguments": "{}"},
                    },
                ],
            },
            {"role": "tool", "tool_call_id": "call-2", "content": "{}"},
        ],
    ]
    for payload in legacy_payloads:
        with pytest.raises(AssertionError):
            _ProtocolTransport._validate(payload)


def test_strict_api_protocol_rehearsal_full_l0(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _live_policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "live-ledger.jsonl")
    transport = _ProtocolTransport(GENERATOR_SCRIPT, VERIFIER_SCRIPT)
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
    from app.scheme_a.a5_orchestrator import (
        DualAgentBudget, DualAgentOrchestrator, DualAgentRequest,
    )

    result = DualAgentOrchestrator(platform=platform).run(
        DualAgentRequest(
            project_id=project["id"],
            user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=DualAgentBudget(
                max_model_requests=8, max_generation_requests=4,
                max_verification_requests=4, max_input_tokens=100000,
                max_output_tokens=20000, max_total_tokens=120000,
                max_cost_usd=0.30, max_elapsed_seconds=300, max_repairs=2,
            ),
        ),
        generator,
        verifier,
    )
    assert result["status"] == "committed", json.dumps(result, ensure_ascii=False)[:4000]
    assert transport.payloads
    native_tool_payloads = [
        payload for payload in transport.payloads
        if any(
            message.get("role") == "assistant" and message.get("tool_calls")
            for message in payload["messages"]
        )
    ]
    assert native_tool_payloads
    for payload in native_tool_payloads:
        _ProtocolTransport._validate(payload["messages"])


def test_a3_multi_tool_call_pairs_every_observation(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _live_policy(platform)
    ledger = LiveUsageLedger(policy, tmp_path / "live-ledger.jsonl")
    script = [
        _calls([
            ("construct__line", {"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}}),
            ("construct__line", {"start": {"x": 0, "y": 10}, "end": {"x": 100, "y": 10}}),
        ]),
        _text(json.dumps({"action": "output_candidate"}, ensure_ascii=False)),
    ]
    transport = _ProtocolTransport(script, [])
    model = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    generator = LLMFirstGenerator(
        platform=platform, scene_service=platform.scene_service,
    )
    result = generator.generate(
        GenerationRequest(
            project_id=project["id"],
            user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=GenerationBudget(
                max_model_requests=4, max_tool_calls=8,
                max_candidate_operations=8, max_input_tokens=100000,
                max_output_tokens=20000, max_cost_usd=0.30,
                max_elapsed_seconds=300, max_total_tokens=120000,
                max_repairs=2,
            ),
        ),
        model,
    )
    # The prompt asks for exactly one line, but text is no longer parsed into a
    # hidden task count.  Two uncontracted calls are simply two observations;
    # a cardinality claim requires an explicit source-bound model contract.
    assert result["status"] == "completed", json.dumps(result, ensure_ascii=False)[:4000]
    assert result["candidate"]["geometry_count"] == 2
    second = transport.payloads[1]["messages"]
    assistant_index = next(
        index for index, message in enumerate(second)
        if message.get("role") == "assistant" and message.get("tool_calls")
    )
    assistant = second[assistant_index]
    ids = [item["id"] for item in assistant["tool_calls"]]
    assert len(ids) == 2
    tool_messages = second[assistant_index + 1:assistant_index + 3]
    assert [message["role"] for message in tool_messages] == ["tool", "tool"]
    assert [message["tool_call_id"] for message in tool_messages] == ids
    assert all(message["content"] for message in tool_messages)
