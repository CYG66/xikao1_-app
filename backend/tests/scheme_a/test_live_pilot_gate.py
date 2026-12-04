from __future__ import annotations

import json
import math

import pytest

from app.scheme_a import live_provider
from app.scheme_a.a5_budget import BudgetLimits, SharedBudgetLedger
from app.scheme_a.live_provider import (
    GENERATOR_PROMPT_SHA_ENV,
    GENERATOR_TOOLS_SHA_ENV,
    LIVE_SEND_ENV,
    MESSAGE_BUILDER_ENV,
    MESSAGE_BUILDER_VERSION,
    VERIFIER_PROMPT_SHA_ENV,
    VERIFIER_TOOLS_SHA_ENV,
    DeepSeekLiveAdapter,
    LivePilotPolicy,
    LiveSendBlocked,
    LiveUsageError,
    LiveUsageLedger,
    ModelOutputRejected,
    canonical_hash,
    parse_structured_output,
)


CASE_ID = "L0-01"
CASE_TEXT = "Create one 100 mm line from (0,0) to (100,0)."
GEN_SYSTEM = "You are the Scheme A generator."
VER_SYSTEM = "You are the Scheme A verifier."
MESSAGES = [
    {"role": "system", "content": GEN_SYSTEM},
    {"role": "user", "content": CASE_TEXT},
]
GEN_DESCRIPTORS = [
    {
        "tool_id": "construct.line",
        "title": "create a line",
        "capability": "create a line",
        "input_schema": {
            "type": "object",
            "properties": {"start": {"type": "object"}, "end": {"type": "object"}},
            "required": ["start", "end"],
        },
    }
]
VER_DESCRIPTORS = [
    {
        "tool_id": "measure.length",
        "title": "measure length",
        "capability": "measure length",
        "input_schema": {
            "type": "object",
            "properties": {"object_id": {"type": "string"}},
            "required": ["object_id"],
        },
    }
]


def _provider(descriptors):
    from app.scheme_a.live_runtime import build_role_catalog
    return build_role_catalog(descriptors, "generator" if descriptors is GEN_DESCRIPTORS else "verifier")


GEN_TOOLS, GEN_NAMES = _provider(GEN_DESCRIPTORS)
VER_TOOLS, VER_NAMES = _provider(VER_DESCRIPTORS)


