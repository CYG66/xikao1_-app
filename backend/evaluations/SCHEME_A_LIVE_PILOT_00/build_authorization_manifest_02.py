"""Build the master-authorized second L0 manifest.

The first manifest and the first run's evidence are read-only inputs here.  This
script writes a separate ``authorization_manifest_02.json`` for the single
``SCHEME-A-L0-20261203-02`` run.  The manifest is authorized only for that one
run; it never enables a default send path.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.scheme_a.live_provider import (  # noqa: E402
    MESSAGE_BUILDER_VERSION,
    RESPONSE_CLASSES,
    LivePilotPolicy,
    canonical_hash,
)
from app.scheme_a.live_runtime import authorization_manifest  # noqa: E402
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_store  # noqa: E402
from tests.scheme_a.test_live_l0_e2e import (  # noqa: E402
    CASE_ID,
    CASE_TEXT,
    _live_policy,
)

HERE = pathlib.Path(__file__).resolve().parent
OUTPUT = HERE / "authorization_manifest_02.json"
SCRATCH = HERE / "manifest_workspace_02"
RECONCILIATION = HERE / "r01_live_accounting_reconciliation.json"
RUN_ID = "SCHEME-A-L0-20261203-02"

CODE_FILES = (
    "backend/app/scheme_a/live_provider.py",
    "backend/app/scheme_a/live_runtime.py",
    "backend/app/scheme_a/a3_generator.py",
    "backend/app/scheme_a/a4_verifier.py",
    "backend/app/scheme_a/a5_budget.py",
    "backend/app/scheme_a/a5_orchestrator.py",
    "backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live.py",
    "backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live_02.py",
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
    "max_conservative_cost_derivation": "100000 input tokens * 0.30/1e6 + 20000 output tokens * 1.20/1e6 = 0.030 + 0.024 = 0.054 USD",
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
    planned = _live_policy(platform)
    code_version = f"code-sha256:{code_sha256()}"
    policy = dataclasses.replace(
        planned,
        send_enabled=False,
        run_id=RUN_ID,
        code_version=code_version,
        input_usd_per_mtok=PRICE_BASIS["input_usd_per_mtok"],
        output_usd_per_mtok=PRICE_BASIS["output_usd_per_mtok"],
    )
    assert policy.generator_prompt_sha256 == planned.system_prompt_pin("generator")
    assert policy.verifier_prompt_sha256 == planned.system_prompt_pin("verifier")
    assert policy.tools_sha256_by_role["generator"] == planned.tools_pin("generator")
    assert policy.tools_sha256_by_role["verifier"] == planned.tools_pin("verifier")

    manifest = authorization_manifest(
        policy=policy,
        platform=platform,
        case_id=CASE_ID,
        case_text=CASE_TEXT,
        code_version=code_version,
        model_id_basis=MODEL_BASIS,
        price_basis=PRICE_BASIS,
    )
    manifest["real_send_authorized"] = True
    manifest["authorization"]["L0"] = "AUTHORIZED_SINGLE_RUN_CONDITIONAL"
    manifest["authorization"]["L1"] = "NOT_AUTHORIZED"
    manifest["authorization"]["L2"] = "NOT_AUTHORIZED"
    manifest["preflight_required"] = True
    manifest["experiment_runs"] = 1
    manifest["auto_retry"] = 0
    manifest["code_sha256"] = code_sha256()
    manifest["case_sha256"] = canonical_hash(CASE_TEXT)
    manifest["repository"] = {
        "repo": "CYG66/xikao1_-app",
        "base_main": "9dd48d0853423c3eece837a9797013d2093a2b6b",
        "pull_request": 32,
        "draft": True,
        "code_commit": os.environ.get("LIVE_CODE_COMMIT") or "UNCOMMITTED",
        "code_tree": os.environ.get("LIVE_CODE_TREE") or "UNCOMMITTED",
        "note": "code_commit carries the R01 protocol fix; this manifest lands in a following evidence commit",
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
    manifest["frozen"].update({
        "response_classification_version": "cad.live-response-diagnostic.v1",
        "response_classes": list(RESPONSE_CLASSES),
        "message_protocol": "openai-chat-completions-assistant-tool-calls",
        "native_assistant_tool_calls_replayed": True,
        "provider_tool_call_id_required_live": True,
        "tool_observation_requires_matching_tool_call_id": True,
        "multi_tool_observation_pairing": "one_tool_message_per_provider_call",
        "structured_action_json_mixed_with_native_calls": False,
        "message_builder_version_effective": MESSAGE_BUILDER_VERSION,
    })
    manifest["send_gate"] = {
        "env": "SCHEME_A_LIVE_SEND",
        "default": "off",
        "off_reads_no_pin_or_credential": True,
        "release_requires_master_authorization": True,
    }
    manifest["prior_experiment"] = {
        "run_id": "SCHEME-A-L0-20261203-01",
        "status": "ARCHIVED_FAILED",
        "run_id_consumed": True,
        "reusable": False,
        "real_send_attempts": 2,
        "successful_responses": 1,
        "failed_responses": 1,
        "confirmed_token_usage": 5273,
        "confirmed_cost_usd": 0.00168,
        "retained_risk_exposure_usd": 0.0144711,
        "total_known_plus_risk_usd": 0.0161511,
        "formal_submission": False,
        "candidate": None,
        "transaction": {},
        "readback": None,
        "independent_math_evaluation": False,
        "reason": "response_model_mismatch",
    }
    reconciliation = (
        json.loads(RECONCILIATION.read_text(encoding="utf-8"))
        if RECONCILIATION.exists() else {}
    )
    manifest["cumulative_experiment_accounting"] = {
        "prior_costs_reset": False,
        "prior_included": True,
        "prior_confirmed_cost_usd": 0.00168,
        "prior_retained_risk_usd": 0.0144711,
        "prior_total_known_plus_risk_usd": 0.0161511,
        "prior_send_attempts": 2,
        "prior_confirmed_token_usage": 5273,
        "reconciliation_schema": reconciliation.get("schema"),
        "reconciliation_verdict": reconciliation.get("verdict"),
        "note": "Prior 2 sends and reserved risk remain in project cumulative cost; the new run does not reset them.",
    }
    manifest["experiment_sequence"] = {
        "run_index": 2,
        "prior_run_id": "SCHEME-A-L0-20261203-01",
        "new_run_id": RUN_ID,
        "same_case": True,
        "same_case_id": CASE_ID,
        "case_pin_changed": False,
        "task_scope_changed": False,
    }
    manifest["blocking_issues"] = []
    manifest["final_state"] = (
        "L0_SECOND_RUN_READY / AUTHORIZED_SINGLE_RUN_CONDITIONAL / "
        "MODEL_FROZEN / DEPLOY_NO_GO"
    )
    OUTPUT.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "status": manifest["status"],
        "run_id": manifest["run_id"],
        "real_send_authorized": manifest["real_send_authorized"],
        "authorization_L0": manifest["authorization"]["L0"],
        "code_sha256": manifest["code_sha256"],
        "message_builder_version": MESSAGE_BUILDER_VERSION,
        "output": str(OUTPUT),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
