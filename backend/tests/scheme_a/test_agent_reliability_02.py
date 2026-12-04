"""AGENT-RELIABILITY-02 counterexamples for the final L0-05 close-out.

These are public development fixtures.  They exercise the general mechanisms
only: no case-specific generator, no natural-language table, no network.
"""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.scheme_a.a4_verifier import IndependentAcceptanceVerifier
from app.scheme_a.a5_budget import BudgetLimits, SharedBudgetLedger
from app.scheme_a.a5_orchestrator import DualAgentBudget
from app.scheme_a.failure_routing import classify_acceptance_failure
from app.scheme_a.task_state import TaskStateLedger
from tests.scheme_a.test_a4_verifier import (
    _candidate_with,
    _measure,
    _obligation,
    _review,
    _run,
    _setup as a4_setup,
)
from tests.scheme_a.test_a5_orchestrator import (
    Scripted as A5Scripted,
    _accept,
    _generate,
    _request as a5_request,
    _setup as a5_setup,
)


@dataclass
class _Obj:
    object_id: str
    object_type: str = "geometry"
    geometry_type: str = "circle"
    logical_object_id: str | None = None
    metadata: dict | None = None
    native_geometry_ids: list | None = None


class _Scene:
    def __init__(self, objects):
        self.objects = list(objects)


class _Workspace:
    def __init__(self, geometries):
        self.geometries = [dict(item) for item in geometries]


def _circle(object_id: str) -> dict:
    return {
        "id": object_id,
        "type": "circle",
        "center": {"x": 0.0, "y": 0.0},
        "radius_mm": 5.0,
    }


# 1. A horizontal and a vertical line are two legal tasks, never one task.
def test_counterexample_horizontal_and_vertical_are_distinct() -> None:
    ledger = TaskStateLedger("创建一条水平线和一条竖直线")
    horizontal = ledger.register_contract({
        "task_id": "h", "operation": "create", "source_text": "水平线",
        "quantity": 1, "scope": "objects",
    })
    vertical = ledger.register_contract({
        "task_id": "v", "operation": "create", "source_text": "竖直线",
        "quantity": 1, "scope": "objects",
    })
    assert horizontal.task_id != vertical.task_id
    assert horizontal.text_span != vertical.text_span


# 2. Existing two circles plus one new circle: only the declared one is counted.
def test_counterexample_existing_two_plus_one_circle() -> None:
    scene = _Scene([_Obj("1"), _Obj("2")])
    workspace = _Workspace([_circle("1"), _circle("2")])
    ledger = TaskStateLedger("再添加一个圆，半径五毫米")
    ledger.set_base_scene(scene)
    ledger.register_contract({
        "task_id": "add-one", "operation": "create",
        "source_text": "一个圆", "quantity": 1, "scope": "objects",
    })
    scene.objects.append(_Obj("3"))
    workspace.geometries.append(_circle("3"))
    ledger.record(
        tool_id="construct.circle",
        arguments={"center": {"x": 0, "y": 0}, "radius_mm": 5},
        task_id="add-one",
        result={"result": {"geometry_id": "3"}},
        scene=scene,
        workspace=workspace,
    )
    assert ledger.consistency_issues(scene, workspace) == []


