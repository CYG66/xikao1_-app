"""Generate a machine-readable audit of the model-visible Scheme-A interface.

This reads the real A2 registry and the real control-layer schemas, then checks
that every provider-visible name resolves by exact, frozen mapping to one
internal tool id.  It never sends a model request.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.scheme_a.a3_generator import (  # noqa: E402
    GENERATOR_SYSTEM_PROMPT,
    LLMFirstGenerator,
)
from app.scheme_a.agent_control import (  # noqa: E402
    is_mutating_descriptor,
    provider_function_name,
    provider_name_map,
    resolve_registered_tool_id,
)
from app.scheme_a.live_runtime import tool_provider_payload  # noqa: E402
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_project, new_store  # noqa: E402


def _dispatch(provider_name: str, internal: str | None) -> str:
    if provider_name.startswith("agent__execute_plan"):
        return "control:agent__execute_plan -> A2 registry inner call"
    if provider_name.startswith("agent__measure"):
        return "control:agent__measure -> A2 registry read-only inner call"
    if provider_name.startswith("agent__query"):
        return "control:agent__query -> A2 registry read-only query"
    if provider_name.startswith("agent__"):
        return "control:plan/task bookkeeping"
    if internal and internal.startswith(("construct.", "edit.", "constraint.")):
        return "direct CAD mutation (non-structured mode only)"
    return "direct CAD read-only"


def _catalog(platform, role: str, structured: bool) -> dict:
    tools, names, sha = tool_provider_payload(platform, role, structured=structured)
    descriptors = {
        item["tool_id"]: item for item in platform.registry.descriptors_json()
    }
    interfaces = []
    for tool in tools:
        fn = tool["function"]
        provider_name = fn["name"]
        internal = resolve_registered_tool_id(provider_name, descriptors)
        if internal is None:
            internal = provider_name_map(role).get(provider_name)
        schema = fn.get("parameters") or {}
        interfaces.append({
            "provider_name": provider_name,
            "internal_tool_id": internal,
            "dispatch_path": _dispatch(provider_name, internal),
            "required": schema.get("required", []),
            "properties": sorted((schema.get("properties") or {}).keys()),
            "schema_bytes": len(json.dumps(tool, ensure_ascii=False).encode("utf-8")),
        })
    duplicate_names = sorted({
        item["provider_name"] for item in interfaces
        if sum(1 for other in interfaces if other["provider_name"] == item["provider_name"]) > 1
    })
    unresolved = [
        item["provider_name"] for item in interfaces if item["internal_tool_id"] is None
    ]
    roundtrip_failures = [
        item["internal_tool_id"] for item in interfaces
        if item["internal_tool_id"]
        and provider_function_name(item["internal_tool_id"]) != item["provider_name"]
    ]
    raw_bytes = sum(item["schema_bytes"] for item in interfaces)
    return {
        "role": role,
        "structured": structured,
        "catalog_sha256": sha,
        "tool_count": len(interfaces),
        "schema_bytes": raw_bytes,
        "duplicate_provider_names": duplicate_names,
        "unresolved_provider_names": unresolved,
        "roundtrip_failures": roundtrip_failures,
        "mutating_direct_tools": [
            item["provider_name"] for item in interfaces
            if item["internal_tool_id"] in descriptors
            and is_mutating_descriptor(descriptors[item["internal_tool_id"]])
            and not item["provider_name"].startswith("agent__")
        ],
        "interfaces": interfaces,
    }


def _estimated_input_tokens(tools: list[dict], case_text: str) -> int:
    payload = {
        "messages": [
            {"role": "system", "content": GENERATOR_SYSTEM_PROMPT},
            {"role": "user", "content": case_text},
        ],
        "tools": tools,
        "scene": {},
        "budget_state": {},
    }
    return max(1, len(json.dumps(payload, ensure_ascii=False, sort_keys=True)) // 4)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="scheme-a-audit-") as tmp:
        store = new_store(Path(tmp))
        new_project(store)
        platform = CadToolPlatform(store=store)
        case_text = "画一条从 (0,0) 到 (100,0) 的水平直线"
        generator_new = _catalog(platform, "generator", True)
        generator_legacy = _catalog(platform, "generator", False)
        verifier = _catalog(platform, "verifier", False)
        tools_new, _, _ = tool_provider_payload(platform, "generator", structured=True)
        tools_legacy, _, _ = tool_provider_payload(platform, "generator", structured=False)
        payload = {
            "schema": "scheme-a.model-interface-audit.v1",
            "source": "A2 ToolRegistry + agent_control schemas + live_runtime provider adapter",
            "real_model_requests": 0,
            "case_text": case_text,
            "generator_structured": generator_new,
            "generator_legacy": generator_legacy,
            "verifier": verifier,
            "complexity_change": {
                "generator_tools_before": generator_legacy["tool_count"],
                "generator_tools_after": generator_new["tool_count"],
                "generator_tools_delta": generator_new["tool_count"] - generator_legacy["tool_count"],
                "generator_schema_bytes_before": generator_legacy["schema_bytes"],
                "generator_schema_bytes_after": generator_new["schema_bytes"],
                "generator_schema_bytes_delta": (
                    generator_new["schema_bytes"] - generator_legacy["schema_bytes"]
                ),
                "synthetic_input_tokens_before": _estimated_input_tokens(tools_legacy, case_text),
                "synthetic_input_tokens_after": _estimated_input_tokens(tools_new, case_text),
                "synthetic_request_count": 1,
            },
            "checks": {
                "all_provider_names_resolve": not (
                    generator_new["unresolved_provider_names"]
                    or generator_legacy["unresolved_provider_names"]
                    or verifier["unresolved_provider_names"]
                ),
                "all_names_roundtrip": not (
                    generator_new["roundtrip_failures"]
                    or generator_legacy["roundtrip_failures"]
                    or verifier["roundtrip_failures"]
                ),
                "no_duplicate_names": not (
                    generator_new["duplicate_provider_names"]
                    or generator_legacy["duplicate_provider_names"]
                    or verifier["duplicate_provider_names"]
                ),
                "structured_hides_direct_mutators": not generator_new["mutating_direct_tools"],
                "execute_plan_exposed": any(
                    item["provider_name"] == "agent__execute_plan"
                    for item in generator_new["interfaces"]
                ),
                "verifier_has_no_direct_mutators": not verifier["mutating_direct_tools"],
            },
        }
        out = Path(__file__).with_name("model_interface_audit.json")
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(payload["checks"], ensure_ascii=False))
        print(json.dumps(payload["complexity_change"], ensure_ascii=False))


if __name__ == "__main__":
    main()
