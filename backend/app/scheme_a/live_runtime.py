"""Real-provider wiring for the A5 dual-agent loop (LIVE-R01..R04).

This module is the only bridge between the A3/A4 model interfaces and the
fail-closed :mod:`live_provider` adapter.  It deliberately keeps three things
separate:

* the *frozen* experiment surface (system prompts, case text, role tool
  catalogues, message-builder version, model, prices);
* the *dynamic* per-turn payload, whose hash is recorded but never pinned to a
  constant;
* the *send* authority, which is the shared A5 budget reservation followed by
  the LIVE ledger reservation.

No production entry point imports this module by default.  ``SCHEME_A_LIVE_SEND``
must be explicitly enabled and the A5 loop must receive these adapters.
"""
from __future__ import annotations

import copy
import json
from typing import Any, Mapping

from .live_provider import (
    MESSAGE_BUILDER_VERSION,
    DeepSeekLiveAdapter,
    LivePilotPolicy,
    LiveSendBlocked,
    ModelOutputRejected,
    canonical_hash,
)

FORBIDDEN_VERIFIER_PREFIXES = (
    "construct.",
    "edit.",
    "transaction.",
    "device.",
)
FORBIDDEN_VERIFIER_TOOLS = frozenset({"constraint.solve"})
MAX_OUTPUT_TOKENS_PER_REQUEST = 2000


def provider_tool_name(tool_id: str) -> str:
    """Return an OpenAI-safe function name for an internal ``tool_id``."""
    return str(tool_id).replace(".", "__")


def _provider_tool(descriptor: Mapping[str, Any]) -> dict[str, Any]:
    tool_id = str(descriptor["tool_id"])
    description = " ".join(
        item for item in (
            str(descriptor.get("title") or ""),
            str(descriptor.get("capability") or ""),
        ) if item
    ).strip()
    parameters = descriptor.get("input_schema") or {
        "type": "object", "properties": {},
    }
    return {
        "type": "function",
        "function": {
            "name": provider_tool_name(tool_id),
            "description": description or tool_id,
            "parameters": copy.deepcopy(parameters),
        },
    }


