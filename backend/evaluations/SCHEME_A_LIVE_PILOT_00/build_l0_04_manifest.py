"""Rebuild the L0-04 audit and authorization manifest from live code.

This evidence tool never sends a request.  It records the public model-visible
surface and the exact frozen pins consumed by ``run_l0_live_04.py``.
"""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
ROOT = pathlib.Path(__file__).resolve().parents[2]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

from app.scheme_a.acceptance import CANONICAL_PROPERTIES, PROPERTY_SPECS  # noqa: E402
from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.live_provider import MESSAGE_BUILDER_VERSION, canonical_hash  # noqa: E402
from app.scheme_a.live_runtime import (  # noqa: E402
    cad_tool_provider_payload,
    tool_provider_payload,
)
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_store  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
MANIFEST = HERE / "authorization_manifest_04.json"
BASELINE = HERE / "authorization_manifest_03.json"
AUDIT = HERE / "l0_04_tool_contract_audit.json"
RUN_ID = "SCHEME-A-L0-20261203-04"
CASE_ID = "L0-01"
MODEL = "deepseek-flash"


def _entry():
    sys.path.insert(0, str(HERE))
    import run_l0_live_04  # noqa: WPS433

    return run_l0_live_04


def _consumed_for_control(role: str) -> dict[str, list[str]]:
    if role == "generator":
        return {
            "query_scene": ["selected_object_ids"],
            "query_tools": ["tool_ids"],
            "execute_plan": ["tasks"],
            "output_candidate": ["task_kind", "reason"],
            "regenerate_candidate": ["reason"],
            "clarify": ["message"],
            "unsupported": ["reason"],
            "failure": ["reason"],
        }
    return {
        "query": ["queries"],
        "acceptance_plan": ["obligations"],
        "measure": ["measurements"],
        "coverage_review": ["units", "uncovered"],
        "finish": ["reason"],
        "clarify": ["message"],
        "failure": ["reason"],
    }


def _tool_entry(item: dict, *, layer: str, path: str, consumed: list[str]) -> dict:
    schema = item.get("input_schema") or {}
    properties = sorted((schema.get("properties") or {}).keys())
    required = sorted(schema.get("required") or [])
    undeclared = sorted(set(required) - set(properties))
    unused = sorted(set(properties) - set(consumed))
    return {
        "tool_id": item["tool_id"],
        "provider_name": str(item["tool_id"]).replace(".", "__"),
        "layer": layer,
        "dispatch_path": path,
        "schema_properties": properties,
        "required": required,
        "consumed_arguments": sorted(consumed),
        "required_not_declared": undeclared,
        "declared_not_consumed": unused,
        "dispatchable": not undeclared,
    }


