"""Smoke test for the A4 independent verifier (offline, scripted)."""
from __future__ import annotations

import json

import pytest

from app.scheme_a.acceptance import AcceptancePlanner
from app.scheme_a.contracts import AcceptanceRequirement
from app.scheme_a.evidence import EvidenceLedger
from app.scheme_a.a3_generator import GenerationBudget, GenerationRequest, LLMFirstGenerator
from app.scheme_a.a3_handoff import TrustedCandidateRegistry
from app.scheme_a.a4_verifier import IndependentAcceptanceVerifier, VerificationBudget, VerificationRequest
from app.scheme_a.scene import SceneContextService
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
    return project, platform, platform.scene_service


def _budget():
    return GenerationBudget(
        max_model_requests=8, max_tool_calls=20, max_candidate_operations=20,
        max_input_tokens=200000, max_output_tokens=200000, max_cost_usd=1.0,
        max_elapsed_seconds=30.0,
    )


def _candidate(tmp_path):
    project, platform, service = _setup(tmp_path)
    return _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ], "画一个半径五毫米的圆")


def _candidate_with(project, platform, service, actions, text):
    registry = TrustedCandidateRegistry()
    generator = LLMFirstGenerator(platform=platform, scene_service=service, candidate_registry=registry)
    model = Scripted(actions)
    result = generator.generate(GenerationRequest(
        project_id=project["id"], user_text=text,
        authorized_project_ids=frozenset({project["id"]}), budget=_budget(),
    ), model)
    assert result["status"] == "completed", result
    return project, platform, service, registry, result


def _review(plan_obligations, uncovered=None):
    units = []
    for index, item in enumerate(plan_obligations):
        units.append({
            "unit_id": f"u{index + 1}",
            "source": item.get("source", "user"),
            "source_text": item["source_text"],
            "obligation_ids": [item["requirement_id"]],
            "status": "covered",
        })
    return {
        "action": "coverage_review",
        "units": units,
        "uncovered": list(uncovered or []),
    }


def _run(project, platform, registry, generated, plan_obligations, measurements,
         text=None, history=(), budget=None, review=None):
    text = text or generated["original_request"]
    actions = [
        {"action": "acceptance_plan", "obligations": plan_obligations},
    ]
    if measurements:
        actions.append({"action": "measure", "measurements": measurements})
    actions.append(review or _review(plan_obligations))
    actions.append({"action": "finish"})
    model = Scripted(actions)
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        history_requirements=tuple(history),
        budget=budget or VerificationBudget(),
    ), model)
    return result, model


def _obligation(rid, text, prop, expected, unit="mm", tolerance=0.001, objects=("1",), source="user"):
    return {
        "requirement_id": rid, "source": source, "source_text": text,
        "property": prop, "expected_value": expected, "unit": unit,
        "tolerance": tolerance, "object_ids": list(objects),
    }


def _measure(rid, tool_id, arguments):
    return {"requirement_id": rid, "tool_id": tool_id, "arguments": arguments}


def test_a4_smoke_verified(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    plan = {
        "action": "acceptance_plan",
        "obligations": [{
            "requirement_id": "r1", "source": "user", "source_text": "画一个半径五毫米的圆",
            "property": "radius_mm", "expected_value": 5.0, "unit": "mm",
            "tolerance": 0.001, "object_ids": ["1"],
            "candidate_revision": generated["candidate"]["candidate_revision"],
        }],
    }
    measure = {"action": "measure", "measurements": [{
        "requirement_id": "r1", "tool_id": "measure.radius",
        "arguments": {"object_id": "1"},
    }]}
    model = Scripted([plan, measure, {
        "action": "coverage_review",
        "units": [{
            "unit_id": "u1", "source": "user",
            "source_text": "画一个半径五毫米的圆",
            "obligation_ids": ["r1"], "status": "covered",
        }],
        "uncovered": [],
    }, {"action": "finish"}])
    result = IndependentAcceptanceVerifier(platform=platform, candidate_registry=registry).verify(
        VerificationRequest(
            project_id=project["id"], user_text="画一个半径五毫米的圆",
            candidate_ref=generated["candidate_handoff"]["reference"],
            authorized_project_ids=frozenset({project["id"]}),
            budget=VerificationBudget(),
        ), model,
    )
    assert result["status"] == "verified", result
    assert result["read_only_authority"] is True
    assert result["generator_context_used"] is False

# 2. Wrong size is rejected by the independent measurement.
def test_a4_rejects_wrong_size(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 7}},
        ]},
        {"action": "output_candidate"},
    ], "画一个半径五毫米的圆")
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
    )
    assert result["status"] == "failed"
    assert result["failed_obligations"][0]["requirement_id"] == "r1"
    assert result["failed_obligations"][0]["actual_value"] == pytest.approx(7.0)


