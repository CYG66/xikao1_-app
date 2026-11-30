"""Independent acceptance cases for exact composite paths and unified evaluation.

These cases use synthetic mathematics only.  They do not read the frozen
private oracle set and they exercise the production plan executor, measurement,
persistence serialisation, DXF export/import and edit transforms.
"""
from __future__ import annotations

import json
import math
from copy import deepcopy
from pathlib import Path

import pytest

from app.cad_construction import (
    ConstructionPlanError,
    construction_geometry_area,
    construction_geometry_bounds,
    execute_construction_plan,
)
from app.cad_geometric_predicates import measure_geometry
from app.cad_import import export_dxf, parse_dxf
from app.cad_selected_operations import apply_selected_operation
from app.exact_composite import (
    exact_bounds,
    measure_exact_composite,
    validate_exact_composite,
)
from app.incremental_cad import edit_candidate_geometries, parse_incremental_edit
from app.tooling import CadPolyline


def _semantic(label: str, object_id: str = "outline") -> dict:
    return {"label": label, "object_type": "court_part", "object_id": object_id}


def _plan(segments, *, closed: bool, steps: int = 1, **extra):
    return {
        "units": "mm",
        "steps": [{
            "op": "add_composite_path",
            "step_id": "path",
            "output_ref": "path",
            "semantic": _semantic("精确复合轮廓"),
            "segments": segments,
            "closed": closed,
            **extra,
        }],
    }


def _line(start, end):
    return {
        "kind": "line",
        "start": {"x": start[0], "y": start[1]},
        "end": {"x": end[0], "y": end[1]},
    }


def _arc(center, radius, start, end, clockwise=False):
    return {
        "kind": "arc",
        "center": {"x": center[0], "y": center[1]},
        "radius": radius,
        "start_angle": start,
        "end_angle": end,
        "clockwise": clockwise,
    }


def _execute(segments, **kwargs) -> dict:
    result = execute_construction_plan(_plan(segments, **kwargs))
    return result["geometries"][0]


def _exact(geometry: dict) -> dict:
    exact = geometry.get("exact_composite")
    assert isinstance(exact, dict)
    return exact


def test_exact_line_and_arc_composite_keeps_native_members() -> None:
    geometry = _execute([
        _arc((0, 0), 1.0, 0.0, 180.0, False),
        _line((-1, 0), (1, 0)),
    ], closed=True)
    exact = _exact(geometry)
    assert exact["schema"] == "cad.exact-composite.v1"
    assert exact["authority"] == "exact_subgeometry"
    assert [m["kind"] for m in exact["segments"]] == ["arc", "line"]
    assert geometry["precision"] == "exact_subgeometry"
    assert geometry["vertices"]  # preview remains available
    assert exact["closed"] is True
    assert exact["junctions"][-1]["closing_joint"] is True
    assert all(joint["g0"] for joint in exact["junctions"])
    measured = measure_exact_composite(exact)
    assert measured["length_mm"] == pytest.approx(math.pi + 2.0, rel=1e-12)
    assert measured["signed_area_mm2"] == pytest.approx(math.pi / 2.0, rel=1e-10)


def test_arc_direction_wrap_major_minor_and_full_circle() -> None:
    cases = {
        "ccw_wrap": _execute([_arc((0, 0), 2.0, 350.0, 10.0, False)], closed=False,
                             allow_self_intersection=True),
        "cw_major": _execute([_arc((0, 0), 2.0, 350.0, 10.0, True)], closed=False,
                             allow_self_intersection=True),
        "cw_minor": _execute([_arc((0, 0), 2.0, 10.0, 350.0, True)], closed=False,
                             allow_self_intersection=True),
        "full": _execute([_arc((0, 0), 2.0, 0.0, 360.0, False)], closed=True,
                         allow_self_intersection=True),
    }
    wrap = cases["ccw_wrap"]["exact_composite"]["segments"][0]
    assert wrap["sweep_deg"] == pytest.approx(20.0)
    assert wrap["clockwise"] is False
    major = cases["cw_major"]["exact_composite"]["segments"][0]
    assert major["sweep_deg"] == pytest.approx(-340.0)
    assert major["clockwise"] is True
    minor = cases["cw_minor"]["exact_composite"]["segments"][0]
    assert minor["sweep_deg"] == pytest.approx(-20.0)
    full = cases["full"]["exact_composite"]["segments"][0]
    assert full["sweep_deg"] == pytest.approx(360.0)
    assert full["full_circle"] is True
    assert full["start_angle"] == pytest.approx(full["end_angle"] - 360.0)