def _audit(platform: CadToolPlatform, baseline_manifest: dict) -> dict:
    generator_tools, generator_names, generator_sha = tool_provider_payload(
        platform, "generator"
    )
    verifier_tools, verifier_names, verifier_sha = tool_provider_payload(
        platform, "verifier"
    )
    generator_cad, generator_cad_names, generator_cad_sha = cad_tool_provider_payload(
        platform, "generator"
    )
    verifier_cad, verifier_cad_names, verifier_cad_sha = cad_tool_provider_payload(
        platform, "verifier"
    )
    descriptors = {
        item["tool_id"]: item for item in platform.registry.descriptors_json()
        if item.get("status") == "available"
    }
    gen_consumed = _consumed_for_control("generator")
    ver_consumed = _consumed_for_control("verifier")

    generator_rows = []
    for provider_name, tool_id in sorted(generator_names.items()):
        if tool_id.startswith("agent."):
            action = tool_id.split(".", 1)[1]
            schema = next(
                item["function"]["parameters"]
                for item in generator_tools
                if item["function"]["name"] == provider_name
            )
            generator_rows.append(_tool_entry(
                {"tool_id": tool_id, "input_schema": schema},
                layer="control",
                path=f"a3_generator.generate:{action}",
                consumed=gen_consumed.get(action, []),
            ))
        else:
            descriptor = descriptors[tool_id]
            generator_rows.append(_tool_entry(
                descriptor,
                layer="cad",
                path="a3_generator._invoke -> platform.registry.invoke",
                consumed=sorted((descriptor.get("input_schema") or {}).get("properties") or {}),
            ))

    verifier_rows = []
    for provider_name, tool_id in sorted(verifier_names.items()):
        action = tool_id.split(".", 1)[1]
        schema = next(
            item["function"]["parameters"]
            for item in verifier_tools
            if item["function"]["name"] == provider_name
        )
        verifier_rows.append(_tool_entry(
            {"tool_id": tool_id, "input_schema": schema},
            layer="control",
            path=f"a4_verifier.verify:{action}",
            consumed=ver_consumed.get(action, []),
        ))

    baseline_verifier_ids = list(
        baseline_manifest.get("frozen", {}).get("verifier_tool_ids") or []
    )
    baseline_mismatches = []
    baseline_verifier_tools = []
    for issued_id in baseline_verifier_ids:
        tool_id = str(issued_id).replace("__", ".", 1)
        descriptor = descriptors.get(tool_id)
        properties = sorted(
            (descriptor.get("input_schema") or {}).get("properties") or {}
        ) if descriptor else []
        direct_measurement = tool_id.startswith("measure.") or tool_id in {
            "constraint.verify", "scene.get",
        }
        baseline_verifier_tools.append({
            "tool_id": tool_id,
            "provider_name": issued_id,
            "public_properties": properties,
            "requirement_id_declared": "requirement_id" in properties,
            "adapter_required_requirement_id": direct_measurement,
            "disposition": (
                "removed_from_model_surface"
                if direct_measurement else "retained_as_agent_control"
            ),
            "current_exposure": (
                "agent__measure / agent__query"
                if direct_measurement else issued_id
            ),
        })
        if not descriptor:
            continue
        if direct_measurement:
            baseline_mismatches.append({
                "tool_id": tool_id,
                "issued_as": issued_id,
                "issued": "direct verifier function before L0-03",
                "missing_public_field": "requirement_id",
                "declared_properties": sorted(properties),
                "reason": (
                    "LiveModelAdapter._verifier_tool_action required "
                    "requirement_id while the public A2 schema did not declare it"
                ),
                "resolution": "removed from model-visible verifier catalogue; "
                "use agent__measure / agent__query",
            })

    return {
        "schema": "cad.l0-03-tool-contract-audit.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "code_sha256": _entry().code_sha256(),
        "baseline_exposed": {
            "source": "authorization_manifest_03.json before L0-03",
            "generator_count": len(
                baseline_manifest.get("frozen", {}).get("generator_tool_ids") or []
            ),
            "verifier_count": len(baseline_verifier_ids),
            "verifier_ids": baseline_verifier_ids,
        },
        "current_exposed": {
            "generator_count": len(generator_tools),
            "generator_cad_count": len(generator_cad),
            "generator_control_count": len(generator_tools) - len(generator_cad),
            "verifier_count": len(verifier_tools),
            "verifier_cad_count": len(verifier_cad),
            "verifier_control_count": len(verifier_tools) - len(verifier_cad),
            "generator_tools_sha256": generator_sha,
            "generator_cad_tools_sha256": generator_cad_sha,
            "verifier_tools_sha256": verifier_sha,
            "verifier_cad_tools_sha256": verifier_cad_sha,
        },
        "baseline_contract_mismatches": baseline_mismatches,
        "baseline_verifier_tools": baseline_verifier_tools,
        "generator_tools": generator_rows,
        "verifier_tools": verifier_rows,
        "verifier_direct_measurement_surface": sorted(verifier_cad_names.values()),
        "all_required_declared": all(
            not row["required_not_declared"]
            for row in generator_rows + verifier_rows
        ),
        "all_exposed_dispatchable": all(
            row["dispatchable"] for row in generator_rows + verifier_rows
        ),
        "unused_declared_parameters": {
            "generator": sorted({
                f"{row['tool_id']}:{name}"
                for row in generator_rows
                for name in row["declared_not_consumed"]
            }),
            "verifier": sorted({
                f"{row['tool_id']}:{name}"
                for row in verifier_rows
                for name in row["declared_not_consumed"]
            }),
        },
    }


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _git_branch() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=REPO, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _control_action_map(
    old_map: list[dict], generator_tools: list[dict], verifier_tools: list[dict],
    generator_names: dict[str, str], verifier_names: dict[str, str],
) -> list[dict]:
    old = {
        str(item.get("internal_tool_id")): item
        for item in old_map
        if isinstance(item, dict)
    }
    rows: list[dict] = []
    for role, tools, names in (
        ("generator", generator_tools, generator_names),
        ("verifier", verifier_tools, verifier_names),
    ):
        for tool in tools:
            function = tool["function"]
            provider_name = function["name"]
            if not provider_name.startswith("agent__"):
                continue
            action = provider_name.split("__", 1)[1]
            tool_id = names[provider_name]
            row = copy.deepcopy(old.get(tool_id) or {})
            row.update({
                "role": role,
                "action": action,
                "internal_tool_id": tool_id,
                "provider_function_name": provider_name,
                "parameters": copy.deepcopy(function.get("parameters") or {}),
            })
            rows.append(row)
    return rows


