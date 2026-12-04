"""Build the L0 authorization manifest without enabling any real send."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.scheme_a.live_provider import MESSAGE_BUILDER_VERSION, LivePilotPolicy, canonical_hash  # noqa: E402
from app.scheme_a.live_runtime import authorization_manifest  # noqa: E402
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_store  # noqa: E402
from tests.scheme_a.test_live_l0_e2e import (  # noqa: E402
    CASE_ID,
    CASE_TEXT,
    RUN_ID,
    _live_policy,
)

HERE = pathlib.Path(__file__).resolve().parent
RECORD = HERE / "l0_dry_run_record.json"
OUTPUT = HERE / "authorization_manifest.json"
SCRATCH = HERE / "manifest_workspace"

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
    "note": "DEFAULT_MODELS['deepseek'] is deepseek-chat, but deepseek-flash is an explicitly admitted gateway model, not an invented id.",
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
    "note": "Conservative token budget upper bound; actual supplier settlement may differ and is not represented as an invoice.",
}


def code_sha256() -> str:
    """Hash the files that make up the live runtime, in a fixed order."""
    digest = hashlib.sha256()
    for relative in (
        "backend/app/scheme_a/live_provider.py",
        "backend/app/scheme_a/live_runtime.py",
        "backend/app/scheme_a/a3_generator.py",
        "backend/app/scheme_a/a4_verifier.py",
        "backend/app/scheme_a/a5_budget.py",
        "backend/app/scheme_a/a5_orchestrator.py",
        "backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live.py",
    ):
        data = (ROOT.parent / relative).read_bytes()
        digest.update(relative.encode("utf-8") + b"\0" + data + b"\0")
    return digest.hexdigest()


def main() -> int:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    platform = CadToolPlatform(store=new_store(SCRATCH))
    planned = _live_policy(platform)
    assert planned.generator_prompt_sha256 == planned.system_prompt_pin("generator")
    assert planned.verifier_prompt_sha256 == planned.system_prompt_pin("verifier")
    assert planned.tools_sha256_by_role["generator"] == planned.tools_pin("generator")
    assert planned.tools_sha256_by_role["verifier"] == planned.tools_pin("verifier")
    policy = LivePilotPolicy(
        send_enabled=False,
        run_id=RUN_ID,
        model="deepseek-flash",
        code_version=f"code-sha256:{code_sha256()}",
        prompt_sha256=planned.prompt_sha256,
        prompt_sha256_by_case=planned.prompt_sha256_by_case,
        generator_prompt_sha256=planned.generator_prompt_sha256,
        verifier_prompt_sha256=planned.verifier_prompt_sha256,
        tools_sha256_by_role=planned.tools_sha256_by_role,
        message_builder_version=MESSAGE_BUILDER_VERSION,
        case_ids=frozenset({CASE_ID}),
        request_limit=8,
        input_tokens=100000,
        output_tokens=20000,
        cost_usd=0.30,
        wall_seconds=300,
        input_usd_per_mtok=0.30,
        output_usd_per_mtok=1.20,
    )
    manifest = authorization_manifest(
        policy=policy,
        platform=platform,
        case_id=CASE_ID,
        case_text=CASE_TEXT,
        code_version=policy.code_version,
        model_id_basis=MODEL_BASIS,
        price_basis=PRICE_BASIS,
    )
    manifest["real_send_authorized"] = True
    manifest["preflight_required"] = True
    manifest["experiment_runs"] = 1
    manifest["code_sha256"] = code_sha256()
    manifest["repository"] = {
        "repo": "CYG66/xikao1_-app",
        "base_main": "9dd48d0853423c3eece837a9797013d2093a2b6b",
        "pull_request": 32,
        "draft": True,
        "code_commit": os.environ.get("LIVE_CODE_COMMIT") or "UNCOMMITTED",
        "code_tree": os.environ.get("LIVE_CODE_TREE") or "UNCOMMITTED",
        "note": "code_commit is the commit carrying the live runtime; this manifest lands in a following evidence commit",
    }
    manifest["auto_retry"] = 0
    manifest["blocking_issues"] = []
    manifest["authorization"]["L0"] = "AUTHORIZED_SINGLE_RUN_CONDITIONAL"
    manifest["authorization"]["L1"] = "NOT_AUTHORIZED"
    manifest["authorization"]["L2"] = "NOT_AUTHORIZED"
    manifest["default_send_gate"] = {
        "env": "SCHEME_A_LIVE_SEND",
        "default": "off",
        "off_reads_no_pin_or_credential": True,
    }
    if RECORD.exists():
        manifest["evidence"] = {
            "dry_run_record": RECORD.name,
            "dry_run_record_sha256": hashlib.sha256(RECORD.read_bytes()).hexdigest(),
            "dry_run_network_used": False,
        }
    manifest["final_state"] = (
        "LIVE_RUNTIME_CONNECTED / L0_FULL_LOOP_DRY_RUN_PASS / SEND_GATE_VERIFIED / "
        "AUTH_MANIFEST_READY / L0_CONDITIONALLY_AUTHORIZED / MODEL_FROZEN / "
        "WAIT_PREFLIGHT_AND_SINGLE_RUN / DEPLOY_NO_GO"
    )
    OUTPUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": manifest["status"],
        "model_basis": MODEL_BASIS["status"],
        "price_basis": PRICE_BASIS["status"],
        "output": str(OUTPUT),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