def test_bezier_and_line_mixed_path_preserves_bezier_degree() -> None:
    geometry = _execute([
        {"kind": "bezier", "control_points": [
            {"x": 0, "y": 0}, {"x": 1, "y": 2}, {"x": 2, "y": 0},
        ]},
        _line((2, 0), (0, 0)),
    ], closed=True)
    exact = _exact(geometry)
    assert [m["kind"] for m in exact["segments"]] == ["bezier", "line"]
    bezier = exact["segments"][0]
    assert bezier["degree"] == 2
    assert len(bezier["control_points"]) == 3
    measured = measure_exact_composite(exact)
    # Sign follows the path direction: this Bezier runs left-to-right and the
    # closing line returns along the bottom, producing a clockwise loop.
    assert measured["signed_area_mm2"] == pytest.approx(-4.0 / 3.0, rel=1e-10)


def test_non_periodic_clamped_spline_path() -> None:
    geometry = _execute([
        {"kind": "spline", "degree": 3, "control_points": [
            {"x": 0, "y": 0}, {"x": 1, "y": 2}, {"x": 2, "y": 2}, {"x": 3, "y": 0},
        ]},
        _line((3, 0), (0, 0)),
    ], closed=True, allow_self_intersection=True)
    exact = _exact(geometry)
    spline = exact["segments"][0]
    assert spline["kind"] == "spline"
    assert spline["periodic"] is False
    assert spline["rational"] is False
    assert spline["degree"] == 3
    assert len(spline["knots"]) == len(spline["control_points"]) + spline["degree"] + 1
    measured = measure_exact_composite(exact)
    assert measured["length_mm"] > 3.0
    assert math.isfinite(measured["signed_area_mm2"])


def test_open_and_closed_path_flags_survive_measurement() -> None:
    open_geometry = _execute([_line((0, 0), (2, 0))], closed=False)
    closed_geometry = _execute([
        _line((0, 0), (2, 0)),
        _line((2, 0), (2, 2)),
        _line((2, 2), (0, 2)),
        _line((0, 2), (0, 0)),
    ], closed=True)
    open_exact = _exact(open_geometry)
    closed_exact = _exact(closed_geometry)
    assert open_exact["closed"] is False
    assert len(open_exact["junctions"]) == 0
    assert closed_exact["closed"] is True
    assert len(closed_exact["junctions"]) == 4
    assert measure_exact_composite(closed_exact)["closure_gap_mm"] == pytest.approx(0.0)


def test_inner_and_outer_boundary_orientation_controls_signed_area() -> None:
    outer = _execute([
        _line((0, 0), (10, 0)), _line((10, 0), (10, 10)),
        _line((10, 10), (0, 10)), _line((0, 10), (0, 0)),
    ], closed=True)
    inner = _execute([
        _line((2, 2), (2, 8)), _line((2, 8), (8, 8)),
        _line((8, 8), (8, 2)), _line((8, 2), (2, 2)),
    ], closed=True)
    outer_exact, inner_exact = _exact(outer), _exact(inner)
    assert measure_exact_composite(outer_exact)["signed_area_mm2"] == pytest.approx(100.0)
    assert measure_exact_composite(inner_exact)["signed_area_mm2"] == pytest.approx(-36.0)
    assert measure_exact_composite(outer_exact)["segment_kinds"] == ["line"] * 4


def test_wrong_connection_self_intersection_and_overlap_are_rejected() -> None:
    with pytest.raises(ConstructionPlanError) as disconnected:
        _execute([_line((0, 0), (1, 0)), _line((2, 0), (3, 0))], closed=False)
    assert disconnected.value.code == "disconnected_composite_path"

    with pytest.raises(ConstructionPlanError) as self_crossing:
        _execute([
            _line((0, 0), (2, 2)), _line((2, 2), (0, 2)),
            _line((0, 2), (2, 0)), _line((2, 0), (0, 0)),
        ], closed=True)
    assert self_crossing.value.code == "self_intersecting_composite_path"

    with pytest.raises(ConstructionPlanError) as duplicate:
        _execute([_line((0, 0), (2, 0)), _line((2, 0), (0, 0))], closed=False)
    assert duplicate.value.code == "duplicate_composite_segment"


