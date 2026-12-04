"""One-shot L0-05 entry for the official DeepSeek direct API.

The same entry supports an explicit offline rehearsal:

* offline replaces only the network transport; A5, A3, A4, the live gate,
  shared budgets, CAD tools, evidence, transaction and readback are real;
* real mode constructs the credential-bearing adapter and performs no retry;
* the frozen manifest is checked before either mode can touch a workspace.

This run follows the L0-03 acceptance-plan protocol repair.  The offline
rehearsal deliberately submits a non-canonical plan first, consumes the safe
diagnostic, then submits the canonical plan before measurement, coverage,
transaction and readback.
"""
from __future__ import annotations

import copy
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

from app.scheme_a.acceptance import CANONICAL_PROPERTIES, PROPERTY_SPECS  # noqa: E402
from app.scheme_a.agent_control import action_mapping  # noqa: E402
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
MANIFEST = HERE / "authorization_manifest_05.json"
CASES = HERE / "cases" / "l0_cases.json"
RUN_ID = "SCHEME-A-L0-20261204-05"
CASE_ID = "L0-01"
MODEL = "deepseek-flash"
INPUT_PRICE = 0.30
OUTPUT_PRICE = 1.20
MAX_CONSERVATIVE_COST = 0.138
REQUEST_LIMIT = 20
INPUT_TOKENS = 300000
OUTPUT_TOKENS = 40000
MAX_TOTAL_TOKENS = 340000
INITIAL_GENERATION_REQUESTS = 8
INITIAL_VERIFICATION_REQUESTS = 8
REPAIR_REQUESTS = 4
MAX_OUTPUT_TOKENS_PER_REQUEST = 2000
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
    "backend/evaluations/SCHEME_A_LIVE_PILOT_00/run_l0_live_05.py",
)

PROPERTY_SPECS_SHA256 = canonical_hash(PROPERTY_SPECS)
INDEPENDENT_MATH_SPEC = {
    "schema": "cad.l0-independent-math-spec.v1",
    "case_id": CASE_ID,
    "geometry": "single horizontal line from (0,0) to (100,0)",
    "checks": [
        "start_x", "start_y", "end_x", "end_y", "horizontal",
        "length", "object_count", "object_type",
    ],
    "expected": {
        "start_x": 0.0, "start_y": 0.0, "end_x": 100.0, "end_y": 0.0,
        "horizontal": 0.0, "length": 100.0, "object_count": 1,
        "object_type": "line",
    },
    "tolerance": 1e-6,
    "source": "external evaluator; never injected into either agent",
}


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
        "workspace": HERE / f"l0_05_{suffix}_workspace",
        "preflight": HERE / f"l0_05_{suffix}_preflight.json",
        "record": HERE / f"l0_05_{suffix}_record.json",
        "trace": HERE / f"l0_05_{suffix}_workspace" / "live-trace.jsonl",
    }


def _load_manifest(offline: bool = False) -> dict:
    if not MANIFEST.exists():
        raise Blocked("manifest_missing")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("schema") != "cad.live-pilot-authorization-manifest.v1":
        raise Blocked("manifest_schema_mismatch")
    if offline and manifest.get("status") != "AUTH_MANIFEST_READY":
        # A rehearsal must exercise the current code, while the historical
        # authorization manifest is frozen at the consumed L0-05 revision.
        # Derive an in-memory rehearsal view; never rewrite the archived file
        # and never route this branch to a real provider.
        manifest = copy.deepcopy(manifest)
        manifest["status"] = "AUTH_MANIFEST_READY"
        actual_code = code_sha256()
        manifest["code_sha256"] = actual_code
        manifest["code_version"] = f"code-sha256:{actual_code}"
        manifest["rehearsal_derived_from"] = "L0-05 frozen manifest (read-only)"
        manifest["real_send_authorized"] = False
        manifest["rehearsal_only"] = True
    if manifest.get("status") != "AUTH_MANIFEST_READY":
        raise Blocked("manifest_not_ready")
    if manifest.get("model_frozen") is not True or manifest.get("deploy") != "NO_GO":
        raise Blocked("manifest_freeze_state_invalid")
    if manifest.get("real_send_authorized") is not True and not offline:
        raise Blocked("real_send_not_authorized")
    if manifest.get("run_id") != RUN_ID or manifest.get("case_id") != CASE_ID:
        raise Blocked("manifest_scope_mismatch")
    if manifest.get("model", {}).get("candidate_model") != MODEL:
        raise Blocked("manifest_model_mismatch")
    if (
        manifest.get("authorization", {}).get("L0")
        != "AUTHORIZED_SINGLE_RUN_CONDITIONAL"
        and not offline
    ):
        raise Blocked("manifest_l0_not_authorized")
    if manifest.get("experiment_runs") != EXPERIMENT_RUNS:
        raise Blocked("manifest_run_count_invalid")
    if manifest.get("auto_retry") != AUTOMATIC_RETRIES:
        raise Blocked("manifest_retry_invalid")
    return manifest


