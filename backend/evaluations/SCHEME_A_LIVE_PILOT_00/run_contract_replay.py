"""Replay the ten archived failure shapes against the current code.

The L0-01..L0-05 records stay untouched.  Each matrix row points at offline
tests that reproduce the failure shape and prove the current protocol either
rejects it safely, corrects it inside the phase, or completes independent
acceptance.  No model request is sent.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
NODE = "tests/scheme_a/"

MATRIX = {
    "01_native_message_and_tool_call_id_pairing": [
        NODE + "test_live_control_protocol_r02.py::test_native_control_happy_path_rehearsal",
        NODE + "test_live_control_protocol_r02.py::test_third_turn_exception_keeps_first_two_turn_events",
    ],
    "02_control_action_name_inconsistency": [
        NODE + "test_live_control_protocol_r02.py::test_unknown_and_bare_control_names_are_not_allowlisted",
        NODE + "test_live_control_protocol_r02.py::test_catalogs_separate_cad_and_control_layers",
    ],
    "03_canonical_property_and_amendable_acceptance_plan": [
        NODE + "test_agent_reliability_01.py::test_r01_property_capability_audit",
        NODE + "test_agent_reliability_02.py::test_counterexample_rejected_plan_preserves_bindings",
    ],
    "04_wrong_character_offset_and_source_disambiguation": [
        NODE + "test_agent_reliability_01.py::test_r01_duplicate_and_history_require_occurrence",
        NODE + "test_agent_reliability_01.py::test_r01_fabricated_quote_is_rejected",
        NODE + "test_agent_reliability_02.py::test_counterexample_ambiguous_source_occurrence",
    ],
    "05_duplicate_construction_and_legal_duplicate_objects": [
        NODE + "test_agent_reliability_01.py::test_r02_duplicate_construction_does_not_add_object",
        NODE + "test_agent_reliability_01.py::test_r02_explicit_identical_objects_are_preserved",
        NODE + "test_agent_reliability_02.py::test_counterexample_legal_coincident_objects_are_not_merged",
    ],
    "06_missing_task_contract": [
        NODE + "test_agent_interface_simplification_01.py::test_r03_missing_contract_is_correctable_without_losing_workspace",
    ],
    "07_provider_vs_internal_tool_name": [
        NODE + "test_agent_interface_simplification_01.py::test_r02_one_naming_authority_and_exact_only_resolution",
        NODE + "test_agent_interface_simplification_01.py::test_r01_archived_direct_construct_is_corrected_in_phase_then_plan_commits",
    ],
    "08_initial_protocol_correction_does_not_take_repair_budget": [
        NODE + "test_agent_interface_simplification_01.py::test_r03_missing_contract_is_correctable_without_losing_workspace",
        NODE + "test_agent_reliability_02.py::test_counterexample_ninth_initial_generation_is_blocked",
    ],
    "09_correct_draft_preserved_and_candidate_handoff": [
        NODE + "test_agent_interface_simplification_01.py::test_r01_archived_direct_construct_is_corrected_in_phase_then_plan_commits",
        NODE + "test_agent_reliability_02.py::test_counterexample_rejected_plan_preserves_bindings",
    ],
    "10_full_acceptance_transaction_and_readback": [
        NODE + "test_formal_entry_rehearsal.py::test_formal_entry_offline_rehearsal",
        NODE + "test_agent_reliability_01.py::test_r05_submission_and_readback_gates",
    ],
}


def main() -> int:
    nodes = list(dict.fromkeys(node for group in MATRIX.values() for node in group))
    env = dict(os.environ)
    env["PYTHONPATH"] = str(BACKEND)
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", *nodes, "-v", "--tb=short", "--no-header"],
        cwd=BACKEND,
        env=env,
        text=True,
        capture_output=True,
    )
    output = completed.stdout + completed.stderr
    failed = set(re.findall(r"^FAILED\s+(\S+)", output, flags=re.MULTILINE))
    rows = {}
    for name, group in MATRIX.items():
        rows[name] = {
            "nodes": group,
            "status": "passed" if not any(node in failed for node in group) and completed.returncode == 0 else "failed",
        }
    last_line = output.strip().splitlines()[-1] if output.strip() else ""
    payload = {
        "schema": "cad.scheme-a-contract-replay.v1",
        "real_model_requests": 0,
        "historical_records_rewritten": False,
        "command": "pytest <matrix nodes> -v --tb=short --no-header",
        "exit_code": completed.returncode,
        "summary": last_line,
        "matrix": rows,
        "failed_nodes": sorted(failed),
        "output": output,
    }
    (HERE / "contract_replay_matrix.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps({
        "exit_code": completed.returncode,
        "summary": last_line,
        "rows": {key: value["status"] for key, value in rows.items()},
        "failed": sorted(failed),
    }, ensure_ascii=False))
    return 0 if completed.returncode == 0 and all(
        value["status"] == "passed" for value in rows.values()
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