# 3. Two circles and one line are all legal, coexisting objects.
def test_counterexample_two_circles_and_one_line() -> None:
    scene = _Scene([])
    workspace = _Workspace([])
    ledger = TaskStateLedger("画两个圆和一条直线")
    ledger.set_base_scene(scene)
    ledger.register_contract({
        "task_id": "circles", "operation": "create", "source_text": "两个圆",
        "quantity": 2, "scope": "objects",
    })
    ledger.register_contract({
        "task_id": "line", "operation": "create", "source_text": "一条直线",
        "quantity": 1, "scope": "objects",
    })
    for object_id, geometry in (
        ("1", _circle("1")),
        ("2", _circle("2")),
        ("3", {"id": "3", "type": "line", "start": {"x": 0, "y": 0},
               "end": {"x": 100, "y": 0}}),
    ):
        scene.objects.append(_Obj(object_id, geometry_type=geometry["type"]))
        workspace.geometries.append(geometry)
    ledger.record(
        tool_id="construct.circle", arguments={"center": {"x": 0, "y": 0}, "radius_mm": 5},
        task_id="circles", result={"result": {"geometry_ids": ["1", "2"]}},
        scene=scene, workspace=workspace,
    )
    ledger.record(
        tool_id="construct.line", arguments={"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}},
        task_id="line", result={"result": {"geometry_id": "3"}},
        scene=scene, workspace=workspace,
    )
    assert ledger.consistency_issues(scene, workspace) == []
    assert len(scene.objects) == 3


# 4. "Do not copy" carries no copy operation; an unrelated call is not merged.
def test_counterexample_do_not_copy_does_not_change_identity() -> None:
    ledger = TaskStateLedger("画一个圆，不要复制")
    contract = ledger.register_contract({
        "task_id": "one", "operation": "create", "source_text": "一个圆",
        "quantity": 1, "scope": "objects",
    })
    assert contract.source_text == "一个圆"
    assert contract.task_id == "one"


# 5. Legal coincident objects are preserved; a signature is only a hint.
def test_counterexample_legal_coincident_objects_are_not_merged() -> None:
    scene = _Scene([])
    workspace = _Workspace([])
    ledger = TaskStateLedger("画两个完全重合的圆")
    ledger.set_base_scene(scene)
    for task_id in ("coincident-a", "coincident-b"):
        ledger.register_contract({
            "task_id": task_id, "operation": "create", "source_text": "两个完全重合的圆",
            "quantity": 1, "scope": "objects",
        })
    args = {"center": {"x": 0, "y": 0}, "radius_mm": 5}
    assert ledger.check_duplicate(
        tool_id="construct.circle", arguments=args, task_id="coincident-b",
        scene=scene, workspace=workspace,
    ) is None
    for index, task_id in enumerate(("coincident-a", "coincident-b"), start=1):
        if task_id == "coincident-b":
            assert ledger.check_duplicate(
                tool_id="construct.circle", arguments=args, task_id="coincident-b",
                scene=scene, workspace=workspace,
            ) is None
        scene.objects.append(_Obj(str(index)))
        workspace.geometries.append(_circle(str(index)))
        ledger.record(
            tool_id="construct.circle", arguments=args, task_id=task_id,
            result={"result": {"geometry_id": str(index)}},
            scene=scene, workspace=workspace,
        )
    assert len(scene.objects) == 2
    assert ledger.signature_hints
    assert all(item["diagnostic"] == "POSSIBLE_DUPLICATE_SIGNATURE" for item in ledger.signature_hints)


# 6. Different task identities with identical geometry stay separate.
def test_counterexample_same_geometry_different_identity() -> None:
    scene = _Scene([])
    workspace = _Workspace([])
    ledger = TaskStateLedger("画两个半径五毫米的圆，圆心都在原点")
    ledger.set_base_scene(scene)
    for task_id in ("t-a", "t-b"):
        ledger.register_contract({
            "task_id": task_id, "operation": "create", "source_text": "半径五毫米的圆",
            "quantity": 1, "scope": "objects",
        })
    args = {"center": {"x": 0, "y": 0}, "radius_mm": 5}
    scene.objects.append(_Obj("1"))
    workspace.geometries.append(_circle("1"))
    ledger.record(
        tool_id="construct.circle", arguments=args, task_id="t-a",
        result={"result": {"geometry_id": "1"}}, scene=scene, workspace=workspace,
    )
    assert ledger.check_duplicate(
        tool_id="construct.circle", arguments=args, task_id="t-b",
        scene=scene, workspace=workspace,
    ) is None


# 7. A repeated logical operation is idempotent and adds no object.
def test_counterexample_repeated_logical_operation_adds_nothing() -> None:
    scene = _Scene([])
    workspace = _Workspace([])
    ledger = TaskStateLedger("画一个半径五毫米的圆")
    ledger.set_base_scene(scene)
    ledger.register_contract({
        "task_id": "same", "operation": "create", "source_text": "半径五毫米的圆",
        "quantity": 1, "scope": "objects",
    })
    args = {"center": {"x": 0, "y": 0}, "radius_mm": 5}
    scene.objects.append(_Obj("1"))
    workspace.geometries.append(_circle("1"))
    ledger.record(
        tool_id="construct.circle", arguments=args, task_id="same",
        result={"result": {"geometry_id": "1"}}, scene=scene, workspace=workspace,
    )
    duplicate = ledger.check_duplicate(
        tool_id="construct.circle", arguments=args, task_id="same",
        scene=scene, workspace=workspace,
    )
    assert duplicate["status"] == "duplicate_detected"
    assert duplicate["existing_object_ids"] == ["1"]
    assert len(scene.objects) == 1


# 8. Same identity with conflicting parameters is diagnosed, not executed.
def test_counterexample_identity_conflict_is_diagnosed() -> None:
    scene = _Scene([])
    workspace = _Workspace([])
    ledger = TaskStateLedger("画一个半径五毫米的圆")
    ledger.set_base_scene(scene)
    ledger.register_contract({
        "task_id": "same", "operation": "create", "source_text": "半径五毫米的圆",
        "quantity": 1, "scope": "objects",
    })
    scene.objects.append(_Obj("1"))
    workspace.geometries.append(_circle("1"))
    ledger.record(
        tool_id="construct.circle",
        arguments={"center": {"x": 0, "y": 0}, "radius_mm": 5},
        task_id="same", result={"result": {"geometry_id": "1"}},
        scene=scene, workspace=workspace,
    )
    conflict = ledger.check_duplicate(
        tool_id="construct.circle",
        arguments={"center": {"x": 0, "y": 0}, "radius_mm": 9},
        task_id="same", scene=scene, workspace=workspace,
    )
    assert conflict["error_code"] == "TASK_IDENTITY_CONFLICT"
    assert conflict["executed"] is False


# 9. Deleting or changing a produced object invalidates the old completion.
def test_counterexample_stale_object_is_not_replayed() -> None:
    scene = _Scene([])
    workspace = _Workspace([])
    ledger = TaskStateLedger("画一个半径五毫米的圆，然后删除它")
    ledger.set_base_scene(scene)
    ledger.register_contract({
        "task_id": "make", "operation": "create", "source_text": "半径五毫米的圆",
        "quantity": 1, "scope": "objects",
    })
    scene.objects.append(_Obj("1"))
    workspace.geometries.append(_circle("1"))
    args = {"center": {"x": 0, "y": 0}, "radius_mm": 5}
    ledger.record(
        tool_id="construct.circle", arguments=args, task_id="make",
        result={"result": {"geometry_id": "1"}}, scene=scene, workspace=workspace,
    )
    scene.objects.clear()
    workspace.geometries.clear()
    assert ledger.check_duplicate(
        tool_id="construct.circle", arguments=args, task_id="make",
        scene=scene, workspace=workspace,
    ) is None
    assert any(item["diagnostic"] == "STALE_OPERATION_RECORD" for item in ledger.diagnostics)


# 10. Duplicate source quotes require an explicit occurrence.
def test_counterexample_ambiguous_source_occurrence() -> None:
    ledger = TaskStateLedger("半径五毫米；再画一个圆，半径五毫米")
    with pytest.raises(ValueError) as error:
        ledger.register_contract({
            "task_id": "ambiguous", "operation": "create",
            "source_text": "半径五毫米", "quantity": 1, "scope": "objects",
        })
    assert "SOURCE_AMBIGUOUS" in str(error.value)
    second = ledger.register_contract({
        "task_id": "second", "operation": "create",
        "source_text": "半径五毫米", "source_occurrence": 1,
        "quantity": 1, "scope": "objects",
    })
    text = ledger.user_text
    assert second.text_span == [text.rindex("半径五毫米"), text.rindex("半径五毫米") + 5]


# 11. Native acceptance-plan interface disambiguates a repeated quote.
def test_counterexample_native_plan_source_occurrence(tmp_path) -> None:
    project, platform, service = a4_setup(tmp_path)
    text = "第一个半径五毫米；第二个圆，半径五毫米"
    generated = _candidate_with(
        project, platform, service,
        [
            {"action": "tool_calls", "calls": [{
                "tool_id": "construct.circle",
                "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5},
            }]},
            {"action": "output_candidate"},
        ],
        text,
    )
    obligation = _obligation("r2", "半径五毫米", "radius_mm", 5.0)
    obligation["source_occurrence"] = 1
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [obligation],
        [_measure("r2", "measure.radius", {"object_id": "1"})],
        text=text,
        review=_review([obligation]),
    )
    requirement = result["requirements"][0]
    second = text.rindex("半径五毫米")
    assert requirement["source_span"] == {"start": second, "end": second + 5}
    assert requirement["source_binding"]["model_span_used"] is False