def test_tangent_continuity_does_not_imply_c1_continuity() -> None:
    geometry = _execute([
        _line((0, 0), (1, 0)),
        _arc((1, 1), 1.0, 270.0, 360.0, False),
    ], closed=False)
    joint = _exact(geometry)["junctions"][0]
    assert joint["g0"] is True
    assert joint["g1"] is True
    assert joint["c1"] is False


def test_closed_path_last_to_first_wrong_connection_is_rejected() -> None:
    with pytest.raises(ConstructionPlanError) as error:
        _execute([_line((0, 0), (1, 0)), _line((1, 0), (2, 0))], closed=True)
    assert error.value.code == "open_composite_path"
    assert error.value.details["previous_segment"] == 2
    assert error.value.details["next_segment"] == 1


def test_schema_round_trip_preserves_exact_identity() -> None:
    """Schema round-trip only; project-store reload is covered separately."""
    geometry = _execute([
        _arc((0, 0), 4.0, 45.0, 315.0, False),
        _line((4 / math.sqrt(2), -4 / math.sqrt(2)),
              (4 / math.sqrt(2), 4 / math.sqrt(2))),
    ], closed=True, allow_self_intersection=True)
    payload = json.loads(json.dumps(geometry))
    restored = CadPolyline.model_validate(payload).model_dump(exclude_none=True)
    assert restored["geometry_id"] == geometry["geometry_id"]
    assert restored["exact_composite"]["logical_object_id"] == _exact(geometry)["logical_object_id"]
    assert restored["exact_composite"]["segments"] == _exact(geometry)["segments"]
    assert restored["exact_composite"]["junctions"] == _exact(geometry)["junctions"]
    assert restored["vertices"] == geometry["vertices"]


def test_dxf_round_trip_keeps_actual_curve_types(tmp_path: Path) -> None:
    geometry = _execute([
        _line((0, 0), (2, 0)),
        _arc((2, 1), 1.0, 270.0, 360.0, False),
        {"kind": "bezier", "control_points": [
            {"x": 3, "y": 1}, {"x": 4, "y": 3}, {"x": 5, "y": 1},
        ]},
        {"kind": "spline", "degree": 3, "control_points": [
            {"x": 5, "y": 1}, {"x": 6, "y": 2}, {"x": 7, "y": 2}, {"x": 8, "y": 1},
        ]},
        _line((8, 1), (9, 1)),
    ], closed=False, allow_self_intersection=True)
    data, warnings = export_dxf({
        "layers": [{"id": 1, "name": "EXACT"}],
        "lines": [geometry],
    })
    assert b"SECTION" in data[:32]
    path = tmp_path / "exact-roundtrip.dxf"
    path.write_bytes(data)
    parsed, parse_warnings = parse_dxf(path, "mm")
    kinds = [str(item.get("type")) for item in parsed["lines"]]
    assert kinds == ["line", "arc", "spline", "spline", "line"]  # no preview polyline
    line_start, arc, bezier, spline, line_end = parsed["lines"]
    assert line_start["start"]["x"] == pytest.approx(0.0)
    assert line_start["end"]["x"] == pytest.approx(2.0)
    assert arc["center"]["x"] == pytest.approx(2.0)
    assert arc["center"]["y"] == pytest.approx(1.0)
    assert arc["radius"] == pytest.approx(1.0)
    assert arc["start_angle"] == pytest.approx(270.0)
    assert arc["end_angle"] == pytest.approx(360.0)
    assert bezier["degree"] == 2
    assert [(p["x"], p["y"]) for p in bezier["control_points"]] == [
        (3.0, 1.0), (4.0, 3.0), (5.0, 1.0),
    ]
    assert spline["degree"] == 3
    assert [(p["x"], p["y"]) for p in spline["control_points"]] == [
        (5.0, 1.0), (6.0, 2.0), (7.0, 2.0), (8.0, 1.0),
    ]
    assert line_end["end"]["x"] == pytest.approx(9.0)
    assert warnings == []
    assert isinstance(parse_warnings, list)


