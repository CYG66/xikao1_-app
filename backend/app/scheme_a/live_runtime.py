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

from .agent_control import (
    ControlSchemaError,
    action_for_tool_id,
    control_catalog_sha256,
    is_control_tool_id,
    is_mutating_descriptor,
    provider_function_name,
    provider_name_map,
    provider_tools,
    specs_for_role,
    validate_control_call,
)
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
    """Delegate to the single provider-name authority in agent_control."""
    return provider_function_name(tool_id)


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
    *,
    include_control: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Build the provider-format catalogue and its name -> tool_id map.

    The descriptor list comes from A2/A3/A4; this function never adds a CAD tool
    that is absent from the authoritative registry view it is given.  The
    separate ``agent.*`` control layer is added explicitly and is never derived
    from a model-supplied name.
    """
    if role not in {"generator", "verifier"}:
        raise ValueError(f"unknown role {role!r}")
    tools: list[dict[str, Any]] = []
    names: dict[str, str] = {}
    for descriptor in descriptors:
        tool_id = str(descriptor.get("tool_id") or "")
        if not tool_id:
            continue
        if is_control_tool_id(tool_id):
            raise ValueError(f"CAD descriptor may not claim control tool {tool_id}")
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
    if include_control:
        for tool in provider_tools(role):
            name = tool["function"]["name"]
            internal = provider_name_map(role)[name]
            if name in names:
                raise ValueError(f"provider control name collision: {name}")
            names[name] = internal
            tools.append(tool)
    tools.sort(key=lambda item: item["function"]["name"])
    return tools, names


def role_catalog_sha256(tools: list[dict[str, Any]]) -> str:
    return canonical_hash(tools)


def _role_descriptors(platform, role: str, *, structured: bool = False) -> list[Mapping[str, Any]]:
    """Return model-callable CAD descriptors for a role.

    The verifier has no independent CAD function surface.  Its read-only
    capabilities are invoked through ``agent__measure``/``agent__query`` so
    that requirement binding is part of the declared control schema and the
    A2 registry still validates every inner argument against the real tool
    schema.

    In structured-contract mode the generator sees no bare workspace mutation
    function.  Every such capability remains in the A2 registry and is reached
    through ``agent__execute_plan``.
    """
    if role == "verifier":
        return []
    descriptors = [
        item for item in platform.registry.descriptors_json()
        if item.get("status") == "available"
        and role in (item.get("allowed_roles") or [])
    ]
    if structured and role == "generator":
        descriptors = [
            item for item in descriptors
            if not is_mutating_descriptor(item)
        ]
    return descriptors


def cad_tool_provider_payload(
    platform, role: str, *, structured: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, str], str]:
    """CAD/measurement layer only, with no control tools."""
    tools, names = build_role_catalog(
        _role_descriptors(platform, role, structured=structured),
        role,
        include_control=False,
    )
    return tools, names, role_catalog_sha256(tools)


def tool_provider_payload(
    platform, role: str, *, structured: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, str], str]:
    """Derive the complete role catalogue from the A2 ToolRegistry and control layer.

    ``allowed_roles`` in the registry is a coarse declaration; the verifier's
    actual read-only boundary is enforced by A4, so the registry view is
    intersected with that boundary instead of hard-coding a second list.
    """
    tools, names = build_role_catalog(
        _role_descriptors(platform, role, structured=structured), role,
    )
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
        trace=None,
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
        self.trace = trace
        self._turn = 0
        self._budget = None
        self.stage = ""
        self.last_usage: dict[str, Any] | None = None
        self._send = DeepSeekLiveAdapter(
            policy=policy,
            ledger=ledger,
            transport=transport,
            offline=offline,
            environ=environ,
            trace=trace,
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
        turn = self._turn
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
        if self.trace is not None:
            self.trace.record(
                "model_request",
                agent_role=self.agent_role,
                turn=turn,
                action="model_request",
                status="sent",
                result={
                    "messages_sha256": canonical_hash(messages),
                    "tools_sha256": actual_tools,
                    "provider": self.policy.provider,
                    "model": self.policy.model,
                    "prior_source": prior_source,
                },
            )
        try:
            result = self._send.send(
                agent_role=self.agent_role,
                case_id=self.case_id,
                context_id=f"{'generation' if self.agent_role == 'generator' else 'verification'}:{self.case_id}:turn-{turn}",
                messages=messages,
                tools=role_tools,
                max_output_tokens=min(
                    getattr(
                        self.policy,
                        "max_output_tokens_per_request",
                        MAX_OUTPUT_TOKENS_PER_REQUEST,
                    ),
                    max(1, int((budget_state or {}).get("max_output_tokens") or MAX_OUTPUT_TOKENS_PER_REQUEST)),
                ),
                allowed_tools=frozenset(names.values()),
                tool_names=names,
                case_text=self.case_text,
                budget=self._budget,
                turn=turn,
                prior_source=prior_source,
                run_id=self.run_id,
                code_version=self.code_version,
                stage=str(getattr(self, "stage", "") or ""),
            )
        except Exception as error:
            diagnostic = dict(self._send.last_diagnostic or {})
            if self.trace is not None:
                self.trace.record(
                    "model_exception",
                    agent_role=self.agent_role,
                    turn=turn,
                    provider_request_id=diagnostic.get("provider_request_id")
                    or self._send.last_request_id,
                    action="model_exception",
                    status="error",
                    error_code=getattr(error, "code", None) or type(error).__name__,
                    result={
                        "classification": diagnostic.get("classification"),
                        "output_rejection": diagnostic.get("output_rejection"),
                        "usage": self._send.last_usage,
                        "response_sha256": diagnostic.get("body_sha256"),
                    },
                )
            raise
        self.last_usage = self._send.last_usage
        diagnostic = dict(result.get("response_diagnostic") or {})
        structured = result["structured_output"]
        if self.trace is not None:
            self.trace.record(
                "model_response",
                agent_role=self.agent_role,
                turn=turn,
                provider_request_id=diagnostic.get("provider_request_id")
                or self._send.last_request_id,
                action="model_response",
                status="ok",
                result={
                    "classification": diagnostic.get("classification"),
                    "finish_reason": diagnostic.get("finish_reason"),
                    "usage": self.last_usage,
                    "response_sha256": diagnostic.get("body_sha256"),
                    "tool_call_count": len(structured.get("actions") or []),
                },
            )
        return self._to_action(structured)

    # ------------------------------------------------------------- conversion
    def _to_action(self, structured: Mapping[str, Any]) -> dict[str, Any]:
        actions = list(structured.get("actions") or [])
        assistant_message = structured.get("assistant_message")
        tool_calls = [item for item in actions if item.get("type") == "tool_call"]
        if tool_calls:
            if len(tool_calls) != len(actions):
                raise ModelOutputRejected("mixed_tool_calls_and_text")
            control_calls = [
                item for item in tool_calls if is_control_tool_id(str(item.get("tool_id")))
            ]
            cad_calls = [
                item for item in tool_calls if not is_control_tool_id(str(item.get("tool_id")))
            ]
            if control_calls:
                normalised = []
                for item in control_calls:
                    action = action_for_tool_id(str(item["tool_id"]))
                    if action not in specs_for_role(self.agent_role):
                        # Unknown or role-illegal native tools remain hard
                        # rejections.  Only a registered, role-legal control
                        # tool with ordinary argument defects is correctable.
                        raise ModelOutputRejected(
                            f"control_action_not_allowed:{action}"
                        )
                    try:
                        arguments = validate_control_call(
                            self.agent_role, str(action), item.get("arguments")
                        )
                    except ControlSchemaError as error:
                        if self.trace is not None:
                            self.trace.record(
                                "control_rejection",
                                agent_role=self.agent_role,
                                turn=self._turn,
                                provider_tool_call_id=item.get("provider_call_id"),
                                action=str(action),
                                tool_id=str(item["tool_id"]),
                                arguments=item.get("arguments"),
                                status="rejected",
                                error_code=error.code,
                                detail=error.detail,
                            )
                        # Return a structured, non-executing observation.  A3
                        # applies the same bounded protocol-correction budget
                        # used for CAD protocol errors and keeps the native
                        # provider tool_call_id paired with this observation.
                        return {
                            "action": "protocol_error",
                            "protocol_code": "CONTROL_SCHEMA_INVALID",
                            "message": (
                                f"control tool {action} arguments rejected: "
                                f"{error.code}"
                            ),
                            "details": {
                                "control_action": str(action),
                                "provider_function_name": item.get("provider_function_name"),
                                "schema_error": error.code,
                                "schema_detail": error.detail,
                            },
                            "provider_call_id": item.get("provider_call_id"),
                            "_live_provider_message": assistant_message,
                        }
                    if self.trace is not None:
                        self.trace.record(
                            "control_attempt",
                            agent_role=self.agent_role,
                            turn=self._turn,
                            provider_tool_call_id=item.get("provider_call_id"),
                            action=str(action),
                            tool_id=str(item["tool_id"]),
                            arguments=arguments,
                            status="accepted",
                            result={"schema": "valid"},
                        )
                    normalised.append(
                        {
                            "action": action,
                            "arguments": arguments,
                            "provider_call_id": item.get("provider_call_id"),
                            "provider_function_name": item.get("provider_function_name"),
                            "tool_id": item.get("tool_id"),
                        }
                    )
                payload: dict[str, Any] = {
                    "action": "control_calls",
                    "control_calls": normalised,
                    "_live_provider_message": assistant_message,
                }
                if cad_calls:
                    # The adapter does not execute either half of a mixed
                    # batch.  It returns both sides so the agent can issue a
                    # visible diagnostic and choose one layer next turn.
                    payload["mixed_control_and_cad"] = True
                    payload["calls"] = [
                        {
                            "tool_id": item["tool_id"],
                            "arguments": item["arguments"],
                            "provider_call_id": item.get("provider_call_id"),
                            "provider_function_name": item.get("provider_function_name"),
                        }
                        for item in cad_calls
                    ]
                return payload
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
        if "control_calls" in payload:
            # Control tools are native-only.  A content action may not smuggle
            # a control batch past the provider's function-call catalog.
            raise ModelOutputRejected("content_control_calls_forbidden")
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
    generator_tools, generator_names, generator_sha = tool_provider_payload(platform, "generator")
    verifier_tools, verifier_names, verifier_sha = tool_provider_payload(platform, "verifier")
    cad_generator_tools, _, cad_generator_sha = cad_tool_provider_payload(platform, "generator")
    cad_verifier_tools, _, cad_verifier_sha = cad_tool_provider_payload(platform, "verifier")
    from .agent_control import action_mapping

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
            "initial_generation_requests": policy.initial_generation_requests,
            "initial_verification_requests": policy.initial_verification_requests,
            "repair_requests": policy.repair_requests,
            "max_output_tokens_per_request": policy.max_output_tokens_per_request,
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
            "cad_generator_tools_sha256": cad_generator_sha,
            "cad_verifier_tools_sha256": cad_verifier_sha,
            "agent_control_generator_sha256": control_catalog_sha256("generator"),
            "agent_control_verifier_sha256": control_catalog_sha256("verifier"),
            "complete_provider_schema_sha256": {
                "generator": generator_sha,
                "verifier": verifier_sha,
            },
            "agent_control_action_map": action_mapping(),
            "generator_tool_ids": [
                item["function"]["name"] for item in generator_tools
            ],
            "verifier_tool_ids": [
                item["function"]["name"] for item in verifier_tools
            ],
            "cad_generator_tool_ids": [
                item["function"]["name"] for item in cad_generator_tools
            ],
            "cad_verifier_tool_ids": [
                item["function"]["name"] for item in cad_verifier_tools
            ],
            "agent_control_tool_ids": {
                "generator": [
                    item["function"]["name"] for item in provider_tools("generator")
                ],
                "verifier": [
                    item["function"]["name"] for item in provider_tools("verifier")
                ],
            },
            "provider_name_to_tool_id": {
                "generator": generator_names,
                "verifier": verifier_names,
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
    "cad_tool_provider_payload",
    "provider_tool_name",
    "role_catalog_sha256",
    "tool_provider_payload",
]
