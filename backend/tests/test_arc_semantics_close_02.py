"""Close-02 evidence for arc invariants, source acceptance and requirement facts.

The tests use the real construction executor, deterministic edit executor,
source acceptance matcher and atomic requirement prover.  No model request is
made and no expected acceptance result is injected into production code.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from app.cad_atomic_requirement_proof import prove_general_requirement_clause
from app.cad_constraint_solver import _rotate as solve_rotate
from app.cad_construction import execute_construction_plan
from app.cad_geometric_predicates import measure_geometry
from app.cad_source_acceptance import verify_scoped_primitives
from app.cad_structure_contract import StructureContractError
from app.image_drawing_import import primitives_to_app_lines
from app.incremental_cad import edit_candidate_geometries, parse_incremental_edit


def _arc_plan(start: float, end: float, clockwise: bool | None) -> dict:
    step = {
        "op": "add_arc", "step_id": "arc-1", "output_ref": "arc-1",
        "layer_id": 1, "semantic": {"label": "圆弧"},
        "center": {"x": 0.0, "y": 0.0}, "radius": 10.0,
        "start_angle": start, "end_angle": end,
    }
    if clockwise is not None:
        step["clockwise"] = clockwise
    return {
        "schema_version": "cad.construction-plan.v1", "units": "mm",
        "steps": [step], "assertions": [],
    }


def _arc(start: float, end: float, clockwise: bool | None) -> dict:
    [geometry] = execute_construction_plan(_arc_plan(start, end, clockwise))["geometries"]
    return geometry


def _inventory(geometry: dict) -> list[dict]:
    measured = measure_geometry(geometry)
    assert measured is not None
    return [{
        "object_id": "arc-object", "object_type": "arc", "label": "圆弧",
        "kind": "arc", "geometries": [measured],
        "geometry_ids": [geometry["id"]], "step_id": None, "output_ref": None,
        "assembly_id": None, "assembly_label": None,
    }]


def _rotate_geometry(geometry: dict, degrees: float) -> dict:
    source = {**geometry, "template_instance": 1}
    edit = parse_incremental_edit(f"把图形逆时针旋转 {degrees} 度")
    assert edit is not None
    edited, error = edit_candidate_geometries([source], edit)
    assert error is None and edited is not None
    return edited[1] if len(edited) == 2 else edited[0]


def test_rotation_preserves_an_explicit_full_turn() -> None:
    rotated = _rotate_geometry(_arc(0.0, 360.0, False), 40.0)
    measured = measure_geometry(rotated)
    assert measured is not None
    assert measured["start_angle_deg"] == pytest.approx(40.0)
    assert measured["end_angle_deg"] == pytest.approx(400.0)
    assert measured["sweep_deg"] == pytest.approx(360.0)
    assert measured["clockwise"] is False
    assert measured["bounds"]["min_x"] == pytest.approx(-10.0)
    assert measured["bounds"]["max_x"] == pytest.approx(10.0)


def test_mirror_preserves_a_full_turn_and_reverses_direction() -> None:
    source = {**_arc(0.0, 360.0, False), "template_instance": 1}
    edited, error = edit_candidate_geometries([source], {
        "operation": "mirror", "instance": 1, "mirror_axis": "vertical",
    })
    assert error is None and edited is not None
    [original, mirrored] = edited
    assert original == source
    measured = measure_geometry(mirrored)
    assert measured is not None
    assert measured["start_angle_deg"] == pytest.approx(180.0)
    assert measured["end_angle_deg"] == pytest.approx(-180.0)
    assert measured["sweep_deg"] == pytest.approx(-360.0)
    assert measured["clockwise"] is True
    assert measured["bounds"]["min_x"] == pytest.approx(-10.0)
    assert measured["bounds"]["max_x"] == pytest.approx(10.0)


def test_mirror_uses_the_actual_arc_bounds_not_the_full_circle_centre() -> None:
    # Lower-right quarter: actual bounds centre is (5, -5), not the circle
    # centre (0, 0).  Mirroring about the divisor without an explicit coordinate
    # must move the reflected circle centre to (10, 0).
    source = {**_arc(0.0, -90.0, True), "template_instance": 1}
    edited, error = edit_candidate_geometries([source], {
        "operation": "mirror", "instance": 1, "mirror_axis": "vertical",
    })
    assert error is None and edited is not None
    [_, mirrored] = edited
    measured = measure_geometry(mirrored)
    assert measured is not None
    assert measured["center_mm"] == pytest.approx([10.0, 0.0])
    assert measured["start_angle_deg"] == pytest.approx(180.0)
    assert measured["end_angle_deg"] == pytest.approx(270.0)
    assert measured["sweep_deg"] == pytest.approx(90.0)
    assert measured["clockwise"] is False
    assert measured["bounds"]["min_x"] == pytest.approx(0.0)
    assert measured["bounds"]["max_x"] == pytest.approx(10.0)


def test_legacy_multi_turn_arc_survives_rotation_and_mirror() -> None:
    rotated = _rotate_geometry(_arc(0.0, 720.0, None), 40.0)
    measured = measure_geometry(rotated)
    assert measured is not None
    assert measured["start_angle_deg"] == pytest.approx(40.0)
    assert measured["end_angle_deg"] == pytest.approx(760.0)
    assert measured["sweep_deg"] == pytest.approx(720.0)
    assert measured["legacy_arc"] is True

    source = {**_arc(0.0, 720.0, None), "template_instance": 1}
    edited, error = edit_candidate_geometries([source], {
        "operation": "mirror", "instance": 1, "mirror_axis": "horizontal",
    })
    assert error is None and edited is not None
    [_, mirrored] = edited
    reflected = measure_geometry(mirrored)
    assert reflected is not None
    assert reflected["sweep_deg"] == pytest.approx(720.0)
    assert reflected["legacy_arc"] is True


def test_constraint_solver_rotation_preserves_a_full_turn() -> None:
    geometry = _arc(0.0, 360.0, False)
    solve_rotate(geometry, math.radians(40.0))
    measured = measure_geometry(geometry)
    assert measured is not None
    assert measured["start_angle_deg"] == pytest.approx(40.0)
    assert measured["end_angle_deg"] == pytest.approx(400.0)
    assert measured["sweep_deg"] == pytest.approx(360.0)


def test_image_import_preserves_a_full_turn_arc() -> None:
    primitive = SimpleNamespace(
        type="arc", center=(50.0, 50.0), radius=20.0, angular_span=360.0,
        clockwise=False, start_angle=0.0, end_angle=0.0, id=1, confidence=0.9,
    )
    [arc] = primitives_to_app_lines(
        [primitive], image_width_px=100, image_height_px=100,
        physical_width_mm=100.0,
    )
    measured = measure_geometry(arc)
    assert measured is not None
    assert measured["sweep_deg"] == pytest.approx(360.0)
    assert measured["clockwise"] is False
    assert measured["bounds"]["min_x"] == pytest.approx(30.0)
    assert measured["bounds"]["max_x"] == pytest.approx(70.0)


_SOURCE = (
    "弧1：圆弧，圆心(0,0)，半径10毫米，坐标单位毫米，"
    "起始角0度，终止角180度"
)


def test_source_acceptance_accepts_the_legacy_upper_semicircle() -> None:
    geometry = _arc(0.0, 180.0, False)
    result = verify_scoped_primitives(_SOURCE, [geometry])
    assert result["status"] != "failed"
    [check] = result["checks"]
    assert check["status"] == "passed"
    assert check["geometry_ids"] == [geometry["id"]]


def test_source_acceptance_rejects_the_opposite_semicircle() -> None:
    wrong = _arc(0.0, 180.0, True)
    assert measure_geometry(wrong)["sweep_deg"] == pytest.approx(-180.0)
    with pytest.raises(StructureContractError):
        verify_scoped_primitives(_SOURCE, [wrong])


def test_independent_clockwise_sweep_requirement_is_proven_from_geometry() -> None:
    geometry = _arc(0.0, -90.0, True)
    accepted = prove_general_requirement_clause(
        {"requirement": "绘制半径为10毫米的圆弧，起始角0度，顺时针扫过90度"},
        "", _inventory(geometry),
    )
    assert accepted is not None and accepted["status"] == "verified"
    span = next(c for c in accepted["checks"] if c["predicate"] == "arc_angular_span")
    assert span["expected"]["sweep_deg"] == pytest.approx(-90.0)

    rejected = prove_general_requirement_clause(
        {"requirement": "绘制半径为10毫米的圆弧，起始角0度，逆时针扫过90度"},
        "", _inventory(geometry),
    )
    assert rejected is not None and rejected["status"] == "failed"


def test_direction_and_sweep_are_mandatory_facts_even_without_a_pair() -> None:
    geometry = _arc(0.0, -210.0, True)
    result = prove_general_requirement_clause(
        {"requirement": "绘制半径为10毫米的圆弧，顺时针扫过210度"},
        "", _inventory(geometry),
    )
    assert result is not None and result["status"] == "verified"
    span = next(c for c in result["checks"] if c["predicate"] == "arc_angular_span")
    assert {"arc_sweep", "arc_direction"} <= set(span["covers"])
    coverage = next(
        c for c in result["checks"] if c["predicate"] == "mandatory_fact_coverage"
    )
    assert coverage["status"] == "verified"


def test_mirror_axis_uses_small_first_quadrant_arc_bounds() -> None:
    # A 30..60 degree arc at r=10 has true bounds 5..8.6603 on both axes.
    # Including the circle centre (0,0) would put the mirror axis at 4.3301
    # and move the reflected circle centre only to 8.6603 instead of 13.6603.
    source = {**_arc(30.0, 60.0, False), "template_instance": 1}
    edited, error = edit_candidate_geometries([source], {
        "operation": "mirror", "instance": 1, "mirror_axis": "vertical",
    })
    assert error is None and edited is not None
    [_, mirrored] = edited
    measured = measure_geometry(mirrored)
    assert measured is not None
    assert measured["center_mm"] == pytest.approx([13.660254, 0.0], abs=1e-4)
    assert measured["bounds"]["min_x"] == pytest.approx(5.0)
    assert measured["bounds"]["max_x"] == pytest.approx(8.660254, abs=1e-4)


def test_terminal_angle_with_clockwise_sweep_derives_start_and_keeps_end() -> None:
    geometry = _arc(180.0, 90.0, True)
    requirement = "绘制半径为10毫米的圆弧，终止角90度，顺时针扫过90度"
    accepted = prove_general_requirement_clause(
        {"requirement": requirement}, "", _inventory(geometry),
    )
    assert accepted is not None and accepted["status"] == "verified"
    span = next(c for c in accepted["checks"] if c["predicate"] == "arc_angular_span")
    assert span["expected"]["start_deg"] == pytest.approx(180.0)
    assert span["expected"]["end_deg"] == pytest.approx(90.0)
    assert span["expected"]["sweep_deg"] == pytest.approx(-90.0)
    assert span["expected"]["clockwise"] is True
    assert {"arc_end_angle", "arc_sweep", "arc_direction"} <= set(span["covers"])


def test_terminal_angle_with_sweep_rejects_the_opposite_trajectory() -> None:
    wrong = _arc(0.0, -90.0, True)
    result = prove_general_requirement_clause(
        {"requirement": "绘制半径为10毫米的圆弧，终止角90度，顺时针扫过90度"},
        "", _inventory(wrong),
    )
    assert result is not None and result["status"] == "failed"
    span = next(c for c in result["checks"] if c["predicate"] == "arc_angular_span")
    assert span["status"] == "failed"
    assert "arc_end_angle" in set(span["covers"])


def test_unparseable_terminal_angle_is_not_dropped_when_sweep_is_parseable() -> None:
    geometry = _arc(180.0, 90.0, True)
    result = prove_general_requirement_clause(
        {"requirement": "绘制半径为10毫米的圆弧，终止角约九十度，顺时针扫过90度"},
        "", _inventory(geometry),
    )
    assert result is not None and result["status"] == "failed"
    span = next(c for c in result["checks"] if c["predicate"] == "arc_angular_span")
    assert span["status"] == "failed"
    assert (span.get("detail") or {}).get("invalid") == "arc_requirement_unparsed"


@pytest.mark.parametrize("requirement, reason", [
    ("绘制半径为10毫米的圆弧，起始角0度，顺时针扫过0度", "arc_sweep_zero"),
    ("绘制半径为10毫米的圆弧，顺时针扫过400度", "arc_sweep_exceeds_one_turn"),
    ("绘制半径为10毫米的圆弧，从0度到720度，顺时针", "arc_sweep_exceeds_one_turn"),
    ("绘制半径为10毫米的圆弧，从0度到180度，顺时针和逆时针", "arc_direction_conflict"),
    ("绘制半径为10毫米的圆弧，扫过90度", "arc_direction_required"),
    ("绘制半径为10毫米的圆弧，起始角约九十度", "arc_requirement_unparsed"),
])
def test_invalid_or_unresolvable_arc_requirements_fail_closed(requirement, reason) -> None:
    # A body that would otherwise look plausible must not rescue the invalid
    # requirement through legacy strict=False normalisation.
    geometry = _arc(0.0, 180.0, None)
    result = prove_general_requirement_clause(
        {"requirement": requirement}, "", _inventory(geometry),
    )
    assert result is not None and result["status"] == "failed"
    span = next(c for c in result["checks"] if c["predicate"] == "arc_angular_span")
    assert span["status"] == "failed"
    detail = span.get("detail") or {}
    assert detail.get("invalid") == reason
    coverage = next(
        c for c in result["checks"] if c["predicate"] == "mandatory_fact_coverage"
    )
    assert coverage["status"] == "verified"


def test_http_arc_generation_and_edit_keep_signed_direction(tmp_path, monkeypatch) -> None:
    """Exercise the real /api/agent/chat generation and edit entry points.

    The controlled model callback only supplies a generic construction plan.
    Construction, measurement, source acceptance, persistence, target binding
    and edit verification are all executed by production code.
    """
    from copy import deepcopy
    from pathlib import Path

    from fastapi.testclient import TestClient

    from app import agent_http_service, agent_service
    from app.cad_construction_interpreter import interpret_construction_request
    from app.conversation_memory import ConversationMemoryStore
    from app.creative_projects import CreativeProjectStore
    from app.main import app

    source = "新建图纸，半径10毫米圆弧，圆心(0,0)，从0度到-90度顺时针"
    plan = {
        "schema_version": "cad.construction-plan.v1", "units": "m",
        "steps": [{
            "op": "add_arc", "step_id": "arc-1", "output_ref": "arc-1",
            "layer_id": 1, "semantic": {"label": "圆弧1"},
            "center": {"x": 0.0, "y": 0.0}, "radius": 0.01,
            "start_angle": 0.0, "end_angle": -90.0, "clockwise": True,
        }],
        "assertions": [],
    }
    payload = {
        "schema_version": "cad.construction-interpretation.v1",
        "is_construction_request": True, "plan": plan,
        "evidence_text": [source], "assumptions": [], "confidence": 0.99,
    }
    frozen = interpret_construction_request(
        source, model_callback=lambda *_: payload, force_structured_model=True
    )
    assert frozen["status"] == "ready"

    project_path = Path(tmp_path) / "projects.json"
    store = CreativeProjectStore(project_path)
    memory = ConversationMemoryStore(Path(tmp_path) / "memory.json")
    state: dict[str, str | None] = {"phase": "create"}

    def route(*_args, **_kwargs):
        if state["phase"] == "create":
            return {
                "name": "drawing_design", "tool_family": "cad",
                "operation": "create", "decision_source": "close02_http_generation",
            }
        return {
            "name": "drawing_design", "tool_family": "cad",
            "operation": "modify", "decision_source": "incremental_cad_edit",
            "selected_project_id": state["project_id"],
            "selected_variant_id": state["variant_id"],
            "drawing_selection": {
                "project_id": state["project_id"],
                "variant_id": state["variant_id"],
                "scope": "entity", "geometry_ids": [1], "instance_id": 1,
            },
        }

    monkeypatch.setattr(agent_service.robot_agent, "mode", "local")
    monkeypatch.setattr(agent_service.robot_agent, "api_keys", {})
    monkeypatch.setattr(agent_service.robot_agent, "resolve_intent", route)
    monkeypatch.setattr(
        agent_service.robot_agent, "_interpret_cad_construction_plan",
        lambda _message, mode=None: deepcopy(frozen),
    )
    monkeypatch.setattr(agent_service, "get_creative_project_store", lambda: store)
    monkeypatch.setattr(agent_http_service, "get_creative_project_store", lambda: store)
    monkeypatch.setattr(agent_service, "conversation_memory", memory)
    monkeypatch.setattr(agent_http_service, "conversation_memory", memory)

    client = TestClient(app)
    conversation = "close02-arc-http"
    generated = client.post("/api/agent/chat", json={
        "message": source, "mode": "advanced",
        "conversation_id": conversation, "client_id": "close02",
    })
    assert generated.status_code == 200
    body = generated.json()
    assert body["ok"] is True
    assert body["candidate_visibility"]["status"] == "visible"
    project_id = str(body["project_id"])
    saved = store.get(project_id)
    assert saved is not None
    parent = saved["variants"][0]
    [parent_arc] = parent["geometries"]
    assert parent_arc["clockwise"] is True
    assert parent_arc["start_angle"] == pytest.approx(0.0)
    assert parent_arc["end_angle"] == pytest.approx(-90.0)
    assert parent["acceptance_summary"]["status"] == "passed"
    assert measure_geometry(parent_arc)["sweep_deg"] == pytest.approx(-90.0)

    state.update(
        project_id=project_id, variant_id=str(parent["id"]), phase="edit"
    )
    edited = client.post("/api/agent/chat", json={
        "message": "把选中的圆弧逆时针旋转40度", "mode": "advanced",
        "conversation_id": conversation, "client_id": "close02",
        "project_id": project_id,
    })
    assert edited.status_code == 200
    edit_body = edited.json()
    assert edit_body["ok"] is True
    assert edit_body["candidate_visibility"]["status"] == "visible"
    assert edit_body["variant"]["parent_version_id"] == parent["id"]
    [edited_arc] = edit_body["variant"]["geometries"]
    assert edited_arc["clockwise"] is True
    assert edited_arc["start_angle"] == pytest.approx(40.0)
    assert edited_arc["end_angle"] == pytest.approx(-50.0)
    measured = measure_geometry(edited_arc)
    assert measured["sweep_deg"] == pytest.approx(-90.0)
    assert measured["clockwise"] is True

    reopened = CreativeProjectStore(project_path).get(project_id)
    assert reopened is not None
    assert len(reopened["variants"]) == 2
    reloaded = next(
        item for item in reopened["variants"]
        if item["id"] == edit_body["variant"]["id"]
    )
    [reloaded_arc] = reloaded["geometries"]
    assert reloaded_arc["clockwise"] is True
    assert reloaded_arc["start_angle"] == pytest.approx(40.0)
    assert reloaded_arc["end_angle"] == pytest.approx(-50.0)
    assert measure_geometry(reloaded_arc)["sweep_deg"] == pytest.approx(-90.0)
    [unchanged] = next(
        item for item in reopened["variants"] if item["id"] == parent["id"]
    )["geometries"]
    assert unchanged["start_angle"] == pytest.approx(0.0)
    assert unchanged["end_angle"] == pytest.approx(-90.0)

    drawing = client.post("/api/drawings/import-json", json={
        "name": f"close02_arc_{state['variant_id'][:8]}",
        "payload": {
            "schema_version": "1.0", "unit": "mm",
            "lines": [{**reloaded_arc, "role": "printing",
                       "path_semantic": "DRAW"}],
        },
    })
    assert drawing.status_code == 200 and drawing.json()["ok"] is True
    file_name = drawing.json()["file_name"]
    exported = client.get(f"/api/drawings/{file_name}/export-dxf")
    assert exported.status_code == 200
    assert b"SECTION" in exported.content[:40]
    uploaded = client.post(
        "/api/drawings/import-cad",
        files={"file": ("close02_arc.dxf", exported.content, "application/dxf")},
        params={"unit": "mm"},
    )
    assert uploaded.status_code == 200 and uploaded.json()["ok"] is True
    import_token = uploaded.json()["import_token"]
    filtered = client.post("/api/drawings/import-cad/filtered", json={
        "import_token": import_token, "roles": {"1": "DRAW"},
    })
    assert filtered.status_code == 200 and filtered.json()["ok"] is True
    readback = client.get(f"/api/drawings/{filtered.json()['file_name']}")
    assert readback.status_code == 200
    [roundtrip_arc] = readback.json()["geometries"]
    assert roundtrip_arc["clockwise"] is True
    # DXF bulge storage has finite precision; direction must remain exact.  A
    # 0.0022 degree residual is 0.0004 mm at r=10 mm, far below drawing
    # tolerance, while the signed sweep is still proof of the trajectory.
    assert roundtrip_arc["start_angle"] == pytest.approx(40.0, abs=0.01)
    assert roundtrip_arc["end_angle"] == pytest.approx(-50.0, abs=0.01)
    assert measure_geometry(roundtrip_arc)["sweep_deg"] == pytest.approx(-90.0, abs=0.01)


def test_independent_start_and_end_angles_are_both_mandatory() -> None:
    requirement = "绘制半径为10毫米的圆弧，起始角0度，终止角90度"
    accepted = prove_general_requirement_clause(
        {"requirement": requirement}, "", _inventory(_arc(0.0, 90.0, None)),
    )
    assert accepted is not None and accepted["status"] == "verified"
    span = next(c for c in accepted["checks"] if c["predicate"] == "arc_angular_span")
    assert "arc_angles" in set(span["covers"])

    rejected = prove_general_requirement_clause(
        {"requirement": requirement}, "", _inventory(_arc(0.0, -90.0, True)),
    )
    assert rejected is not None and rejected["status"] == "failed"
    failed = next(c for c in rejected["checks"] if c["predicate"] == "arc_angular_span")
    assert failed["status"] == "failed"
    assert failed["actual"]["sweep_deg"] == pytest.approx(-90.0)


def test_end_angle_only_requirement_is_not_silently_ignored() -> None:
    requirement = "绘制半径为10毫米的圆弧，终止角90度"
    result = prove_general_requirement_clause(
        {"requirement": requirement}, "", _inventory(_arc(0.0, 90.0, None)),
    )
    assert result is not None and result["status"] == "verified"
    span = next(c for c in result["checks"] if c["predicate"] == "arc_angular_span")
    assert "arc_end_angle" in set(span["covers"])
    rejected = prove_general_requirement_clause(
        {"requirement": requirement}, "", _inventory(_arc(0.0, 120.0, None)),
    )
    assert rejected is not None and rejected["status"] == "failed"
