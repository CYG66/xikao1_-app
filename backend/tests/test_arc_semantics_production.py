"""Production-path evidence for the unified arc direction contract.

These tests exercise the real construction executor, preview sampler, geometric
measurement, deterministic edit executor, DXF writer/reader, and the public HTTP
drawing import/export routes.  No model request is made.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.arc_semantics import ArcSemanticsError, resolve_arc
from app.cad_atomic_requirement_proof import prove_general_requirement_clause
from app.cad_construction import execute_construction_plan
from app.cad_geometric_predicates import measure_geometry
from app.cad_import import parse_dxf
from app.drawing_store import preview_paths
from app.incremental_cad import edit_candidate_geometries, parse_incremental_edit
from app.main import app


def _arc_plan(*, clockwise: bool | None, assert_bounds: bool = True) -> dict:
    step = {
        "op": "add_arc", "step_id": "arc-1", "output_ref": "arc-1",
        "layer_id": 1, "semantic": {"label": "clockwise arc"},
        "center": {"x": 0.0, "y": 0.0}, "radius": 10.0,
        "start_angle": 0.0, "end_angle": -90.0,
    }
    if clockwise is not None:
        step["clockwise"] = clockwise
    assertions = []
    if assert_bounds:
        assertions.append({
            "kind": "bounds_size", "assertion_id": "arc-bounds",
            "target_ref": "arc-1", "width": 10.0, "height": 10.0,
        })
    return {
        "schema_version": "cad.construction-plan.v1", "units": "mm",
        "steps": [step], "assertions": assertions,
    }


def test_construction_measurement_and_preview_follow_the_same_cw_arc() -> None:
    result = execute_construction_plan(_arc_plan(clockwise=True))
    [geometry] = result["geometries"]

    assert geometry["clockwise"] is True
    measured = measure_geometry(geometry)
    assert measured is not None
    assert measured["clockwise"] is True
    assert measured["legacy_arc"] is False
    assert measured["sweep_deg"] == pytest.approx(-90.0)
    # A clockwise quarter arc from 0 to -90 is the lower-right quarter.
    assert measured["bounds"]["min_x"] == pytest.approx(0.0, abs=1e-9)
    assert measured["bounds"]["min_y"] == pytest.approx(-10.0)
    assert measured["bounds"]["max_x"] == pytest.approx(10.0)
    assert measured["bounds"]["max_y"] == pytest.approx(0.0, abs=1e-9)

    [path] = preview_paths({"lines": [geometry]})
    start_x, start_y = path[0]
    second_x, second_y = path[1]
    end_x, end_y = path[-1]
    assert start_x == pytest.approx(0.01)  # preview is expressed in metres
    assert start_y == pytest.approx(0.0, abs=1e-12)
    assert second_y < start_y  # preview travels clockwise into negative Y
    assert end_x == pytest.approx(0.0, abs=1e-9)
    assert end_y == pytest.approx(-0.01)


def test_omitting_direction_preserves_the_legacy_positive_sweep_shape() -> None:
    result = execute_construction_plan(_arc_plan(clockwise=None, assert_bounds=False))
    [geometry] = result["geometries"]

    assert "clockwise" not in geometry
    measured = measure_geometry(geometry)
    assert measured is not None
    assert measured["clockwise"] is None
    assert measured["legacy_arc"] is True
    assert measured["sweep_deg"] == pytest.approx(270.0)


def test_deterministic_rotation_keeps_direction_and_updates_both_angles() -> None:
    [source] = execute_construction_plan(_arc_plan(clockwise=True))["geometries"]
    source = {**source, "template_instance": 1}
    edit = parse_incremental_edit("把图形逆时针旋转 90 度")
    assert edit is not None

    edited, error = edit_candidate_geometries([source], edit)
    assert error is None
    assert edited is not None
    [rotated] = edited
    assert rotated["clockwise"] is True
    measured = measure_geometry(rotated)
    assert measured is not None
    assert measured["start_angle_deg"] == pytest.approx(90.0)
    assert measured["end_angle_deg"] == pytest.approx(0.0)
    assert measured["sweep_deg"] == pytest.approx(-90.0)
    assert measured["bounds"]["min_x"] == pytest.approx(0.0, abs=1e-9)
    assert measured["bounds"]["min_y"] == pytest.approx(0.0, abs=1e-9)
    assert measured["bounds"]["max_x"] == pytest.approx(10.0)
    assert measured["bounds"]["max_y"] == pytest.approx(10.0)


def test_vertical_mirror_reverses_direction_and_keeps_the_reflected_trajectory() -> None:
    [source] = execute_construction_plan(_arc_plan(clockwise=True))["geometries"]
    source = {**source, "template_instance": 1}

    edited, error = edit_candidate_geometries([source], {
        "operation": "mirror", "instance": 1, "mirror_axis": "vertical",
        "mirror_coordinate_mm": 0.0,
    })
    assert error is None
    assert edited is not None
    [original, mirrored] = edited
    assert original == source  # the source instance is untouched

    assert mirrored["clockwise"] is False
    measured = measure_geometry(mirrored)
    assert measured is not None
    assert measured["start_angle_deg"] == pytest.approx(180.0)
    assert measured["end_angle_deg"] == pytest.approx(270.0)
    assert measured["sweep_deg"] == pytest.approx(90.0)
    # The lower-right clockwise quarter reflects into the lower-left quarter.
    assert measured["bounds"]["min_x"] == pytest.approx(-10.0)
    assert measured["bounds"]["max_x"] == pytest.approx(0.0, abs=1e-9)
    assert measured["bounds"]["min_y"] == pytest.approx(-10.0)
    assert measured["bounds"]["max_y"] == pytest.approx(0.0, abs=1e-9)


def _arc_inventory(geometry: dict) -> list[dict]:
    measured = measure_geometry(geometry)
    assert measured is not None
    return [{
        "object_id": "arc-object", "object_type": "arc", "label": "圆弧",
        "kind": "arc", "geometries": [measured], "geometry_ids": [geometry["id"]],
        "step_id": None, "output_ref": None,
        "assembly_id": None, "assembly_label": None,
    }]


def test_atomic_proof_accepts_the_measured_direction_and_rejects_the_opposite() -> None:
    [geometry] = execute_construction_plan(_arc_plan(clockwise=True))["geometries"]
    inventory = _arc_inventory(geometry)

    accepted = prove_general_requirement_clause(
        {"requirement": "绘制半径为10毫米的圆弧，从0度到-90度顺时针"}, "",
        inventory,
    )
    assert accepted is not None
    assert accepted["status"] == "verified"

    rejected = prove_general_requirement_clause(
        {"requirement": "绘制半径为10毫米的圆弧，从0度到-90度逆时针"}, "",
        inventory,
    )
    assert rejected is not None
    assert rejected["status"] == "failed"
    span = next(
        check for check in rejected["checks"] if check["predicate"] == "arc_angular_span"
    )
    assert span["status"] == "failed"
    assert span["actual"]["sweep_deg"] == pytest.approx(-90.0)
    assert span["actual"]["clockwise"] is True


def test_conflicting_direction_and_zero_sweep_are_rejected_by_generation() -> None:
    plan = _arc_plan(clockwise=True)
    plan["steps"][0]["end_angle"] = 0.0

    with pytest.raises(Exception) as raised:
        execute_construction_plan(plan)
    assert "arc_zero_sweep" in str(raised.value)

    with pytest.raises(ArcSemanticsError) as direct:
        resolve_arc(0.0, 720.0, True)
    assert direct.value.code == "arc_sweep_exceeds_one_turn"


def test_composite_path_arc_uses_the_same_signed_trajectory() -> None:
    plan = {
        "units": "mm",
        "steps": [{
            "op": "add_composite_path", "step_id": "path-1", "output_ref": "path-1",
            "layer_id": 1, "semantic": {"label": "clockwise composite arc"},
            "closed": False, "samples_per_curve": 8,
            "segments": [{
                "kind": "arc", "center": {"x": 0.0, "y": 0.0}, "radius": 10.0,
                "start_angle": 0.0, "end_angle": -90.0, "clockwise": True,
            }],
        }],
    }
    [geometry] = execute_construction_plan(plan)["geometries"]
    assert geometry["type"] == "polyline"
    assert geometry["closed"] is False
    vertices = geometry["vertices"]
    assert vertices[0]["x"] == pytest.approx(10.0)
    assert vertices[0]["y"] == pytest.approx(0.0, abs=1e-9)
    assert vertices[1]["y"] < 0.0
    assert vertices[-1]["x"] == pytest.approx(0.0, abs=1e-8)
    assert vertices[-1]["y"] == pytest.approx(-10.0)
    assert all(
        (point["x"] ** 2 + point["y"] ** 2) ** 0.5 == pytest.approx(10.0, abs=1e-8)
        for point in vertices
    )


def test_dxf_positive_and_negative_bulge_import_keep_signed_direction(tmp_path) -> None:
    import ezdxf

    document = ezdxf.new()
    modelspace = document.modelspace()
    # Quarter-circle bulges: positive is counter-clockwise, negative clockwise.
    modelspace.add_lwpolyline(
        [(0.0, 0.0, 0.41421356237309503), (10.0, 0.0, 0.0)],
        format="xyb", dxfattribs={"layer": "DRAW"},
    )
    modelspace.add_lwpolyline(
        [(0.0, 20.0, -0.41421356237309503), (10.0, 20.0, 0.0)],
        format="xyb", dxfattribs={"layer": "DRAW"},
    )
    path = tmp_path / "bulge_roundtrip.dxf"
    document.saveas(path)

    payload, _warnings = parse_dxf(path, "mm")
    arcs = sorted(
        (line for line in payload["lines"] if line["type"] == "arc"),
        key=lambda line: line["center"]["y"],
    )
    assert len(arcs) == 2
    positive, negative = arcs
    assert positive["clockwise"] is False
    assert negative["clockwise"] is True
    assert measure_geometry(positive)["sweep_deg"] == pytest.approx(90.0, abs=1e-3)
    assert measure_geometry(negative)["sweep_deg"] == pytest.approx(-90.0, abs=1e-3)


def test_http_import_readback_dxf_roundtrip_preserves_cw_arc() -> None:
    client = TestClient(app)
    suffix = uuid.uuid4().hex[:10]
    payload = {
        "schema_version": "1.0", "unit": "mm",
        "lines": [{
            "id": 1, "type": "arc", "layer_id": 1,
            "role": "printing", "path_semantic": "DRAW",
            "center": {"x": 0.0, "y": 0.0, "z": 0.0},
            "radius": 10.0, "start_angle": 30.0, "end_angle": -60.0,
            "clockwise": True,
        }],
    }

    imported = client.post("/api/drawings/import-json", json={
        "name": f"arc_http_{suffix}", "payload": payload,
    })
    assert imported.status_code == 200
    imported_body = imported.json()
    assert imported_body["ok"] is True
    file_name = imported_body["file_name"]

    readback = client.get(f"/api/drawings/{file_name}")
    assert readback.status_code == 200
    [arc] = readback.json()["geometries"]
    assert arc["clockwise"] is True
    assert arc["start_angle"] == pytest.approx(30.0)
    assert arc["end_angle"] == pytest.approx(-60.0)

    exported = client.get(f"/api/drawings/{file_name}/export-dxf")
    assert exported.status_code == 200
    assert b"SECTION" in exported.content[:40]

    uploaded = client.post(
        "/api/drawings/import-cad",
        files={"file": (f"arc_roundtrip_{suffix}.dxf", exported.content, "application/dxf")},
        params={"unit": "mm"},
    )
    assert uploaded.status_code == 200
    upload_body = uploaded.json()
    assert upload_body["ok"] is True
    assert upload_body["requires_layer_selection"] is True

    filtered = client.post("/api/drawings/import-cad/filtered", json={
        "import_token": upload_body["import_token"],
        "roles": {"1": "DRAW"},
    })
    assert filtered.status_code == 200
    filtered_body = filtered.json()
    assert filtered_body["ok"] is True

    roundtrip = client.get(f"/api/drawings/{filtered_body['file_name']}")
    assert roundtrip.status_code == 200
    [arc_roundtrip] = roundtrip.json()["geometries"]
    assert arc_roundtrip["type"] == "arc"
    assert arc_roundtrip["clockwise"] is True
    assert arc_roundtrip["start_angle"] == pytest.approx(30.0, abs=1e-3)
    assert arc_roundtrip["end_angle"] == pytest.approx(-60.0, abs=1e-3)
