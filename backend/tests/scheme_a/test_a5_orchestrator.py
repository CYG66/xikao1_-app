"""A5 dual-agent closed-loop tests (offline, scripted models only)."""
from __future__ import annotations

import pytest

from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest
from app.scheme_a.a4_handoff import AcceptanceReferenceError
from app.scheme_a.a5_orchestrator import DualAgentBudget, DualAgentOrchestrator, DualAgentRequest
from app.scheme_a.tools import CadToolPlatform
from tests.scheme_a.helpers import new_project, new_store


class Scripted:
    provider = "scripted"
    cost_per_request = 0.0

    def __init__(self, actions):
        self.actions = list(actions)
        self.calls = []

    def respond(self, **kwargs):
        self.calls.append(kwargs)
        return self.actions.pop(0)


def _setup(tmp_path):
    store = new_store(tmp_path)
    project = new_project(store)
    platform = CadToolPlatform(store=store)
    orchestrator = DualAgentOrchestrator(platform=platform)
    return project, platform, orchestrator


def _generate(radius=5, center=None):
    return [
        {"action": "tool_calls", "calls": [{
            "tool_id": "construct.circle",
            "arguments": {"center": center or {"x": 0, "y": 0}, "radius_mm": radius},
        }]},
        {"action": "output_candidate"},
    ]


def _generate_two(radii):
    return [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": radii[0]}},
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 20, "y": 0}, "radius_mm": radii[1]}},
        ]},
        {"action": "output_candidate"},
    ]


def _accept_two(obligations):
    measurements = [
        {"requirement_id": item["requirement_id"], "tool_id": "measure.radius",
         "arguments": {"object_id": item["object_ids"][0]}}
        for item in obligations
    ]
    text = "画两个圆，半径都是五毫米"
    return [
        {"action": "acceptance_plan", "obligations": obligations},
        {"action": "measure", "measurements": measurements},
        {"action": "coverage_review", "units": [{
            "unit_id": "u1", "source": "user", "source_text": text,
            "obligation_ids": [item["requirement_id"] for item in obligations], "status": "covered",
        }], "uncovered": []},
        {"action": "finish"},
    ]


def _req_two(rid, object_id):
    return {
        "requirement_id": rid, "source": "user", "source_text": "半径都是五毫米",
        "property": "radius_mm", "expected_value": 5, "unit": "mm",
        "tolerance": 0.001, "object_ids": [object_id],
    }


def _accept(expected=5.0, text="画一个半径五毫米的圆", objects=("1",), review_uncovered=None, review_units=None):
    obligation = {
        "requirement_id": "r1", "source": "user", "source_text": text,
        "property": "radius_mm", "expected_value": expected, "unit": "mm",
        "tolerance": 0.001, "object_ids": list(objects),
    }
    units = review_units or [{
        "unit_id": "u1", "source": "user", "source_text": text,
        "obligation_ids": ["r1"], "status": "covered",
    }]
    return [
        {"action": "acceptance_plan", "obligations": [obligation]},
        {"action": "measure", "measurements": [{
            "requirement_id": "r1", "tool_id": "measure.radius",
            "arguments": {"object_id": "1"},
        }]},
        {"action": "coverage_review", "units": units, "uncovered": list(review_uncovered or [])},
        {"action": "finish"},
    ]


def _request(project, **overrides):
    data = {
        "project_id": project["id"],
        "user_text": "画一个半径五毫米的圆",
        "authorized_project_ids": frozenset({project["id"]}),
        "budget": DualAgentBudget(
            max_model_requests=24,
            max_generation_requests=24,
            max_verification_requests=24,
        ),
    }
    data.update(overrides)
    return DualAgentRequest(**data)


