"""Role-scoped native control tools for the A3/A4 agent loops.

The model-facing provider catalogue has two permission layers:

* ordinary CAD / measurement tools, whose authority comes from the A2 registry;
* ``agent.*`` control tools, which only request a lifecycle transition and
  never carry transaction or geometry authority.

The control layer is deliberately small and explicit.  A provider function is
recognised only through the exact name returned by :func:`provider_name`; there
is no suffix matching and no fallback that turns an unknown tool into a control
action.  Every argument object is validated locally against a closed schema
before the A3/A4 loop is allowed to see it.
"""
from __future__ import annotations

import copy
import hashlib
import json
from typing import Any, Mapping

from .acceptance import CANONICAL_PROPERTIES

PROVIDER_PREFIX = "agent__"
INTERNAL_PREFIX = "agent."

# Roles and the complete set of lifecycle actions each role may request.
GENERATOR_ACTIONS = (
    "query_scene",
    "query_tools",
    "execute_plan",
    "output_candidate",
    "regenerate_candidate",
    "clarify",
    "unsupported",
    "failure",
)
VERIFIER_ACTIONS = (
    "query",
    "acceptance_plan",
    "measure",
    "coverage_review",
    "finish",
    "clarify",
    "failure",
)

ROLE_ACTIONS = {
    "generator": GENERATOR_ACTIONS,
    "verifier": VERIFIER_ACTIONS,
}

# Actions that end the model loop.  They are requests, never verdicts: A3/A4
# still run their deterministic completion/acceptance gates.
TERMINAL_ACTIONS = frozenset(
    {"output_candidate", "clarify", "unsupported", "failure", "finish"}
)


def _object(properties: dict[str, Any], *, required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(required or []),
        "additionalProperties": False,
    }


def _array(items: dict[str, Any], *, min_items: int = 0, max_items: int = 200) -> dict[str, Any]:
    return {
        "type": "array",
        "items": items,
        "minItems": min_items,
        "maxItems": max_items,
    }


def _string(max_length: int = 4000, *, min_length: int = 1) -> dict[str, Any]:
    return {"type": "string", "minLength": min_length, "maxLength": max_length}


_STRING_LIST = _array({"type": "string", "minLength": 1, "maxLength": 256}, max_items=200)
_SPAN = _array({"type": "integer"}, min_items=2, max_items=2)

_CAD_CALL = _object(
    {
        "tool_id": _string(256),
        # CAD arguments are already governed by the A2 tool schema.  The
        # control layer validates only the envelope and leaves the inner
        # object to the authoritative CAD registry.
        "arguments": {"type": "object", "additionalProperties": True},
        "provider_call_id": {"type": ["string", "null"], "maxLength": 256},
    },
    required=["tool_id", "arguments"],
)

_TASK_CONTRACT = _object(
    {
        "task_id": _string(128),
        "operation": {
            "type": "string",
            "enum": ["create", "modify", "delete", "query", "no_change"],
        },
        "source_text": _string(4000),
        "source_occurrence": {"type": "integer", "minimum": 0},
        "quantity": {"type": "integer", "minimum": 1, "maximum": 20},
        "scope": {"type": "string", "enum": ["objects", "scene"]},
        "target_object_ids": _STRING_LIST,
    },
    required=["operation", "source_text", "quantity", "scope"],
)

_GENERATOR_TASK = _object(
    {
        "task_id": _string(128),
        "depends_on": _STRING_LIST,
        "calls": _array(_CAD_CALL, min_items=1, max_items=20),
        "contract": _TASK_CONTRACT,
    },
    required=["task_id", "calls", "contract"],
)

