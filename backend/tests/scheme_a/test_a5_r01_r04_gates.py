"""A5-R01..R04 targeted counterexamples (offline, no model or network)."""
from __future__ import annotations

import copy

from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest
from app.scheme_a.a5_budget import BudgetLimits, SharedBudgetLedger
from app.scheme_a.a5_obligations import ObligationLedger
from app.scheme_a.a5_orchestrator import DualAgentBudget, DualAgentOrchestrator, DualAgentRequest
from app.scheme_a.tools import CadToolPlatform
from tests.scheme_a.helpers import new_project, new_store
from tests.scheme_a.test_a5_orchestrator import Scripted, _accept, _generate


def _setup(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    return project, platform, DualAgentOrchestrator(platform=platform)


def _request(project, **overrides):
    data = {
        "project_id": project["id"],
        "user_text": "画一个半径五毫米的圆",
        "authorized_project_ids": frozenset({project["id"]}),
        "budget": DualAgentBudget(),
    }
    data.update(overrides)
    return DualAgentRequest(**data)


def _three_circles(radii):
    return [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {
                "center": {"x": index * 20, "y": 0}, "radius_mm": radius,
            }}
            for index, radius in enumerate(radii)
        ]},
        {"action": "output_candidate"},
    ]


def _gen_budget(**overrides):
    data = dict(
        max_model_requests=8, max_tool_calls=20, max_candidate_operations=20,
        max_input_tokens=200000, max_output_tokens=200000,
        max_total_tokens=400000, max_cost_usd=1.0, max_elapsed_seconds=20.0,
    )
    data.update(overrides)
    return GenerationBudget(**data)