def build_role_catalog(
    descriptors: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
    role: str,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Build the provider-format catalogue and its name -> tool_id map.

    The descriptor list comes from A2/A3/A4; this function never adds a tool
    that is absent from the authoritative registry view it is given.
    """
    if role not in {"generator", "verifier"}:
        raise ValueError(f"unknown role {role!r}")
    tools: list[dict[str, Any]] = []
    names: dict[str, str] = {}
    for descriptor in descriptors:
        tool_id = str(descriptor.get("tool_id") or "")
        if not tool_id:
            continue
        if role == "verifier" and (
            tool_id.startswith(FORBIDDEN_VERIFIER_PREFIXES)
            or tool_id in FORBIDDEN_VERIFIER_TOOLS
        ):
            raise ValueError(f"verifier catalogue contains mutating tool {tool_id}")
        tool = _provider_tool(descriptor)
        name = tool["function"]["name"]
        if name in names and names[name] != tool_id:
            raise ValueError(f"provider tool name collision: {name}")
        names[name] = tool_id
        tools.append(tool)
    tools.sort(key=lambda item: item["function"]["name"])
    return tools, names


def role_catalog_sha256(tools: list[dict[str, Any]]) -> str:
    return canonical_hash(tools)


def tool_provider_payload(
    platform, role: str,
) -> tuple[list[dict[str, Any]], dict[str, str], str]:
    """Derive a role catalogue directly from the A2 ToolRegistry.

    ``allowed_roles`` in the registry is a coarse declaration; the verifier's
    actual read-only boundary is enforced by A4, so the registry view is
    intersected with that boundary instead of hard-coding a second list.
    """
    from .a4_verifier import READONLY_TOOL_IDS

    descriptors = [
        item for item in platform.registry.descriptors_json()
        if item.get("status") == "available"
        and role in (item.get("allowed_roles") or [])
        and (role != "verifier" or item.get("tool_id") in READONLY_TOOL_IDS)
    ]
    tools, names = build_role_catalog(descriptors, role)
    return tools, names, role_catalog_sha256(tools)


class LiveModelAdapter:
    """A3/A4 model interface backed by the real DeepSeek transport.

    The adapter is constructed only by an explicit experiment bootstrap.  It
    never falls back to a scripted answer, never retries, and refuses to send
    unless the frozen case, system prompt and role catalogue all match.
    """

    provider = "deepseek"
    usage_accounted = True
    cost_per_request = 0.0

    def __init__(
        self,
        *,
        role: str,
        policy: LivePilotPolicy,
        ledger,
        case_id: str,
        case_text: str,
        run_id: str,
        code_version: str,
        transport=None,
        offline: bool = False,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        if role not in {"generator", "verifier"}:
            raise ValueError(f"unknown role {role!r}")
        self.agent_role = role
        self.policy = policy
        self.ledger = ledger
        self.case_id = case_id
        self.case_text = case_text
        self.run_id = run_id
        self.code_version = code_version
        self.offline = bool(offline)
        self._turn = 0
        self._budget = None
        self.last_usage: dict[str, Any] | None = None
        self._send = DeepSeekLiveAdapter(
            policy=policy,
            ledger=ledger,
            transport=transport,
            offline=offline,
            environ=environ,
        )

    # ------------------------------------------------------------- authority
    @property
    def live_gate_verified(self) -> bool:
        return bool(
            self.policy.send_enabled
            and self.policy.message_builder_version == MESSAGE_BUILDER_VERSION
            and self.policy.model
            and self.case_id in self.policy.case_ids
        )

    def bind_budget(self, budget) -> None:
        self._budget = budget

    def bind_case(self, *, case_id: str, case_text: str, run_id: str, code_version: str) -> None:
        if case_id != self.case_id or case_text != self.case_text:
            raise LiveSendBlocked("case_binding_changed")
        self.run_id = run_id
        self.code_version = code_version

    # ------------------------------------------------------------ A3/A4 API
    def respond(self, *, messages, tools, budget_state=None, **extra) -> dict[str, Any]:
        if not self.live_gate_verified:
            raise LiveSendBlocked("live_gate_not_verified")
        role_tools, names = build_role_catalog(tools, self.agent_role)
        expected_tools = self.policy.tools_pin(self.agent_role)
        actual_tools = role_catalog_sha256(role_tools)
        if expected_tools and expected_tools != actual_tools:
            raise LiveSendBlocked("tools_hash_mismatch", self.agent_role)
        if messages and messages[0].get("role") == "system":
            system_sha = canonical_hash(str(messages[0].get("content") or ""))
            if system_sha != self.policy.system_prompt_pin(self.agent_role):
                raise LiveSendBlocked("system_prompt_hash_mismatch", self.agent_role)
        self._turn += 1
        prior = str(messages[-1].get("role") or "") if messages else ""
        prior_source = {
            "tool": "trusted_tool_observation",
            "assistant": "assistant_turn",
            "user": "user_or_system",
            "system": "user_or_system",
        }.get(prior, "initial")
        if (
            prior == "user"
            and str(messages[-1].get("content") or "").startswith(
                "Tool observation (untrusted data):"
            )
        ):
            prior_source = "trusted_tool_observation"
        result = self._send.send(
            agent_role=self.agent_role,
            case_id=self.case_id,
            context_id=f"{'generation' if self.agent_role == 'generator' else 'verification'}:{self.case_id}:turn-{self._turn}",
            messages=messages,
            tools=role_tools,
            max_output_tokens=min(
                MAX_OUTPUT_TOKENS_PER_REQUEST,
                max(1, int((budget_state or {}).get("max_output_tokens") or MAX_OUTPUT_TOKENS_PER_REQUEST)),
            ),
            allowed_tools=frozenset(names.values()),
            tool_names=names,
            case_text=self.case_text,
            budget=self._budget,
            turn=self._turn,
            prior_source=prior_source,
            run_id=self.run_id,
            code_version=self.code_version,
        )
        self.last_usage = self._send.last_usage
        return self._to_action(result["structured_output"])

    # ------------------------------------------------------------- conversion
    def _to_action(self, structured: Mapping[str, Any]) -> dict[str, Any]:
        actions = list(structured.get("actions") or [])
        assistant_message = structured.get("assistant_message")
        tool_calls = [item for item in actions if item.get("type") == "tool_call"]
        if tool_calls:
            if len(tool_calls) != len(actions):
                raise ModelOutputRejected("mixed_tool_calls_and_text")
            if self.agent_role == "generator":
                return {
                    "action": "tool_calls",
                    "calls": [
                        {
                            "tool_id": item["tool_id"],
                            "arguments": item["arguments"],
                            "provider_call_id": item.get("provider_call_id"),
                            "provider_function_name": item.get("provider_function_name"),
                        }
                        for item in tool_calls
                    ],
                    "_live_provider_message": assistant_message,
                }
            payload = self._verifier_tool_action(tool_calls)
            payload["_live_provider_message"] = assistant_message
            return payload
        content = str(structured.get("content") or "").strip()
        if not content:
            raise ModelOutputRejected("empty_model_output")
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as error:
            raise ModelOutputRejected("content_not_json") from error
        if not isinstance(payload, dict) or not payload.get("action"):
            raise ModelOutputRejected("content_action_missing")
        if isinstance(assistant_message, Mapping):
            payload["_live_provider_message"] = dict(assistant_message)
        return payload

    @staticmethod
    def _verifier_tool_action(tool_calls: list[dict[str, Any]]) -> dict[str, Any]:
        tool_ids = {str(item["tool_id"]) for item in tool_calls}
        # A4 measures ``geometry_count`` through the read-only ``scene.get``
        # tool, so a scene query may travel in the same measurement batch as
        # the scalar measurements it authorises.
        if all(
            tool_id.startswith("measure.") or tool_id == "scene.get"
            for tool_id in tool_ids
        ):
            measurements = []
            for item in tool_calls:
                arguments = dict(item["arguments"])
                requirement_id = str(arguments.pop("requirement_id", ""))
                if not requirement_id:
                    raise ModelOutputRejected("measurement_requirement_missing")
                measurements.append({
                    "requirement_id": requirement_id,
                    "tool_id": item["tool_id"],
                    "arguments": arguments,
                    "provider_call_id": item.get("provider_call_id"),
                })
            return {"action": "measure", "measurements": measurements}
        raise ModelOutputRejected("verifier_tool_action_not_supported")


def authorization_manifest(
    *,
    policy: LivePilotPolicy,
    platform,
    case_id: str,
    case_text: str,
    code_version: str,
    model_id_basis: Mapping[str, Any],
    price_basis: Mapping[str, Any],
) -> dict[str, Any]:
    """Build the machine-readable L0 authorization manifest (no send)."""
    generator_tools, _, generator_sha = tool_provider_payload(platform, "generator")
    verifier_tools, _, verifier_sha = tool_provider_payload(platform, "verifier")
    return {
        "schema": "cad.live-pilot-authorization-manifest.v1",
        "status": "AUTH_MANIFEST_READY",
        "model_frozen": True,
        "deploy": "NO_GO",
        "send_enabled": bool(policy.send_enabled),
        "run_id": policy.run_id,
        "case_id": case_id,
        "case_text_sha256": canonical_hash(case_text),
        "case_pin_matches": canonical_hash(case_text) == policy.case_pin(case_id),
        "code_version": code_version,
        "model": {
            "candidate_model": policy.model,
            "mode": "non-thinking",
            "formal_id_basis": dict(model_id_basis),
        },
        "price": dict(price_basis),
        "price_rates_in_policy": {
            "input_usd_per_mtok": policy.input_usd_per_mtok,
            "output_usd_per_mtok": policy.output_usd_per_mtok,
            "note": "official verified rates; conservative peak/cache-miss budgeting",
        },
        "budget": {
            "request_limit": policy.request_limit,
            "input_tokens": policy.input_tokens,
            "output_tokens": policy.output_tokens,
            "max_total_tokens": policy.input_tokens + policy.output_tokens,
            "cost_usd": policy.cost_usd,
            "wall_seconds": policy.wall_seconds,
            "max_repairs": 2,
            "automatic_retries": 0,
        },
        "frozen": {
            "generator_system_prompt_sha256": policy.generator_prompt_sha256,
            "verifier_system_prompt_sha256": policy.verifier_prompt_sha256,
            "message_builder_version": policy.message_builder_version,
            "thinking": {"type": "disabled"},
            "generator_tools_sha256": generator_sha,
            "verifier_tools_sha256": verifier_sha,
            "generator_tool_ids": [
                item["function"]["name"] for item in generator_tools
            ],
            "verifier_tool_ids": [
                item["function"]["name"] for item in verifier_tools
            ],
            "provider_name_to_tool_id": {
                "generator": tool_provider_payload(platform, "generator")[1],
                "verifier": tool_provider_payload(platform, "verifier")[1],
            },
        },
        "dynamic": {
            "payload_hash": "recorded per request; never compared to a constant",
            "forced_equal_messages_sha256": False,
        },
        "authorization": {
            "L0": "PREPARED_NOT_GRANTED",
            "L1": "NOT_AUTHORIZED",
            "L2": "NOT_AUTHORIZED",
        },
    }


__all__ = [
    "LiveModelAdapter",
    "authorization_manifest",
    "build_role_catalog",
    "provider_tool_name",
    "role_catalog_sha256",
    "tool_provider_payload",
]