_OBLIGATION = _object(
    {
        "requirement_id": _string(128),
        "property": {
            "type": "string",
            "minLength": 1,
            "maxLength": 128,
            "description": (
                "Canonical read-only property, derived from PROPERTY_SPECS. "
                "Use exactly one of: "
                + ", ".join(CANONICAL_PROPERTIES)
                + ". Unknown aliases are recorded as unsupported and cannot "
                "pass acceptance."
            ),
        },
        "source": {"type": "string", "enum": ["user", "history"]},
        "source_text": {"type": "string", "maxLength": 4000},
        "source_occurrence": {"type": "integer", "minimum": 0},
        "text_span": _SPAN,
        "expected_value": {"type": "number"},
        "expected": {"type": "number"},
        "unit": {"type": "string", "maxLength": 32},
        "tolerance": {"type": "number"},
        "tolerance_mm": {"type": "number"},
        "object_ids": _STRING_LIST,
        "candidate_revision": {"type": ["integer", "string", "null"]},
    },
    required=["requirement_id", "property", "source", "source_text", "object_ids"],
)
# ``expected_value`` and ``expected`` are aliases in the existing A4 parser;
# the native schema makes the alias explicit instead of guessing.
_OBLIGATION["anyOf"] = [
    {"required": ["expected_value"]},
    {"required": ["expected"]},
]

_MEASUREMENT = _object(
    {
        "requirement_id": _string(128),
        "tool_id": _string(256),
        "arguments": {"type": "object", "additionalProperties": True},
        "provider_call_id": {"type": ["string", "null"], "maxLength": 256},
    },
    required=["requirement_id", "tool_id", "arguments"],
)

_QUERY = _object(
    {
        "query_id": _string(128),
        "kind": {
            "type": "string",
            "enum": ["scene", "parent", "object", "selection", "history", "tools", "diff"],
        },
        "object_id": _string(256),
    },
    required=["kind"],
)

_COVERAGE_UNIT = _object(
    {
        "unit_id": _string(128),
        "source": {"type": "string", "enum": ["user", "history"]},
        "source_text": {"type": "string", "maxLength": 4000},
        "source_occurrence": {"type": "integer", "minimum": 0},
        "text_span": _SPAN,
        "obligation_ids": _STRING_LIST,
        "status": {"type": "string", "enum": ["covered", "unsupported", "ambiguous"]},
        "note": {"type": "string", "maxLength": 4000},
    },
    required=["unit_id", "source", "source_text", "obligation_ids", "status"],
)