# 3. Right count but wrong position is not accepted.
def test_a4_rejects_count_ok_position_wrong(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 20, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ], "在原点画一个半径五毫米的圆")
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [
            _obligation("count", "在原点画一个半径五毫米的圆", "geometry_count", 1.0, unit="count", tolerance=0, objects=()),
            _obligation("pos", "在原点画一个半径五毫米的圆", "center_x_mm", 0.0),
        ],
        [
            _measure("count", "scene.get", {}),
            _measure("pos", "measure.center", {"geometry_id": 1, "axis": "x"}),
        ],
    )
    assert result["status"] == "failed"
    statuses = {item["requirement_id"]: item["status"] for item in result["requirements"]}
    assert statuses["count"] == "verified"
    assert statuses["pos"] == "failed"


# 4. Correct radius but wrong equidistance is rejected.
def test_a4_rejects_radius_ok_equidistance_wrong(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 10, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ], "画两个半径五毫米的圆，圆心距二十毫米")
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [
            _obligation("r1", "画两个半径五毫米的圆，圆心距二十毫米", "radius_mm", 5.0, objects=("1",)),
            _obligation("r2", "画两个半径五毫米的圆，圆心距二十毫米", "radius_mm", 5.0, objects=("2",)),
            _obligation("d", "画两个半径五毫米的圆，圆心距二十毫米", "center_distance_mm", 20.0, objects=("1", "2")),
        ],
        [
            _measure("r1", "measure.radius", {"object_id": "1"}),
            _measure("r2", "measure.radius", {"object_id": "2"}),
            _measure("d", "measure.center_distance", {"first_geometry_id": 1, "second_geometry_id": 2}),
        ],
    )
    assert result["status"] == "failed"
    statuses = {item["requirement_id"]: item["status"] for item in result["requirements"]}
    assert statuses["r1"] == "verified" and statuses["r2"] == "verified"
    assert statuses["d"] == "failed"


# 5. A generator's completed claim cannot make a wrong candidate pass.
def test_a4_generator_completed_claim_does_not_override_geometry(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 7}},
        ]},
        {"action": "output_candidate"},
    ], "画一个半径五毫米的圆")
    assert generated[4]["status"] == "completed"
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
    )
    assert result["status"] == "failed"
    assert result["generator_completion_claimed"] is False


# 6. Omitting part of the request is detected and cannot pass.
def test_a4_omitted_requirement_blocks_pass(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    text = "画一个半径五毫米的圆，圆心在原点"
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ], text)
    a4, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        text=text,
    )
    assert a4["status"] == "unverified"
    assert a4["requirement_coverage"]["status"] == "partial"
    assert any("圆心在原点" in item["text"] for item in a4["requirement_coverage"]["unexplained_spans"])


# 7. An evidence object bound to the wrong target is not accepted.
def test_a4_rejects_wrong_measurement_object_binding(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 20, "y": 0}, "radius_mm": 9}},
        ]},
        {"action": "output_candidate"},
    ], "第二个圆半径九毫米")
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r2", "第二个圆半径九毫米", "radius_mm", 9.0, objects=("2",))],
        [_measure("r2", "measure.radius", {"object_id": "1"})],
    )
    assert result["status"] != "verified"
    assert result["requirements"][0]["status"] in {"unverified", "failed"}


# 8. A stale candidate revision is detected before verification.
def test_a4_rejects_stale_candidate(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    registry._entries[generated["candidate_handoff"]["reference"]][2].revision += 1
    model = Scripted([{"action": "acceptance_plan", "obligations": [
        _obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)
    ]}])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text="画一个半径五毫米的圆",
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "stale"
    assert model.calls == []