def test_edit_only_changes_authorised_object_and_exact_arc() -> None:
    result = execute_construction_plan({
        "units": "mm",
        "steps": [
            {
                "op": "add_composite_path", "step_id": "a", "output_ref": "a",
                "semantic": _semantic("圆弧轮廓", "left"),
                "segments": [
                    _arc((0, 0), 2.0, 0.0, 180.0, False),
                    _line((-2, 0), (2, 0)),
                ], "closed": True,
            },
            {
                "op": "add_line", "step_id": "b", "output_ref": "b",
                "semantic": _semantic("保护对象", "right"),
                "start": {"x": 10, "y": 0}, "end": {"x": 12, "y": 0},
            },
        ],
    })
    source = [deepcopy(item) for item in result["geometries"]]
    protected_before = deepcopy(source[1])
    edit = parse_incremental_edit("把第1个图形逆时针旋转 90 度")
    assert edit is not None
    edited, error = edit_candidate_geometries(
        [{**source[0], "template_instance": 1}, {**source[1], "template_instance": 2}], edit,
    )
    assert error is None and edited is not None
    assert {k: v for k, v in edited[1].items() if k != "template_instance"} == protected_before
    arc = edited[0]["exact_composite"]["segments"][0]
    assert arc["start_angle"] == pytest.approx(90.0)
    assert arc["end_angle"] == pytest.approx(270.0)
    assert arc["sweep_deg"] == pytest.approx(180.0)
    assert measure_geometry(edited[0])["exact_signed_area_mm2"] == pytest.approx(
        measure_geometry(source[0])["exact_signed_area_mm2"], rel=1e-9,
    )