_SPECS: dict[str, dict[str, dict[str, Any]]] = {
    "generator": {
        "query_scene": {
            "description": (
                "Read the authoritative current candidate scene. This is a control "
                "request; it does not mutate geometry."
            ),
            "parameters": _object(
                {"selected_object_ids": _STRING_LIST},
            ),
            "state_condition": "any generation turn",
            "requires_observation": True,
            "budget": "agent_action",
            "permission": "read_only_control",
            "terminal": False,
        },
        "query_tools": {
            "description": "Read the generator CAD tool catalogue, optionally filtered by id.",
            "parameters": _object({"tool_ids": _STRING_LIST}),
            "state_condition": "any generation turn",
            "requires_observation": True,
            "budget": "agent_action",
            "permission": "read_only_control",
            "terminal": False,
        },
        "execute_plan": {
            "description": (
                "Execute a bounded, ordered CAD task plan. Each inner call remains "
                "subject to the A2 CAD registry and the A3 tool budget."
            ),
            "parameters": _object(
                {"tasks": _array(_GENERATOR_TASK, min_items=1, max_items=20)},
                required=["tasks"],
            ),
            "state_condition": "any generation turn before output_candidate",
            "requires_observation": True,
            "budget": "cad_tool_calls_per_inner_call",
            "permission": "cad_workspace_write_via_registry",
            "terminal": False,
        },
        "output_candidate": {
            "description": (
                "Request the end of the generation phase. The server, not the model, "
                "decides whether a candidate is complete and ready for handoff."
            ),
            "parameters": _object(
                {
                    "task_kind": {
                        "type": ["string", "null"],
                        "enum": ["modify", "query", "delete_all", "no_change", None],
                    },
                    "reason": {"type": "string", "maxLength": 4000},
                },
            ),
            "state_condition": (
                "a real CAD execution or read observation exists; no unresolved tool "
                "failure or remaining task; deterministic completion gate still decides"
            ),
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "request_generation_finish_only",
            "terminal": True,
        },
        "regenerate_candidate": {
            "description": (
                "Explicitly abandon local repair and rebuild the candidate from the "
                "base scene. Allowed at most once."
            ),
            "parameters": _object({"reason": _string(4000)}, required=["reason"]),
            "state_condition": "before the single allowed regeneration",
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "request_regeneration_only",
            "terminal": False,
        },
        "clarify": {
            "description": "Stop generation and ask the user a clarification question.",
            "parameters": _object({"message": _string(4000)}, required=["message"]),
            "state_condition": "any generation turn",
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "request_user_clarification",
            "terminal": True,
        },
        "unsupported": {
            "description": "Stop generation because the request is outside the CAD tool capability.",
            "parameters": _object({"reason": _string(4000)}, required=["reason"]),
            "state_condition": "any generation turn",
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "report_unsupported",
            "terminal": True,
        },
        "failure": {
            "description": "Stop generation and report a controlled failure.",
            "parameters": _object({"reason": _string(4000)}, required=["reason"]),
            "state_condition": "any generation turn",
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "report_failure",
            "terminal": True,
        },
    },
    "verifier": {
        "query": {
            "description": "Read authoritative candidate/parent/history/selection facts.",
            "parameters": _object(
                {"queries": _array(_QUERY, min_items=1, max_items=16)},
                required=["queries"],
            ),
            "state_condition": "any verification turn within max_queries",
            "requires_observation": True,
            "budget": "agent_action_plus_query_budget",
            "permission": "read_only_control",
            "terminal": False,
        },
        "acceptance_plan": {
            "description": (
                "Submit the independent acceptance plan. It is parsed and bounded by "
                "A4; it cannot itself certify any measurement."
            ),
            "parameters": _object(
                {"obligations": _array(_OBLIGATION, min_items=1, max_items=200)},
                required=["obligations"],
            ),
            "state_condition": "no acceptance plan has been accepted yet",
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "plan_only_no_measurement_authority",
            "terminal": False,
        },
        "measure": {
            "description": (
                "Request read-only measurements for obligations in the accepted plan. "
                "A4 still validates the tool, property, revision and tolerance."
            ),
            "parameters": _object(
                {"measurements": _array(_MEASUREMENT, min_items=1, max_items=32)},
                required=["measurements"],
            ),
            "state_condition": "an acceptance plan exists; within measurement budget",
            "requires_observation": True,
            "budget": "measurement_budget",
            "permission": "read_only_measurement_via_registry",
            "terminal": False,
        },
        "coverage_review": {
            "description": (
                "Submit a semantic coverage review of the model's own decomposition. "
                "It is recorded as a review, not as a mathematical proof."
            ),
            "parameters": _object(
                {
                    "units": _array(_COVERAGE_UNIT, min_items=1, max_items=200),
                    "uncovered": _array(
                        {"type": ["string", "object"]}, max_items=200
                    ),
                },
                required=["units"],
            ),
            "state_condition": "an acceptance plan exists",
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "review_only_no_verdict",
            "terminal": False,
        },
        "finish": {
            "description": (
                "Request the end of independent verification. The deterministic "
                "AcceptanceVerifier and A5 transaction gate decide the verdict."
            ),
            "parameters": _object({"reason": {"type": "string", "maxLength": 4000}}),
            "state_condition": (
                "an acceptance plan exists; no mixed unexecuted measurement batch; "
                "deterministic gate still decides"
            ),
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "request_verification_finish_only",
            "terminal": True,
        },
        "clarify": {
            "description": "Stop verification and ask the user a clarification question.",
            "parameters": _object({"message": _string(4000)}, required=["message"]),
            "state_condition": "any verification turn",
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "request_user_clarification",
            "terminal": True,
        },
        "failure": {
            "description": "Stop verification and report a controlled failure.",
            "parameters": _object({"reason": _string(4000)}, required=["reason"]),
            "state_condition": "any verification turn",
            "requires_observation": False,
            "budget": "agent_action",
            "permission": "report_failure",
            "terminal": True,
        },
    },
}