# 9. Unsupported curve properties remain unsupported instead of being deleted.
def test_a4_unsupported_curve_property_stays_unsupported(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    result, _ = _run(
        project, platform, registry, generated,
        [{
            "requirement_id": "curvature", "source": "user",
            "source_text": "画一个半径五毫米的圆", "property": "curvature",
            "expected_value": 0.2, "unit": "1/mm", "tolerance": 0.001,
            "object_ids": ["1"],
        }],
        [],
    )
    assert result["status"] == "unsupported"
    assert result["unsupported_obligations"][0]["requirement_id"] == "curvature"


# 9b. A pending plan without supported obligations is replaceable before measurement.
def test_a4_pending_plan_can_be_replaced_before_measurement(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    text = "画一个半径五毫米的圆"
    bad_plan = {
        "action": "acceptance_plan",
        "obligations": [
            _obligation("bad", text, "line_start_x", 0.0),
        ],
    }
    good_obligation = _obligation("r1", text, "radius_mm", 5.0)
    good_plan = {
        "action": "acceptance_plan",
        "obligations": [good_obligation],
    }
    measure = {
        "action": "measure",
        "measurements": [
            _measure("r1", "measure.radius", {"object_id": "1"}),
        ],
    }
    model = Scripted([
        bad_plan,
        good_plan,
        measure,
        _review([good_obligation]),
        {"action": "finish"},
    ])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "verified", result
    assert [item["requirement_id"] for item in result["requirements"]] == ["r1"]
    replacement_observation = json.dumps(model.calls[1]["messages"], ensure_ascii=False)
    assert "acceptance_plan_pending" in replacement_observation
    assert "start_x_mm" in replacement_observation


# 9c. Canonical property names are visible in both the prompt and tool schema.
def test_a4_canonical_property_names_are_model_visible() -> None:
    from app.scheme_a.a4_verifier import VERIFIER_SYSTEM_PROMPT, _PROPERTY_SPECS
    from app.scheme_a.agent_control import provider_tools

    schema_text = json.dumps(provider_tools("verifier"), ensure_ascii=False)
    for property_name in _PROPERTY_SPECS:
        assert property_name in VERIFIER_SYSTEM_PROMPT
        assert property_name in schema_text


# 9d. The property contract has one authority and both model surfaces derive from it.
def test_a4_property_contract_has_single_authority() -> None:
    from app.scheme_a import acceptance, a4_verifier, agent_control

    assert a4_verifier._PROPERTY_SPECS is acceptance.PROPERTY_SPECS
    assert acceptance.CANONICAL_PROPERTIES == tuple(acceptance.PROPERTY_SPECS)
    assert len(acceptance.CANONICAL_PROPERTIES) == 19
    schema_text = json.dumps(agent_control.provider_tools("verifier"), ensure_ascii=False)
    for property_name in acceptance.CANONICAL_PROPERTIES:
        assert property_name in a4_verifier.VERIFIER_SYSTEM_PROMPT
        assert property_name in schema_text


# 9e. A revision cannot silently drop an unresolved obligation.
def test_a4_plan_revision_cannot_drop_unresolved_obligation(tmp_path) -> None:
    text = "画一个半径五毫米的圆，并标注圆心"
    project, platform, service = _setup(tmp_path)
    project, platform, service, registry, generated = _candidate_with(
        project, platform, service, [
            {"action": "tool_calls", "calls": [
                {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            ]},
            {"action": "output_candidate"},
        ], text,
    )
    first = {
        "action": "acceptance_plan",
        "obligations": [
            _obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0),
            {
                "requirement_id": "u1", "source": "user",
                "source_text": "并标注圆心", "property": "center_mark",
                "expected_value": 1.0, "unit": "count", "object_ids": ["1"],
            },
        ],
    }
    second = {
        "action": "acceptance_plan",
        "obligations": [_obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)],
    }
    model = Scripted([first, second, {"action": "finish"}])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "unsupported"
    assert result["plan_revision"] == 1
    assert len(result["plan_proposals"]) == 2
    assert result["plan_proposals"][1]["accepted_as_revision"] is None
    assert any(
        "UNRESOLVED_OBLIGATION_DROPPED" in item
        for item in result["diagnostics"]
    )


# 9f. A revision cannot widen a tolerance established by the previous proposal.
def test_a4_plan_revision_cannot_widen_tolerance(tmp_path) -> None:
    text = "画一个半径五毫米的圆，并标注圆心"
    project, platform, service = _setup(tmp_path)
    project, platform, service, registry, generated = _candidate_with(
        project, platform, service, [
            {"action": "tool_calls", "calls": [
                {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            ]},
            {"action": "output_candidate"},
        ], text,
    )
    def obligation(tolerance):
        item = _obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)
        item["tolerance"] = tolerance
        return item
    unsupported = {
        "requirement_id": "u1", "source": "user",
        "source_text": "并标注圆心", "property": "center_mark",
        "expected_value": 1.0, "unit": "count", "object_ids": ["1"],
    }
    model = Scripted([
        {"action": "acceptance_plan", "obligations": [obligation(0.01), unsupported]},
        {"action": "acceptance_plan", "obligations": [obligation(0.2), unsupported]},
        {"action": "finish"},
    ])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["plan_revision"] == 1
    assert any("TOLERANCE_WIDENED" in item for item in result["diagnostics"])


# 9g. An ordinary plan parameter error is diagnostic, not a terminal stop.
def test_a4_ordinary_plan_error_is_recoverable(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    text = "画一个半径五毫米的圆"
    bad = {
        "action": "acceptance_plan",
        "obligations": [{
            "requirement_id": "r1", "source": "user", "source_text": text,
            "property": "radius_mm", "expected_value": "not-a-number",
            "unit": "mm", "object_ids": ["1"],
        }],
    }
    good = {
        "action": "acceptance_plan",
        "obligations": [_obligation("r1", text, "radius_mm", 5.0)],
    }
    model = Scripted([
        bad, good,
        {"action": "measure", "measurements": [
            _measure("r1", "measure.radius", {"object_id": "1"}),
        ]},
        _review([_obligation("r1", text, "radius_mm", 5.0)]),
        {"action": "finish"},
    ])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "verified", result
    assert any("EXPECTED_VALUE_INVALID" in item for item in result["diagnostics"])
    assert len(result["plan_proposals"]) == 2
    assert result["plan_proposals"][0]["accepted_as_revision"] is None


# 9h. Any measurement attempt locks the accepted plan revision.
def test_a4_measurement_locks_plan_revision(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    text = "画一个半径五毫米的圆"
    good = {
        "action": "acceptance_plan",
        "obligations": [_obligation("r1", text, "radius_mm", 5.0)],
    }
    model = Scripted([
        good,
        {"action": "measure", "measurements": [
            _measure("r1", "measure.radius", {"object_id": "1"}),
        ]},
        good,
    ])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "failed"
    assert result["plan_locked"] is True
    assert result["measurements_executed"] == 1
    assert "cannot change after measurement started" in result["reason"]


# 9i. An invalid replacement preserves the previous plan and its trusted state.
def test_a4_invalid_replacement_preserves_previous_plan(tmp_path) -> None:
    text = "画一个半径五毫米的圆，并标注圆心"
    project, platform, service = _setup(tmp_path)
    project, platform, service, registry, generated = _candidate_with(
        project, platform, service, [
            {"action": "tool_calls", "calls": [
                {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            ]},
            {"action": "output_candidate"},
        ], text,
    )
    first = {
        "action": "acceptance_plan",
        "obligations": [
            _obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0),
            {
                "requirement_id": "u1", "source": "user",
                "source_text": "并标注圆心", "property": "center_mark",
                "expected_value": 1.0, "unit": "count", "object_ids": ["1"],
            },
        ],
    }
    malformed = {
        "action": "acceptance_plan",
        "obligations": [{
            "requirement_id": "r1", "source": "user",
            "source_text": "画一个半径五毫米的圆", "property": "radius_mm",
            "expected_value": "bad", "unit": "mm", "object_ids": ["1"],
        }],
    }
    model = Scripted([first, malformed, {"action": "finish"}])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["plan_revision"] == 1
    assert result["plan_status"] == "pending"
    assert result["requirements"][0]["requirement_id"] == "r1"
    assert result["unsupported_obligations"][0]["requirement_id"] == "u1"
    assert any("EXPECTED_VALUE_INVALID" in item for item in result["diagnostics"])



def test_a4_cannot_construct_geometry(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    before = generated["candidate"]["geometry_hash"]
    result, _ = _run(
        project, platform, registry, generated,
        [_obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)],
        [_measure("r1", "construct.circle", {"center": {"x": 0, "y": 0}, "radius_mm": 5})],
    )
    assert result["status"] != "verified"
    assert any(item["error_code"] == "READ_ONLY_SCOPE_VIOLATION" for item in result["tool_rejections"])
    assert result["candidate_revision"] == generated["candidate"]["candidate_revision"]
    assert result["geometry_hash"] == before
    assert result["a5_feedback"]["candidate_mutated"] is False


# 11. A model assertion of "passed" is ignored.
def test_a4_model_cannot_fake_passed(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    model = Scripted([
        {"action": "acceptance_plan", "obligations": [
            _obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)
        ]},
        {"action": "finish", "verdict": "passed", "reason": "I declare it correct"},
    ])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text="画一个半径五毫米的圆",
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "unverified"
    assert result["model_can_write_verified"] is False


# 12. An explicit strict user tolerance cannot be loosened by the model.
def test_a4_strict_user_tolerance_is_not_loosened(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    text = "画一个半径二十点零一毫米的圆，公差0.001mm"
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 20.01}},
        ]},
        {"action": "output_candidate"},
    ], text)
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r1", text, "radius_mm", 20.0, tolerance=1.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        text=text,
    )
    assert result["status"] == "failed"
    assert result["requirements"][0]["tolerance_mm"] == pytest.approx(0.001)