def test_controlled_mock_http_generation_and_edit_keep_exact_composite(tmp_path, monkeypatch) -> None:
    """Real /api/agent/chat entry points with a frozen structured plan.

    The mock only supplies the intent/plan.  Construction, acceptance,
    persistence, variant creation and edit verification run in production code.
    """
    from fastapi.testclient import TestClient

    from app import agent_http_service, agent_service
    from app.cad_construction_interpreter import interpret_construction_request
    from app.conversation_memory import ConversationMemoryStore
    from app.creative_projects import CreativeProjectStore
    from app.main import app

    source = "新建一个宽20毫米、高10毫米的闭合精确半圆轮廓"
    plan = {
        "schema_version": "cad.construction-plan.v1", "units": "m",
        "steps": [
            {
                "op": "add_composite_path", "step_id": "exact", "output_ref": "exact",
                "layer_id": 1, "semantic": {"label": "精确半圆轮廓", "object_id": "exact"},
                "segments": [
                    {"kind": "arc", "center": {"x": 0.0, "y": 0.0}, "radius": 0.01,
                     "start_angle": 0.0, "end_angle": 180.0, "clockwise": False},
                    {"kind": "line", "start": {"x": -0.01, "y": 0.0},
                     "end": {"x": 0.01, "y": 0.0}},
                ],
                "closed": True,
            },
        ],
        "assertions": [{
            "kind": "bounds_size", "assertion_id": "exact_extent",
            "target_ref": "exact", "width": 0.02, "height": 0.01,
            "tolerance": 1e-6,
        }],
    }
    payload = {
        "schema_version": "cad.construction-interpretation.v1",
        "is_construction_request": True, "plan": plan,
        "evidence_text": [source], "assumptions": [], "confidence": 0.99,
    }
    frozen = interpret_construction_request(
        source, model_callback=lambda *_: payload, force_structured_model=True,
    )
    assert frozen["status"] == "ready"
    store_path = Path(tmp_path) / "projects.json"
    store = CreativeProjectStore(store_path)
    memory = ConversationMemoryStore(Path(tmp_path) / "memory.json")
    state: dict[str, str | None] = {"phase": "create"}

    def route(*_args, **_kwargs):
        if state["phase"] == "create":
            return {"name": "drawing_design", "tool_family": "cad",
                    "operation": "create", "decision_source": "prod01_http_generation"}
        return {"name": "drawing_design", "tool_family": "cad",
                "operation": "modify", "decision_source": "incremental_cad_edit",
                "selected_project_id": state["project_id"],
                "selected_variant_id": state["variant_id"],
                "drawing_selection": {
                    "project_id": state["project_id"],
                    "variant_id": state["variant_id"],
                    "scope": "entity", "geometry_ids": [1], "instance_id": 1,
                }}

    monkeypatch.setattr(agent_service.robot_agent, "mode", "local")
    monkeypatch.setattr(agent_service.robot_agent, "api_keys", {})
    monkeypatch.setattr(agent_service.robot_agent, "resolve_intent", route)
    monkeypatch.setattr(agent_service.robot_agent, "_interpret_cad_construction_plan",
                        lambda _message, mode=None: deepcopy(frozen))
    monkeypatch.setattr(agent_service, "get_creative_project_store", lambda: store)
    monkeypatch.setattr(agent_http_service, "get_creative_project_store", lambda: store)
    monkeypatch.setattr(agent_service, "conversation_memory", memory)
    monkeypatch.setattr(agent_http_service, "conversation_memory", memory)

    client = TestClient(app)
    conversation = "prod01-exact-http"
    generated = client.post("/api/agent/chat", json={
        "message": source, "mode": "advanced",
        "conversation_id": conversation, "client_id": "prod01",
    })
    assert generated.status_code == 200
    body = generated.json()
    print(json.dumps({k: body.get(k) for k in (
        "ok", "project_id", "variant", "candidate_visibility", "active_variant_id",
    )}, ensure_ascii=False, default=str)[:1500])
    assert body["ok"] is True
    project_id = str(body["project_id"])
    saved = store.get(project_id)
    assert saved is not None
    parent = saved["variants"][0]
    exact_geometry = next(g for g in parent["geometries"] if g["id"] == 1)
    assert exact_geometry["precision"] == "exact_subgeometry"
    exact = exact_geometry["exact_composite"]
    assert [m["kind"] for m in exact["segments"]] == ["arc", "line"]
    assert exact["segments"][0]["sweep_deg"] == pytest.approx(180.0)
    assert exact["junctions"][-1]["closing_joint"] is True
    # The semantic sentence is not an independently provable geometric clause,
    # so production correctly asks for review instead of claiming completion.
    assert parent["acceptance_summary"]["geometry_validity"] == "passed"
    assert parent["acceptance_summary"]["assertion_status"] == "passed"
    assert parent["acceptance_summary"]["unverified_geometry_ids"] == []
    assert parent["acceptance_summary"]["status"] in {"passed", "review_required"}

    state.update(project_id=project_id, variant_id=str(parent["id"]), phase="edit")
    edited = client.post("/api/agent/chat", json={
        "message": "把选中的图形逆时针旋转90度", "mode": "advanced",
        "conversation_id": conversation, "client_id": "prod01",
        "project_id": project_id,
    })
    assert edited.status_code == 200
    edit_body = edited.json()
    assert edit_body["ok"] is True, edit_body.get("message")
    variant = edit_body["variant"]
    edited_exact = next(g for g in variant["geometries"] if g["id"] == 1)
    segment = edited_exact["exact_composite"]["segments"][0]
    assert segment["start_angle"] == pytest.approx(90.0)
    assert segment["end_angle"] == pytest.approx(270.0)
    assert segment["sweep_deg"] == pytest.approx(180.0)

    # A fresh store instance must reload the persisted authority and remain
    # editable; json.dumps/json.loads in the schema test is not a reload.
    reloaded = CreativeProjectStore(store_path)
    persisted = reloaded.get(project_id)
    assert persisted is not None
    persisted_variant = next(
        item for item in persisted["variants"] if str(item["id"]) == str(variant["id"])
    )
    persisted_exact = next(
        g for g in persisted_variant["geometries"] if g["id"] == 1
    )["exact_composite"]
    assert persisted_exact["segments"] == edited_exact["exact_composite"]["segments"]

    state.update(variant_id=str(variant["id"]), phase="edit")
    edited_again = client.post("/api/agent/chat", json={
        "message": "把选中的图形向右移动2毫米", "mode": "advanced",
        "conversation_id": conversation, "client_id": "prod01",
        "project_id": project_id,
    })
    assert edited_again.status_code == 200
    again_body = edited_again.json()
    assert again_body["ok"] is True, again_body.get("message")
    again_geometry = next(
        g for g in again_body["variant"]["geometries"] if g["id"] == 1
    )
    again_exact = again_geometry["exact_composite"]
    assert again_exact["segments"][0]["start_angle"] == pytest.approx(90.0)
    assert again_exact["segments"][0]["radius"] == pytest.approx(10.0)
    assert again_exact["segments"][1]["start"]["x"] > edited_exact["exact_composite"]["segments"][1]["start"]["x"]

    final_store = CreativeProjectStore(store_path).get(project_id)
    assert final_store is not None
    final_variant = next(
        item for item in final_store["variants"]
        if str(item["id"]) == str(again_body["variant"]["id"])
    )
    final_exact = next(
        g for g in final_variant["geometries"] if g["id"] == 1
    )["exact_composite"]
    assert final_exact["segments"] == again_exact["segments"]