class ControlSchemaError(ValueError):
    """Raised when a control tool name, role or argument object is invalid."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}:{detail}" if detail else code)


def provider_name(action: str) -> str:
    return PROVIDER_PREFIX + str(action)


def internal_tool_id(action: str) -> str:
    return INTERNAL_PREFIX + str(action)


def provider_function_name(tool_id: str) -> str:
    """Return the single provider-visible name for an internal CAD tool id.

    This is the naming authority for both CAD and control tools.  No other
    module may derive a provider name by string substitution.
    """
    raw = str(tool_id or "")
    if not raw:
        raise ControlSchemaError("empty_tool_id")
    if is_control_tool_id(raw):
        return provider_name(action_for_tool_id(raw) or "")
    return raw.replace(".", "__")


def resolve_registered_tool_id(
    value: str,
    known_internal_ids: Mapping[str, Any] | set[str] | tuple[str, ...] | list[str],
) -> str | None:
    """Resolve an exact internal id or exact provider name to one internal id.

    Resolution is deliberately limited to two exact forms.  It performs no
    suffix matching, normalisation beyond the documented provider separator,
    or unknown-name guessing.  Ambiguity is treated as unresolved.
    """
    raw = str(value or "")
    known = set(known_internal_ids)
    if raw in known:
        return raw
    if not raw:
        return None
    matches = [
        tool_id for tool_id in known
        if provider_function_name(tool_id) == raw
    ]
    return matches[0] if len(matches) == 1 else None


MUTATING_SIDE_EFFECTS = frozenset({"workspace_only", "project_store_write"})


def is_mutating_descriptor(descriptor: Mapping[str, Any]) -> bool:
    """True when a CAD descriptor changes the workspace or project store."""
    return str(descriptor.get("side_effects") or "") in MUTATING_SIDE_EFFECTS


def is_control_provider_name(name: str) -> bool:
    return isinstance(name, str) and name.startswith(PROVIDER_PREFIX)


def is_control_tool_id(tool_id: str) -> bool:
    return isinstance(tool_id, str) and tool_id.startswith(INTERNAL_PREFIX)


def action_for_tool_id(tool_id: str) -> str | None:
    if not is_control_tool_id(tool_id):
        return None
    action = tool_id[len(INTERNAL_PREFIX):]
    return action if action else None


def specs_for_role(role: str) -> dict[str, dict[str, Any]]:
    if role not in _SPECS:
        raise ControlSchemaError("unknown_role", str(role))
    return _SPECS[role]


def spec_for(role: str, action: str) -> dict[str, Any]:
    try:
        return specs_for_role(role)[action]
    except KeyError as error:
        raise ControlSchemaError(
            "control_action_not_allowed_for_role", f"{role}:{action}"
        ) from error


def provider_tools(role: str) -> list[dict[str, Any]]:
    """Return provider-format control functions for a role, sorted by name."""
    tools = []
    for action, spec in specs_for_role(role).items():
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": provider_name(action),
                    "description": str(spec["description"]),
                    "parameters": copy.deepcopy(spec["parameters"]),
                },
            }
        )
    tools.sort(key=lambda item: item["function"]["name"])
    return tools


def provider_name_map(role: str) -> dict[str, str]:
    return {
        provider_name(action): internal_tool_id(action)
        for action in specs_for_role(role)
    }


def control_catalog_sha256(role: str) -> str:
    payload = json.dumps(
        provider_tools(role), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def validate_control_call(
    role: str,
    action: str,
    arguments: Any,
) -> dict[str, Any]:
    """Validate and return a defensive copy of control arguments.

    The validator is intentionally closed: unknown keys, wrong types, missing
    required fields and out-of-range arrays are rejected rather than coerced.
    """
    spec = spec_for(role, action)
    if not isinstance(arguments, dict):
        raise ControlSchemaError("arguments_not_object", action)
    copied = copy.deepcopy(arguments)
    _validate(copied, spec["parameters"], path=action)
    return copied


def _validate(value: Any, schema: Mapping[str, Any], *, path: str) -> None:
    expected = schema.get("type")
    if expected is not None:
        expected_types = expected if isinstance(expected, list) else [expected]
        if not any(_matches_type(value, item) for item in expected_types):
            raise ControlSchemaError(
                "type_mismatch", f"{path}: expected {expected_types}, got {type(value).__name__}"
            )
    if "enum" in schema and value not in schema["enum"]:
        raise ControlSchemaError("enum_mismatch", f"{path}: {value!r}")

    if isinstance(value, dict):
        properties = schema.get("properties") or {}
        required = schema.get("required") or []
        missing = [name for name in required if name not in value]
        if missing:
            raise ControlSchemaError("required_missing", f"{path}:{','.join(missing)}")
        if schema.get("additionalProperties") is False:
            unknown = sorted(set(value) - set(properties))
            if unknown:
                raise ControlSchemaError("unknown_argument", f"{path}:{','.join(unknown)}")
        for name, item in value.items():
            item_schema = properties.get(name)
            if item_schema is not None:
                _validate(item, item_schema, path=f"{path}.{name}")

    if isinstance(value, list):
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if min_items is not None and len(value) < int(min_items):
            raise ControlSchemaError("array_too_short", f"{path}:{len(value)}")
        if max_items is not None and len(value) > int(max_items):
            raise ControlSchemaError("array_too_long", f"{path}:{len(value)}")
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            for index, item in enumerate(value):
                _validate(item, item_schema, path=f"{path}[{index}]")

    if isinstance(value, str):
        min_length = schema.get("minLength")
        max_length = schema.get("maxLength")
        if min_length is not None and len(value) < int(min_length):
            raise ControlSchemaError("string_too_short", path)
        if max_length is not None and len(value) > int(max_length):
            raise ControlSchemaError("string_too_long", path)

    any_of = schema.get("anyOf")
    if any_of:
        matched = False
        for candidate in any_of:
            try:
                _validate(value, candidate, path=path)
                matched = True
                break
            except ControlSchemaError:
                continue
        if not matched:
            raise ControlSchemaError("any_of_mismatch", path)


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def action_mapping() -> list[dict[str, Any]]:
    """Machine-readable A3/A4 action map for the report and manifest."""
    rows: list[dict[str, Any]] = []
    for role in ("generator", "verifier"):
        for action, spec in specs_for_role(role).items():
            rows.append(
                {
                    "role": role,
                    "action": action,
                    "internal_tool_id": internal_tool_id(action),
                    "provider_function_name": provider_name(action),
                    "parameters": copy.deepcopy(spec["parameters"]),
                    "state_condition": spec["state_condition"],
                    "terminal": bool(spec["terminal"]),
                    "requires_observation": bool(spec["requires_observation"]),
                    "budget": spec["budget"],
                    "permission": spec["permission"],
                }
            )
    return rows


__all__ = [
    "ControlSchemaError",
    "GENERATOR_ACTIONS",
    "ROLE_ACTIONS",
    "TERMINAL_ACTIONS",
    "VERIFIER_ACTIONS",
    "action_for_tool_id",
    "action_mapping",
    "control_catalog_sha256",
    "internal_tool_id",
    "is_control_provider_name",
    "is_control_tool_id",
    "provider_name",
    "provider_name_map",
    "provider_tools",
    "spec_for",
    "specs_for_role",
    "validate_control_call",
]