# 12. A rejected new plan cannot overwrite the last accepted source binding.
def test_counterexample_rejected_plan_preserves_bindings(tmp_path) -> None:
    from types import SimpleNamespace

    project, platform, _ = a4_setup(tmp_path)
    scene = platform.scene_service.context_from_bundle(
        project_id=project["id"],
        version_id="v1",
        geometries=[{"id": "1", "type": "circle",
                     "center": {"x": 0, "y": 0}, "radius_mm": 5.0}],
        candidate_revision=1,
    )
    text = "画一个半径五毫米的圆"
    good = _obligation("r1", "半径五毫米", "radius_mm", 5.0)
    bad = _obligation("r1", "不存在的原文", "radius_mm", 5.0)
    state = {
        "source_bindings": {},
        "tolerance_ambiguities": [],
        "authoritative_history": [],
    }
    verifier = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=None
    )
    request = SimpleNamespace(user_text=text, history_requirements=())
    first_plan, first_unsupported, _ = verifier._build_plan(
        request, scene, {"obligations": [good]}, state,
    )
    assert first_plan is not None
    assert first_unsupported == []
    preserved = dict(state["source_bindings"])
    assert preserved["r1"]["text_span"] == [text.index("半径五毫米"), text.index("半径五毫米") + 5]

    rejected_plan, rejected_unsupported, diagnostics = verifier._build_plan(
        request, scene, {"obligations": [bad]}, state,
    )
    assert rejected_plan is None
    assert rejected_unsupported
    assert diagnostics
    assert state["source_bindings"] == preserved