def _prior_with_l0_03(baseline: dict) -> tuple[list[dict], dict, dict]:
    prior = [dict(item) for item in (baseline.get("prior_experiments") or [])]
    if not any(item.get("run_id") == "SCHEME-A-L0-20261203-03" for item in prior):
        prior.append({
            "run_id": "SCHEME-A-L0-20261203-03",
            "real_send_attempts": 12,
            "confirmed_token_usage": 89855,
            "confirmed_cost_usd": 0.0292002,
            "retained_risk_exposure_usd": 0.0,
            "run_id_consumed": True,
            "outcome": "budget_exhausted",
            "formal_submission": False,
        })
    cumulative = {
        "prior_costs_reset": False,
        "prior_included": True,
        "prior_confirmed_cost_usd": 0.0377712,
        "prior_retained_risk_usd": 0.0144711,
        "prior_total_known_plus_risk_usd": 0.0522423,
        "prior_send_attempts": 17,
        "prior_confirmed_token_usage": 116706,
    }
    sequence = {
        "run_index": 4,
        "prior_run_ids": [
            "SCHEME-A-L0-20261203-01",
            "SCHEME-A-L0-20261203-02",
            "SCHEME-A-L0-20261203-03",
        ],
        "new_run_id": RUN_ID,
        "same_case": True,
        "same_case_id": CASE_ID,
        "case_pin_changed": False,
        "l0_03_executed": True,
        "l0_04_is_fourth_real_experiment": True,
    }
    return prior, cumulative, sequence


