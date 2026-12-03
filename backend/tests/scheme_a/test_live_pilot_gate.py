from __future__ import annotations

import json
import time

import pytest

from app.scheme_a import live_provider
from app.scheme_a.live_provider import (
    LIVE_SEND_ENV,
    LivePilotPolicy,
    LiveSendBlocked,
    LiveUsageError,
    LiveUsageLedger,
    ModelOutputRejected,
    canonical_hash,
    parse_structured_output,
)
from app.scheme_a.live_provider import DeepSeekLiveAdapter


MESSAGES = [
    {"role": "system", "content": "You are the Scheme A generator."},
    {"role": "user", "content": "Create one 100 mm line from (0,0) to (100,0)."},
]
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "construct.line",
            "description": "create a line",
            "parameters": {
                "type": "object",
                "properties": {
                    "start": {"type": "object"},
                    "end": {"type": "object"},
                },
                "required": ["start", "end"],
            },
        },
    }
]
PROMPT_SHA = canonical_hash(MESSAGES)
TOOLS_SHA = canonical_hash(TOOLS)


def _env(**overrides):
    values = {
        LIVE_SEND_ENV: "1",
        "SCHEME_A_LIVE_RUN_ID": "run-l0-001",
        "SCHEME_A_LIVE_MODEL": "deepseek-flash",
        "SCHEME_A_LIVE_CODE_VERSION": "0c007be",
        "SCHEME_A_LIVE_PROMPT_SHA256": PROMPT_SHA,
        "SCHEME_A_LIVE_TOOLS_SHA256": TOOLS_SHA,
        "SCHEME_A_LIVE_CASE_IDS": "L0-01",
        "SCHEME_A_LIVE_REQUEST_LIMIT": "8",
        "SCHEME_A_LIVE_INPUT_TOKENS": "100000",
        "SCHEME_A_LIVE_OUTPUT_TOKENS": "20000",
        "SCHEME_A_LIVE_COST_USD": "0.30",
        "SCHEME_A_LIVE_WALL_SECONDS": "600",
        "SCHEME_A_LIVE_INPUT_USD_PER_MTOK": "1.00",
        "SCHEME_A_LIVE_OUTPUT_USD_PER_MTOK": "2.00",
    }
    values.update(overrides)
    return values


class _FakeResponse:
    pass


class _FakeTransport:
    def __init__(self, response: dict):
        self.response = response
        self.calls = 0
        self.payloads = []
        self.closed = False

    def open(self, payload):
        self.calls += 1
        self.payloads.append(payload)
        return (object(), _FakeResponse())

    def unpack(self, result):
        return result

    def read_body(self, response, connection, deadline):
        return json.dumps(self.response)

    def close(self, connection, response):
        self.closed = True


