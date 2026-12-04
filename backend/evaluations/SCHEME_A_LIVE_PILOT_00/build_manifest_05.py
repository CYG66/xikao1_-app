"""Build the frozen L0-05 authorization manifest from current code."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPO = ROOT.parent
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from app.scheme_a.acceptance import CANONICAL_PROPERTIES  # noqa: E402
from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.live_provider import LivePilotPolicy, canonical_hash  # noqa: E402
from app.scheme_a.live_runtime import (  # noqa: E402
    authorization_manifest,
    tool_provider_payload,
)
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_store  # noqa: E402
from evaluations.SCHEME_A_LIVE_PILOT_00 import run_l0_live_05 as runner  # noqa: E402

TEXT = runner.case_text()
CODE = runner.code_sha256()
POLICY = LivePilotPolicy(
    send_enabled=True,
    run_id=runner.RUN_ID,
    model=runner.MODEL,
    code_version=f"code-sha256:{CODE}",
    prompt_sha256_by_case={runner.CASE_ID: canonical_hash(TEXT)},
    generator_prompt_sha256=canonical_hash(GENERATOR_SYSTEM_PROMPT),
    verifier_prompt_sha256=canonical_hash(VERIFIER_SYSTEM_PROMPT),
    message_builder_version="scheme-a-live-message-builder.v1",
    case_ids=frozenset({runner.CASE_ID}),
    request_limit=runner.REQUEST_LIMIT,
    input_tokens=runner.INPUT_TOKENS,
    output_tokens=runner.OUTPUT_TOKENS,
    max_total_tokens=runner.MAX_TOTAL_TOKENS,
    max_repairs=runner.MAX_REPAIRS,
    automatic_retries=runner.AUTOMATIC_RETRIES,
    cost_usd=runner.COST_USD,
    wall_seconds=runner.WALL_SECONDS,
    input_usd_per_mtok=runner.INPUT_PRICE,
    output_usd_per_mtok=runner.OUTPUT_PRICE,
    initial_generation_requests=runner.INITIAL_GENERATION_REQUESTS,
    initial_verification_requests=runner.INITIAL_VERIFICATION_REQUESTS,
    repair_requests=runner.REPAIR_REQUESTS,
    max_output_tokens_per_request=runner.MAX_OUTPUT_TOKENS_PER_REQUEST,
)

model_basis = {
    "status": "VERIFIED_IN_GATEWAY_CODE",
    "candidate_model": runner.MODEL,
    "evidence": [
        "backend/app/eval_request_guard.py:29 DEFAULT_EXPECTED_MODEL = 'deepseek-flash'",
        "backend/app/eval_request_guard.py:34 response allowlist {'deepseek-flash'}",
        "backend/app/agent_service.py:737 admits {'deepseek-chat','deepseek-reasoner','deepseek-flash'}",
        "backend/app/agent_service.py:2537 and :3015 emit thinking={'type':'disabled'} for deepseek-flash",
    ],
    "gateway_base_url": "https://api.deepseek.com",
    "note": "Strict exact-match freeze; no prefix, alias or broad string matching.",
}
price_basis = {
    "status": "OFFICIAL_VERIFIED",
    "authoritative": True,
    "source": "https://api-docs.deepseek.com/quick_start/pricing/",
    "verified_date": "2026-12-04",
    "model": runner.MODEL,
    "basis": "peak hours, cache miss, conservative budgeting",
    "input_usd_per_mtok": runner.INPUT_PRICE,
    "output_usd_per_mtok": runner.OUTPUT_PRICE,
    "max_conservative_cost_usd": runner.MAX_CONSERVATIVE_COST,
    "max_conservative_cost_derivation": (
        "300000 input * 0.30/1e6 + 40000 output * 1.20/1e6 = 0.138 USD"
    ),
    "authorized_total_cap_usd": 0.30,
}

with tempfile.TemporaryDirectory(prefix="l0-05-manifest-") as scratch:
    platform = CadToolPlatform(store=new_store(pathlib.Path(scratch)))
    generator_tools, generator_names, _ = tool_provider_payload(platform, "generator")
    verifier_tools, verifier_names, _ = tool_provider_payload(platform, "verifier")
    manifest = authorization_manifest(
        policy=POLICY,
        platform=platform,
        case_id=runner.CASE_ID,
        case_text=TEXT,
        code_version=POLICY.code_version,
        model_id_basis=model_basis,
        price_basis=price_basis,
    )

manifest["frozen"]["property_specs_sha256"] = runner.PROPERTY_SPECS_SHA256
manifest["frozen"]["canonical_properties"] = list(CANONICAL_PROPERTIES)
manifest["frozen"]["independent_math_spec_sha256"] = canonical_hash(
    runner.INDEPENDENT_MATH_SPEC
)
manifest["frozen"]["generator_tool_count"] = len(generator_tools)
manifest["frozen"]["verifier_tool_count"] = len(verifier_tools)
manifest["frozen"]["generator_tool_ids"] = sorted(generator_names.values())
manifest["frozen"]["verifier_tool_ids"] = sorted(verifier_names.values())
manifest["code_sha256"] = CODE
manifest["real_send_authorized"] = True
manifest["experiment_runs"] = runner.EXPERIMENT_RUNS
manifest["auto_retry"] = runner.AUTOMATIC_RETRIES
manifest["authorization"] = {
    "L0": "AUTHORIZED_SINGLE_RUN_CONDITIONAL",
    "L1": "NOT_AUTHORIZED",
    "L2": "NOT_AUTHORIZED",
}
manifest["authorization_note"] = (
    "Single L0-05 run, conditional on the master's final收口 gates: "
    "counterexamples, offline rehearsal, full regression, frozen identifiers "
    "and remote CI 9/9. No scope expansion."
)
path = HERE / "authorization_manifest_05.json"
path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "path": str(path),
    "run_id": manifest["run_id"],
    "code_sha256": CODE,
    "budget": manifest["budget"],
    "status": manifest["status"],
    "authorization": manifest["authorization"],
}, ensure_ascii=False))