# 13. A valid history requirement is inherited and independently re-measured.
def test_a4_history_requirement_is_inherited(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    platform.store.update(
        project["id"],
        requirements={"accepted": ["半径五毫米"]},
    )
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ], "画一个半径五毫米的圆")
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("u1", "画一个半径五毫米的圆", "radius_mm", 5.0),
         _obligation("h1", "半径五毫米", "radius_mm", 5.0, source="history")],
        [_measure("u1", "measure.radius", {"object_id": "1"})],
        text="画一个半径五毫米的圆",
        history=["半径五毫米"],
    )
    assert result["status"] == "verified"
    assert result["requirement_coverage"]["history"]["uncovered"] == []


# 14. A non-target object changed by the generator is caught by its own obligation.
def test_a4_non_target_object_modification_is_caught(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    text = "第一个圆不动，第二个圆向右移动五毫米"
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 20, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "tool_calls", "calls": [
            {"tool_id": "edit.translate", "arguments": {"geometry_ids": [1, 2], "dx_mm": 5, "dy_mm": 0}},
        ]},
        {"action": "output_candidate"},
    ], text)
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [
            _obligation("keep", text, "center_x_mm", 0.0, objects=("1",)),
            _obligation("moved", text, "center_x_mm", 25.0, objects=("2",)),
        ],
        [
            _measure("keep", "measure.center", {"geometry_id": 1, "axis": "x"}),
            _measure("moved", "measure.center", {"geometry_id": 2, "axis": "x"}),
        ],
        text=text,
    )
    assert result["status"] == "failed"
    statuses = {item["requirement_id"]: item["status"] for item in result["requirements"]}
    assert statuses["keep"] == "failed"
    assert statuses["moved"] == "verified"


