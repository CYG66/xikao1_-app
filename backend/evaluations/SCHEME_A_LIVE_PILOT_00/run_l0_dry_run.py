"""Run the L0-01 offline rehearsal and write a machine-readable record.

This is evidence tooling, not production.  It drives the real A5/A3/A4 path
with an injected offline transport (explicitly ``offline=True``, no network),
then evaluates the committed readback against the independent L0-01 math
specification outside both agents' contexts.
"""
from __future__ import annotations

import json
import math
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.scheme_a.test_live_l0_e2e import (  # noqa: E402
    CASE_ID,
    CASE_TEXT,
    CODE_VERSION,
    GENERATOR_SCRIPT,
    RUN_ID,
    VERIFIER_SCRIPT,
    _ScriptedTransport,
    _live_policy,
)

from app.scheme_a.a5_orchestrator import (  # noqa: E402
    DualAgentBudget,
    DualAgentOrchestrator,
    DualAgentRequest,
)
from app.scheme_a.live_provider import LiveUsageLedger, canonical_hash  # noqa: E402
from app.scheme_a.live_runtime import LiveModelAdapter  # noqa: E402
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_project, new_store  # noqa: E402


HERE = pathlib.Path(__file__).resolve().parent
WORKSPACE = HERE / "l0_dry_run_workspace"
RECORD = HERE / "l0_dry_run_record.json"
TOLERANCE = 1e-6


def _geometry(variant):
    geometries = variant.get("geometries") or []
    return geometries[0] if geometries else {}


def _external_verdict(variant) -> dict:
    geometries = variant.get("geometries") or []
    line = _geometry(variant)
    start = line.get("start") or {}
    end = line.get("end") or {}
    checks = {}

    def check(name, ok, actual, expected):
        checks[name] = {
            "status": "verified" if ok else "failed",
            "actual": actual,
            "expected": expected,
            "tolerance": TOLERANCE,
        }

    sx, sy = float(start.get("x", math.nan)), float(start.get("y", math.nan))
    ex, ey = float(end.get("x", math.nan)), float(end.get("y", math.nan))
    check("start_x", abs(sx - 0.0) <= TOLERANCE, sx, 0.0)
    check("start_y", abs(sy - 0.0) <= TOLERANCE, sy, 0.0)
    check("end_x", abs(ex - 100.0) <= TOLERANCE, ex, 100.0)
    check("end_y", abs(ey - 0.0) <= TOLERANCE, ey, 0.0)
    check("horizontal", abs(sy - ey) <= TOLERANCE, sy - ey, 0.0)
    length = math.hypot(ex - sx, ey - sy)
    check("length", abs(length - 100.0) <= TOLERANCE, length, 100.0)
    check("object_count", len(geometries) == 1, len(geometries), 1)
    check("object_type", line.get("type") == "line", line.get("type"), "line")
    return {
        "schema": "cad.l0-independent-math-evaluation.v1",
        "source": "external evaluator reading the committed readback; never injected into either agent",
        "case_id": CASE_ID,
        "checks": checks,
        "verified": all(item["status"] == "verified" for item in checks.values()),
        "unverified": [name for name, item in checks.items() if item["status"] != "verified"],
    }


def main() -> int:
    if WORKSPACE.exists():
        shutil.rmtree(WORKSPACE)
    WORKSPACE.mkdir(parents=True)

    store = new_store(WORKSPACE)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _live_policy(platform)
    ledger = LiveUsageLedger(policy, WORKSPACE / "live-ledger.jsonl")
    transport = _ScriptedTransport(GENERATOR_SCRIPT, VERIFIER_SCRIPT)

    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True,
    )
    result = DualAgentOrchestrator(platform=platform).run(
        DualAgentRequest(
            project_id=project["id"],
            user_text=CASE_TEXT,
            authorized_project_ids=frozenset({project["id"]}),
            budget=DualAgentBudget(
                max_model_requests=8,
                max_generation_requests=4,
                max_verification_requests=4,
                max_input_tokens=100000,
                max_output_tokens=20000,
                max_total_tokens=120000,
                max_cost_usd=0.30,
                max_elapsed_seconds=300,
                max_repairs=2,
            ),
        ),
        generator,
        verifier,
    )

    variant = platform.store.get(project["id"])["variants"][0]
    evaluation = _external_verdict(variant)
    records = ledger.snapshot()["records"]
    generation = result["attempts"][0]["generation"]
    verification = result["attempts"][0]["verification"]

    record = {
        "schema": "cad.live-pilot-l0-dry-run-record.v1",
        "run_id": RUN_ID,
        "case_id": CASE_ID,
        "mode": "offline_fake_transport_real_cad_tools",
        "network_used": False,
        "case_text_sha256": canonical_hash(CASE_TEXT),
        "transport": {
            "injected": True,
            "offline_flag": True,
            "max_attempts": 1,
            "calls": len(records),
        },
        "result_status": result["status"],
        "formal_submission": result["formal_submission"],
        "provider_route": result["provider_route"],
        "usage_accounted": result["usage_accounted"],
        "candidate": generation.get("candidate"),
        "generation_status": generation.get("status"),
        "verification_status": verification.get("status"),
        "verification_full_task": verification.get("full_task_verified"),
        "transaction": result.get("transaction"),
        "readback": result.get("readback"),
        "independent_math_evaluation": evaluation,
        "requests": [
            {
                "index": index + 1,
                "agent_role": item["agent_role"],
                "context_id": item["context_id"],
                "turn": item["turn"],
                "prior_observation_source": item["prior_observation_source"],
                "case_sha256": item["case_sha256"],
                "system_prompt_sha256": item["system_prompt_sha256"],
                "tools_sha256": item["tools_sha256"],
                "payload_sha256": item["payload_sha256"],
                "prompt_tokens": item["prompt_tokens"],
                "completion_tokens": item["completion_tokens"],
                "total_tokens": item["total_tokens"],
                "cost_usd": item["cost_usd"],
                "reservation_id": item.get("reservation_id"),
                "status": item["status"],
            }
            for index, item in enumerate(records)
        ],
        "dynamic_messages": {
            "forced_equal_messages_sha256": False,
            "distinct_payload_hashes": len({item["payload_sha256"] for item in records}),
            "frozen": {
                "generator_system_prompt_sha256": records[0]["system_prompt_sha256"],
                "verifier_system_prompt_sha256": records[4]["system_prompt_sha256"],
                "case_text_sha256": records[0]["case_sha256"],
                "message_builder_version": policy.message_builder_version,
                "generator_tools_sha256": records[0]["tools_sha256"],
                "verifier_tools_sha256": records[4]["tools_sha256"],
            },
        },
    }
    RECORD.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": result["status"],
        "record": str(RECORD),
        "requests": len(records),
        "external_verified": evaluation["verified"],
    }, ensure_ascii=False))
    return 0 if result["status"] == "committed" and evaluation["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