def _verify_manifest(
    manifest: dict, platform: CadToolPlatform, *, offline: bool = False,
) -> LivePilotPolicy:
    text = case_text()
    actual_code = code_sha256()
    code_version = f"code-sha256:{actual_code}"
    frozen = manifest.get("frozen") or {}
    if not offline:
        if manifest.get("code_sha256") != actual_code:
            raise Blocked("code_sha256_mismatch")
        if manifest.get("code_version") != code_version:
            raise Blocked("code_version_mismatch")
        if manifest.get("case_text_sha256") != canonical_hash(text):
            raise Blocked("case_text_mismatch")
        if manifest.get("case_pin_matches") is not True:
            raise Blocked("case_pin_not_matching")
        if frozen.get("generator_system_prompt_sha256") != canonical_hash(GENERATOR_SYSTEM_PROMPT):
            raise Blocked("generator_prompt_sha256_mismatch")
        if frozen.get("verifier_system_prompt_sha256") != canonical_hash(VERIFIER_SYSTEM_PROMPT):
            raise Blocked("verifier_prompt_sha256_mismatch")
        if frozen.get("property_specs_sha256") != PROPERTY_SPECS_SHA256:
            raise Blocked("property_specs_sha256_mismatch")
        if list(frozen.get("canonical_properties") or []) != list(CANONICAL_PROPERTIES):
            raise Blocked("canonical_properties_changed")
        if frozen.get("independent_math_spec_sha256") != canonical_hash(INDEPENDENT_MATH_SPEC):
            raise Blocked("independent_math_spec_sha256_mismatch")
    generator_tools, generator_names, generator_sha = tool_provider_payload(
        platform, "generator", structured=True
    )
    verifier_tools, verifier_names, verifier_sha = tool_provider_payload(
        platform, "verifier"
    )
    if not offline:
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
    provider_parameters = {
        tool["function"]["name"]: tool["function"].get("parameters") or {}
        for tool in tuple(generator_tools) + tuple(verifier_tools)
    }
    control_map = action_mapping() if offline else (frozen.get("agent_control_action_map") or [])
    if offline:
        manifest["control_map_source"] = "live_current_code"
    control_ids = set()
    for row in control_map:
        provider_name = row.get("provider_function_name")
        tool_id = row.get("internal_tool_id")
        if provider_name not in provider_parameters:
            raise Blocked("control_action_map_provider_tool_missing")
        if row.get("parameters") != provider_parameters[provider_name]:
            raise Blocked("control_action_map_schema_changed")
        control_ids.add(tool_id)
    expected_control_ids = {
        tool_id for tool_id in tuple(generator_names.values()) + tuple(verifier_names.values())
        if tool_id.startswith("agent.")
    }
    if control_ids != expected_control_ids:
        raise Blocked("control_action_map_tool_set_changed")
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
        "initial_generation_requests": INITIAL_GENERATION_REQUESTS,
        "initial_verification_requests": INITIAL_VERIFICATION_REQUESTS,
        "repair_requests": REPAIR_REQUESTS,
        "max_output_tokens_per_request": MAX_OUTPUT_TOKENS_PER_REQUEST,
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
        initial_generation_requests=INITIAL_GENERATION_REQUESTS,
        initial_verification_requests=INITIAL_VERIFICATION_REQUESTS,
        repair_requests=REPAIR_REQUESTS,
        max_output_tokens_per_request=MAX_OUTPUT_TOKENS_PER_REQUEST,
    )