# 15. Measurement budget exhaustion is a controlled stop, not a pass.
def test_a4_budget_exhaustion_is_controlled(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    result, _ = _run(
        project, platform, registry, generated,
        [_obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)],
        [
            _measure("r1", "measure.radius", {"object_id": "1"}),
            _measure("r1", "measure.radius", {"object_id": "1"}),
        ],
        budget=VerificationBudget(max_measurements=1),
    )
    assert result["status"] == "budget_exhausted"
    assert result["measurements_executed"] == 1


# 16. A3 and A4 use independent message contexts.
def test_a4_context_is_independent_from_generator(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    result, model = _run(
        project, platform, registry, generated,
        [_obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
    )
    assert result["status"] == "verified"
    payload = str(model.calls[0]["messages"])
    assert "candidate_artifact" not in payload
    assert "tool_log" not in payload
    assert "completion" not in payload
    assert "generator_context_used" not in payload
    assert result["generator_context_used"] is False


# 17. An obligation cannot silently target an older candidate revision.
def test_a4_obligation_revision_mismatch_is_stale(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    obligation = _obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)
    obligation["candidate_revision"] = 0
    model = Scripted([
        {"action": "acceptance_plan", "obligations": [obligation]},
        {"action": "finish"},
    ])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text="画一个半径五毫米的圆",
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "stale"
    assert "revision" in result["reason"]


# 18. Exhausting the request budget without a finish action cannot pass.
def test_a4_request_budget_without_finish_is_controlled(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    model = Scripted([
        {"action": "acceptance_plan", "obligations": [
            _obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)
        ]},
        {"action": "measure", "measurements": [
            _measure("r1", "measure.radius", {"object_id": "1"})
        ]},
    ])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text="画一个半径五毫米的圆",
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(max_model_requests=2),
    ), model)
    assert result["status"] == "budget_exhausted"


