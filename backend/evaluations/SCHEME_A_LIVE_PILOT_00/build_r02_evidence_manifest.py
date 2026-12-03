"""Write a hash manifest for the R02 evidence files (no network)."""
from __future__ import annotations

import hashlib
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
FILES = [
    "r02_gap_analysis.md",
    "r02_action_mapping.md",
    "r02_action_mapping.json",
    "r02_control_tool_schema.json",
    "r02_prompt_tool_consistency.json",
    "r02_production_diff.patch",
    "r02_diff_stat.txt",
    "r02_test_results.json",
    "r02_native_control_examples.md",
    "r02_exception_trace.jsonl",
    "r02_exception_trace_summary.json",
    "r02_exception_result.json",
    "r02_exception_draft_snapshot.json",
    "r02_exception_projects_snapshot.json",
    "r02_erratum_02.json",
    "r02_cumulative_cost.json",
    "authorization_manifest_03.json",
    "auth_request_03.md",
    "r02_capture_trace.py",
    "build_r02_evidence.py",
    "run_r02_verification.py",
]


def main() -> int:
    files = {}
    for name in FILES:
        path = HERE / name
        files[name] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
    result = {
        "schema": "cad.scheme-a-r02-evidence-manifest.v1",
        "code_commit": "53108e8198543da59d201ceeb367ac39bd9279a4",
        "code_tree": "45f56b2a798b5b44e1e3feed93004a4a883c5899",
        "run_id": "SCHEME-A-L0-20261203-03",
        "real_send_authorized": False,
        "real_requests_sent": 0,
        "files": files,
    }
    (HERE / "r02_evidence_manifest.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"files": len(files), "real_requests_sent": 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
