"""Formal entry offline rehearsal: plan error -> diagnosis -> correction ->
measurement -> committed delivery, with the real CAD tools and no network."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def test_formal_entry_offline_rehearsal() -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "evaluations"
        / "SCHEME_A_LIVE_PILOT_00"
        / "run_l0_live_05.py"
    )
    spec = importlib.util.spec_from_file_location("l0_formal_entry_rehearsal", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    assert module.main(offline=True) == 0
    record = json.loads(module._paths(True)["record"].read_text(encoding="utf-8"))
    assert record["mode"] == "offline_rehearsal_fake_transport_real_cad_tools"
    assert record["network_used"] is False
    assert record["refrozen"]["run_id_consumed"] is False
    assert record["result_status"] == "committed"
    assert record["formal_submission"] is True
    assert record["readback"]["ok"] is True
    assert record["readback"]["geometry_hash"] == record["transaction"]["geometry_hash"]
    protocol = record["rehearsal_acceptance_protocol"]
    assert protocol["first_plan_pending_with_diagnostic"] is True
    assert protocol["first_plan_not_accepted"] is True
    assert protocol["corrected_plan_accepted"] is True
    assert protocol["measurements_executed"] > 0
    assert protocol["full_task_verified"] is True
    assert record["independent_math_evaluation"]["verified"] is True