def test_free_outline_layout_scales_exact_members_and_preview_together() -> None:
    plan = _plan([
        _arc((0, 0), 1.0, 0.0, 180.0, False),
        _line((-1, 0), (1, 0)),
    ], closed=True)
    plan["free_outline_layout"] = [{
        "target_ref": "path", "width": 4.0, "height": 2.0,
        "preserve_shape": True,
    }]
    geometry = execute_construction_plan(plan)["geometries"][0]
    exact = _exact(geometry)
    assert exact["segments"][0]["radius"] == pytest.approx(2.0)
    line = exact["segments"][1]
    assert math.dist(
        (line["start"]["x"], line["start"]["y"]),
        (line["end"]["x"], line["end"]["y"]),
    ) == pytest.approx(4.0)
    measured = exact_bounds(exact)
    assert measured["width_mm"] == pytest.approx(4.0)
    assert measured["height_mm"] == pytest.approx(2.0)
    public_bounds = construction_geometry_bounds([geometry])
    assert public_bounds["max_x"] - public_bounds["min_x"] == pytest.approx(4.0)
    assert construction_geometry_area([geometry]) == pytest.approx(2.0 * math.pi)


def test_non_uniform_exact_layout_is_rejected_without_mutating_source() -> None:
    plan = _plan([
        _arc((0, 0), 1.0, 0.0, 180.0, False),
        _line((-1, 0), (1, 0)),
    ], closed=True)
    plan["free_outline_layout"] = [{
        "target_ref": "path", "width": 4.0, "height": 1.0,
        "preserve_shape": False,
    }]
    snapshot = deepcopy(plan)
    with pytest.raises(ConstructionPlanError) as error:
        execute_construction_plan(plan)
    assert error.value.code == "unsupported_exact_composite_transform"
    assert plan == snapshot


def test_exact_composite_offset_is_explicitly_rejected_and_unchanged() -> None:
    geometry = _execute([
        _arc((0, 0), 1.0, 0.0, 180.0, False),
        _line((-1, 0), (1, 0)),
    ], closed=True)
    source = deepcopy(geometry)
    result, message = apply_selected_operation(
        [geometry], [geometry],
        {"operation": "offset", "distance_mm": 1.0, "offset_side": "outside"},
    )
    assert result is None
    assert "暂不支持" in message
    assert geometry == source


def test_duplicate_exact_path_gets_independent_authority_identity() -> None:
    geometry = _execute([
        _arc((0, 0), 1.0, 0.0, 180.0, False),
        _line((-1, 0), (1, 0)),
    ], closed=True)
    original = deepcopy(geometry)
    result, error = apply_selected_operation(
        [geometry], [geometry],
        {"operation": "duplicate", "direction": "右", "distance_mm": 10.0},
    )
    assert error is None and result is not None and len(result) == 2
    source, copy = result
    assert source["id"] != copy["id"]
    assert source["geometry_id"] != copy["geometry_id"]
    source_exact, copy_exact = _exact(source), _exact(copy)
    assert source_exact["geometry_id"] != copy_exact["geometry_id"]
    assert copy_exact["source_geometry_id"] == source_exact["geometry_id"]
    assert copy_exact["logical_object_id"] != source_exact["logical_object_id"]
    assert copy_exact["assembly_id"] == source_exact["assembly_id"]
    copy_exact["segments"][0]["radius"] = 99.0
    assert _exact(source) == original["exact_composite"]


