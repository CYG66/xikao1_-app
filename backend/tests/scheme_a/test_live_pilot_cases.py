from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "evaluations" / "SCHEME_A_LIVE_PILOT_00"


def _load(name: str):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def test_l0_has_one_fully_specified_calibration_case():
    payload = _load("cases/l0_cases.json")
    assert payload["tier"] == "L0"
    cases = payload["cases"]
    assert [item["case_id"] for item in cases] == ["L0-01"]
    case = cases[0]
    assert case["expected_termination"]["mode"] == "formal_delivery"
    assert case["requirements"]
    assert case["math_spec"]
    for requirement in case["requirements"]:
        for key in (
            "requirement_id",
            "source_text",
            "object_role",
            "property",
            "expected_value",
            "unit",
            "tolerance",
            "relation",
            "relation_parameters",
        ):
            assert key in requirement


def test_l1_covers_the_five_required_capability_classes():
    payload = _load("cases/l1_cases.json")
    cases = payload["cases"]
    assert len(cases) == 5
    assert {item["case_id"] for item in cases} == {
        "L1-01",
        "L1-02",
        "L1-03",
        "L1-04",
        "L1-05",
    }
    assert [item["expected_termination"]["mode"] for item in cases] == [
        "formal_delivery",
        "formal_delivery",
        "formal_delivery",
        "formal_delivery",
        "clarify_or_refuse",
    ]
    assert cases[-1]["exclude_from_delivery_denominator"] is True
    assert cases[-1]["max_repair_rounds"] == 0
    assert len(cases[3]["requirements"]) == 3
    assert any("preserve" in item["relation"] for item in cases[3]["requirements"])


def test_plan_freezes_off_and_keeps_l2_unimplemented():
    plan = _load("live_pilot_plan.json")
    assert plan["send_gate"]["default"] == "off"
    assert plan["tiers"]["L0"]["request_limit"] == 8
    assert plan["tiers"]["L0"]["input_token_limit"] == 100000
    assert plan["tiers"]["L0"]["output_token_limit"] == 20000
    assert plan["tiers"]["L0"]["cost_limit_usd"] == 0.30
    assert plan["tiers"]["L1"]["request_limit"] == 40
    assert plan["tiers"]["L1"]["input_token_limit"] == 500000
    assert plan["tiers"]["L1"]["output_token_limit"] == 80000
    assert plan["tiers"]["L1"]["cost_limit_usd"] == 1.00
    assert plan["tiers"]["L2"]["status"].startswith("NOT_IMPLEMENTED")
    assert plan["current_authorization"]["real_model_calls_authorized"] == 0
    assert plan["current_authorization"]["real_model_calls_executed"] == 0


def test_case_ids_are_unique_and_requirements_resolvable():
    ids = []
    for name in ("cases/l0_cases.json", "cases/l1_cases.json"):
        for case in _load(name)["cases"]:
            ids.append(case["case_id"])
            requirement_ids = [item["requirement_id"] for item in case["requirements"]]
            assert len(requirement_ids) == len(set(requirement_ids))
    assert len(ids) == len(set(ids))


def test_scoring_excludes_expected_non_delivery_cases_from_delivery_denominator():
    scoring = _load("scoring.json")
    excluded = scoring["denominators"]["excluded_from_delivery_denominator"]
    assert excluded == ["L1-05"]
    assert scoring["ground_truth"]["reserved_set_used"] is False
    assert scoring["ground_truth"]["model_claimed_verified_is_truth"] is False