def _preflight(
    manifest: dict,
    policy: LivePilotPolicy,
    platform: CadToolPlatform,
    *,
    offline: bool,
) -> dict:
    generator_tools, generator_names, generator_sha = tool_provider_payload(
        platform, "generator", structured=True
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
            "initial_generation_requests": policy.initial_generation_requests,
            "initial_verification_requests": policy.initial_verification_requests,
            "repair_requests": policy.repair_requests,
            "max_output_tokens_per_request": policy.max_output_tokens_per_request,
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


def _external_verdict(
    geometry_payload: dict, basis: str, submission: dict | None = None,
    acceptance_verified: bool | None = None,
) -> dict:
    """Independent v2 evaluator.

    Cardinality, per-entity geometry, whole-scene intent, submission and
    readback are reported separately.  Multiple coincident native entities are
    never collapsed into one object.
    """
    geometries = list(geometry_payload.get("geometries") or [])
    checks: dict[str, dict] = {}

    def check(name, ok, actual, expected, tolerance=1e-6, status=None, detail=""):
        checks[name] = {
            "status": status or ("verified" if ok else "failed"),
            "actual": actual,
            "expected": expected,
            "tolerance": tolerance,
            "detail": detail,
        }

    def entity_checks(index: int, item: dict, prefix: str) -> bool:
        start = item.get("start") or {}
        end = item.get("end") or {}
        correct_type = item.get("type") == "line"
        check(f"{prefix}.type", correct_type, item.get("type"), "line", 0)
        try:
            sx, sy = float(start.get("x")), float(start.get("y"))
            ex, ey = float(end.get("x")), float(end.get("y"))
        except (TypeError, ValueError):
            for name in ("start_x", "start_y", "end_x", "end_y", "horizontal", "length"):
                check(f"{prefix}.{name}", False, None, None)
            return False
        check(f"{prefix}.start_x", abs(sx - 0.0) <= 1e-6, sx, 0.0)
        check(f"{prefix}.start_y", abs(sy - 0.0) <= 1e-6, sy, 0.0)
        check(f"{prefix}.end_x", abs(ex - 100.0) <= 1e-6, ex, 100.0)
        check(f"{prefix}.end_y", abs(ey - 0.0) <= 1e-6, ey, 0.0)
        check(f"{prefix}.horizontal", abs(sy - ey) <= 1e-6, sy - ey, 0.0)
        length = math.hypot(ex - sx, ey - sy)
        check(f"{prefix}.length", abs(length - 100.0) <= 1e-6, length, 100.0)
        return all(
            checks[key]["status"] == "verified"
            for key in checks
            if key.startswith(f"{prefix}.")
        )

    if not geometries:
        for name, expected in (
            ("type", "line"), ("start_x", 0.0), ("start_y", 0.0),
            ("end_x", 100.0), ("end_y", 0.0), ("horizontal", 0.0),
            ("length", 100.0),
        ):
            check(f"entity_1.{name}", False, None, expected)
        check(
            "single_entity_geometry", False, "no_entity", "one_correct_line",
            detail="zero objects",
        )
        check(
            "object_cardinality", False, 0, 1, 0,
            detail="zero_objects",
        )
        check(
            "scene_overall", False, "empty", "one_line_0_0_to_100_0",
            detail="zero_objects",
        )
    else:
        first_correct = entity_checks(1, geometries[0], "entity_1")
        check(
            "single_entity_geometry", first_correct, "entity_1",
            "line_0_0_to_100_0",
            detail="first native entity evaluated independently",
        )
        check(
            "object_cardinality", len(geometries) == 1, len(geometries), 1, 0,
            detail=(
                "ok" if len(geometries) == 1
                else "multiple_objects" if len(geometries) > 1
                else "zero_objects"
            ),
        )
        extra = []
        for index, item in enumerate(geometries[1:], start=2):
            matches = entity_checks(index, item, f"extra_object_{index}")
            extra.append({"index": index, "matches_expected": matches})
            check(
                f"extra_object_{index}", False, matches, False,
                detail="additional native entity is a distinct object",
            )
        check(
            "scene_overall",
            first_correct and len(geometries) == 1,
            {"count": len(geometries), "extra": extra},
            {"count": 1},
            0,
            detail=(
                "single correct entity"
                if first_correct and len(geometries) == 1
                else "scene cardinality or geometry differs from user intent"
            ),
        )

    if submission is None:
        check("submission", False, "unknown", "formal_submission", 0, status="unverified")
        check("readback_consistency", False, "unknown", "readback_ok", 0, status="unverified")
    else:
        transaction = submission.get("transaction") or {}
        readback = submission.get("readback") or {}
        formal = bool(submission.get("formal_submission"))
        submitted = formal and bool(transaction.get("ok"))
        check(
            "submission", submitted, {
                "formal_submission": formal,
                "transaction_ok": bool(transaction.get("ok")),
            },
            {"formal_submission": True, "transaction_ok": True},
            0,
            status="verified" if submitted else (
                "not_submitted" if not formal else "failed"
            ),
            detail="formal commit state",
        )
        consistent = bool(readback.get("ok")) and (
            not transaction.get("geometry_hash")
            or readback.get("geometry_hash") == transaction.get("geometry_hash")
        )
        check(
            "readback_consistency", consistent, {
                "readback_ok": bool(readback.get("ok")),
                "readback_hash": readback.get("geometry_hash"),
                "transaction_hash": transaction.get("geometry_hash"),
            },
            {"readback_ok": True, "same_geometry_hash": True},
            0,
            status=(
                "verified" if consistent
                else "not_applicable" if not formal
                else "failed"
            ),
            detail="committed readback must agree with the transaction",
        )

    core = ("single_entity_geometry", "object_cardinality", "scene_overall")
    draft_geometry_verified = all(
        checks.get(name, {}).get("status") == "verified" for name in core
    )
    acceptance_ok = bool(acceptance_verified)
    submission_verified = checks.get("submission", {}).get("status") == "verified"
    readback_verified = (
        checks.get("readback_consistency", {}).get("status") == "verified"
    )
    full_task_verified = bool(
        draft_geometry_verified
        and acceptance_ok
        and submission_verified
        and readback_verified
    )
    return {
        "schema": "cad.l0-independent-math-evaluation.v3",
        "source": "external evaluator; never injected into either agent",
        "basis": basis,
        "case_id": CASE_ID,
        "checks": checks,
        "dimensions": {
            "single_entity_geometry": checks.get("single_entity_geometry", {}).get("status"),
            "object_cardinality": checks.get("object_cardinality", {}).get("status"),
            "scene_overall": checks.get("scene_overall", {}).get("status"),
            "submission": checks.get("submission", {}).get("status"),
            "readback_consistency": checks.get("readback_consistency", {}).get("status"),
        },
        # R05: a verified draft is never a verified delivery.  Only the full
        # chain (geometry + independent acceptance + formal submission +
        # readback) may set ``verified``.
        "draft_geometry_verified": bool(draft_geometry_verified),
        "acceptance_verified": acceptance_ok,
        "submission_verified": bool(submission_verified),
        "readback_verified": bool(readback_verified),
        "full_task_verified": full_task_verified,
        "verified": full_task_verified,
        "unverified": [
            name for name, item in checks.items()
            if item.get("status") in {"failed", "unverified"}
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
        manifest = _load_manifest(offline=offline)
        text = case_text()

        with tempfile.TemporaryDirectory(prefix="l0-live-04-preflight-") as scratch:
            scratch_platform = CadToolPlatform(store=new_store(pathlib.Path(scratch)))
            policy = _verify_manifest(manifest, scratch_platform, offline=offline)
            checks = _preflight(manifest, policy, scratch_platform, offline=offline)

        # The manifest and every frozen pin are verified before this entry
        # touches any prior rehearsal or live evidence directory.
        if workspace.exists() and any(workspace.iterdir()):
            if not offline:
                raise Blocked("experiment_workspace_not_pristine")
            shutil.rmtree(workspace)
        if record_path.exists() and not offline:
            raise Blocked("experiment_record_already_exists")
        if record_path.exists() and offline:
            record_path.unlink()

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
                    "agent__execute_plan",
                    {"tasks": [{
                        "task_id": "t-line-1",
                        "depends_on": [],
                        "calls": [{
                            "tool_id": "construct.line",
                            "arguments": {
                                "start": {"x": 0.0, "y": 0.0},
                                "end": {"x": 100.0, "y": 0.0},
                            },
                        }],
                        "contract": {
                            "operation": "create",
                            "source_text": "一条从原点 (0,0) 到 (100,0) 的水平直线",
                            "quantity": 1,
                            "scope": "objects",
                        },
                    }]},
                )]),
                _calls([(
                    "agent__output_candidate",
                    {"task_kind": "modify", "reason": "native candidate handoff"},
                )]),
            ]

        def native_verifier_script() -> list[dict]:
            plan = {k: v for k, v in _plan().items() if k != "action"}
            coverage = {k: v for k, v in _coverage().items() if k != "action"}

            # First proposal is intentionally non-canonical.  It must be
            # stored as pending, must not measure, and must return a safe
            # diagnostic so the next turn can correct it.
            invalid_plan = copy.deepcopy(plan)
            aliases = {
                "start_x_mm": "line_start_x",
                "start_y_mm": "line_start_y",
                "end_x_mm": "line_end_x",
                "end_y_mm": "line_end_y",
                "length_mm": "line_length",
                "geometry_count": "object_count",
            }
            for obligation in invalid_plan["obligations"]:
                obligation["property"] = aliases[obligation["property"]]

            return [
                _calls([("agent__acceptance_plan", invalid_plan)]),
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
                    max_initial_generation_requests=INITIAL_GENERATION_REQUESTS,
                    max_initial_verification_requests=INITIAL_VERIFICATION_REQUESTS,
                    max_repair_requests=REPAIR_REQUESTS,
                ),
                require_structured_task_contracts=True,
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
    verification = ((result or {}).get("attempts") or [{}])[0].get("verification") or {}
    draft_artifact = generation.get("candidate_artifact") or {}

    proposals = verification.get("plan_proposals") or []
    first_proposal = proposals[0] if proposals else {}
    accepted_proposals = [
        item for item in proposals if item.get("accepted_as_revision") is not None
    ]
    rehearsal_protocol = None
    if offline:
        rehearsal_protocol = {
            "first_plan_pending_with_diagnostic": bool(
                first_proposal
                and first_proposal.get("plan_status") == "pending"
                and first_proposal.get("diagnostics")
            ),
            "first_plan_not_accepted": first_proposal.get("plan_status") != "accepted",
            "corrected_plan_accepted": any(
                item.get("plan_status") == "accepted" for item in accepted_proposals
            ),
            "plan_locked_before_measurement": verification.get("plan_locked") is True,
            "measurements_executed": int(
                verification.get("measurements_executed") or 0
            ),
            "coverage_reviewed": verification.get("coverage_status") == "complete",
            "transaction_committed": bool(transaction.get("ok")),
            "readback_verified": bool(readback.get("ok")),
            "full_task_verified": verification.get("full_task_verified") is True,
        }
        rehearsal_protocol["passed"] = all(
            (value >= 6) if type(value) is int else bool(value)
            for key, value in rehearsal_protocol.items()
            if key not in {"passed"}
        )
    if variant is not None:
        evaluation = _external_verdict(variant, "committed_readback", {
            "formal_submission": result.get("formal_submission") if isinstance(result, dict) else None,
            "transaction": transaction if isinstance(result, dict) else None,
            "readback": readback if isinstance(result, dict) else None,
        }, acceptance_verified=(
            verification.get("full_task_verified") is True
            if isinstance(verification, dict) else None
        ))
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
        "schema": "cad.live-pilot-l0-live-record.v2",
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
            "initial_generation_requests": policy.initial_generation_requests,
            "initial_verification_requests": policy.initial_verification_requests,
            "repair_requests": policy.repair_requests,
            "max_output_tokens_per_request": policy.max_output_tokens_per_request,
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
        "verification_summary": {
            "draft_geometry_verified": evaluation.get("draft_geometry_verified"),
            "acceptance_verified": evaluation.get("acceptance_verified"),
            "formal_submission": bool((result or {}).get("formal_submission")),
            "submission_verified": evaluation.get("submission_verified"),
            "readback_verified": evaluation.get("readback_verified"),
            "full_task_verified": evaluation.get("full_task_verified"),
            "verified": evaluation.get("verified"),
        },
        "request_accounting": {
            "model_send_attempts": int(
                ((result or {}).get("global_usage") or {}).get("model_send_attempts") or 0
            ),
            "preflight_blocked": int(trace_summary.get("send_blocks") or 0),
            "protocol_corrections": sum(
                1 for item in (generation.get("diagnostics") or [])
                if str(item).startswith("protocol_error:")
            ),
            "geometry_repair_rounds": int(
                ((result or {}).get("global_usage") or {}).get("repairs") or 0
            ),
            "generator_sent": int(
                ((result or {}).get("global_usage") or {}).get("generator_requests") or 0
            ),
            "verifier_sent": int(
                ((result or {}).get("global_usage") or {}).get("verifier_requests") or 0
            ),
            "stage_counts": {
                name: int(
                    ((result or {}).get("global_usage") or {}).get(name) or 0
                )
                for name in (
                    "initial_generation_requests",
                    "initial_verification_requests",
                    "repair_generation_requests",
                    "repair_verification_requests",
                )
            },
        },
        "rehearsal_acceptance_protocol": rehearsal_protocol,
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
            "run_id_consumed": not offline,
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
    return 0 if (
        status == "committed"
        and evaluation["verified"]
        and (not offline or (rehearsal_protocol or {}).get("passed") is True)
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main(offline="--offline" in sys.argv[1:]))