def _env(**overrides):
    values = {
        LIVE_SEND_ENV: "1",
        "SCHEME_A_LIVE_RUN_ID": "run-l0-001",
        "SCHEME_A_LIVE_MODEL": "deepseek-flash",
        "SCHEME_A_LIVE_CODE_VERSION": "0c007be",
        "SCHEME_A_LIVE_PROMPT_SHA256": f"{CASE_ID}={canonical_hash(CASE_TEXT)}",
        GENERATOR_PROMPT_SHA_ENV: canonical_hash(GEN_SYSTEM),
        VERIFIER_PROMPT_SHA_ENV: canonical_hash(VER_SYSTEM),
        GENERATOR_TOOLS_SHA_ENV: canonical_hash(GEN_TOOLS),
        VERIFIER_TOOLS_SHA_ENV: canonical_hash(VER_TOOLS),
        MESSAGE_BUILDER_ENV: MESSAGE_BUILDER_VERSION,
        "SCHEME_A_LIVE_CASE_IDS": CASE_ID,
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


def _success_response(usage=None, name="construct__line"):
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
                                "name": name,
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


def _adapter(tmp_path, transport, env=None, role="generator", ledger_name="ledger.jsonl"):
    policy = LivePilotPolicy.from_env(env or _env())
    ledger = LiveUsageLedger(policy, tmp_path / ledger_name)
    return (
        DeepSeekLiveAdapter(
            policy=policy,
            ledger=ledger,
            transport=transport,
            offline=True,
            environ={"DEEPSEEK_API_KEY": "present-but-must-not-be-used"},
        ),
        ledger,
    )


def _send(adapter, **overrides):
    role = overrides.pop("agent_role", "generator")
    tools = overrides.pop("tools", GEN_TOOLS if role == "generator" else VER_TOOLS)
    allowed = overrides.pop(
        "allowed_tools",
        frozenset(GEN_NAMES.values()) if role == "generator" else frozenset(VER_NAMES.values()),
    )
    names = overrides.pop("tool_names", GEN_NAMES if role == "generator" else VER_NAMES)
    params = {
        "agent_role": role,
        "case_id": CASE_ID,
        "context_id": f"{'generation' if role == 'generator' else 'verification'}:{CASE_ID}:turn-1",
        "messages": MESSAGES,
        "tools": tools,
        "max_output_tokens": 2000,
        "allowed_tools": allowed,
        "tool_names": names,
        "case_text": CASE_TEXT,
        "budget": None,
        "turn": 1,
        "prior_source": "initial",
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
        offline=True,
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
        ({"system_prompt": "other"}, "system_prompt_hash_mismatch"),
        ({"case_text": "changed"}, "case_prompt_hash_mismatch"),
    ):
        if "system_prompt" in override:
            messages = [{"role": "system", "content": override.pop("system_prompt")}, MESSAGES[1]]
            with pytest.raises(LiveSendBlocked, match=reason):
                _send(adapter, messages=messages)
        else:
            with pytest.raises(LiveSendBlocked, match=reason):
                _send(adapter, **override)
    assert transport.calls == 0
    assert ledger.snapshot()["records"] == []


def test_success_records_request_level_usage_cost_and_dynamic_hash(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    response = _send(adapter)
    assert transport.calls == 1
    parsed = parse_structured_output(
        response, allowed_tools={"construct.line"}, tool_names=GEN_NAMES,
    )
    assert parsed["actions"][0]["tool_id"] == "construct.line"
    record = ledger.snapshot()["records"][0]
    assert record["provider"] == "deepseek"
    assert record["model"] == "deepseek-flash"
    assert record["agent_role"] == "generator"
    assert record["case_id"] == CASE_ID
    assert record["prompt_tokens"] == 120
    assert record["completion_tokens"] == 40
    assert record["total_tokens"] == 160
    assert record["usage_available"] is True
    assert record["cost_usd"] == pytest.approx(0.0002)
    assert record["status"] == "succeeded"
    assert record["payload_sha256"] == canonical_hash(transport.payloads[0])
    assert record["case_sha256"] == canonical_hash(CASE_TEXT)
    assert record["system_prompt_sha256"] == canonical_hash(GEN_SYSTEM)
    assert record["turn"] == 1
    assert record["prior_observation_source"] == "initial"
    assert ledger.snapshot()["remaining"]["requests"] == 7
    assert transport.payloads[0]["model"] == "deepseek-flash"
    assert transport.payloads[0]["stream"] is False
    assert transport.payloads[0]["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in transport.payloads[0]


def test_dynamic_payloads_differ_but_frozen_pins_do_not(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    _send(adapter)
    second = MESSAGES + [
        {"role": "assistant", "content": '{"action":"tool_calls"}'},
        {"role": "tool", "content": '{"observation":"ok"}'},
    ]
    _send(adapter, messages=second, turn=2, prior_source="trusted_tool_observation")
    records = ledger.snapshot()["records"]
    assert records[0]["payload_sha256"] != records[1]["payload_sha256"]
    assert records[0]["case_sha256"] == records[1]["case_sha256"]
    assert records[0]["system_prompt_sha256"] == records[1]["system_prompt_sha256"]
    assert records[1]["prior_observation_source"] == "trusted_tool_observation"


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


def test_input_and_cost_caps_refuse_before_transport(tmp_path):
    for override, reason in (
        ({"SCHEME_A_LIVE_INPUT_TOKENS": "10"}, "input_token_quota_exceeded"),
        ({"SCHEME_A_LIVE_COST_USD": "0.000001"}, "cost_quota_exceeded"),
    ):
        transport = _FakeTransport(_success_response())
        adapter, ledger = _adapter(tmp_path, transport, env=_env(**override))
        with pytest.raises(LiveSendBlocked, match=reason):
            _send(adapter)
        assert transport.calls == 0
        assert ledger.snapshot()["records"] == []


def test_per_case_case_pins_are_required_and_enforced(tmp_path):
    other = canonical_hash("other case")
    env = _env(
        **{
            "SCHEME_A_LIVE_CASE_IDS": "L0-01,L1-01",
            "SCHEME_A_LIVE_PROMPT_SHA256": f"L0-01={canonical_hash(CASE_TEXT)},L1-01={other}",
        }
    )
    adapter, ledger = _adapter(tmp_path, _FakeTransport(_success_response()), env=env)
    assert adapter.policy.case_pin("L0-01") == canonical_hash(CASE_TEXT)
    _send(adapter)
    with pytest.raises(LiveSendBlocked, match="case_prompt_hash_mismatch"):
        _send(adapter, case_id="L1-01", context_id="generation:L1-01:turn-1")
    assert len(ledger.snapshot()["records"]) == 1


def test_per_case_case_pins_must_cover_every_authorized_case(tmp_path):
    with pytest.raises(LiveSendBlocked, match="invalid_live_pin"):
        LivePilotPolicy.from_env(
            _env(
                **{
                    "SCHEME_A_LIVE_CASE_IDS": "L0-01,L1-01",
                    "SCHEME_A_LIVE_PROMPT_SHA256": f"L0-01={canonical_hash(CASE_TEXT)}",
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


def test_transport_injection_requires_explicit_offline_mode(tmp_path):
    policy = LivePilotPolicy.from_env(_env())
    with pytest.raises(ValueError, match="offline=True"):
        DeepSeekLiveAdapter(
            policy=policy,
            ledger=LiveUsageLedger(policy, tmp_path / "ledger.jsonl"),
            transport=_FakeTransport(_success_response()),
        )


def test_transport_error_freezes_instead_of_retrying(tmp_path):
    class BrokenTransport(_FakeTransport):
        def open(self, payload):
            self.calls += 1
            raise OSError("connection reset")

    transport = BrokenTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(OSError, match="connection reset"):
        _send(adapter)
    assert transport.calls == 1
    assert ledger.snapshot()["records"][0]["status"] == "transport_error"
    assert ledger.stopped is True
    with pytest.raises(LiveSendBlocked, match="ledger_stopped"):
        _send(adapter)
    assert transport.calls == 1


def test_structured_output_rejects_unknown_tool_and_hidden_text():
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
    transport = _FakeTransport(_success_response(name="edit__translate"))
    adapter, ledger = _adapter(tmp_path, transport)
    with pytest.raises(ModelOutputRejected, match="tool_not_allowlisted"):
        _send(adapter)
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


def test_shared_budget_is_reloaded_from_the_live_ledger(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    budget = SharedBudgetLedger(limits=BudgetLimits(
        max_model_requests=8, max_input_tokens=100000,
        max_output_tokens=20000, max_total_tokens=120000,
        max_cost_usd=0.30,
    ))
    _send(adapter, budget=budget)
    assert budget.model_requests == 1
    assert budget.input_tokens == 120
    fresh = SharedBudgetLedger(limits=budget.limits)
    ledger.restore_budget(fresh)
    assert fresh.model_requests == 1
    assert fresh.input_tokens == 120
    assert fresh.cost_usd == pytest.approx(0.0002)


def test_shared_budget_refuses_before_the_ledger_is_touched(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    budget = SharedBudgetLedger(limits=BudgetLimits(
        max_model_requests=0, max_input_tokens=100000,
        max_output_tokens=20000, max_total_tokens=120000,
        max_cost_usd=0.30,
    ))
    with pytest.raises(LiveSendBlocked, match="shared_budget_request_limit"):
        _send(adapter, budget=budget)
    assert transport.calls == 0
    assert ledger.snapshot()["records"] == []


def test_shared_budget_rejects_invalid_numbers():
    budget = SharedBudgetLedger(limits=BudgetLimits())
    for value in (float("nan"), float("inf"), -1.0, True):
        reservation, info = budget.admit_request(
            role="generator", input_tokens=10, output_tokens=10, cost_usd=value,
        )
        assert reservation is None
        assert info["boundary"] == "invalid_cost"


def test_generation_and_verification_have_separate_contexts(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    _send(adapter)
    adapter._transport.response = _success_response(name="measure__length")
    _send(
        adapter,
        agent_role="verifier",
        context_id="verification:L0-01:turn-1",
        messages=[{"role": "system", "content": VER_SYSTEM}, MESSAGES[1]],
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
            messages=[{"role": "system", "content": VER_SYSTEM}, MESSAGES[1]],
        )
    assert transport.calls == 0
    assert ledger.snapshot()["records"] == []


def test_policy_pins_are_required_only_when_live_is_enabled(tmp_path):
    with pytest.raises(LiveSendBlocked, match="missing_live_pin"):
        LivePilotPolicy.from_env({LIVE_SEND_ENV: "1"})
    disabled = LivePilotPolicy.from_env({LIVE_SEND_ENV: "0"})
    assert disabled.send_enabled is False


def test_closed_run_cannot_be_reused(tmp_path):
    transport = _FakeTransport(_success_response())
    adapter, ledger = _adapter(tmp_path, transport)
    _send(adapter)
    ledger.close_run("completed")
    with pytest.raises(LiveSendBlocked, match="run_id_reused"):
        _send(adapter)
    with pytest.raises(LiveSendBlocked, match="run_id_reused"):
        LiveUsageLedger(LivePilotPolicy.from_env(_env()), tmp_path / "ledger.jsonl")