def test_constraint_translation_moves_exact_members_and_preview_together() -> None:
    result = execute_construction_plan({
        "schema_version": "cad.construction-plan.v1", "units": "m",
        "steps": [
            {
                "op": "add_composite_path", "step_id": "path", "output_ref": "path",
                "semantic": _semantic("精确轮廓", "path"),
                "segments": [
                    {"kind": "line", "start": {"x": 0, "y": 0},
                     "end": {"x": 1, "y": 0}},
                ], "closed": False,
            },
            {
                "op": "add_line", "step_id": "ref", "output_ref": "ref",
                "semantic": _semantic("参考线", "ref"),
                "start": {"x": 5, "y": 0}, "end": {"x": 6, "y": 0},
            },
        ],
        "constraints": [{
            "kind": "center_distance", "constraint_id": "distance",
            "target_ref": "path", "reference_ref": "ref", "distance": 0.01,
        }],
    })
    geometry = result["geometries"][0]
    exact = _exact(geometry)
    expected_shift = (5500.0 - 10.0) - 500.0
    assert exact["segments"][0]["start"]["x"] == pytest.approx(expected_shift)
    assert exact["segments"][0]["end"]["x"] == pytest.approx(expected_shift + 1000.0)
    assert geometry["vertices"][0]["x"] == pytest.approx(expected_shift)


def test_measurement_recomputes_junctions_and_rejects_broken_structures() -> None:
    geometry = _execute([
        _line((0, 0), (2, 0)),
        _line((2, 0), (2, 2)),
        _line((2, 2), (0, 2)),
        _line((0, 2), (0, 0)),
    ], closed=True)
    exact = deepcopy(_exact(geometry))
    exact["junctions"] = [{"g0": False, "g1": False, "c1": False} for _ in exact["junctions"]]
    measured = measure_exact_composite(exact)
    assert measured["g0"] is True and measured["g1"] is False
    assert measured["junction_source"] == "remeasured_current_segments"
    assert all(item["g0"] for item in exact["junctions"])

    empty = deepcopy(exact)
    empty["segments"] = []
    with pytest.raises(ValueError):
        validate_exact_composite(empty)
    broken = deepcopy(exact)
    broken["segments"][-1]["end"] = {"x": 1.0, "y": 1.0}
    with pytest.raises(ValueError):
        measure_exact_composite(broken)
    nonfinite = deepcopy(exact)
    nonfinite["segments"][0]["parameter_interval"] = [0.0, float("nan")]
    with pytest.raises(ValueError):
        validate_exact_composite(nonfinite)


def test_exact_bounds_use_derivative_roots_not_control_hull() -> None:
    geometry = _execute([{
        "kind": "bezier", "control_points": [
            {"x": 0, "y": 0}, {"x": 1, "y": 2}, {"x": 2, "y": 0},
        ],
    }], closed=False)
    measured = exact_bounds(_exact(geometry))
    assert measured["max_y"] == pytest.approx(1.0)
    assert measured["method"] == "actual_exact_members"
    assert "conservative" not in measured["segment_methods"][0]


def test_spline_normalized_tangent_uses_parameter_span() -> None:
    exact = {
        "schema": "cad.exact-composite.v1", "authority": "exact_subgeometry",
        "geometry_id": "spline-span", "logical_object_id": "spline-span",
        "assembly_id": None, "closed": False, "units": "mm",
        "connection_tolerance_mm": 1e-6, "tangent_tolerance_deg": 1e-6,
        "segments": [
            {
                "kind": "spline", "degree": 3,
                "control_points": [
                    {"x": 0, "y": 0}, {"x": 0.5, "y": 0},
                    {"x": 1.5, "y": 0}, {"x": 2, "y": 0},
                ],
                "knots": [0, 0, 0, 0, 2, 2, 2, 2],
                "rational": False, "periodic": False,
                "member_index": 0, "parameter_interval": [0.0, 1.0],
            },
            {
                "kind": "line", "start": {"x": 2, "y": 0}, "end": {"x": 3.5, "y": 0},
                "member_index": 1, "parameter_interval": [0.0, 1.0],
            },
        ],
        "junctions": [{}], "segment_count": 2,
    }
    measured = measure_exact_composite(exact)
    assert measured["g1"] is True
    assert measured["c1"] is True