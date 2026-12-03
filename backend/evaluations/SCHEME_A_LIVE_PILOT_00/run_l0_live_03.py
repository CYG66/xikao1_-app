"""One-shot L0-03 entry for the official DeepSeek direct API.

The same entry supports an explicit offline rehearsal:

* offline replaces only the network transport; A5, A3, A4, the live gate,
  shared budgets, CAD tools, evidence, transaction and readback are real;
* real mode constructs the credential-bearing adapter and performs no retry;
* the frozen manifest is checked before either mode can touch a workspace.

The verifier's model-visible tool catalogue is control-only.  Measurements are
carried by the declared ``agent__measure`` schema, never by an undeclared
``requirement_id`` added to a direct read-only CAD function.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import pathlib
import shutil
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

from app.scheme_a.a3_generator import GENERATOR_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT  # noqa: E402
from app.scheme_a.a5_orchestrator import (  # noqa: E402
    DualAgentBudget,
    DualAgentOrchestrator,
    DualAgentRequest,
)
from app.scheme_a.execution_trace import ExecutionTrace  # noqa: E402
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
MANIFEST = HERE / "authorization_manifest_03.json"
CASES = HERE / "cases" / "l0_cases.json"
RUN_ID = "SCHEME-A-L0-20261203-03"
CASE_ID = "L0-01"
MODEL = "deepseek-flash"
INPUT_PRICE = 0.30
OUTPUT_PRICE = 1.20
MAX_CONSERVATIVE_COST = 0.0888
REQUEST_LIMIT = 12
INPUT_TOKENS = 200000
OUTPUT_TOKENS = 24000
MAX_TOTAL_TOKENS = 224000
COST_USD = 0.30
WALL_SECONDS = 300
MAX_REPAIRS = 2
AUTOMATIC_RETRIES = 0
EXPERIMENT_RUNS = 1

CODE_FILES = tuple(
    str(path.relative_to(REPO)).replace("\\", "/")
    for path in sorted((ROOT / "app" / "scheme_a").glob("*.py"))
) + (
    "backend/app/deepseek_transport.py",
    "backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live_03.py",
)


class Blocked(RuntimeError):
    pass


def code_sha256() -> str:
    digest = hashlib.sha256()
    for relative in CODE_FILES:
        data = (REPO / relative).read_bytes().replace(b"\r\n", b"\n")
        digest.update(relative.encode("utf-8") + b"\0" + data + b"\0")
    return digest.hexdigest()


def case_text() -> str:
    payload = json.loads(CASES.read_text(encoding="utf-8"))
    for item in payload.get("cases") or []:
        if item.get("case_id") == CASE_ID:
            return str(item["raw_request"])
    raise Blocked("case_missing")


def _paths(offline: bool) -> dict[str, pathlib.Path]:
    suffix = "rehearsal" if offline else "live"
    return {
        "workspace": HERE / f"l0_03_{suffix}_workspace",
        "preflight": HERE / f"l0_03_{suffix}_preflight.json",
        "record": HERE / f"l0_03_{suffix}_record.json",
        "trace": HERE / f"l0_03_{suffix}_workspace" / "live-trace.jsonl",
    }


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
    if manifest.get("experiment_runs") != EXPERIMENT_RUNS:
        raise Blocked("manifest_run_count_invalid")
    if manifest.get("auto_retry") != AUTOMATIC_RETRIES:
        raise Blocked("manifest_retry_invalid")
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
    generator_tools, generator_names, generator_sha = tool_provider_payload(
        platform, "generator"
    )
    verifier_tools, verifier_names, verifier_sha = tool_provider_payload(
        platform, "verifier"
    )
    if frozen.get("generator_tools_sha256") != generator_sha:
        raise Blocked("generator_tools_sha256_mismatch")
    if frozen.get("verifier_tools_sha256") != verifier_sha:
        raise Blocked("verifier_tools_sha256_mismatch")
    if sorted(generator_names.values()) != sorted(frozen.get("generator_tool_ids") or []):
        raise Blocked("generator_tool_ids_changed")
    if sorted(verifier_names.values()) != sorted(frozen.get("verifier_tool_ids") or []):
        raise Blocked("verifier_tool_ids_changed")
    if frozen.get("generator_tool_count") != len(generator_tools):
        raise Blocked("generator_tool_count_changed")
    if frozen.get("verifier_tool_count") != len(verifier_tools):
        raise Blocked("verifier_tool_count_changed")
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
    if float(price.get("max_conservative_cost_usd")) != MAX_CONSERVATIVE_COST:
        raise Blocked("conservative_cost_mismatch")

    budget = manifest.get("budget") or {}
    expected_budget = {
        "request_limit": REQUEST_LIMIT,
        "input_tokens": INPUT_TOKENS,
        "output_tokens": OUTPUT_TOKENS,
        "max_total_tokens": MAX_TOTAL_TOKENS,
        "cost_usd": COST_USD,
        "wall_seconds": WALL_SECONDS,
        "max_repairs": MAX_REPAIRS,
        "automatic_retries": AUTOMATIC_RETRIES,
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
        request_limit=REQUEST_LIMIT,
        input_tokens=INPUT_TOKENS,
        output_tokens=OUTPUT_TOKENS,
        max_total_tokens=MAX_TOTAL_TOKENS,
        max_repairs=MAX_REPAIRS,
        automatic_retries=AUTOMATIC_RETRIES,
        cost_usd=COST_USD,
        wall_seconds=WALL_SECONDS,
        input_usd_per_mtok=INPUT_PRICE,
        output_usd_per_mtok=OUTPUT_PRICE,
    )


def _preflight(
    manifest: dict,
    policy: LivePilotPolicy,
    platform: CadToolPlatform,
    *,
    offline: bool,
) -> dict:
    generator_tools, generator_names, generator_sha = tool_provider_payload(
        platform, "generator"
    )
    verifier_tools, verifier_names, verifier_sha = tool_provider_payload(
        platform, "verifier"
    )
    checks = {
        "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "code_sha256": manifest["code_sha256"],
        "code_version": policy.code_version,
        "case_text_sha256": canonical_hash(case_text()),
        "generator_prompt_sha256": policy.generator_prompt_sha256,
        "verifier_prompt_sha256": policy.verifier_prompt_sha256,
        "generator_tools_sha256": generator_sha,
        "verifier_tools_sha256": verifier_sha,
        "generator_tool_count": len(generator_tools),
        "verifier_tool_count": len(verifier_tools),
        "generator_tool_ids": sorted(generator_names.values()),
        "verifier_tool_ids": sorted(verifier_names.values()),
        "message_builder_version": policy.message_builder_version,
        "model": policy.model,
        "thinking": {"type": "disabled"},
        "budget": {
            "requests": policy.request_limit,
            "input_tokens": policy.input_tokens,
            "output_tokens": policy.output_tokens,
            "max_total_tokens": policy.max_total_tokens,
            "cost_usd": policy.cost_usd,
            "wall_seconds": policy.wall_seconds,
            "max_repairs": policy.max_repairs,
            "automatic_retries": policy.automatic_retries,
        },
        "prices": {
            "input_usd_per_mtok": policy.input_usd_per_mtok,
            "output_usd_per_mtok": policy.output_usd_per_mtok,
        },
        "offline_rehearsal": offline,
    }
    if not offline:
        if not os.environ.get("DEEPSEEK_API_KEY", "").strip():
            raise Blocked("provider_credential_missing")
        if os.environ.get("P12_EVAL_MODE") == "1":
            raise Blocked("p12_eval_mode_conflict")
        checks["credential_present"] = True
    else:
        checks["credential_present"] = "not_required_in_offline_mode"
    checks["status"] = "ready"
    return checks


def _synthetic_usage(role: str, index: int) -> dict:
    """Synthetic pressure usage in the magnitude of the archived real runs."""
    if role == "generator":
        prompt = 4600 + index * 260
        completion = 820 + index * 55
    else:
        prompt = 5200 + index * 310
        completion = 1040 + index * 65
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
    }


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
    if len(requests) >= REQUEST_LIMIT:
        return "request_budget_exhausted"
    return "model_or_verification_failure"


def _external_verdict(geometry_payload: dict, basis: str) -> dict:
    geometries = geometry_payload.get("geometries") or []
    line = geometries[0] if len(geometries) == 1 else {}
    start = line.get("start") or {}
    end = line.get("end") or {}
    checks = {}

    def check(name, ok, actual, expected, tolerance=1e-6):
        checks[name] = {
            "status": "verified" if ok else "failed",
            "actual": actual,
            "expected": expected,
            "tolerance": tolerance,
        }

    try:
        sx, sy = float(start.get("x")), float(start.get("y"))
        ex, ey = float(end.get("x")), float(end.get("y"))
        check("start_x", abs(sx - 0.0) <= 1e-6, sx, 0.0)
        check("start_y", abs(sy - 0.0) <= 1e-6, sy, 0.0)
        check("end_x", abs(ex - 100.0) <= 1e-6, ex, 100.0)
        check("end_y", abs(ey - 0.0) <= 1e-6, ey, 0.0)
        check("horizontal", abs(sy - ey) <= 1e-6, sy - ey, 0.0)
        length = math.hypot(ex - sx, ey - sy)
        check("length", abs(length - 100.0) <= 1e-6, length, 100.0)
        check("object_count", len(geometries) == 1, len(geometries), 1, 0)
        check("object_type", line.get("type") == "line", line.get("type"), "line", 0)
    except (TypeError, ValueError):
        checks = {"not_evaluable": {"status": "unverified"}}
    return {
        "schema": "cad.l0-independent-math-evaluation.v1",
        "source": "external evaluator; never injected into either agent",
        "basis": basis,
        "case_id": CASE_ID,
        "checks": checks,
        "verified": bool(checks) and all(
            item.get("status") == "verified" for item in checks.values()
        ),
        "unverified": [
            name for name, item in checks.items()
            if item.get("status") != "verified"
        ],
    }


def main(*, offline: bool = False) -> int:
    os.environ.pop("SCHEME_A_LIVE_SEND", None)
    started_wall = time.time()
    paths = _paths(offline)
    workspace = paths["workspace"]
    record_path = paths["record"]
    preflight_path = paths["preflight"]

    try:
        manifest = _load_manifest()
        text = case_text()
        if workspace.exists() and any(workspace.iterdir()):
            if not offline:
                raise Blocked("experiment_workspace_not_pristine")
            shutil.rmtree(workspace)
        if record_path.exists() and not offline:
            raise Blocked("experiment_record_already_exists")
        if record_path.exists() and offline:
            record_path.unlink()

        with tempfile.TemporaryDirectory(prefix="l0-live-03-preflight-") as scratch:
            scratch_platform = CadToolPlatform(store=new_store(pathlib.Path(scratch)))
            policy = _verify_manifest(manifest, scratch_platform)
            checks = _preflight(manifest, policy, scratch_platform, offline=offline)

        workspace.mkdir(parents=True, exist_ok=True)
        store = new_store(workspace)
        project = new_project(store)
        platform = CadToolPlatform(store=store)
        checks["workspace_pristine"] = True
    except Blocked as exc:
        blocked = {
            "schema": "cad.live-pilot-l0-live-preflight.v1",
            "run_id": RUN_ID,
            "case_id": CASE_ID,
            "mode": "offline_rehearsal" if offline else "real_deepseek_official_direct_non_thinking",
            "status": "blocked",
            "blocking_issue": str(exc),
            "real_request_sent": False,
            "run_id_consumed": False,
            "checked_at": time.time(),
        }
        preflight_path.write_text(
            json.dumps(blocked, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(blocked, ensure_ascii=False))
        return 2

    preflight_path.write_text(json.dumps({
        "schema": "cad.live-pilot-l0-live-preflight.v1",
        "run_id": RUN_ID,
        "case_id": CASE_ID,
        "mode": "offline_rehearsal" if offline else "real_deepseek_official_direct_non_thinking",
        "status": "ready",
        "checks": checks,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    trace = ExecutionTrace(paths["trace"], run_id=RUN_ID, case_id=CASE_ID)
    ledger = LiveUsageLedger(policy, workspace / "live-ledger.jsonl")
    if offline:
        # Imported only in rehearsal mode.  The fake transport is schema-strict
        # and this entry never falls back to it in real mode.
        from tests.scheme_a.test_live_l0_e2e import (  # noqa: WPS433
            _calls,
            _coverage,
            _measurements,
            _plan,
            _ScriptedTransport,
        )

        def native_generator_script() -> list[dict]:
            return [
                _calls([("agent__query_scene", {})]),
                _calls([(
                    "agent__query_tools",
                    {"tool_ids": [
                        "construct.line", "measure.endpoints",
                        "measure.length", "scene.get",
                    ]},
                )]),
                _calls([(
                    "construct__line",
                    {"start": {"x": 0.0, "y": 0.0},
                     "end": {"x": 100.0, "y": 0.0}},
                )]),
                _calls([(
                    "agent__output_candidate",
                    {"task_kind": "modify", "reason": "native candidate handoff"},
                )]),
            ]

        def native_verifier_script() -> list[dict]:
            plan = {k: v for k, v in _plan().items() if k != "action"}
            coverage = {k: v for k, v in _coverage().items() if k != "action"}
            return [
                _calls([("agent__acceptance_plan", plan)]),
                _measurements(),
                _calls([("agent__coverage_review", coverage)]),
                _calls([("agent__finish", {"reason": "all obligations measured"})]),
            ]

        transport = _ScriptedTransport(
            native_generator_script(),
            native_verifier_script(),
            usage_factory=_synthetic_usage,
        )
    else:
        transport = None

    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=text, run_id=RUN_ID, code_version=policy.code_version,
        transport=transport, offline=offline, environ=os.environ, trace=trace,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=text, run_id=RUN_ID, code_version=policy.code_version,
        transport=transport, offline=offline, environ=os.environ, trace=trace,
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
                    max_model_requests=REQUEST_LIMIT,
                    max_generation_requests=REQUEST_LIMIT,
                    max_verification_requests=REQUEST_LIMIT,
                    max_tool_calls=80,
                    max_candidate_operations=80,
                    max_input_tokens=INPUT_TOKENS,
                    max_output_tokens=OUTPUT_TOKENS,
                    max_total_tokens=MAX_TOTAL_TOKENS,
                    max_cost_usd=COST_USD,
                    max_elapsed_seconds=WALL_SECONDS,
                    max_repairs=MAX_REPAIRS,
                ),
            ),
            generator,
            verifier,
        )
    except BaseException as exc:  # record the failure, never retry
        error = exc
        trace.record(
            "run_exception",
            action="dual_agent_run",
            status="failed",
            error_code=getattr(exc, "code", None) or type(exc).__name__,
            result={"message": str(exc)[:1200]},
        )

    status = (result or {}).get("status") or "failed"
    transaction = (result or {}).get("transaction") or {}
    if transaction.get("ok"):
        trace.record(
            "transaction_commit",
            action="commit_variant",
            status="committed",
            result={
                "variant_id": transaction.get("variant_id"),
                "candidate_ref": transaction.get("candidate_ref"),
                "acceptance_ref": transaction.get("acceptance_ref"),
                "geometry_hash": transaction.get("geometry_hash"),
            },
            geometry_hash=transaction.get("geometry_hash"),
        )
    readback = (result or {}).get("readback") or {}
    if readback.get("ok"):
        trace.record(
            "readback_verified",
            action="readback_after_commit",
            status="verified",
            result={
                "variant_id": readback.get("variant_id"),
                "geometry_hash": readback.get("geometry_hash"),
                "acceptance_status": readback.get("acceptance_status"),
                "logical_validation_verified": readback.get("logical_validation_verified"),
                "geometry_count": readback.get("geometry_count"),
            },
            geometry_hash=readback.get("geometry_hash"),
        )
    trace.record(
        "run_finished",
        action="dual_agent_run",
        status=status,
        result={
            "formal_submission": bool((result or {}).get("formal_submission")),
            "provider_route": (result or {}).get("provider_route"),
            "error": None if error is None else str(error)[:1200],
        },
    )
    trace.close()
    trace_summary = trace.summary()

    ledger.close_run(status)
    snapshot = ledger.snapshot()
    requests = snapshot["records"]
    actual_cost = sum(float(item.get("cost_usd") or 0.0) for item in requests)
    reserved_cost = sum(float(item.get("reserved_cost_usd") or 0.0) for item in requests)
    elapsed = time.time() - started_wall

    transaction = (result or {}).get("transaction") or {}
    variant = None
    if transaction.get("ok") and transaction.get("variant_id"):
        for item in store.get(project["id"]).get("variants") or []:
            if item.get("variant_id") == transaction["variant_id"]:
                variant = item
                break
    if variant is None and transaction.get("readback"):
        variants = store.get(project["id"]).get("variants") or []
        variant = variants[-1] if variants else None

    generation = ((result or {}).get("attempts") or [{}])[0].get("generation") or {}
    draft_artifact = generation.get("candidate_artifact") or {}
    if variant is not None:
        evaluation = _external_verdict(variant, "committed_readback")
        geometry_hash = variant.get("geometry_hash")
        revision = variant.get("revision")
    elif draft_artifact:
        evaluation = _external_verdict(draft_artifact, "draft_candidate_artifact")
        geometry_hash = draft_artifact.get("geometry_hash")
        revision = draft_artifact.get("candidate_revision")
    else:
        evaluation = {
            "schema": "cad.l0-independent-math-evaluation.v1",
            "source": "external evaluator; never injected into either agent",
            "basis": "no_candidate",
            "case_id": CASE_ID,
            "checks": {},
            "verified": False,
            "unverified": ["no_candidate_geometry"],
        }
        geometry_hash = None
        revision = None

    record = {
        "schema": "cad.live-pilot-l0-live-record.v1",
        "run_id": RUN_ID,
        "case_id": CASE_ID,
        "mode": (
            "offline_rehearsal_fake_transport_real_cad_tools"
            if offline else "real_deepseek_official_direct_non_thinking"
        ),
        "synthetic_pressure_test": bool(offline),
        "synthetic_usage_note": (
            "Offline rehearsal usage is synthetic, sized to the archived real-run "
            "token magnitude. It is not real model consumption."
            if offline else ""
        ),
        "network_used": bool(requests) and not offline,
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
            "max_total_tokens": policy.max_total_tokens,
            "cost_usd": policy.cost_usd,
            "wall_seconds": policy.wall_seconds,
            "max_repairs": policy.max_repairs,
            "automatic_retries": policy.automatic_retries,
            "experiment_runs": EXPERIMENT_RUNS,
        },
        "result_status": status,
        "status": status,
        "reason": (result or {}).get("reason") or (str(error) if error else ""),
        "formal_submission": bool((result or {}).get("formal_submission")),
        "provider_route": (result or {}).get("provider_route"),
        "usage_accounted": bool((result or {}).get("usage_accounted")),
        "candidate": generation.get("candidate"),
        "candidate_revision": revision,
        "geometry_hash": geometry_hash,
        "attempts": (result or {}).get("attempts"),
        "global_usage": (result or {}).get("global_usage"),
        "transaction": transaction,
        "readback": (result or {}).get("readback"),
        "independent_math_evaluation": evaluation,
        "execution_trace": trace_summary,
        "requests": requests,
        "accounting": {
            "actual_cost_usd_estimate": actual_cost,
            "conservative_reserved_cost_usd": reserved_cost,
            "cost_basis": "actual prompt/completion tokens x official frozen price; not an invoice",
            "conservative_upper_bound_usd": MAX_CONSERVATIVE_COST,
        },
        "failure_class": _failure_class(result, error, requests),
        "error": None if error is None else {
            "type": type(error).__name__,
            "message": str(error),
        },
        "refrozen": {
            "send_switch_after": "off",
            "run_id_consumed": True,
            "second_run_performed": False,
            "model_state": "MODEL_REFROZEN",
            "deploy": "NO_GO",
        },
    }
    record_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": status,
        "mode": record["mode"],
        "requests": len(requests),
        "formal_submission": record["formal_submission"],
        "external_verified": evaluation["verified"],
        "failure_class": record["failure_class"],
        "record": str(record_path),
        "trace": str(paths["trace"]),
    }, ensure_ascii=False))
    return 0 if status == "committed" and evaluation["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main(offline="--offline" in sys.argv[1:]))
