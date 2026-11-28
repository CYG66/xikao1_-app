"""P3 production-entry offline experiment: non-rectangular structural repair.

Only the model text outlet is mocked (``_structured_review_text``); the real
``RobotAgentService._formal_cad_construction`` loop, execution, independent
acceptance, residual records and two-repair budget all run.  The first plan is
the production F03 teardrop plan captured in GENERALIZATION-RETEST-02, whose
widest point sits at y=2.7 m instead of mid-height 1.8 m.  The second plan is a
corrected four-segment Bezier outline with the widest point at mid-height.
"""
from __future__ import annotations

import json
from unittest.mock import PropertyMock, patch

from app.agent_service import RobotAgentService
from app.creative_projects import CreativeProjectStore


SOURCE = (
    "画一个水滴形幕墙轮廓，总宽2400毫米、总高3600毫米，底部尖点在(0,0)，"
    "最宽处在高度正中，左右对称，轮廓闭合且除底部尖点外平滑。"
)


def _bezier(points):
    return {"kind": "bezier", "control_points": [{"x": x, "y": y} for x, y in points]}


def _teardrop_plan(segments):
    return {
        "schema_version": "cad.construction-plan.v1",
        "units": "m",
        "steps": [{
            "step_id": "drop-outline",
            "output_ref": "drop_outline",
            "layer_id": 1,
            "semantic": {
                "assembly_id": "teardrop_curtain_wall",
                "assembly_label": "水滴形幕墙轮廓",
                "object_id": "teardrop_outer",
                "object_type": "outline",
                "label": "水滴形外轮廓",
                "role": "outer_boundary",
            },
            "op": "add_composite_path",
            "segments": segments,
            "closed": True,
            "samples_per_curve": 64,
            "connection_tolerance": 1e-06,
            "continuity": "C0",
            "tangent_tolerance_deg": 1.0,
            "allow_self_intersection": False,
            "allow_duplicate_segments": False,
        }],
        "constraints": [],
        "assertions": [
            {"kind": "closed", "assertion_id": "drop-closed", "target_ref": "drop_outline"},
            {
                "kind": "bounds_size",
                "assertion_id": "explicit-outline-size",
                "target_ref": "drop_outline",
                "width": 2.4,
                "height": 3.6,
                "tolerance": 0.001,
            },
        ],
        "budgets": {"max_steps": 100, "max_entities": 500},
    }


BAD_PLAN = _teardrop_plan([
    _bezier([(0.0, 0.0), (-0.6, 1.2), (-1.2, 2.1), (-1.2, 2.7)]),
    _bezier([(-1.2, 2.7), (-1.2, 3.3), (-0.6, 3.6), (0.0, 3.6)]),
    _bezier([(0.0, 3.6), (0.6, 3.6), (1.2, 3.3), (1.2, 2.7)]),
    _bezier([(1.2, 2.7), (1.2, 2.1), (0.6, 1.2), (0.0, 0.0)]),
])

GOOD_PLAN = _teardrop_plan([
    _bezier([(0.0, 0.0), (-0.75, 0.7), (-1.2, 1.2), (-1.2, 1.8)]),
    _bezier([(-1.2, 1.8), (-1.2, 2.6), (-0.7, 3.6), (0.0, 3.6)]),
    _bezier([(0.0, 3.6), (0.7, 3.6), (1.2, 2.6), (1.2, 1.8)]),
    _bezier([(1.2, 1.8), (1.2, 1.2), (0.75, 0.7), (0.0, 0.0)]),
])


def _envelope(plan):
    return json.dumps({
        "schema_version": "cad.construction-interpretation.v1",
        "is_construction_request": True,
        "confidence": 0.95,
        "evidence_text": [SOURCE],
        "assumptions": [],
        "plan": plan,
    }, ensure_ascii=False)


def test_nonrectangular_structural_failure_repairs_through_production_entry(tmp_path):
    service = RobotAgentService(restore_pending_actions=False)
    service.mode = "deepseek"

    store = CreativeProjectStore(tmp_path / "projects.json")
    project = store.create(
        "水滴幕墙", SOURCE,
        requirements={
            "shape": "generic_2d_cad",
            "dimensions": {"width_m": 2.4, "height_m": 3.6},
        },
        missing_parameters=[],
    )
    route = {
        "name": "drawing_design",
        "operation": "create",
        "stage": "candidate_generation",
        "selected_project_id": project["id"],
    }

    with patch("app.agent_service.get_creative_project_store", return_value=store), \
         patch.object(RobotAgentService, "configured", new_callable=PropertyMock,
                      return_value=True), \
         patch.object(service, "_structured_review_text",
                      side_effect=[_envelope(BAD_PLAN), _envelope(GOOD_PLAN)]) as review:
        result = service._formal_cad_construction(SOURCE, route, mode="advanced")

    assert review.call_count == 2, json.dumps(result, ensure_ascii=False)[:2000]
    recovery = result["construction_commit"]["recovery"]
    attempts = recovery["attempts"]
    assert len(attempts) == 2
    first = attempts[0]
    first_residual = first.get("residual_vector") or {}
    first_discrete = [
        record for record in first_residual.get("records", [])
        if record.get("residual_type") == "discrete"
        and record.get("verification_status") == "measured"
        and record.get("mandatory") is True
        and record.get("passed") is False
    ]
    assert first_discrete, first_residual
    assert any(
        record.get("predicate") in {"source_requirement", "widest_point_at_mid_height"}
        and record.get("repair_scope", {}).get("object_ids") == ["teardrop_outer"]
        for record in first_discrete
    )
    first_widest = next(
        record for record in first_residual.get("records", [])
        if record.get("predicate") == "widest_point_at_mid_height"
    )
    assert first_widest["mandatory"] is True
    assert first_widest["verification_status"] == "measured"
    assert first_widest["passed"] is False
    assert first_widest["measured"] == 2700.0
    assert first_widest["expected"] == 1800.0

    assert attempts[1]["status"] == "ready", json.dumps(attempts[1], ensure_ascii=False)[:2000]
    second_residual = attempts[1].get("residual_vector") or {}
    second_failures = [
        record for record in second_residual.get("records", [])
        if record.get("mandatory") is True and record.get("passed") is False
    ]
    assert not second_failures, second_failures
    assert result["variant"]["acceptance_summary"]["status"] == "passed"
    assert result["variant"]["acceptance_summary"]["review_required"] is False
    assert recovery["repair_count"] == 1
    assert recovery["max_repairs"] == 2
    assert result["construction_commit"]["persisted_candidate_count"] == 1
    reloaded = CreativeProjectStore(tmp_path / "projects.json").get(project["id"])
    variants = reloaded.get("variants") or []
    assert len(variants) == 1
    assert len(variants[0].get("geometries") or []) == 1
    vertices = variants[0]["geometries"][0]["vertices"]
    widest = max(vertices, key=lambda point: abs(float(point["x"])))
    assert abs(float(widest["x"])) == 1200.0
    assert widest["y"] == 1800.0
    bounds = {
        "min_x": min(float(point["x"]) for point in vertices),
        "max_x": max(float(point["x"]) for point in vertices),
        "min_y": min(float(point["y"]) for point in vertices),
        "max_y": max(float(point["y"]) for point in vertices),
    }
    assert bounds["max_x"] - bounds["min_x"] == 2400.0
    assert bounds["max_y"] - bounds["min_y"] == 3600.0