def test_a4_unauthorized_project_is_blocked_before_any_model_turn(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    model = Scripted([])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"],
        user_text=generated["original_request"],
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({"some-other-project"}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "permission_denied"
    assert result["reason"] == "project is not authorized"
    assert model.calls == []


# 19. A pending plan cannot enter measurement, even for a supported obligation.
def test_a4_pending_plan_cannot_enter_measurement(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 7}},
        ]},
        {"action": "output_candidate"},
    ], "画一个半径五毫米的圆")
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [
            _obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0),
            {
                "requirement_id": "curvature", "source": "user",
                "source_text": "画一个半径五毫米的圆", "property": "curvature",
                "expected_value": 0.2, "unit": "1/mm", "tolerance": 0.001,
                "object_ids": ["1"],
            },
        ],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
    )
    statuses = {item["requirement_id"]: item["status"] for item in result["requirements"]}
    assert result["status"] == "unsupported"
    assert result["plan_status"] == "pending"
    assert result["plan_locked"] is False
    assert result["measurements_executed"] == 0
    assert statuses["r1"] == "unverified"


# 20. Rejected measurement attempts consume the measurement budget.
def test_a4_rejected_measurements_count_against_budget(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    result, _ = _run(
        project, platform, registry, generated,
        [_obligation("r1", "画一个半径五毫米的圆", "radius_mm", 5.0)],
        [
            _measure("r1", "construct.circle", {"center": {"x": 0, "y": 0}, "radius_mm": 5}),
            _measure("r1", "construct.circle", {"center": {"x": 0, "y": 0}, "radius_mm": 5}),
        ],
        budget=VerificationBudget(max_measurements=1),
    )
    assert result["status"] == "budget_exhausted"
    assert result["measurements_executed"] == 0
    assert result["measurement_attempts"] == 2


# 21. Genuinely ambiguous text produces a bounded clarification request.
def test_a4_clarification_is_reported_not_passed(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    text = "在这里画一个圆"
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ], text)
    model = Scripted([
        {"action": "clarify", "questions": ["请确认圆心的具体坐标"]},
    ])
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=generated[3]
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated[4]["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        budget=VerificationBudget(),
    ), model)
    assert result["status"] == "needs_clarification"
    assert result["clarifications"] == ["请确认圆心的具体坐标"]
    assert result["model_can_write_verified"] is False


# 22. Evidence measured against an older candidate revision is not reusable.
def test_a4_old_revision_evidence_is_rejected_by_binding(tmp_path) -> None:
    project, platform, _, registry, generated = _candidate(tmp_path)
    trusted = registry.read(
        generated["candidate_handoff"]["reference"],
        project_id=project["id"], expected_request="画一个半径五毫米的圆",
    )
    session = trusted.session
    old_view = trusted.view(platform.scene_service)
    old_ledger = EvidenceLedger()
    context = platform.issue_context(
        project_id=project["id"], role="verifier",
        workspace=old_view, ledger=old_ledger,
    )
    platform.registry.invoke(
        "measure.radius", {"object_id": "1"}, context=context, role="verifier",
    )
    assert len(old_ledger.to_records()) == 1

    old_scene = old_view.scene()
    new_scene = platform.scene_service.context_from_bundle(
        project_id=session.project_id,
        version_id=old_scene.version_id + "-next",
        geometries=list(session.geometries),
        logical_objects=list(session.logical_objects),
        candidate_id=session.candidate_id,
        candidate_revision=session.candidate_revision + 1,
        native_version_id=session.base_version_id,
        selected_object_ids=list(session.selected_object_ids),
        effective_requirements=dict(session.effective_requirements),
        construction_record=dict(session.construction_record),
    )
    requirement = AcceptanceRequirement(
        requirement_id="r1", source_text="画一个半径五毫米的圆",
        object_ids=["1"], property="radius_mm", expected_value=5.0,
        tolerance_mm=0.01, capability="measure.radius", scene_version=new_scene.version_id,
    )
    plan = AcceptancePlanner().build(
        task_id="stale-evidence", scene=new_scene, requirements=[requirement],
    )
    AcceptancePlanner().bind_evidence(
        plan=plan, scene=new_scene, ledger=old_ledger, role="verifier",
    )
    assert plan.obligations[0].evidence_ids == []