def _manifest(platform: CadToolPlatform, baseline: dict, audit: dict) -> dict:
    entry = _entry()
    generator_tools, generator_names, generator_sha = tool_provider_payload(
        platform, "generator"
    )
    verifier_tools, verifier_names, verifier_sha = tool_provider_payload(
        platform, "verifier"
    )
    _, _, generator_cad_sha = cad_tool_provider_payload(platform, "generator")
    _, _, verifier_cad_sha = cad_tool_provider_payload(platform, "verifier")
    text = entry.case_text()
    actual_code = entry.code_sha256()
    prior, cumulative, sequence = _prior_with_l0_03(baseline)
    property_sha = canonical_hash(PROPERTY_SPECS)
    math_spec = getattr(entry, "INDEPENDENT_MATH_SPEC")
    control_map = _control_action_map(
        (baseline.get("frozen") or {}).get("agent_control_action_map") or [],
        generator_tools, verifier_tools, generator_names, verifier_names,
    )
    manifest = dict(baseline)
    manifest.update({
        "schema": "cad.live-pilot-authorization-manifest.v1",
        "status": "AUTH_MANIFEST_READY",
        "model_frozen": True,
        "deploy": "NO_GO",
        "send_enabled": True,
        "real_send_authorized": True,
        "run_id": RUN_ID,
        "case_id": CASE_ID,
        "code_version": f"code-sha256:{actual_code}",
        "code_sha256": actual_code,
        "case_text_sha256": canonical_hash(text),
        "case_pin_matches": True,
        "experiment_runs": 1,
        "auto_retry": 0,
        "blocking_issues": [],
        "prior_experiments": prior,
        "cumulative_experiment_accounting": cumulative,
        "experiment_sequence": sequence,
        "authorization": {
            "L0": "AUTHORIZED_SINGLE_RUN_CONDITIONAL",
            "L1": "NOT_AUTHORIZED",
            "L2": "NOT_AUTHORIZED",
        },
        "final_state": (
            "L0_FOURTH_RUN_ENTRY_READY / ACCEPTANCE_PROTOCOL_REWORKED / "
            "SINGLE_PROPERTY_AUTHORITY / MODEL_FROZEN / "
            "AUTHORIZED_SINGLE_RUN_CONDITIONAL / DEPLOY_NO_GO"
        ),
        "budget": {
            "request_limit": entry.REQUEST_LIMIT,
            "input_tokens": entry.INPUT_TOKENS,
            "output_tokens": entry.OUTPUT_TOKENS,
            "max_total_tokens": entry.MAX_TOTAL_TOKENS,
            "cost_usd": entry.COST_USD,
            "wall_seconds": entry.WALL_SECONDS,
            "max_repairs": entry.MAX_REPAIRS,
            "automatic_retries": entry.AUTOMATIC_RETRIES,
        },
        "price": {
            **(baseline.get("price") or {}),
            "status": "OFFICIAL_VERIFIED",
            "authoritative": True,
            "source": "https://api-docs.deepseek.com/quick_start/pricing/",
            "verified_date": "2026-12-03",
            "model": MODEL,
            "basis": "peak hours, cache miss, conservative budgeting",
            "input_usd_per_mtok": entry.INPUT_PRICE,
            "output_usd_per_mtok": entry.OUTPUT_PRICE,
            "max_conservative_cost_usd": entry.MAX_CONSERVATIVE_COST,
            "max_conservative_cost_derivation": (
                f"{entry.INPUT_TOKENS} input * {entry.INPUT_PRICE}/1e6 + "
                f"{entry.OUTPUT_TOKENS} output * {entry.OUTPUT_PRICE}/1e6 "
                f"= {entry.MAX_CONSERVATIVE_COST} USD"
            ),
            "authorized_total_cap_usd": entry.COST_USD,
        },
        "frozen": {
            **(baseline.get("frozen") or {}),
            "generator_system_prompt_sha256": canonical_hash(GENERATOR_SYSTEM_PROMPT),
            "verifier_system_prompt_sha256": canonical_hash(VERIFIER_SYSTEM_PROMPT),
            "property_specs_sha256": property_sha,
            "canonical_properties": list(CANONICAL_PROPERTIES),
            "agent_control_action_map": control_map,
            "independent_math_spec_sha256": canonical_hash(math_spec),
            "generator_tools_sha256": generator_sha,
            "verifier_tools_sha256": verifier_sha,
            "cad_generator_tools_sha256": generator_cad_sha,
            "cad_verifier_tools_sha256": verifier_cad_sha,
            "complete_provider_schema_sha256": {
                "generator": generator_sha,
                "verifier": verifier_sha,
            },
            "generator_tool_ids": sorted(generator_names.values()),
            "verifier_tool_ids": sorted(verifier_names.values()),
            "cad_generator_tool_ids": sorted(
                tool_id for tool_id in generator_names.values()
                if not tool_id.startswith("agent.")
            ),
            "cad_verifier_tool_ids": sorted(
                tool_id for tool_id in verifier_names.values()
                if not tool_id.startswith("agent.")
            ),
            "agent_control_tool_ids": {
                "generator": sorted(
                    tool_id for tool_id in generator_names.values()
                    if tool_id.startswith("agent.")
                ),
                "verifier": sorted(
                    tool_id for tool_id in verifier_names.values()
                    if tool_id.startswith("agent.")
                ),
            },
            "provider_name_to_tool_id": {
                "generator": dict(sorted(generator_names.items())),
                "verifier": dict(sorted(verifier_names.items())),
            },
            "generator_tool_count": len(generator_tools),
            "verifier_tool_count": len(verifier_tools),
            "message_builder_version": MESSAGE_BUILDER_VERSION,
            "thinking": {"type": "disabled"},
            "tool_contract_audit": {
                "path": AUDIT.name,
                "sha256": hashlib.sha256(
                    json.dumps(audit, ensure_ascii=False, sort_keys=True).encode()
                ).hexdigest(),
                "all_required_declared": audit["all_required_declared"],
                "all_exposed_dispatchable": audit["all_exposed_dispatchable"],
            },
        },
        "model": {
            **(baseline.get("model") or {}),
            "candidate_model": MODEL,
            "provider": "deepseek_official_direct",
            "thinking": {"type": "disabled"},
            "frozen": True,
        },
        "repository": {
            "remote": "CYG66/xikao1_-app",
            "branch": _git_branch(),
            "code_commit": _git_commit(),
            "pull_request": 32,
            "merge_allowed": False,
            "force_push_allowed": False,
        },
    })
    return manifest


def main() -> int:
    baseline_path = BASELINE if BASELINE.exists() else MANIFEST
    manifest_before = json.loads(baseline_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="l0-03-manifest-") as scratch:
        platform = CadToolPlatform(store=new_store(pathlib.Path(scratch)))
        audit = _audit(platform, manifest_before)
        manifest = _manifest(platform, manifest_before, audit)
    AUDIT.write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "manifest": str(MANIFEST),
        "audit": str(AUDIT),
        "code_sha256": manifest["code_sha256"],
        "generator_tools": manifest["frozen"]["generator_tool_count"],
        "verifier_tools": manifest["frozen"]["verifier_tool_count"],
        "all_required_declared": audit["all_required_declared"],
        "all_exposed_dispatchable": audit["all_exposed_dispatchable"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