# 13. D needs candidate-bound evidence; free text and bare values do not count.
def test_counterexample_failure_routing_evidence_gate() -> None:
    base = {
        "status": "failed",
        "candidate_revision": 3,
        "geometry_hash": "hash-3",
        "failed_obligations": [{"requirement_id": "r1", "actual_value": 6.0}],
        "coverage_status": "complete",
    }
    no_evidence = classify_acceptance_failure(
        {**base, "diagnostics": ["PROTECTED object changed"]},
    )
    assert no_evidence["failure_type"] == "C"
    assert no_evidence["regenerate_geometry"] is False

    wrong_revision = classify_acceptance_failure({
        **base,
        "failure_evidence": [{
            "kind": "measurement", "candidate_revision": 2,
            "geometry_hash": "hash-3", "evidence_id": "e1", "actual_value": 6.0,
        }],
    })
    assert wrong_revision["failure_type"] == "C"

    trusted = classify_acceptance_failure({
        **base,
        "failure_evidence": [{
            "kind": "measurement", "candidate_revision": 3,
            "geometry_hash": "hash-3", "evidence_id": "e1", "actual_value": 6.0,
        }],
    })
    assert trusted["failure_type"] == "D"
    assert trusted["regenerate_geometry"] is True


# 14. Plan rejection is protocol A, not unsupported F; coverage is B; budget G.
def test_counterexample_failure_classes_are_not_collapsed() -> None:
    plan = classify_acceptance_failure({
        "status": "plan_rejected",
        "unsupported_obligations": [{
            "requirement_id": "r1", "error_code": "SOURCE_NOT_AUTHORITATIVE",
        }],
        "diagnostics": ["SOURCE_NOT_AUTHORITATIVE: fabricated quote"],
    })
    assert plan["failure_type"] == "A"
    coverage = classify_acceptance_failure({
        "status": "failed", "coverage_status": "partial", "failed_obligations": [],
    })
    assert coverage["failure_type"] == "B"
    budget = classify_acceptance_failure({"status": "budget_exhausted"})
    assert budget["failure_type"] == "G"


# 15. The ninth initial generation request is blocked by stage capacity.
def test_counterexample_ninth_initial_generation_is_blocked() -> None:
    ledger = SharedBudgetLedger(BudgetLimits())
    for _ in range(8):
        reservation, admission = ledger.admit_request(
            role="generator", input_tokens=100, output_tokens=50,
            cost_usd=0.001, stage="initial_generation",
        )
        assert reservation is not None, admission
        ledger.record_send_attempt(reservation)
    ninth, admission = ledger.admit_request(
        role="generator", input_tokens=100, output_tokens=50,
        cost_usd=0.001, stage="initial_generation",
    )
    assert ninth is None
    assert admission["boundary"] == "stage:initial_generation"
    assert admission["stage_remaining"] == 0