# ------------------------------------------------------------------ A4-R01
def test_a4_full_text_citation_alone_is_not_full_task_coverage(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    text = "画一个半径五毫米的圆"
    result, _ = _run(
        project, platform, registry, generated,
        [_obligation("r1", text, "radius_mm", 5.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        text=text,
        review={
            "action": "coverage_review",
            "units": [{"unit_id": "u1", "source": "user", "source_text": text,
                       "obligation_ids": ["r1"], "status": "covered"}],
            "uncovered": [{"text": "圆心位置", "reason": "only radius was extracted"}],
        },
    )
    assert result["status"] == "unverified"
    assert result["full_task_verified"] is False
    assert result["semantic_completeness_proven"] is False


def test_a4_quantity_omission_is_unverified(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    text = "画两个半径五毫米的圆"
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 20, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ], text)
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r1", "半径五毫米", "radius_mm", 5.0, objects=("1",))],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        text=text,
        review={"action": "coverage_review", "units": [
            {"unit_id": "u1", "source": "user", "source_text": "半径五毫米",
             "obligation_ids": ["r1"], "status": "covered"},
        ], "uncovered": [{"text": "第二个圆的数量遗漏", "reason": "quantity omission"}]},
    )
    assert result["status"] == "unverified"
    assert result["full_task_verified"] is False


def test_a4_multi_object_attribute_omission_is_unverified(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    text = "两个圆的半径分别是五毫米和八毫米"
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 20, "y": 0}, "radius_mm": 8}},
        ]},
        {"action": "output_candidate"},
    ], text)
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r1", "五毫米", "radius_mm", 5.0, objects=("1",))],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        text=text,
        review={"action": "coverage_review", "units": [
            {"unit_id": "u1", "source": "user", "source_text": "五毫米",
             "obligation_ids": ["r1"], "status": "covered"},
        ], "uncovered": [{"text": "第二个对象的八毫米属性", "reason": "multi-object omission"}]},
    )
    assert result["status"] == "unverified"
    assert result["full_task_verified"] is False


def test_a4_compound_relation_omission_is_unverified(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    text = "画两个同心圆，半径分别是五毫米和八毫米"
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 8}},
        ]},
        {"action": "output_candidate"},
    ], text)
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r1", "五毫米", "radius_mm", 5.0, objects=("1",))],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        text=text,
        review={"action": "coverage_review", "units": [
            {"unit_id": "u1", "source": "user", "source_text": "五毫米",
             "obligation_ids": ["r1"], "status": "covered"},
        ], "uncovered": [{"text": "两个圆同心这一复合关系", "reason": "compound relation omission"}]},
    )
    assert result["status"] == "unverified"
    assert result["full_task_verified"] is False


# ------------------------------------------------------------------ A4-R02
def test_a4_non_authoritative_history_is_rejected(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    result, model = _run(
        project, platform, registry, generated,
        [_obligation("r1", "半径五毫米", "radius_mm", 5.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        history=("半径必须为九毫米",),
    )
    assert result["status"] == "invalid_request"
    assert model.calls == []


def test_a4_selection_mismatch_is_rejected(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text="画一个半径五毫米的圆",
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        selected_object_ids=("2",), budget=VerificationBudget(),
    ), Scripted([]))
    assert result["status"] == "invalid_request"


def test_a4_base_version_mismatch_is_rejected(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text="画一个半径五毫米的圆",
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}),
        base_version_id="not-the-parent", budget=VerificationBudget(),
    ), Scripted([]))
    assert result["status"] == "invalid_request"


def test_a4_tolerance_is_bound_to_property_unit_family(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    verifier = IndependentAcceptanceVerifier(platform=platform, candidate_registry=registry)
    request = VerificationRequest(
        project_id=project["id"], user_text="半径五毫米±0.1毫米，角度三十度±0.5度",
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}), budget=VerificationBudget(),
    )
    state = {"tolerance_ambiguities": []}
    angle = verifier._tolerance(
        request, {"requirement_id": "r1", "tolerance": 1.0}, "角度三十度±0.5度", "angle_deg", state
    )
    area = verifier._tolerance(
        request, {"requirement_id": "r2", "tolerance": 1.0}, "半径五毫米", "area_mm2", state
    )
    count = verifier._tolerance(
        request, {"requirement_id": "r3", "tolerance": 1.0}, "半径五毫米", "geometry_count", state
    )
    assert angle == pytest.approx(0.5)
    assert area == pytest.approx(1.0)
    assert count == 0.0
    assert state["tolerance_ambiguities"] == []


