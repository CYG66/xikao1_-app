"""Build the R02 action/schema/consistency evidence and the third-L0 draft manifest.

No provider request is made.  The script reads the committed code and the real
A2 catalogue, then writes machine-readable evidence files next to this script.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.agent_control import (  # noqa: E402
    GENERATOR_ACTIONS,
    VERIFIER_ACTIONS,
    action_mapping,
    control_catalog_sha256,
    provider_tools,
)
from app.scheme_a.live_provider import (  # noqa: E402
    MESSAGE_BUILDER_VERSION,
    LivePilotPolicy,
    canonical_hash,
)
from app.scheme_a.live_runtime import (  # noqa: E402
    authorization_manifest,
    cad_tool_provider_payload,
    tool_provider_payload,
)
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_store  # noqa: E402
from tests.scheme_a.test_live_control_protocol_r02 import (  # noqa: E402
    CASE_ID,
    CASE_TEXT,
    _policy,
)

RUN_ID = "SCHEME-A-L0-20261203-03"
SCRATCH = HERE / "r02_manifest_workspace"

CODE_FILES = (
    "backend/app/scheme_a/agent_control.py",
    "backend/app/scheme_a/execution_trace.py",
    "backend/app/scheme_a/live_provider.py",
    "backend/app/scheme_a/live_runtime.py",
    "backend/app/scheme_a/a3_generator.py",
    "backend/app/scheme_a/a4_verifier.py",
    "backend/app/scheme_a/a5_budget.py",
    "backend/app/scheme_a/a5_orchestrator.py",
)

MODEL_BASIS = {
    "status": "VERIFIED_IN_GATEWAY_CODE",
    "candidate_model": "deepseek-flash",
    "evidence": [
        "backend/app/eval_request_guard.py:29 DEFAULT_EXPECTED_MODEL = 'deepseek-flash'",
        "backend/app/eval_request_guard.py:34 response allowlist {'deepseek-flash'}",
        "backend/app/agent_service.py:737 admits {'deepseek-chat','deepseek-reasoner','deepseek-flash'}",
        "backend/app/agent_service.py:2537 and :3015 emit thinking={'type':'disabled'} for deepseek-flash",
    ],
    "gateway_base_url": "https://api.deepseek.com",
    "note": "Strict exact-match freeze; no prefix, alias or broad string matching.",
}

PRICE_BASIS = {
    "status": "OFFICIAL_VERIFIED",
    "authoritative": True,
    "source": "https://api-docs.deepseek.com/quick_start/pricing/",
    "verified_date": "2026-12-03",
    "model": "deepseek-flash",
    "basis": "peak hours, cache miss, conservative budgeting",
    "input_usd_per_mtok": 0.30,
    "output_usd_per_mtok": 1.20,
    "max_conservative_cost_usd": 0.054,
    "max_conservative_cost_derivation": "100000 input * 0.30/1e6 + 20000 output * 1.20/1e6 = 0.054 USD",
    "authorized_total_cap_usd": 0.30,
}


def code_sha256() -> str:
    digest = hashlib.sha256()
    for relative in CODE_FILES:
        data = (ROOT.parent / relative).read_bytes().replace(b"\r\n", b"\n")
        digest.update(relative.encode("utf-8") + b"\0" + data + b"\0")
    return digest.hexdigest()


def main() -> int:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    platform = CadToolPlatform(store=new_store(SCRATCH))

    mapping = action_mapping()
    schema = {
        "schema": "cad.agent-control-tool-schema.v1",
        "provider_prefix": "agent__",
        "internal_prefix": "agent.",
        "generator": provider_tools("generator"),
        "verifier": provider_tools("verifier"),
        "sha256": {
            "generator": control_catalog_sha256("generator"),
            "verifier": control_catalog_sha256("verifier"),
        },
        "separate_permission_layer": True,
        "transaction_authority": False,
    }
    (HERE / "r02_action_mapping.json").write_text(
        json.dumps({
            "schema": "cad.agent-control-action-mapping.v1",
            "generator_actions": list(GENERATOR_ACTIONS),
            "verifier_actions": list(VERIFIER_ACTIONS),
            "mapping": mapping,
            "cad_layer_reused": {
                "generator": "A2 CAD tools are called by native provider name without a control wrapper",
                "verifier": "measure.* / scene.get remain read-only native calls; agent.measure is an optional control wrapper",
            },
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (HERE / "r02_control_tool_schema.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    generator_tools, generator_names, generator_sha = tool_provider_payload(platform, "generator")
    verifier_tools, verifier_names, verifier_sha = tool_provider_payload(platform, "verifier")
    cad_generator, _, cad_generator_sha = cad_tool_provider_payload(platform, "generator")
    cad_verifier, _, cad_verifier_sha = cad_tool_provider_payload(platform, "verifier")
    consistency = {
        "schema": "cad.agent-control-consistency.v1",
        "generator_system_prompt_sha256": canonical_hash(GENERATOR_SYSTEM_PROMPT),
        "verifier_system_prompt_sha256": canonical_hash(VERIFIER_SYSTEM_PROMPT),
        "message_builder_version": MESSAGE_BUILDER_VERSION,
        "cad_generator_tools_sha256": cad_generator_sha,
        "cad_verifier_tools_sha256": cad_verifier_sha,
        "agent_control_generator_sha256": control_catalog_sha256("generator"),
        "agent_control_verifier_sha256": control_catalog_sha256("verifier"),
        "complete_provider_schema_sha256": {
            "generator": generator_sha,
            "verifier": verifier_sha,
        },
        "provider_tool_ids": {
            "generator": [item["function"]["name"] for item in generator_tools],
            "verifier": [item["function"]["name"] for item in verifier_tools],
        },
        "cad_tool_ids": {
            "generator": [item["function"]["name"] for item in cad_generator],
            "verifier": [item["function"]["name"] for item in cad_verifier],
        },
        "control_tool_ids": {
            "generator": [item["function"]["name"] for item in provider_tools("generator")],
            "verifier": [item["function"]["name"] for item in provider_tools("verifier")],
        },
        "provider_name_to_tool_id": {
            "generator": generator_names,
            "verifier": verifier_names,
        },
        "prompt_controls_present": {
            "generator": all(
                name in GENERATOR_SYSTEM_PROMPT
                for name in ("agent__output_candidate", "agent__query_scene", "agent__execute_plan")
            ),
            "verifier": all(
                name in VERIFIER_SYSTEM_PROMPT
                for name in ("agent__acceptance_plan", "agent__measure", "agent__finish")
            ),
        },
        "prompt_claims_completed_or_verified": {
            "generator": "no; agent__output_candidate only requests phase end",
            "verifier": "no; agent__finish only requests verification end",
        },
        "no_l0_answer_injection": True,
        "case_text_sha256": canonical_hash(CASE_TEXT),
        "code_commit": os.environ.get("LIVE_CODE_COMMIT", "53108e8198543da59d201ceeb367ac39bd9279a4"),
        "code_tree": os.environ.get("LIVE_CODE_TREE", "45f56b2a798b5b44e1e3feed93004a4a883c5899"),
        "code_sha256": code_sha256(),
    }
    (HERE / "r02_prompt_tool_consistency.json").write_text(
        json.dumps(consistency, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    cumulative = {
        "schema": "cad.l0-cumulative-cost.v1",
        "prior_runs": [
            {
                "run_id": "SCHEME-A-L0-20261203-01",
                "real_send_attempts": 2,
                "confirmed_token_usage": 5273,
                "confirmed_cost_usd": 0.001680,
                "retained_risk_exposure_usd": 0.0144711,
                "run_id_consumed": True,
            },
            {
                "run_id": "SCHEME-A-L0-20261203-02",
                "real_send_attempts": 3,
                "confirmed_token_usage": 21578,
                "confirmed_cost_usd": 0.006891,
                "retained_risk_exposure_usd": 0.0,
                "run_id_consumed": True,
            },
        ],
        "cumulative_confirmed": {
            "real_send_attempts": 5,
            "confirmed_token_usage": 26851,
            "confirmed_cost_usd": 0.008571,
            "retained_risk_exposure_usd": 0.0144711,
            "known_cost_plus_risk_usd": 0.0230421,
        },
        "third_run_budget": {
            "request_limit": 8,
            "input_tokens": 100000,
            "output_tokens": 20000,
            "max_total_tokens": 120000,
            "cost_usd": 0.30,
            "wall_seconds": 300,
            "max_repairs": 2,
            "automatic_retries": 0,
            "max_conservative_cost_usd": 0.054,
        },
        "prior_costs_reset": False,
        "note": "The third run budget is additive to the 0.0230421 USD known cost plus retained risk.",
    }
    (HERE / "r02_cumulative_cost.json").write_text(
        json.dumps(cumulative, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    planned = _policy(platform)
    code_version = f"code-sha256:{code_sha256()}"
    policy = dataclasses.replace(
        planned,
        send_enabled=False,
        run_id=RUN_ID,
        code_version=code_version,
        input_usd_per_mtok=0.30,
        output_usd_per_mtok=1.20,
    )
    manifest = authorization_manifest(
        policy=policy,
        platform=platform,
        case_id=CASE_ID,
        case_text=CASE_TEXT,
        code_version=code_version,
        model_id_basis=MODEL_BASIS,
        price_basis=PRICE_BASIS,
    )
    manifest["real_send_authorized"] = False
    manifest["authorization"] = {
        "L0": "NOT_AUTHORIZED_WAITING_MASTER",
        "L1": "NOT_AUTHORIZED",
        "L2": "NOT_AUTHORIZED",
    }
    manifest["send_enabled"] = False
    manifest["preflight_required"] = True
    manifest["experiment_runs"] = 0
    manifest["auto_retry"] = 0
    manifest["code_sha256"] = code_sha256()
    manifest["case_sha256"] = canonical_hash(CASE_TEXT)
    manifest["repository"] = {
        "repo": "CYG66/xikao1_-app",
        "base_main": "9dd48d0853423c3eece837a9797013d2093a2b6b",
        "pull_request": 32,
        "draft": True,
        "code_commit": os.environ.get("LIVE_CODE_COMMIT", "53108e8198543da59d201ceeb367ac39bd9279a4"),
        "code_tree": os.environ.get("LIVE_CODE_TREE", "45f56b2a798b5b44e1e3feed93004a4a883c5899"),
    }
    manifest["model_parameters"] = {
        "provider": "deepseek-official-direct",
        "model": "deepseek-flash",
        "thinking": {"type": "disabled"},
        "stream": False,
        "max_tokens": 2000,
        "tool_choice": "auto",
        "temperature": None,
        "top_p": None,
        "automatic_retries": 0,
    }
    manifest["control_protocol"] = {
        "schema": "cad.agent-control-tool-schema.v1",
        "provider_prefix": "agent__",
        "internal_prefix": "agent.",
        "generator_actions": list(GENERATOR_ACTIONS),
        "verifier_actions": list(VERIFIER_ACTIONS),
        "mixed_control_and_cad": "rejected as a whole batch; no CAD execution",
        "output_candidate_is_request_only": True,
        "finish_is_request_only": True,
        "control_tools_have_transaction_authority": False,
    }
    manifest["prior_experiments"] = cumulative["prior_runs"]
    manifest["cumulative_experiment_accounting"] = {
        "prior_costs_reset": False,
        "prior_included": True,
        "prior_confirmed_cost_usd": 0.008571,
        "prior_retained_risk_usd": 0.0144711,
        "prior_total_known_plus_risk_usd": 0.0230421,
        "prior_send_attempts": 5,
        "prior_confirmed_token_usage": 26851,
    }
    manifest["experiment_sequence"] = {
        "run_index": 3,
        "prior_run_ids": ["SCHEME-A-L0-20261203-01", "SCHEME-A-L0-20261203-02"],
        "new_run_id": RUN_ID,
        "same_case": True,
        "same_case_id": CASE_ID,
        "case_pin_changed": False,
    }
    manifest["blocking_issues"] = ["NEW_L0_NOT_AUTHORIZED"]
    manifest["final_state"] = (
        "L0_SECOND_RUN_ARCHIVED / UNIFIED_AGENT_CONTROL_PROTOCOL_READY / "
        "NATIVE_CONTROL_LOOP_VERIFIED / LIVE_EXECUTION_TRACE_VERIFIED / "
        "L0_THIRD_RUN_READY / MODEL_FROZEN / WAIT_MASTER_NEW_L0_AUTHORIZATION / DEPLOY_NO_GO"
    )
    (HERE / "authorization_manifest_03.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "status": manifest["status"],
        "run_id": RUN_ID,
        "real_send_authorized": manifest["real_send_authorized"],
        "authorization_L0": manifest["authorization"]["L0"],
        "code_sha256": code_sha256(),
        "generator_control_sha256": control_catalog_sha256("generator"),
        "verifier_control_sha256": control_catalog_sha256("verifier"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