# 16. The global 20-request boundary remains hard when stages are wide open.
def test_counterexample_global_twenty_request_boundary() -> None:
    ledger = SharedBudgetLedger(BudgetLimits(
        max_model_requests=20,
        max_initial_generation_requests=20,
        max_initial_verification_requests=20,
    ))
    for index in range(20):
        reservation, admission = ledger.admit_request(
            role="generator", input_tokens=10, output_tokens=10,
            cost_usd=0.0001,
        )
        assert reservation is not None, (index, admission)
        ledger.record_send_attempt(reservation)
    blocked, admission = ledger.admit_request(
        role="generator", input_tokens=10, output_tokens=10,
        cost_usd=0.0001,
    )
    assert blocked is None
    assert admission["boundary"] == "request_limit"


# 17. Controlled transfer moves only unused initial capacity, never repair reserve.
def test_counterexample_stage_transfer_is_controlled() -> None:
    ledger = SharedBudgetLedger(BudgetLimits())
    ledger.transfer_stage_capacity(
        "initial_generation", "initial_verification", 2,
        reason="generation converged early; give the verifier room",
    )
    assert ledger.stage_limit("initial_generation") == 6
    assert ledger.stage_limit("initial_verification") == 10
    with pytest.raises(ValueError):
        ledger.transfer_stage_capacity("repair_generation", "initial_generation", 1, reason="illegal")
    with pytest.raises(ValueError):
        ledger.transfer_stage_capacity("initial_generation", "initial_verification", 7, reason="over")


# 18. A D repair with insufficient repair/verification capacity stops before redraw.
def test_counterexample_repair_capacity_shortage_stops_before_redraw(tmp_path) -> None:
    project, _, orchestrator = a5_setup(tmp_path)
    generator = A5Scripted(_generate(6))
    result = orchestrator.run(
        a5_request(project, budget=DualAgentBudget(max_repair_requests=1)),
        generator,
        A5Scripted(_accept(5)),
    )
    assert result["status"] == "budget_exhausted", result
    assert len(generator.calls) == 2  # one tool batch + one output_candidate only
    assert result["formal_submission"] is False


# 19. The live ledger enforces the same stage quota before a real send.
def test_counterexample_live_ledger_stage_quota_before_send(tmp_path) -> None:
    from app.scheme_a.live_provider import (
        LivePilotPolicy,
        LiveSendBlocked,
        LiveUsageLedger,
    )

    pin = "a" * 64
    policy = LivePilotPolicy(
        send_enabled=True,
        run_id="run-05",
        model="deepseek-flash",
        code_version="code-sha256:" + pin,
        prompt_sha256_by_case={"L0-01": pin},
        generator_prompt_sha256=pin,
        verifier_prompt_sha256=pin,
        tools_sha256_by_role={"generator": pin, "verifier": pin},
        message_builder_version="scheme-a-live-message-builder.v1",
        case_ids=frozenset({"L0-01"}),
        request_limit=20,
        input_tokens=300000,
        output_tokens=40000,
        max_total_tokens=340000,
        max_repairs=2,
        cost_usd=0.30,
        wall_seconds=300,
        input_usd_per_mtok=0.30,
        output_usd_per_mtok=1.20,
        initial_generation_requests=8,
        initial_verification_requests=8,
        repair_requests=4,
        max_output_tokens_per_request=2000,
    )
    ledger = LiveUsageLedger(policy, tmp_path / "ledger.jsonl")
    for index in range(8):
        ledger.start_request(
            agent_role="generator",
            case_id="L0-01",
            context_id=f"generation:L0-01:turn-{index + 1}",
            run_id="run-05",
            model="deepseek-flash",
            code_version=policy.code_version,
            case_sha256=pin,
            system_prompt_sha256=pin,
            payload_sha256=pin,
            tools_sha256=pin,
            turn=index + 1,
            prior_source="user_or_system" if index == 0 else "trusted_tool_observation",
            message_builder_version="scheme-a-live-message-builder.v1",
            input_upper_bound=100,
            max_output_tokens=50,
            stage="initial_generation",
        )
    with pytest.raises(LiveSendBlocked) as error:
        ledger.start_request(
            agent_role="generator",
            case_id="L0-01",
            context_id="generation:L0-01:turn-9",
            run_id="run-05",
            model="deepseek-flash",
            code_version=policy.code_version,
            case_sha256=pin,
            system_prompt_sha256=pin,
            payload_sha256=pin,
            tools_sha256=pin,
            turn=9,
            prior_source="trusted_tool_observation",
            message_builder_version="scheme-a-live-message-builder.v1",
            input_upper_bound=100,
            max_output_tokens=50,
            stage="initial_generation",
        )
    assert error.value.reason == "stage_quota_exhausted"
    assert ledger.snapshot()["totals"]["requests"] == 8
