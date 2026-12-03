"""One-shot real L0-01 calibration entry (official DeepSeek direct API).

This is deliberately separate from ``run_l0_dry_run.py``: that script injects a
fake transport for rehearsal and must never be flipped to real traffic.  This
entry refuses to run unless the frozen authorization manifest matches the
actual code, prompts, role catalogues, case text, model and official prices.
It sends at most once and never retries.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.a5_orchestrator import (  # noqa: E402
    DualAgentBudget,
    DualAgentOrchestrator,
    DualAgentRequest,
)
from app.scheme_a.live_provider import (  # noqa: E402
    MESSAGE_BUILDER_VERSION,
    LivePilotPolicy,
    LiveUsageLedger,
    canonical_hash,
)
from app.scheme_a.live_runtime import LiveModelAdapter, tool_provider_payload  # noqa: E402
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_project, new_store  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
MANIFEST = HERE / "authorization_manifest.json"
CASES = HERE / "cases" / "l0_cases.json"
WORKSPACE = HERE / "l0_live_workspace_SCHEME-A-L0-20261203-01"
PREFLIGHT = HERE / "l0_live_preflight.json"
RECORD = HERE / "l0_live_record.json"
RUN_ID = "SCHEME-A-L0-20261203-01"
CASE_ID = "L0-01"
MODEL = "deepseek-flash"
INPUT_PRICE = 0.30
OUTPUT_PRICE = 1.20

CODE_FILES = (
    "backend/app/scheme_a/live_provider.py",
    "backend/app/scheme_a/live_runtime.py",
    "backend/app/scheme_a/a3_generator.py",
    "backend/app/scheme_a/a4_verifier.py",
    "backend/app/scheme_a/a5_budget.py",
    "backend/app/scheme_a/a5_orchestrator.py",
    "backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live.py",
)


class Blocked(RuntimeError):
    pass


def code_sha256() -> str:
    digest = hashlib.sha256()
    for relative in CODE_FILES:
        data = (ROOT.parent / relative).read_bytes()
        digest.update(relative.encode("utf-8") + b"\0" + data + b"\0")
    return digest.hexdigest()


def case_text() -> str:
    payload = json.loads(CASES.read_text(encoding="utf-8"))
    for item in payload.get("cases") or []:
        if item.get("case_id") == CASE_ID:
            return str(item["raw_request"])
    raise Blocked("case_missing")


def _load_manifest() -> dict:
    if not MANIFEST.exists():
        raise Blocked("manifest_missing")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("schema") != "cad.live-pilot-authorization-manifest.v1":
        raise Blocked("manifest_schema_mismatch")
    if manifest.get("status") != "AUTH_MANIFEST_READY":
        raise Blocked("manifest_not_ready")
    if manifest.get("model_frozen") is not True or manifest.get("deploy") != "NO_GO":
        raise Blocked("manifest_freeze_state_invalid")
    if manifest.get("real_send_authorized") is not True:
        raise Blocked("real_send_not_authorized")
    if manifest.get("run_id") != RUN_ID or manifest.get("case_id") != CASE_ID:
        raise Blocked("manifest_scope_mismatch")
    if manifest.get("model", {}).get("candidate_model") != MODEL:
        raise Blocked("manifest_model_mismatch")
    if manifest.get("authorization", {}).get("L0") != "AUTHORIZED_SINGLE_RUN_CONDITIONAL":
        raise Blocked("manifest_l0_not_authorized")
    if manifest.get("experiment_runs") != 1 or manifest.get("auto_retry") != 0:
        raise Blocked("manifest_run_count_invalid")
    return manifest


def _verify_manifest(manifest: dict, platform: CadToolPlatform) -> LivePilotPolicy:
    text = case_text()
    actual_code = code_sha256()
    if manifest.get("code_sha256") != actual_code:
        raise Blocked("code_sha256_mismatch")
    code_version = f"code-sha256:{actual_code}"
    if manifest.get("code_version") != code_version:
        raise Blocked("code_version_mismatch")
    if manifest.get("case_text_sha256") != canonical_hash(text):
        raise Blocked("case_text_mismatch")
    if manifest.get("case_pin_matches") is not True:
        raise Blocked("case_pin_not_matching")

    frozen = manifest.get("frozen") or {}
    if frozen.get("generator_system_prompt_sha256") != canonical_hash(GENERATOR_SYSTEM_PROMPT):
        raise Blocked("generator_prompt_sha256_mismatch")
    if frozen.get("verifier_system_prompt_sha256") != canonical_hash(VERIFIER_SYSTEM_PROMPT):
        raise Blocked("verifier_prompt_sha256_mismatch")
    generator_tools, _, generator_sha = tool_provider_payload(platform, "generator")
    verifier_tools, _, verifier_sha = tool_provider_payload(platform, "verifier")
    if frozen.get("generator_tools_sha256") != generator_sha:
        raise Blocked("generator_tools_sha256_mismatch")
    if frozen.get("verifier_tools_sha256") != verifier_sha:
        raise Blocked("verifier_tools_sha256_mismatch")
    if len(generator_tools) != 37 or len(verifier_tools) != 15:
        raise Blocked("role_catalogue_size_changed")
    if frozen.get("message_builder_version") != MESSAGE_BUILDER_VERSION:
        raise Blocked("message_builder_mismatch")
    if frozen.get("thinking") != {"type": "disabled"}:
        raise Blocked("non_thinking_not_frozen")

    price = manifest.get("price") or {}
    if price.get("status") != "OFFICIAL_VERIFIED":
        raise Blocked("price_not_verified")
    if float(price.get("input_usd_per_mtok")) != INPUT_PRICE:
        raise Blocked("input_price_mismatch")
    if float(price.get("output_usd_per_mtok")) != OUTPUT_PRICE:
        raise Blocked("output_price_mismatch")
    if float(price.get("max_conservative_cost_usd")) != 0.054:
        raise Blocked("conservative_cost_mismatch")

    budget = manifest.get("budget") or {}
    expected_budget = {
        "request_limit": 8,
        "input_tokens": 100000,
        "output_tokens": 20000,
        "max_total_tokens": 120000,
        "cost_usd": 0.30,
        "wall_seconds": 300,
        "max_repairs": 2,
        "automatic_retries": 0,
    }
    for key, value in expected_budget.items():
        if budget.get(key) != value:
            raise Blocked(f"budget_mismatch:{key}")

    return LivePilotPolicy(
        send_enabled=True,
        run_id=RUN_ID,
        model=MODEL,
        code_version=code_version,
        prompt_sha256_by_case={CASE_ID: canonical_hash(text)},
        generator_prompt_sha256=canonical_hash(GENERATOR_SYSTEM_PROMPT),
        verifier_prompt_sha256=canonical_hash(VERIFIER_SYSTEM_PROMPT),
        tools_sha256_by_role={
            "generator": generator_sha,
            "verifier": verifier_sha,
        },
        message_builder_version=MESSAGE_BUILDER_VERSION,
        case_ids=frozenset({CASE_ID}),
        request_limit=8,
        input_tokens=100000,
        output_tokens=20000,
        cost_usd=0.30,
        wall_seconds=300,
        input_usd_per_mtok=INPUT_PRICE,
        output_usd_per_mtok=OUTPUT_PRICE,
    )


def _preflight(manifest: dict, policy: LivePilotPolicy) -> dict:
    checks = {
        "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "code_sha256": manifest["code_sha256"],
        "code_version": policy.code_version,
        "case_text_sha256": canonical_hash(case_text()),
        "generator_prompt_sha256": policy.generator_prompt_sha256,
        "verifier_prompt_sha256": policy.verifier_prompt_sha256,
        "generator_tools_sha256": policy.tools_pin("generator"),
        "verifier_tools_sha256": policy.tools_pin("verifier"),
        "message_builder_version": policy.message_builder_version,
        "model": policy.model,
        "thinking": {"type": "disabled"},
        "budget": {
            "requests": policy.request_limit,
            "input_tokens": policy.input_tokens,
            "output_tokens": policy.output_tokens,
            "cost_usd": policy.cost_usd,
            "wall_seconds": policy.wall_seconds,
        },
        "prices": {
            "input_usd_per_mtok": policy.input_usd_per_mtok,
            "output_usd_per_mtok": policy.output_usd_per_mtok,
        },
    }
    if not os.environ.get("DEEPSEEK_API_KEY", "").strip():
        raise Blocked("provider_credential_missing")
    if os.environ.get("P12_EVAL_MODE") == "1":
        raise Blocked("p12_eval_mode_conflict")
    checks["credential_present"] = True
    checks["status"] = "ready"
    return checks


def _failure_class(result: dict | None, error: BaseException | None, requests: list[dict]) -> str:
    if error is not None:
        name = type(error).__name__
        if "LiveSendBlocked" in name:
            return "send_gate_blocked"
        if "LiveUsageError" in name:
            return "usage_invalid_or_unknown"
        if "Timeout" in name:
            return "transport_timeout"
        return "runtime_error"
    if result is None:
        return "no_result"
    if result.get("status") == "committed":
        return "none"
    if len(requests) >= 8:
        return "request_budget_exhausted"
    return "model_or_verification_failure"


def main() -> int:
    # The one-shot switch is never inherited from the caller.
    os.environ.pop("SCHEME_A_LIVE_SEND", None)
    started_wall = time.time()
    try:
        manifest = _load_manifest()
        text = case_text()
        if WORKSPACE.exists() and any(WORKSPACE.iterdir()):
            raise Blocked("experiment_workspace_not_pristine")
        if RECORD.exists():
            raise Blocked("experiment_record_already_exists")

        with tempfile.TemporaryDirectory(prefix="l0-live-preflight-") as scratch:
            scratch_platform = CadToolPlatform(store=new_store(pathlib.Path(scratch)))
            policy = _verify_manifest(manifest, scratch_platform)
            checks = _preflight(manifest, policy)

        WORKSPACE.mkdir(parents=True, exist_ok=True)
        store = new_store(WORKSPACE)
        project = new_project(store)
        platform = CadToolPlatform(store=store)
        checks["workspace_pristine"] = True
    except Blocked as exc:
        blocked = {
            "schema": "cad.live-pilot-l0-live-preflight.v1",
            "run_id": RUN_ID,
            "case_id": CASE_ID,
            "status": "blocked",
            "blocking_issue": str(exc),
            "real_request_sent": False,
            "run_id_consumed": False,
            "checked_at": time.time(),
        }
        PREFLIGHT.write_text(json.dumps(blocked, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(blocked, ensure_ascii=False))
        return 2

    PREFLIGHT.write_text(json.dumps({
        "schema": "cad.live-pilot-l0-live-preflight.v1",
        "run_id": RUN_ID,
        "case_id": CASE_ID,
        "status": "ready",
        "checks": checks,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ledger = LiveUsageLedger(policy, WORKSPACE / "live-ledger.jsonl")
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=text, run_id=RUN_ID, code_version=policy.code_version,
        offline=False, environ=os.environ,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=text, run_id=RUN_ID, code_version=policy.code_version,
        offline=False, environ=os.environ,
    )

    result: dict | None = None
    error: BaseException | None = None
    try:
        result = DualAgentOrchestrator(platform=platform).run(
            DualAgentRequest(
                project_id=project["id"],
                user_text=text,
                authorized_project_ids=frozenset({project["id"]}),
                budget=DualAgentBudget(
                    max_model_requests=8,
                    max_generation_requests=8,
                    max_verification_requests=8,
                    max_tool_calls=80,
                    max_candidate_operations=80,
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
    except BaseException as exc:  # record the real failure, never retry
        error = exc

    status = (result or {}).get("status") or "failed"
    ledger.close_run(status)
    snapshot = ledger.snapshot()
    requests = snapshot["records"]
    actual_cost = sum(float(item.get("cost_usd") or 0.0) for item in requests)
    reserved_cost = sum(float(item.get("reserved_cost_usd") or 0.0) for item in requests)
    elapsed = time.time() - started_wall

    transaction = (result or {}).get("transaction") or {}
    variant = None
    if transaction.get("ok") and transaction.get("variant_id"):
        variants = store.get(project["id"]).get("variants") or []
        for item in variants:
            if item.get("variant_id") == transaction["variant_id"]:
                variant = item
                break
    if variant is None and transaction.get("readback"):
        # The readback is the committed variant; use the store's committed head.
        variants = store.get(project["id"]).get("variants") or []
        variant = variants[-1] if variants else None

    if variant is not None:
        geometries = variant.get("geometries") or []
        line = geometries[0] if len(geometries) == 1 else {}
        start = line.get("start") or {}
        end = line.get("end") or {}
        checks_math = {}
        def check(name, ok, actual, expected, tolerance):
            checks_math[name] = {
                "status": "verified" if ok else "failed",
                "actual": actual,
                "expected": expected,
                "tolerance": tolerance,
            }
        try:
            sx, sy = float(start.get("x")), float(start.get("y"))
            ex, ey = float(end.get("x")), float(end.get("y"))
            check("start_x", abs(sx - 0.0) <= 1e-6, sx, 0.0, 1e-6)
            check("start_y", abs(sy - 0.0) <= 1e-6, sy, 0.0, 1e-6)
            check("end_x", abs(ex - 100.0) <= 1e-6, ex, 100.0, 1e-6)
            check("end_y", abs(ey - 0.0) <= 1e-6, ey, 0.0, 1e-6)
            check("horizontal", abs(sy - ey) <= 1e-6, sy - ey, 0.0, 1e-6)
            length = math.hypot(ex - sx, ey - sy)
            check("length", abs(length - 100.0) <= 1e-6, length, 100.0, 1e-6)
            check("object_count", len(geometries) == 1, len(geometries), 1, 0)
            check("object_type", line.get("type") == "line", line.get("type"), "line", 0)
        except (TypeError, ValueError):
            checks_math = {"not_evaluable": {"status": "unverified"}}
        evaluation = {
            "schema": "cad.l0-independent-math-evaluation.v1",
            "source": "external evaluator reading the committed variant; never injected into either agent",
            "case_id": CASE_ID,
            "checks": checks_math,
            "verified": bool(checks_math) and all(
                item.get("status") == "verified" for item in checks_math.values()
            ),
            "unverified": [
                name for name, item in checks_math.items()
                if item.get("status") != "verified"
            ],
        }
        geometry_hash = variant.get("geometry_hash")
        revision = variant.get("revision")
    else:
        evaluation = {
            "schema": "cad.l0-independent-math-evaluation.v1",
            "source": "external evaluator reading the committed variant; never injected into either agent",
            "case_id": CASE_ID,
            "checks": {},
            "verified": False,
            "unverified": ["no_committed_variant"],
        }
        geometry_hash = None
        revision = None

    record = {
        "schema": "cad.live-pilot-l0-live-record.v1",
        "run_id": RUN_ID,
        "case_id": CASE_ID,
        "mode": "real_deepseek_official_direct_non_thinking",
        "network_used": bool(requests),
        "started_at": started_wall,
        "elapsed_seconds": elapsed,
        "manifest_sha256": checks["manifest_sha256"],
        "code_version": policy.code_version,
        "code_sha256": manifest["code_sha256"],
        "provider": "deepseek",
        "model": MODEL,
        "thinking": {"type": "disabled"},
        "preflight": checks,
        "budget_limits": {
            "request_limit": policy.request_limit,
            "input_tokens": policy.input_tokens,
            "output_tokens": policy.output_tokens,
            "max_total_tokens": policy.input_tokens + policy.output_tokens,
            "cost_usd": policy.cost_usd,
            "wall_seconds": policy.wall_seconds,
            "max_repairs": 2,
            "automatic_retries": 0,
            "experiment_runs": 1,
        },
        "result_status": status,
        "reason": (result or {}).get("reason") or (str(error) if error else ""),
        "formal_submission": bool((result or {}).get("formal_submission")),
        "provider_route": (result or {}).get("provider_route"),
        "usage_accounted": bool((result or {}).get("usage_accounted")),
        "candidate": ((result or {}).get("attempts") or [{}])[0].get("generation", {}).get("candidate")
        if result else None,
        "candidate_revision": revision,
        "geometry_hash": geometry_hash,
        "attempts": (result or {}).get("attempts"),
        "global_usage": (result or {}).get("global_usage"),
        "transaction": transaction,
        "readback": (result or {}).get("readback"),
        "independent_math_evaluation": evaluation,
        "requests": requests,
        "accounting": {
            "actual_cost_usd_estimate": actual_cost,
            "conservative_reserved_cost_usd": reserved_cost,
            "cost_basis": "actual prompt/completion tokens x official frozen price; not an invoice",
            "conservative_upper_bound_usd": 0.054,
        },
        "failure_class": _failure_class(result, error, requests),
        "error": None if error is None else {"type": type(error).__name__, "message": str(error)},
        "refrozen": {
            "send_switch_after": "off",
            "run_id_consumed": True,
            "second_run_performed": False,
            "model_state": "MODEL_REFROZEN",
            "deploy": "NO_GO",
        },
    }
    RECORD.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": status,
        "requests": len(requests),
        "formal_submission": record["formal_submission"],
        "external_verified": evaluation["verified"],
        "failure_class": record["failure_class"],
        "record": str(RECORD),
    }, ensure_ascii=False))
    return 0 if status == "committed" and evaluation["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
