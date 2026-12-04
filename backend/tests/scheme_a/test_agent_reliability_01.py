"""SCHEME-A / AGENT-RELIABILITY-01 offline verification.

Covers the unified source resolver, property capability audit, task-state
idempotency, failure routing, phase budgets and the external evaluator v2.
No real model is called and every case is a public development fixture.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest, LLMFirstGenerator
from app.scheme_a.a5_budget import BudgetLimits, SharedBudgetLedger
from app.scheme_a.acceptance import (
    AcceptancePlanner,
    property_supported,
    validate_property_binding,
)
from app.scheme_a.source_resolution import (
    SourceResolutionError,
    binding_for_requirement,
    resolve_source,
)
from app.scheme_a.task_state import TaskStateLedger
from tests.scheme_a.test_a4_verifier import (
    _candidate_with,
    _measure,
    _obligation,
    _run,
    _setup as a4_setup,
)
from tests.scheme_a.test_a5_orchestrator import (
    Scripted,
    _accept,
    _generate,
    _request as a5_request,
    _setup as a5_setup,
)


# 1. A unique Chinese quote gets a server-derived span.
def test_r01_unique_chinese_quote_derives_span() -> None:
    text = "在原点画一个半径五毫米的圆"
    binding = resolve_source(
        quote="半径五毫米",
        user_text=text,
        history=[],
        source_kind="user",
    )
    assert binding["authority"] == "server_exact_match"
    assert binding["text_span"] == [text.index("半径五毫米"), text.index("半径五毫米") + 5]
    assert binding["model_span_used"] is False
    assert binding["message_sha256"]
    assert binding_for_requirement(binding)["text_span"] == binding["text_span"]


# 2. Mixed Chinese/English duplicates and history need explicit disambiguation.
def test_r01_duplicate_and_history_require_occurrence() -> None:
    text = "draw two circles. 半径五毫米；再画一个圆，半径五毫米"
    with pytest.raises(SourceResolutionError) as ambiguous:
        resolve_source(
            quote="半径五毫米", user_text=text, history=[], source_kind="user"
        )
    assert ambiguous.value.code == "SOURCE_AMBIGUOUS"
    assert len(ambiguous.value.candidates) == 2
    chosen = resolve_source(
        quote="半径五毫米",
        user_text=text,
        history=[],
        source_kind="user",
        occurrence=1,
    )
    assert chosen["text_span"] == [text.rindex("半径五毫米"), text.rindex("半径五毫米") + 5]
    history_binding = resolve_source(
        quote="上一轮半径是八毫米",
        user_text="这一轮不要改动",
        history=["上一轮半径是八毫米"],
        source_kind="history",
    )
    assert history_binding["source_kind"] == "history"
    assert history_binding["source_index"] == 0
    assert history_binding["text_span"] == [0, 9]


# 3. A fabricated quote is rejected; no fuzzy match is attempted.
def test_r01_fabricated_quote_is_rejected() -> None:
    with pytest.raises(SourceResolutionError) as error:
        resolve_source(
            quote="半径五毫米",
            user_text="画一个半径六毫米的圆",
            history=[],
            source_kind="user",
        )
    assert error.value.code == "SOURCE_NOT_AUTHORITATIVE"


# 4. Coverage review uses the same resolver and the same derived span.
def test_r01_coverage_review_reuses_source_resolver(tmp_path) -> None:
    project, platform, service = a4_setup(tmp_path)
    text = "在原点画一个半径五毫米的圆"
    generated = _candidate_with(
        project,
        platform,
        service,
        [
            {"action": "tool_calls", "calls": [
                {"tool_id": "construct.circle",
                 "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            ]},
            {"action": "output_candidate"},
        ],
        text,
    )
    review = {"action": "coverage_review", "units": [{
        "unit_id": "u1", "source": "user", "source_text": "半径五毫米",
        "obligation_ids": ["r1"], "status": "covered",
        "text_span": [0, 1],
    }], "uncovered": [{"text": "在原点画一个圆", "reason": "wrong on purpose"}]}
    result, _ = _run(
        project,
        platform,
        generated[3],
        generated[4],
        [_obligation("r1", "半径五毫米", "radius_mm", 5.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        text=text,
        review=review,
    )
    unit = result["requirement_coverage"]["review"]["units"][0]
    start = text.index("半径五毫米")
    assert unit["span"] == {"start": start, "end": start + 5}
    assert unit["source_binding"]["authority"] == "server_exact_match"
    assert unit["source_binding"]["model_span_used"] is False


# 5. Unsupported or wrongly bound properties cannot become verifiable by name.
def test_r01_property_capability_audit(tmp_path) -> None:
    supported, reason = property_supported("surface_finish")
    assert supported is False and reason
    supported, reason = property_supported("constraint_residual")
    assert supported is False and "constraint_id" in reason

    class _Object:
        geometry_type = "circle"

    class _Scene:
        def find_object(self, object_id):
            return _Object() if object_id == "1" else None

    scene = _Scene()
    assert validate_property_binding(
        property_name="angle_deg",
        object_ids=["1", "1"],
        scene=scene,
        expected_value=0.0,
    ).startswith("OBJECT_IDENTITY_DUPLICATED")
    assert validate_property_binding(
        property_name="angle_deg",
        object_ids=["1"],
        scene=scene,
        expected_value=0.0,
    ).startswith("OBJECT_CARDINALITY_MISMATCH")
    assert validate_property_binding(
        property_name="radius_mm",
        object_ids=["1"],
        scene=scene,
        expected_value=5.0,
    ) is None


# 6. A repeated construction is reported, not silently added.
def test_r02_duplicate_construction_does_not_add_object(tmp_path) -> None:
    # Use the A3 harness for a direct two-round duplicate.
    from tests.scheme_a.test_a3_generator import (
        ScriptedModel,
        _request as a3_request,
        _setup as a3_setup,
    )
    _, project, platform, service = a3_setup(tmp_path)
    text = "画一个半径五毫米的圆"
    contract = {
        "operation": "create",
        "source_text": "一个半径五毫米的圆",
        "quantity": 1,
        "scope": "objects",
    }
    model = ScriptedModel([
        {"action": "tool_calls", "task_id": "draw-circle",
         "task_contract": dict(contract), "calls": [
            {"tool_id": "construct.circle",
             "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "tool_calls", "task_id": "draw-circle",
         "task_contract": dict(contract), "calls": [
            {"tool_id": "construct.circle",
             "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ])
    result = LLMFirstGenerator(
        platform=platform, scene_service=service
    ).generate(a3_request(project["id"], text), model)
    assert result["status"] == "completed"
    duplicate = [
        item for item in result["observations"]
        if item.get("observation") == "tool_calls"
        and item.get("results", [{}])[0].get("status") == "duplicate_detected"
    ]
    assert duplicate
    assert duplicate[0]["results"][0]["existing_object_ids"] == ["obj_circle_1"]
    assert result["candidate"]["geometry_count"] == 1


# 7. Explicitly requested identical objects are all preserved.
def test_r02_explicit_identical_objects_are_preserved(tmp_path) -> None:
    from tests.scheme_a.test_a3_generator import (
        ScriptedModel,
        _request as a3_request,
        _setup as a3_setup,
    )
    _, project, platform, service = a3_setup(tmp_path)
    call = {"tool_id": "construct.circle",
            "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}}
    contract = {
        "operation": "create",
        "source_text": "两个相同的圆",
        "quantity": 2,
        "scope": "objects",
    }
    model = ScriptedModel([
        {"action": "tool_calls", "task_id": "two-circles",
         "task_contract": contract, "calls": [dict(call), dict(call)]},
        {"action": "output_candidate"},
    ])
    text = "画两个相同的圆，半径五毫米"
    result = LLMFirstGenerator(
        platform=platform, scene_service=service
    ).generate(a3_request(project["id"], text), model)
    assert result["status"] == "completed", result.get("reason")
    assert result["candidate"]["geometry_count"] == 2


# 8. Direct tool calls and execute_plan share one duplicate policy.
def test_r02_direct_and_plan_duplicate_policy_match(tmp_path) -> None:
    from tests.scheme_a.test_a3_generator import (
        ScriptedModel,
        _request as a3_request,
        _setup as a3_setup,
    )

    call = {"tool_id": "construct.circle",
            "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}}
    contract = {
        "operation": "create",
        "source_text": "半径五毫米的圆",
        "quantity": 1,
        "scope": "objects",
    }

    (tmp_path / "direct").mkdir()
    (tmp_path / "plan").mkdir()
    _, project, platform, service = a3_setup(tmp_path / "direct")
    direct = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        a3_request(project["id"], "画一个半径五毫米的圆"),
        ScriptedModel([
            {"action": "tool_calls", "task_id": "t1",
             "task_contract": dict(contract), "calls": [dict(call)]},
            {"action": "tool_calls", "task_id": "t1",
             "task_contract": dict(contract), "calls": [dict(call)]},
            {"action": "output_candidate"},
        ]),
    )

    _, project, platform, service = a3_setup(tmp_path / "plan")
    plan = LLMFirstGenerator(platform=platform, scene_service=service).generate(
        a3_request(project["id"], "画一个半径五毫米的圆"),
        ScriptedModel([
            {"action": "execute_plan", "tasks": [
                {"task_id": "t1", "depends_on": [], "calls": [dict(call)],
                 "contract": dict(contract)},
            ]},
            {"action": "execute_plan", "tasks": [
                {"task_id": "t1", "depends_on": [], "calls": [dict(call)],
                 "contract": dict(contract)},
            ]},
            {"action": "output_candidate"},
        ]),
    )

    assert direct["status"] == plan["status"] == "completed"
    assert direct["candidate"]["geometry_count"] == plan["candidate"]["geometry_count"] == 1
    direct_duplicates = [
        result
        for item in direct["observations"]
        if item.get("observation") == "tool_calls"
        for result in item.get("results", [])
        if result.get("status") == "duplicate_detected"
    ]
    assert direct_duplicates
    assert direct_duplicates[0]["existing_object_ids"] == ["obj_circle_1"]
    assert '"duplicate_detected"' in json.dumps(plan["observations"])


# 9. A-type acceptance protocol error never regenerates geometry.
def test_r03_protocol_error_retries_same_candidate(tmp_path) -> None:
    project, _, orchestrator = a5_setup(tmp_path)
    generator = Scripted(_generate(5))
    verifier = Scripted([_bad_plan(), {"action": "finish"}] + _accept(5))
    result = orchestrator.run(a5_request(project), generator, verifier)
    assert result["status"] == "committed", result
    assert result["repair_rounds"] == 0
    assert len(generator.calls) == 2  # one tool batch + output_candidate
    assert result["failure_matrix"][0]["failure_type"] in {"A", "B"}
    assert result["failure_matrix"][0]["regenerate_geometry"] is False


# 10. D-type trusted geometry failure triggers a bounded targeted repair.
def test_r03_geometry_failure_triggers_repair(tmp_path) -> None:
    project, _, orchestrator = a5_setup(tmp_path)
    result = orchestrator.run(
        a5_request(project),
        Scripted(_generate(6) + _generate(5)),
        Scripted(_accept(5) + _accept(5)),
    )
    assert result["status"] == "committed", result
    assert result["repair_rounds"] == 1
    assert result["failure_matrix"][0]["failure_type"] == "D"
    assert result["failure_matrix"][0]["routing"] == "targeted_geometry_repair"


# 11. The trusted candidate keeps its revision and hash during A-type retry.
def test_r03_candidate_hash_survives_protocol_retry(tmp_path) -> None:
    project, _, orchestrator = a5_setup(tmp_path)
    result = orchestrator.run(
        a5_request(project),
        Scripted(_generate(5)),
        Scripted([_bad_plan(), {"action": "finish"}] + _accept(5)),
    )
    assert result["status"] == "committed", result
    failure = result["failure_matrix"][0]
    assert failure["geometry_hash"] == result["transaction"]["geometry_hash"]
    assert failure["candidate_revision"] == 1


# 12. Initial generation cannot consume the repair/re-verification reserve.
def test_r04_initial_generation_cannot_eat_repair_reserve() -> None:
    ledger = SharedBudgetLedger(BudgetLimits(
        max_model_requests=20,
        max_initial_generation_requests=8,
        max_initial_verification_requests=8,
        max_repair_requests=4,
        max_input_tokens=100000,
        max_output_tokens=100000,
        max_total_tokens=200000,
        max_cost_usd=10.0,
    ))
    admitted = 0
    for _ in range(8):
        reservation, admission = ledger.admit_request(
            role="generator", input_tokens=100, output_tokens=50,
            cost_usd=0.001, stage="initial_generation",
        )
        assert reservation is not None, admission
        ledger.record_send_attempt(reservation)
        admitted += 1
    assert admitted == 8
    reservation, admission = ledger.admit_request(
        role="generator", input_tokens=100, output_tokens=50,
        cost_usd=0.001, stage="initial_generation",
    )
    assert reservation is None
    assert admission["boundary"] == "stage:initial_generation"
    reservation, admission = ledger.admit_request(
        role="verifier", input_tokens=100, output_tokens=50,
        cost_usd=0.001, stage="initial_verification",
    )
    assert reservation is not None, admission
    assert ledger.snapshot()["stage_limits"] == {
        "initial_generation": 8, "initial_verification": 8, "repair": 4,
    }


# 13. Agent rounds are not the same counter as real provider sends.
def test_r04_agent_rounds_and_sends_are_distinct() -> None:
    ledger = SharedBudgetLedger(BudgetLimits())
    ledger.record_generation({"model_requests": 2, "usage_accounted": False})
    snapshot = ledger.snapshot()
    assert snapshot["agent_rounds"] == 1
    assert snapshot["generation_requests"] == 1
    assert snapshot["model_send_attempts"] == 2
    assert snapshot["generator_requests"] == 0
    assert snapshot["initial_generation_requests"] == 0


# 14. A multi-object candidate gets explicit cardinality and extra-object checks.
def test_r05_multi_object_verdict_is_explicit() -> None:
    runner = _load_l0_runner()
    line = {"type": "line", "start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}}
    verdict = runner._external_verdict(
        {"geometries": [dict(line), dict(line), dict(line)]},
        "draft_geometry",
    )
    assert verdict["schema"] == "cad.l0-independent-math-evaluation.v2"
    assert verdict["checks"]["object_cardinality"]["status"] == "failed"
    assert verdict["checks"]["object_cardinality"]["actual"] == 3
    assert verdict["checks"]["extra_object_2"]["status"] == "failed"
    assert verdict["checks"]["extra_object_3"]["status"] == "failed"
    assert verdict["dimensions"]["scene_overall"] == "failed"
    assert verdict["verified"] is False

    zero = runner._external_verdict({"geometries": []}, "draft_geometry")
    assert zero["checks"]["object_cardinality"]["actual"] == 0
    assert zero["checks"]["object_cardinality"]["detail"] == "zero_objects"
    assert zero["verified"] is False

    wrong_endpoint = dict(line, end={"x": 100, "y": 10})
    endpoint = runner._external_verdict(
        {"geometries": [wrong_endpoint]}, "draft_geometry"
    )
    assert endpoint["checks"]["entity_1.end_y"]["status"] == "failed"
    assert endpoint["checks"]["single_entity_geometry"]["status"] == "failed"

    wrong_type = {"type": "circle", "start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}}
    typed = runner._external_verdict({"geometries": [wrong_type]}, "draft_geometry")
    assert typed["checks"]["entity_1.type"]["status"] == "failed"


# 15. Evidence/version/transaction gates remain authoritative after commit.
def test_r05_submission_and_readback_gates(tmp_path) -> None:
    runner = _load_l0_runner()
    line = {"type": "line", "start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}}
    unsubmitted = runner._external_verdict(
        {"geometries": [line]},
        "committed_readback",
        {"formal_submission": False, "transaction": {}, "readback": None},
    )
    assert unsubmitted["checks"]["single_entity_geometry"]["status"] == "verified"
    assert unsubmitted["checks"]["submission"]["status"] == "not_submitted"
    assert unsubmitted["checks"]["readback_consistency"]["status"] == "not_applicable"
    assert unsubmitted["verified"] is False

    committed = runner._external_verdict(
        {"geometries": [line]},
        "committed_readback",
        {
            "formal_submission": True,
            "transaction": {"ok": True, "geometry_hash": "abc"},
            "readback": {"ok": True, "geometry_hash": "abc"},
        },
    )
    assert committed["checks"]["submission"]["status"] == "verified"
    assert committed["checks"]["readback_consistency"]["status"] == "verified"
    assert committed["verified"] is True

    mismatch = runner._external_verdict(
        {"geometries": [line]},
        "committed_readback",
        {
            "formal_submission": True,
            "transaction": {"ok": True, "geometry_hash": "abc"},
            "readback": {"ok": True, "geometry_hash": "def"},
        },
    )
    assert mismatch["checks"]["readback_consistency"]["status"] == "failed"
    assert mismatch["verified"] is False


def _bad_plan() -> dict:
    return {
        "action": "acceptance_plan",
        "obligations": [{
            "requirement_id": "r1", "source": "user", "source_text": "不存在的原文",
            "property": "radius_mm", "expected_value": 5, "unit": "mm",
            "tolerance": 0.001, "object_ids": ["1"],
        }],
    }


def _load_l0_runner():
    path = (
        Path(__file__).resolve().parents[2]
        / "evaluations"
        / "SCHEME_A_LIVE_PILOT_00"
        / "run_l0_live_04.py"
    )
    spec = importlib.util.spec_from_file_location("l0_live_runner_reliability", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module
