"""Capture real event-level R02 traces from the offline strict-protocol rehearsal.

This script performs no network request.  It runs the same A5 -> A3/A4 -> live
adapter -> CAD path as the tests, but writes the execution trace and the draft
workspace snapshot into the evidence directory instead of a pytest temp dir.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from app.scheme_a.a5_orchestrator import DualAgentOrchestrator  # noqa: E402
from app.scheme_a.execution_trace import ExecutionTrace  # noqa: E402
from app.scheme_a.live_provider import LiveUsageLedger  # noqa: E402
from app.scheme_a.live_runtime import LiveModelAdapter  # noqa: E402
from app.scheme_a.tools import CadToolPlatform  # noqa: E402
from tests.scheme_a.helpers import new_project, new_store  # noqa: E402
from tests.scheme_a.test_live_control_protocol_r02 import (  # noqa: E402
    CASE_ID,
    CASE_TEXT,
    CODE_VERSION,
    RUN_ID,
    _dual_request,
    _native,
    _policy,
    _ScriptedTransport,
)

TRACE_PATH = HERE / "r02_exception_trace.jsonl"
SUMMARY_PATH = HERE / "r02_exception_trace_summary.json"
RESULT_PATH = HERE / "r02_exception_result.json"
WORKSPACE = HERE / "r02_trace_workspace"
PROJECTS_SNAPSHOT = HERE / "r02_exception_projects_snapshot.json"
DRAFT_SNAPSHOT = HERE / "r02_exception_draft_snapshot.json"


def main() -> int:
    if TRACE_PATH.exists():
        TRACE_PATH.unlink()
    if WORKSPACE.exists():
        shutil.rmtree(WORKSPACE)
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    store = new_store(WORKSPACE)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    policy = _policy(platform)
    ledger = LiveUsageLedger(policy, WORKSPACE / "live-ledger.jsonl")
    trace = ExecutionTrace(TRACE_PATH, run_id=RUN_ID, case_id=CASE_ID)
    transport = _ScriptedTransport(
        [
            _native([("agent__query_scene", {})], prefix="g1"),
            _native([
                ("construct__line", {
                    "start": {"x": 0.0, "y": 0.0},
                    "end": {"x": 100.0, "y": 0.0},
                }),
            ], prefix="g2"),
            _native([("unknown__tool", {})], prefix="g3"),
        ],
        [],
    )
    generator = LiveModelAdapter(
        role="generator", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=transport, offline=True, trace=trace,
    )
    verifier = LiveModelAdapter(
        role="verifier", policy=policy, ledger=ledger, case_id=CASE_ID,
        case_text=CASE_TEXT, run_id=RUN_ID, code_version=CODE_VERSION,
        transport=_ScriptedTransport([], []), offline=True,
    )
    result = DualAgentOrchestrator(platform=platform).run(
        _dual_request(project["id"]), generator, verifier
    )
    trace.close()
    summary = trace.summary()
    SUMMARY_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    RESULT_PATH.write_text(
        json.dumps({
            "status": result.get("status"),
            "reason": result.get("reason"),
            "formal_submission": result.get("formal_submission"),
            "transaction": result.get("transaction"),
            "readback": result.get("readback"),
            "global_usage": result.get("global_usage"),
            "attempts": result.get("attempts"),
            "draft_snapshot": result.get("draft_snapshot"),
            "execution_trace": result.get("execution_trace"),
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    projects = WORKSPACE / "projects.json"
    if projects.exists():
        PROJECTS_SNAPSHOT.write_text(
            json.dumps(json.loads(projects.read_text(encoding="utf-8")), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
    DRAFT_SNAPSHOT.write_text(
        json.dumps(result.get("draft_snapshot"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "trace": str(TRACE_PATH),
        "summary": str(SUMMARY_PATH),
        "result": str(RESULT_PATH),
        "model_requests": summary["model_requests"],
        "tool_executions": summary["tool_executions"],
        "status": result.get("status"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