# 1. Correct first generation -> independent verification -> real commit -> readback.
def test_a5_first_generation_commits_and_reads_back(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    result = orchestrator.run(_request(project), Scripted(_generate(5)), Scripted(_accept(5)))
    assert result["status"] == "committed", result
    assert result["formal_submission"] is True
    assert result["readback"]["ok"] is True
    assert result["readback"]["geometry_hash"] == result["transaction"]["geometry_hash"]
    assert result["readback"]["logical_object_ids"] == ["obj_circle_1"]
    assert result["readback"]["acceptance_status"] == "passed"
    assert result["readback"]["logical_validation_verified"] is True
    variants = platform.store.get(project["id"])["variants"]
    assert len(variants) == 1
    assert variants[0]["id"] == result["transaction"]["variant_id"]


# 2. Initial error, first repair succeeds.
def test_a5_first_repair_succeeds(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    result = orchestrator.run(
        _request(project),
        Scripted(_generate(6) + _generate(5)),
        Scripted(_accept(5) + _accept(5)),
    )
    assert result["status"] == "committed", result
    assert result["repair_rounds"] == 1
    assert result["failures"][0]["category"] == "failed"


# 3. First repair fails, second repair succeeds.
def test_a5_second_repair_succeeds(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    result = orchestrator.run(
        _request(project),
        Scripted(_generate(6) + _generate(7) + _generate(5)),
        Scripted(_accept(5) + _accept(5) + _accept(5)),
    )
    assert result["status"] == "committed", result
    assert result["repair_rounds"] == 2
    assert len(result["attempts"]) == 3


# 4. Two repairs exhausted; nothing is committed.
def test_a5_repair_exhaustion_preserves_failure(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    result = orchestrator.run(
        _request(project),
        Scripted(_generate(6) + _generate(7) + _generate(8)),
        Scripted(_accept(5) + _accept(5) + _accept(5)),
    )
    assert result["status"] == "repair_exhausted", result
    assert result["formal_submission"] is False
    assert platform.store.get(project["id"])["variants"] == []


# 5. Preview-only never becomes a committed version.
def test_a5_preview_only_does_not_commit(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    result = orchestrator.run(
        _request(project, preview_only=True), Scripted(_generate(5)), Scripted(_accept(5))
    )
    assert result["status"] == "preview_ready", result
    assert result["formal_submission"] is False
    assert platform.store.get(project["id"])["variants"] == []


# 6. A later verification that omits a previously verified obligation is blocked.
def test_a5_verification_omission_blocks_delivery(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    text = "画两个圆，半径都是五毫米"
    first = _accept_two([_req_two("r1", "1"), _req_two("r2", "2")])
    # Second and third rounds verify only r2; r1 is silently dropped.
    omitted = _accept_two([_req_two("r2", "2")])
    result = orchestrator.run(
        _request(project, user_text=text),
        Scripted(
            _generate_two((5, 6)) + _generate_two((5, 5)) + _generate_two((5, 5))
        ),
        Scripted(first + omitted + omitted),
    )
    assert result["status"] == "repair_exhausted", result
    assert result["formal_submission"] is False
    assert any(item["category"] == "requirement_regression" for item in result["failures"])
    regression = next(item for item in result["failures"] if item["category"] == "requirement_regression")
    assert regression["feedback"]["schema"] == "cad.a5-repair-feedback.v1"
    assert regression["feedback"]["requirements"]
    assert regression["feedback"]["requirements"][0]["allowed_scope"]["must_not_modify_object_ids"] == []
    assert platform.store.get(project["id"])["variants"] == []


# 7. A physical device request cannot enter the CAD loop.
def test_a5_device_authorization_is_separate(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    result = orchestrator.run(
        _request(project, device_request=True),
        Scripted([]), Scripted([]),
    )
    assert result["status"] == "preflight_rejected"
    assert "authorization boundary" in result["reason"]


# 8. Real provider is blocked by MODEL_FROZEN.
def test_a5_real_provider_is_blocked(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)

    class Real:
        provider = "openai"

    result = orchestrator.run(_request(project), Real(), Scripted([]))
    assert result["status"] == "preflight_rejected"
    assert "MODEL_FROZEN" in result["reason"]


# 9. Global budget exhaustion is controlled, not a pass.
def test_a5_global_budget_exhaustion_is_controlled(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    result = orchestrator.run(
        _request(project, budget=DualAgentBudget(max_tool_calls=1)),
        Scripted(_generate(5)), Scripted(_accept(5)),
    )
    assert result["status"] == "budget_exhausted", result
    assert result["formal_submission"] is False
    assert platform.store.get(project["id"])["variants"] == []

# 5. Repairing one property must not silently break a previously verified one.
def test_a5_repair_regression_blocks_until_all_obligations_reverified(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    text = "画两个圆，半径都是五毫米"
    both = _accept_two([_req_two("r1", "1"), _req_two("r2", "2")])
    result = orchestrator.run(
        _request(project, user_text=text),
        Scripted(
            _generate_two((5, 6)) + _generate_two((7, 5)) + _generate_two((5, 5))
        ),
        Scripted(both + both + both),
    )
    assert result["status"] == "committed", result
    assert any(item["category"] == "failed" for item in result["failures"])
    assert result["attempts"][1]["verification"]["status"] == "failed"


# 7. Generator claims candidate completion while the geometry is still wrong.
def test_a5_generator_completion_claim_does_not_override_math(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    result = orchestrator.run(
        _request(project),
        Scripted(_generate(6) + _generate(7) + _generate(8)),
        Scripted(_accept(5) + _accept(5) + _accept(5)),
    )
    assert result["status"] == "repair_exhausted", result
    first_generation = result["attempts"][0]["generation"]
    assert first_generation["status"] == "completed"
    assert first_generation["candidate_ready"] is True
    assert result["formal_submission"] is False


# 8. A made-up acceptance reference is not authority.
def test_a5_forged_acceptance_reference_is_rejected(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    with pytest.raises(AcceptanceReferenceError):
        orchestrator.acceptance_registry.require_complete(
            "accref:forged",
            project_id=project["id"],
            expected_request="画一个半径五毫米的圆",
            expected_history=None,
            expected_selected=(),
            expected_base_version_id=None,
            candidate_registry=orchestrator.candidate_registry,
        )


# 11. Editing must protect non-target objects; a changed protected object is blocked.
def test_a5_protected_object_change_is_rejected(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    first = orchestrator.run(_request(project), Scripted(_generate(5)), Scripted(_accept(5)))
    assert first["status"] == "committed", first
    variant = platform.store.get(project["id"])["variants"][0]
    protected_id = (
        variant["logical_objects"][0].get("logical_id")
        or variant["logical_objects"][0].get("id")
        or platform.scene_service.get_scene(project["id"]).logical_object_ids[0]
    )
    assert protected_id
    moved = [
        {"action": "tool_calls", "calls": [{
            "tool_id": "edit.translate",
            "arguments": {"geometry_ids": [1], "dx_mm": 10, "dy_mm": 0},
        }]},
        {"action": "output_candidate"},
    ]
    result = orchestrator.run(
        _request(
            project,
            version_id=first["transaction"]["variant_id"],
            protected_object_ids=(protected_id,),
        ),
        Scripted(moved + moved + moved),
        Scripted(_accept(5) + _accept(5) + _accept(5)),
    )
    assert result["status"] == "repair_exhausted", result
    assert any(item["category"] == "failed" for item in result["failures"])
    assert len(platform.store.get(project["id"])["variants"]) == 1


# 12. A committed version can be edited again in a second natural-language turn.
def test_a5_second_edit_after_commit_readback(tmp_path) -> None:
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
        Scripted(moved),
        Scripted(_accept(5)),
    )
    assert second["status"] == "committed", second
    variants = platform.store.get(project["id"])["variants"]
    assert len(variants) == 2
    assert variants[-1]["parent_version_id"] == first_variant


# 15b. A stale candidate based on an older parent cannot overwrite the new head.
def test_a5_stale_parent_cannot_overwrite_new_head(tmp_path) -> None:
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
        Scripted(moved),
        Scripted(_accept(5)),
    )
    assert second["status"] == "committed", second
    # A third turn still bound to the first version is now stale.
    stale = orchestrator.run(
        _request(project, version_id=first_variant),
        Scripted(moved),
        Scripted(_accept(5)),
    )
    assert stale["status"] == "transaction_failed", stale
    assert "parent version moved" in stale["reason"]
    assert len(platform.store.get(project["id"])["variants"]) == 2


# 14. An unsupported property cannot be dropped to manufacture a pass.
def test_a5_unsupported_property_cannot_be_deleted(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    unsupported = [
        {"action": "acceptance_plan", "obligations": [{
            "requirement_id": "r1", "source": "user", "source_text": "表面粗糙度Ra1.6",
            "property": "surface_finish", "expected_value": "Ra1.6", "unit": None,
            "tolerance": None, "object_ids": ["1"],
        }]},
        {"action": "finish"},
    ]
    result = orchestrator.run(
        _request(project),
        Scripted(_generate(5) + _generate(5) + _generate(5)),
        Scripted(unsupported + unsupported + unsupported),
    )
    # Unsupported capability is failure type F: stop without regenerating.
    assert result["status"] == "unsupported", result
    assert result["formal_submission"] is False
    assert platform.store.get(project["id"])["variants"] == []


# 15. A transaction exception cannot be reported as a successful delivery.
def test_a5_transaction_failure_is_not_mocked_as_success(tmp_path, monkeypatch) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    original = platform.registry.invoke

    def fail_transaction(tool_id, arguments, **kwargs):
        if tool_id == "transaction.persist_candidate":
            raise RuntimeError("forced transaction failure")
        return original(tool_id, arguments, **kwargs)

    monkeypatch.setattr(platform.registry, "invoke", fail_transaction)
    result = orchestrator.run(_request(project), Scripted(_generate(5)), Scripted(_accept(5)))
    assert result["status"] == "transaction_failed", result
    assert result["formal_submission"] is False
    assert platform.store.get(project["id"])["variants"] == []


# 18. Generator and verifier do not share the generator context.
def test_a5_agent_contexts_are_isolated(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    generator, verifier = Scripted(_generate(5)), Scripted(_accept(5))
    result = orchestrator.run(_request(project), generator, verifier)
    assert result["status"] == "committed", result
    verifier_text = repr(verifier.calls[0]["messages"])
    assert "candidate_artifact" not in verifier_text
    assert "tool_log" not in verifier_text
    assert "generation completion" not in verifier_text


# 13. A history requirement cannot be silently ignored.
def test_a5_history_requirement_cannot_be_ignored(tmp_path) -> None:
    project, platform, orchestrator = _setup(tmp_path)
    platform.store.update(project["id"], requirements={"accepted": ["半径必须为五毫米"]})
    result = orchestrator.run(
        _request(project, user_text="再画一个半径八毫米的圆"),
        Scripted(_generate(8) + _generate(8) + _generate(8)),
        Scripted(_accept(8, text="再画一个半径八毫米的圆") * 3),
    )
    # Incomplete obligation extraction is failure type B: retry acceptance on
    # the same trusted candidate, never regenerate geometry.
    assert result["status"] == "acceptance_protocol_failed", result
    assert result["formal_submission"] is False
    assert platform.store.get(project["id"])["variants"] == []


# 9. An old acceptance plan cannot authorize a different candidate revision.
def test_a5_old_acceptance_cannot_authorize_new_candidate(tmp_path) -> None:
    project, _, orchestrator = _setup(tmp_path)
    first = orchestrator.run(_request(project), Scripted(_generate(5)), Scripted(_accept(5)))
    assert first["status"] == "committed", first
    old_verification = first["attempts"][0]["verification"]
    generated = orchestrator.generator.generate(
        GenerationRequest(
            project_id=project["id"], user_text="画一个半径五毫米的圆",
            authorized_project_ids=frozenset({project["id"]}),
            budget=GenerationBudget(
                max_model_requests=4, max_tool_calls=8, max_candidate_operations=8,
                max_input_tokens=100000, max_output_tokens=100000,
                max_cost_usd=1.0, max_elapsed_seconds=20.0,
            ),
        ),
        Scripted([
            {"action": "tool_calls", "calls": [{
                "tool_id": "edit.translate",
                "arguments": {"geometry_ids": [1], "dx_mm": 1, "dy_mm": 0},
            }]},
            {"action": "output_candidate"},
        ]),
    )
    assert generated["status"] == "completed", generated
    new_ref = generated["candidate_handoff"]["reference"]
    commit = orchestrator._commit(_request(project), {}, new_ref, old_verification)
    assert commit["ok"] is False
    assert "does not match" in commit["reason"] or "no longer matches" in commit["reason"]
