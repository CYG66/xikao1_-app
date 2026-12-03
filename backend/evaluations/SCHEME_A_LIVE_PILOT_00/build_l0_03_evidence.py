"""Build the L0-03 evidence manifest without contacting any provider."""
from __future__ import annotations

import hashlib
import json
import pathlib
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUN_ID = "SCHEME-A-L0-20261203-03"

FILES = [
    "authorization_manifest_03.json",
    "l0_03_tool_contract_audit.json",
    "l0_03_baseline_manifest_03.json",
    "l0_03_rehearsal_preflight.json",
    "l0_03_rehearsal_record.json",
    "l0_03_test_results.json",
    "l0_03_live_preflight.json",
    "l0_03_rehearsal_workspace/live-trace.jsonl",
    "l0_03_rehearsal_workspace/live-ledger.jsonl",
    "run_l0_live_03.py",
    "build_l0_03_manifest.py",
    "build_l0_03_evidence.py",
    "L0_03_EXECUTION_REPORT.md",
]


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    record = json.loads((HERE / "l0_03_rehearsal_record.json").read_text("utf-8"))
    real = json.loads((HERE / "l0_03_live_preflight.json").read_text("utf-8"))
    tests = json.loads((HERE / "l0_03_test_results.json").read_text("utf-8"))
    audit = json.loads((HERE / "l0_03_tool_contract_audit.json").read_text("utf-8"))
    manifest = json.loads((HERE / "authorization_manifest_03.json").read_text("utf-8"))
    files = []
    for relative in FILES:
        path = HERE / relative
        files.append({
            "path": relative,
            "bytes": path.stat().st_size,
            "sha256": sha(path),
        })
    payload = {
        "schema": "cad.l0-03-evidence-manifest.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_id": RUN_ID,
        "status": "REHEARSAL_COMMITTED_REAL_SEND_BLOCKED_ON_CREDENTIAL",
        "repository": {
            "repo": "CYG66/xikao1_-app",
            "base_main": "9dd48d0853423c3eece837a9797013d2093a2b6b",
            "branch": "scheme-a/live-pilot-00-send-gate",
            "draft_pr": 32,
            "pr_merged": False,
        },
        "artifact": {
            "code_sha256": manifest["code_sha256"],
            "code_version": manifest["code_version"],
            "manifest_status": manifest["status"],
            "real_send_authorized": manifest["real_send_authorized"],
            "generator_tool_count": manifest["frozen"]["generator_tool_count"],
            "verifier_tool_count": manifest["frozen"]["verifier_tool_count"],
            "generator_tools_sha256": manifest["frozen"]["generator_tools_sha256"],
            "verifier_tools_sha256": manifest["frozen"]["verifier_tools_sha256"],
            "cad_verifier_tools_sha256": manifest["frozen"]["cad_verifier_tools_sha256"],
            "complete_provider_schema_sha256": manifest["frozen"]["complete_provider_schema_sha256"],
        },
        "contract_audit": {
            "baseline_generator": audit["baseline_exposed"]["generator_count"],
            "baseline_verifier": audit["baseline_exposed"]["verifier_count"],
            "current_generator": audit["current_exposed"]["generator_count"],
            "current_verifier": audit["current_exposed"]["verifier_count"],
            "current_verifier_cad": audit["current_exposed"]["verifier_cad_count"],
            "baseline_mismatch_count": len(audit["baseline_contract_mismatches"]),
            "all_required_declared": audit["all_required_declared"],
            "all_exposed_dispatchable": audit["all_exposed_dispatchable"],
        },
        "offline_rehearsal": {
            "mode": record["mode"],
            "synthetic_pressure_test": record["synthetic_pressure_test"],
            "network_used": record["network_used"],
            "result_status": record["result_status"],
            "formal_submission": record["formal_submission"],
            "failure_class": record["failure_class"],
            "requests": record["requests"],
            "global_usage": record["global_usage"],
            "execution_trace": record["execution_trace"],
            "transaction": record["transaction"],
            "readback": record["readback"],
            "independent_math_evaluation": record["independent_math_evaluation"],
            "accounting": record["accounting"],
        },
        "real_preflight": {
            "status": real["status"],
            "blocking_issue": real.get("blocking_issue"),
            "real_request_sent": real["real_request_sent"],
            "run_id_consumed": real["run_id_consumed"],
            "credential_in_environment": False,
        },
        "tests": tests,
        "cost": {
            "prior_confirmed_usd": 0.008571,
            "prior_retained_risk_usd": 0.0144711,
            "prior_total_usd": 0.0230421,
            "l0_03_real_confirmed_usd": 0.0,
            "l0_03_real_request_count": 0,
        },
        "files": files,
        "notes": [
            "All eight rehearsal requests use a synthetic offline transport; they are not provider traffic.",
            "Synthetic usage is deliberately near historical real magnitudes and is not real consumption.",
            "The nine frozen controls are expected failures; node-ids match, failure text is not claimed byte-identical.",
            "No real L0-03 preflight beyond credential presence was executed; the run id was not consumed.",
            "PR #32 remains Draft and unmerged; L1/L2 remain unauthorized.",
        ],
    }
    output = HERE / "l0_03_evidence_manifest.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(json.dumps({
        "path": str(output),
        "sha256": sha(output),
        "files": len(files),
        "status": payload["status"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