def test_a4_tolerance_outside_source_clause_is_unverified(tmp_path) -> None:
    project, platform, service = _setup(tmp_path)
    text = "半径五毫米，公差±0.01毫米"
    generated = _candidate_with(project, platform, service, [
        {"action": "tool_calls", "calls": [
            {"tool_id": "construct.circle", "arguments": {"center": {"x": 0, "y": 0}, "radius_mm": 5}},
        ]},
        {"action": "output_candidate"},
    ], text)
    result, _ = _run(
        project, platform, generated[3], generated[4],
        [_obligation("r1", "半径五毫米", "radius_mm", 5.0)],
        [_measure("r1", "measure.radius", {"object_id": "1"})],
        text=text,
        review={"action": "coverage_review", "units": [
            {"unit_id": "u1", "source": "user", "source_text": text,
             "obligation_ids": ["r1"], "status": "covered"},
        ], "uncovered": []},
    )
    assert result["status"] == "unverified"
    assert result["tolerance_ambiguities"]
    assert result["full_task_verified"] is False


# ------------------------------------------------------------------ A4-R03
def test_a4_authoritative_queries_are_read_only_and_counted(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    text = "画一个半径五毫米的圆"
    actions = [
        {"action": "query", "queries": [
            {"query_id": "q1", "kind": "scene"},
            {"query_id": "q2", "kind": "parent"},
            {"query_id": "q3", "kind": "diff"},
            {"query_id": "q4", "kind": "tools"},
        ]},
        {"action": "acceptance_plan", "obligations": [_obligation("r1", text, "radius_mm", 5.0)]},
        {"action": "measure", "measurements": [_measure("r1", "measure.radius", {"object_id": "1"})]},
        _review([_obligation("r1", text, "radius_mm", 5.0)]),
        {"action": "finish"},
    ]
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}), budget=VerificationBudget(),
    ), Scripted(actions))
    assert result["status"] == "verified", result
    assert result["queries_executed"] == 4
    assert {item["kind"] for item in result["authoritative_queries"]} == {"scene", "parent", "diff", "tools"}
    assert all(item["executed"] for item in result["authoritative_queries"])


def test_a4_unknown_query_kind_is_rejected_not_executed(tmp_path) -> None:
    project, platform, service, registry, generated = _candidate(tmp_path)
    text = "画一个半径五毫米的圆"
    actions = [
        {"action": "query", "queries": [{"query_id": "q1", "kind": "other_project"}]},
        {"action": "acceptance_plan", "obligations": [_obligation("r1", text, "radius_mm", 5.0)]},
        {"action": "measure", "measurements": [_measure("r1", "measure.radius", {"object_id": "1"})]},
        _review([_obligation("r1", text, "radius_mm", 5.0)]),
        {"action": "finish"},
    ]
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}), budget=VerificationBudget(),
    ), Scripted(actions))
    assert result["status"] != "verified"
    assert result["queries_executed"] == 0
    assert result["unresolved_failures"]


# ------------------------------------------------------------------ A4-R04
def test_a4_trusted_acceptance_reference_is_required_for_handoff(tmp_path) -> None:
    from app.scheme_a.a4_handoff import AcceptanceReferenceError, TrustedAcceptanceRegistry
    project, platform, service, registry, generated = _candidate(tmp_path)
    acceptance = TrustedAcceptanceRegistry()
    text = "画一个半径五毫米的圆"
    actions = [
        {"action": "acceptance_plan", "obligations": [_obligation("r1", text, "radius_mm", 5.0)]},
        {"action": "measure", "measurements": [_measure("r1", "measure.radius", {"object_id": "1"})]},
        _review([_obligation("r1", text, "radius_mm", 5.0)]),
        {"action": "finish"},
    ]
    result = IndependentAcceptanceVerifier(
        platform=platform, candidate_registry=registry, acceptance_registry=acceptance
    ).verify(VerificationRequest(
        project_id=project["id"], user_text=text,
        candidate_ref=generated["candidate_handoff"]["reference"],
        authorized_project_ids=frozenset({project["id"]}), budget=VerificationBudget(),
    ), Scripted(actions))
    assert result["status"] == "verified", result
    assert result["acceptance_ref"].startswith("accref:")
    session = acceptance.require_complete(
        result["acceptance_ref"], project_id=project["id"], expected_request=text,
        expected_history=(), expected_selected=(), expected_base_version_id=None,
        candidate_registry=registry,
    )
    assert session.session.complete is True
    with pytest.raises(AcceptanceReferenceError):
        acceptance.read("accref:forged")