# R01: a multi-entity repair resumes the trusted snapshot; unrelated entities
# are neither reconstructed nor given new identities.
def test_a5_r01_resume_preserves_unrelated_candidate_entities(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    first = orchestrator.generator.generate(
        GenerationRequest(
            project_id=project["id"], user_text="画三个圆",
            authorized_project_ids=frozenset({project["id"]}),
            budget=_gen_budget(),
        ),
        Scripted(_three_circles((5, 6, 5))),
    )
    assert first["status"] == "completed", first
    prior = orchestrator.candidate_registry.read(
        first["candidate_handoff"]["reference"],
    ).commit_workspace()
    prior_ids = [item["object_id"] for item in prior.logical_objects]
    prior_geometry_hash = prior.scene().geometry_hash

    second = orchestrator.generator.generate(
        GenerationRequest(
            project_id=project["id"], user_text="画三个圆",
            authorized_project_ids=frozenset({project["id"]}),
            budget=_gen_budget(),
            repair_strategy="repair_existing_candidate",
            resume_workspace=prior,
            prior_candidate_ref=first["candidate_handoff"]["reference"],
            prior_candidate_id=prior.candidate_id,
            prior_candidate_revision=prior.revision,
        ),
        Scripted([
            {"action": "tool_calls", "calls": [{
                "tool_id": "edit.translate",
                "arguments": {"geometry_ids": [2], "dx_mm": 1, "dy_mm": 0},
            }]},
            {"action": "output_candidate"},
        ]),
    )
    assert second["status"] == "completed", second
    artifact = second["candidate_artifact"]
    assert [item["object_id"] for item in artifact["logical_objects"]] == prior_ids
    assert artifact["candidate_revision"] >= prior.revision + 1
    assert artifact["candidate_id"] != prior.candidate_id
    lifecycle = second["candidate_lifecycle"]
    assert lifecycle["strategy"] == "repair_existing_candidate"
    assert lifecycle["source_candidate_preserved"] is True
    assert lifecycle["candidate_origin"] == "repair_existing_candidate"
    assert prior_geometry_hash  # the source snapshot stays a formal, hashable base
    operations = artifact["operations"]
    assert [op.get("tool_id") for op in operations].count("construct.circle") == 3
    assert [op.get("tool_id") for op in operations].count("edit.translate") == 1
    assert any(op.get("prior_candidate_id") for op in operations)
    assert [op["operation_id"] for op in operations[:3]] == [
        item["operation_id"] for item in prior.operations
    ]


# R01: an explicit regeneration is recorded as regeneration, not local repair.
def test_a5_r01_explicit_regeneration_is_recorded(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    first = orchestrator.generator.generate(
        GenerationRequest(
            project_id=project["id"], user_text="画三个圆",
            authorized_project_ids=frozenset({project["id"]}),
            budget=_gen_budget(),
        ),
        Scripted(_three_circles((5, 5, 5))),
    )
    prior = orchestrator.candidate_registry.read(
        first["candidate_handoff"]["reference"],
    ).commit_workspace()
    second = orchestrator.generator.generate(
        GenerationRequest(
            project_id=project["id"], user_text="画三个圆",
            authorized_project_ids=frozenset({project["id"]}),
            budget=_gen_budget(),
            repair_strategy="repair_existing_candidate",
            resume_workspace=prior,
            prior_candidate_ref=first["candidate_handoff"]["reference"],
            prior_candidate_revision=prior.revision,
        ),
        Scripted([
            {"action": "regenerate_candidate", "reason": "constraint conflict"},
            *_three_circles((5, 5, 5)),
        ]),
    )
    lifecycle = second["candidate_lifecycle"]
    assert lifecycle["strategy"] == "regenerate_candidate"
    assert lifecycle["candidate_origin"] == "regenerated"
    assert lifecycle["regeneration_count"] == 1
    assert lifecycle["regeneration_reason"] == "constraint conflict"
    assert lifecycle["source_candidate_preserved"] is False


def _req(rid, status, *, tolerance=0.001, relation="", object_id="1"):
    return {
        "requirement_id": rid, "source_kind": "user", "source_text": "半径五毫米",
        "object_ids": [object_id], "property": "radius_mm", "expected_value": 5,
        "unit": "mm", "tolerance": tolerance, "relation": relation, "status": status,
    }


def _result(*items):
    return {"requirements": list(items)}


# R02: any prior obligation, including failed/unverified/unsupported, must
# survive the repair round, and identity/tolerance cannot drift.
def test_a5_r02_all_obligation_states_survive_repair() -> None:
    ledger = ObligationLedger()
    ledger.merge(_result(
        _req("r1", "failed"),
        _req("r2", "verified"),
        _req("r3", "unsupported"),
        _req("r4", "unverified"),
    ), round_number=1)
    violations = ledger.check(_result(_req("r1", "failed"), _req("r2", "verified")))
    kinds = {item["kind"] for item in violations}
    assert "missing_obligation" in kinds
    assert {item["requirement_id"] for item in violations} == {"r3", "r4"}


def test_a5_r02_tolerance_relaxation_is_rejected() -> None:
    ledger = ObligationLedger()
    ledger.merge(_result(_req("r1", "failed", tolerance=0.001)), round_number=1)
    violations = ledger.check(_result(_req("r1", "verified", tolerance=0.2)))
    assert [item["kind"] for item in violations] == ["tolerance_relaxed"]
    assert violations[0]["requires_repair"] is True


def test_a5_r02_same_requirement_id_cannot_change_relation() -> None:
    ledger = ObligationLedger()
    ledger.merge(_result(_req("r1", "failed", relation="distance_to:2")), round_number=1)
    violations = ledger.check(_result(_req("r1", "verified", relation="tangent_to:3")))
    assert [item["kind"] for item in violations] == ["obligation_identity_changed"]


def test_a5_r02_verified_obligation_cannot_regress() -> None:
    ledger = ObligationLedger()
    ledger.merge(_result(_req("r1", "verified")), round_number=1)
    violations = ledger.check(_result(_req("r1", "failed")))
    assert [item["kind"] for item in violations] == ["verified_obligation_regressed"]


def test_a5_r02_unsupported_obligation_cannot_disappear() -> None:
    ledger = ObligationLedger()
    ledger.merge(_result(_req("r1", "unsupported")), round_number=1)
    violations = ledger.check(_result())
    assert [item["kind"] for item in violations] == ["missing_obligation"]


# R03: the shared ledger has one balance, an exact boundary is not an overrun,
# and a reservation prevents an overlapping sub-agent from double-booking.
def test_a5_r03_exact_and_over_boundaries_are_distinct() -> None:
    exact = SharedBudgetLedger(limits=BudgetLimits(max_model_requests=1))
    exact.model_requests = 1
    assert exact.check()["status"] == "exact"

    over = SharedBudgetLedger(limits=BudgetLimits(max_model_requests=1))
    over.model_requests = 2
    assert over.check()["status"] == "over"
    assert over.check()["over"][0]["limit"] == "max_model_requests"


def test_a5_r03_combined_token_cap_and_reservation() -> None:
    ledger = SharedBudgetLedger(limits=BudgetLimits(
        max_input_tokens=1000, max_output_tokens=500, max_total_tokens=1000,
        max_model_requests=4,
    ))
    first, decision = ledger.admit_request(
        role="generator", input_tokens=400, output_tokens=100, cost_usd=0.0,
    )
    assert first is not None and decision["status"] in {"admitted", "ok"}
    second, _ = ledger.admit_request(
        role="verifier", input_tokens=400, output_tokens=100, cost_usd=0.0,
    )
    assert second is not None
    third, refusal = ledger.admit_request(
        role="verifier", input_tokens=50, output_tokens=50, cost_usd=0.0,
    )
    assert third is None
    assert refusal["boundary"] == "total_tokens"
    assert 400 + 400 + 50 <= 1000
    assert 100 + 100 + 50 <= 500


def test_a5_r03_rejections_and_executions_are_counted_separately() -> None:
    ledger = SharedBudgetLedger(limits=BudgetLimits())
    ledger.record_generation({
        "status": "incomplete", "model_requests": 2,
        "tool_attempts": 5, "tool_executions": 3, "tool_calls": 3,
        "candidate_operations": 1, "input_tokens": 100, "output_tokens": 50,
        "estimated_input_tokens": 100, "estimated_output_tokens": 50,
        "usage_available": False, "cost_usd": 0.0,
    })
    assert ledger.tool_attempts == 5
    assert ledger.tool_executions == 3
    assert ledger.tool_rejections == 2
    assert ledger.model_send_attempts == 2
    assert ledger.input_tokens + ledger.output_tokens == 150


# R04: a head move between check and write is rejected without a formal write.
def test_a5_r04_head_change_between_check_and_write_is_rejected(tmp_path, monkeypatch) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    original = platform.registry.invoke

    def race(tool_id, arguments, **kwargs):
        if tool_id == "transaction.persist_candidate":
            platform.store._projects[project["id"]]["selected_variant_id"] = "raced-head"
        return original(tool_id, arguments, **kwargs)

    monkeypatch.setattr(platform.registry, "invoke", race)
    result = orchestrator.run(_request(project), Scripted(_generate(5)), Scripted(_accept(5)))
    assert result["status"] == "transaction_failed", result
    assert result["formal_submission"] is False
    assert platform.store.get(project["id"])["variants"] == []
    side_effects = result["transaction"]["side_effects"]
    assert side_effects["formal_variants_written"] is False
    assert side_effects["project_modified"] is False


# R04: a write that succeeds but fails readback must disclose the side effect.
def test_a5_r04_readback_failure_does_not_hide_a_formal_write(
    tmp_path, monkeypatch
) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    monkeypatch.setattr(
        orchestrator,
        "_readback",
        lambda *args, **kwargs: {"ok": False, "reason": "injected readback mismatch"},
    )
    result = orchestrator.run(
        _request(project), Scripted(_generate(5)), Scripted(_accept(5))
    )
    assert result["status"] == "transaction_failed", result
    assert result["formal_submission"] is False
    assert result["transaction"]["formal_submission"] is False
    side_effects = result["transaction"]["side_effects"]
    assert side_effects["formal_variants_written"] is True
    assert side_effects["project_modified"] is True
    assert len(platform.store.get(project["id"])["variants"]) == 1


# R04: the empty expected object set still participates in readback equality.
def test_a5_r04_empty_expected_object_set_is_not_skipped(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    result = orchestrator.run(_request(project), Scripted(_generate(5)), Scripted(_accept(5)))
    assert result["status"] == "committed", result
    readback = orchestrator._readback(
        project["id"],
        result["transaction"]["variant_id"],
        result["transaction"]["geometry_hash"],
        expected_logical_objects=[],
    )
    assert readback["ok"] is False
    assert readback["reason"] == "persisted logical objects differ from the accepted candidate"


# R04: a persisted variant whose formal parent was lost fails readback.
def test_a5_r04_missing_parent_is_detected(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    first = orchestrator.run(_request(project), Scripted(_generate(5)), Scripted(_accept(5)))
    assert first["status"] == "committed", first
    first_variant = first["transaction"]["variant_id"]
    moved = [
        {"action": "tool_calls", "calls": [{
            "tool_id": "edit.translate",
            "arguments": {"geometry_ids": [1], "dx_mm": 10, "dy_mm": 0},
        }]},
        {"action": "output_candidate"},
    ]
    second = orchestrator.run(
        _request(project, version_id=first_variant),
        Scripted(moved), Scripted(_accept(5)),
    )
    assert second["status"] == "committed", second
    second_variant = second["transaction"]["variant_id"]
    variants = platform.store._projects[project["id"]]["variants"]
    variants[:] = [item for item in variants if item["id"] != first_variant]
    readback = orchestrator._readback(
        project["id"], second_variant, second["transaction"]["geometry_hash"], [],
    )
    assert readback["ok"] is False
    assert "parent" in readback["reason"]