def _success_response(usage=None):
    return {
        "model": "deepseek-flash",
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "type": "function",
                            "function": {
                                "name": "construct.line",
                                "arguments": (
                                    '{"start":{"x":0,"y":0},'
                                    '"end":{"x":100,"y":0}}'
                                ),
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": usage
        if usage is not None
        else {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160},
    }


def _adapter(tmp_path, transport, env=None, ledger_name="ledger.jsonl"):
    policy = LivePilotPolicy.from_env(env or _env())
    ledger = LiveUsageLedger(policy, tmp_path / ledger_name)
    return (
        DeepSeekLiveAdapter(
            policy=policy,
            ledger=ledger,
            transport=transport,
            environ={"DEEPSEEK_API_KEY": "present-but-must-not-be-used"},
        ),
        ledger,
    )


def _send(adapter, **overrides):
    params = {
        "agent_role": "generator",
        "case_id": "L0-01",
        "context_id": "generation:L0-01",
        "messages": MESSAGES,
        "tools": TOOLS,
        "max_output_tokens": 2000,
        "allowed_tools": {"construct.line"},
        "run_id": "run-l0-001",
        "code_version": "0c007be",
    }
    params.update(overrides)
    return adapter.send(**params)


def test_default_off_never_touches_transport_even_with_credential(tmp_path):
    transport = _FakeTransport(_success_response())
    policy = LivePilotPolicy.from_env(
        {LIVE_SEND_ENV: "0", "DEEPSEEK_API_KEY": "sk-valid-looking"}
    )
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    adapter = DeepSeekLiveAdapter(
        policy=policy,
        ledger=ledger,
        transport=transport,
        environ={"DEEPSEEK_API_KEY": "sk-valid-looking"},
    )
    with pytest.raises(LiveSendBlocked, match="send_disabled"):
        _send(adapter)
    assert transport.calls == 0
    assert ledger.snapshot()["records"] == []


def test_gate_rejects_unpinned_run_case_model_and_hashes(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    for override, reason in (
        ({"run_id": "other"}, "run_id_mismatch"),
        ({"case_id": "L1-01"}, "case_not_authorized"),
        ({"code_version": "other"}, "code_version_mismatch"),
        ({"messages": [{"role": "user", "content": "changed"}]}, "prompt_hash_mismatch"),
        ({"tools": []}, "tools_hash_mismatch"),
    ):
        with pytest.raises(LiveSendBlocked, match=reason):
            _send(adapter, **override)
    assert transport.calls == 0
    assert ledger.snapshot()["records"] == []


def test_success_records_request_level_usage_and_cost(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    response = _send(adapter)
    assert transport.calls == 1
    parsed = parse_structured_output(
        response, allowed_tools={"construct.line"}
    )
    assert parsed["actions"][0]["tool_id"] == "construct.line"
    snapshot = ledger.snapshot()
    record = snapshot["records"][0]
    assert record["provider"] == "deepseek"
    assert record["model"] == "deepseek-flash"
    assert record["agent_role"] == "generator"
    assert record["case_id"] == "L0-01"
    assert record["prompt_tokens"] == 120
    assert record["completion_tokens"] == 40
    assert record["total_tokens"] == 160
    assert record["usage_available"] is True
    assert record["cost_usd"] == pytest.approx(0.0002)
    assert record["status"] == "succeeded"
    assert snapshot["remaining"]["requests"] == 7
    assert transport.payloads[0]["model"] == "deepseek-flash"
    assert transport.payloads[0]["stream"] is False


def test_missing_usage_is_not_recorded_as_zero_and_stops_ledger(tmp_path):
    transport = _FakeTransport(_success_response(usage={}))
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(LiveUsageError, match="usage_prompt_tokens_missing"):
        _send(adapter)
    record = ledger.snapshot()["records"][0]
    assert record["usage_available"] is False
    assert record["prompt_tokens"] is None
    assert record["status"] == "invalid_usage"
    assert ledger.stopped is True
    before = transport.calls
    with pytest.raises(LiveSendBlocked, match="ledger_stopped"):
        _send(adapter)
    assert transport.calls == before


def test_total_token_mismatch_stops_before_next_request(tmp_path):
    transport = _FakeTransport(
        _success_response(
            usage={"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 111}
        )
    )
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(LiveUsageError, match="usage_total_mismatch"):
        _send(adapter)
    assert ledger.stopped is True
    assert ledger.snapshot()["records"][0]["total_tokens"] is None


def test_completion_over_reservation_is_rejected(tmp_path):
    transport = _FakeTransport(
        _success_response(
            usage={"prompt_tokens": 10, "completion_tokens": 2001, "total_tokens": 2011}
        )
    )
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(LiveUsageError, match="usage_completion_over_reservation"):
        _send(adapter)
    assert ledger.stopped is True


def test_request_quota_and_cost_are_hard(tmp_path):
    env = _env(SCHEME_A_LIVE_REQUEST_LIMIT="1")
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport, env=env)
    _send(adapter)
    with pytest.raises(LiveSendBlocked, match="request_quota_exhausted"):
        _send(adapter)
    assert transport.calls == 1


def test_per_case_prompt_pins_are_required_and_enforced(tmp_path):
    other = canonical_hash([{"role": "user", "content": "other case"}])
    env = _env(
        **{
            "SCHEME_A_LIVE_CASE_IDS": "L0-01,L1-01",
            "SCHEME_A_LIVE_PROMPT_SHA256": f"L0-01={PROMPT_SHA},L1-01={other}",
        }
    )
    adapter, ledger = _adapter(tmp_path, _FakeTransport(_success_response()), env=env)
    assert adapter.policy.prompt_pin("L0-01") == PROMPT_SHA
    _send(adapter)
    with pytest.raises(LiveSendBlocked, match="prompt_hash_mismatch"):
        _send(adapter, case_id="L1-01", context_id="generation:L1-01")
    assert len(ledger.snapshot()["records"]) == 1


def test_per_case_prompt_pins_must_cover_every_authorized_case(tmp_path):
    with pytest.raises(LiveSendBlocked, match="invalid_live_pin"):
        LivePilotPolicy.from_env(
            _env(
                **{
                    "SCHEME_A_LIVE_CASE_IDS": "L0-01,L1-01",
                    "SCHEME_A_LIVE_PROMPT_SHA256": f"L0-01={PROMPT_SHA}",
                }
            )
        )


def test_adapter_transport_disables_invisible_retry(tmp_path, monkeypatch):
    captured = {}

    class CaptureTransport:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(live_provider, "DeepSeekTransport", CaptureTransport)
    monkeypatch.setattr(
        live_provider, "require_external_model_calls_permitted", lambda env: None
    )
    policy = LivePilotPolicy.from_env(_env())
    adapter = DeepSeekLiveAdapter(
        policy=policy,
        ledger=LiveUsageLedger(policy, tmp_path / "ledger.jsonl"),
        environ={"DEEPSEEK_API_KEY": "present"},
    )
    adapter._get_transport()
    assert captured["max_attempts"] == 1


def test_provider_retry_attempts_are_counted_as_requests(tmp_path):
    class FlakyTransport(_FakeTransport):
        def open(self, payload):
            self.calls += 1
            if self.calls == 1:
                raise OSError("connection reset")
            return (object(), _FakeResponse())

    transport = FlakyTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(OSError, match="connection reset"):
        _send(adapter)
    _send(adapter)
    records = ledger.snapshot()["records"]
    assert len(records) == 2
    assert records[0]["status"] == "transport_error"
    assert records[1]["status"] == "succeeded"
    assert ledger.snapshot()["remaining"]["requests"] == 6


def test_structured_output_rejects_unknown_tool_and_hidden_text(tmp_path):
    response = _success_response()
    with pytest.raises(ModelOutputRejected, match="tool_not_allowlisted"):
        parse_structured_output(response, allowed_tools=set())
    no_action = {
        "choices": [
            {"message": {"content": "", "tool_calls": []}, "finish_reason": "stop"}
        ]
    }
    with pytest.raises(ModelOutputRejected, match="empty_model_output"):
        parse_structured_output(no_action, allowed_tools={"construct.line"})


def test_adapter_rejects_non_allowlisted_tool_before_any_cad_execution(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(ModelOutputRejected, match="tool_not_allowlisted"):
        _send(adapter, allowed_tools={"edit.translate"})
    assert transport.calls == 1
    assert ledger.snapshot()["records"][0]["status"] == "output_rejected"


def test_prompt_usage_over_reservation_stops_ledger(tmp_path):
    response = _success_response(
        {"prompt_tokens": 10**9, "completion_tokens": 40, "total_tokens": 10**9 + 40}
    )
    adapter, ledger = _adapter(tmp_path, _FakeTransport(response))
    with pytest.raises(LiveUsageError, match="usage_prompt_over_reservation"):
        _send(adapter)
    assert ledger.stopped is True


def test_response_model_mismatch_stops_ledger(tmp_path):
    response = _success_response()
    response["model"] = "deepseek-chat"
    transport = _FakeTransport(response)
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(LiveUsageError, match="response_model_mismatch"):
        _send(adapter)
    assert ledger.stopped is True


def test_ledger_reload_preserves_records_and_budget(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    _send(adapter)
    path = tmp_path / "ledger.jsonl"
    policy = LivePilotPolicy.from_env(_env())
    reloaded = LiveUsageLedger(policy, path)
    snapshot = reloaded.snapshot()
    assert len(snapshot["records"]) == 1
    assert snapshot["totals"]["total_tokens"] == 160
    assert snapshot["remaining"]["requests"] == 7


def test_generation_and_verification_have_separate_contexts(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    _send(adapter)
    _send(
        adapter,
        agent_role="verifier",
        context_id="verification:L0-01:round-1",
        messages=MESSAGES,
    )
    records = ledger.snapshot()["records"]
    assert [item["agent_role"] for item in records] == ["generator", "verifier"]
    assert records[0]["context_id"] != records[1]["context_id"]


def test_role_context_prefix_is_enforced_before_send(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(LiveSendBlocked, match="context_role_mismatch"):
        _send(adapter, context_id="verification:L0-01")
    with pytest.raises(LiveSendBlocked, match="context_role_mismatch"):
        _send(
            adapter,
            agent_role="verifier",
            context_id="generation:L0-01",
            messages=MESSAGES,
        )
    assert transport.calls == 0
    assert ledger.snapshot()["records"] == []


def test_policy_pins_are_required_only_when_live_is_enabled(tmp_path):
    with pytest.raises(LiveSendBlocked, match="missing_live_pin"):
        LivePilotPolicy.from_env({LIVE_SEND_ENV: "1"})
    disabled = LivePilotPolicy.from_env({LIVE_SEND_ENV: "0"})
    assert disabled.send_enabled is False
