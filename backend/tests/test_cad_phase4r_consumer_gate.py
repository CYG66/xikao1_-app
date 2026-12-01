"""Phase 4-R precision-consumer gate tests.

These tests exercise the production acceptance entry points with synthetic
precision evidence.  They deliberately do not assert that a discrete sample
value is a continuous upper bound, and they do not lower any acceptance
tolerance.
"""
from __future__ import annotations

import math

import pytest
from shapely.geometry import Polygon

from app import cad_path_relation_acceptance as path_acceptance
from app import cad_repetition_acceptance as repetition
from app import cad_semantic_dispatch as semantic_dispatch
from app.cad_path_relation_acceptance import measure_closed_boundary
from app.cad_geometric_predicates import mirror_symmetry
from app.cad_repetition_acceptance import verify_repetition_requirements
from app.cad_structure_contract import StructureContractError


TOOTH_TEXT = "生成一个齿轮轮廓，外径2米，8个齿，齿根圆直径1.5米，各齿齿顶角宽15度"


def _gear_polygon(*, first_tip_width=15.0):
    points = []
    for i in range(8):
        width = first_tip_width if i == 0 else 15.0
        for delta, radius in [
            (-width / 2.0, 1000.0),
            (width / 2.0, 1000.0),
            (15.0, 750.0),
            (30.0, 750.0),
        ]:
            angle = math.radians(i * 45.0 + delta)
            points.append((radius * math.cos(angle), radius * math.sin(angle)))
    return Polygon(points)


def _fake_tooth_boundary(polygon, position_bound=0.2):
    evidence = {
        "schema": "cad.boundary-measurement.v1",
        "certified": True,
        "position_certified": True,
        "position_error_bound_mm": position_bound,
        "endpoint_snap_error_mm": position_bound,
        "topology_uncertainty_mm": position_bound,
        "verification_level": "bounded_measurement",
    }

    class Boundary:
        certified = True

        def __init__(self):
            self.polygon = polygon

        def evidence(self):
            return dict(evidence)

    return Boundary()


def test_tooth_tip_angle_consumes_position_angle_margin(monkeypatch):
    polygon = _gear_polygon()
    boundary = _fake_tooth_boundary(polygon, position_bound=0.05)
    monkeypatch.setattr(
        path_acceptance, "measure_closed_boundary", lambda geometries: boundary
    )

    # A 0.05 mm outline bound, plus the conservative uncertainty allowance for
    # the candidate centre, leaves less than 0.03 degree for the 15 degree
    # tooth angle.  The centre is still reported as a candidate, never as a
    # proven theoretical centre.
    result = verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])
    tip = next(check for check in result["checks"] if check["name"] == "齿顶角宽")
    assert tip["measurements"]["tolerance_degrees"] < 0.03
    assert tip["measurements"]["position_angle_margin_degrees"] > 0.02
    assert tip["measurements"]["center_error_bound_mm"] is None

    bad = _fake_tooth_boundary(_gear_polygon(first_tip_width=15.03), position_bound=0.05)
    monkeypatch.setattr(
        path_acceptance, "measure_closed_boundary", lambda geometries: bad
    )
    with pytest.raises(StructureContractError, match="齿顶角宽"):
        verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])

    exhausted = _fake_tooth_boundary(_gear_polygon(), position_bound=0.5)
    monkeypatch.setattr(
        path_acceptance, "measure_closed_boundary", lambda geometries: exhausted
    )
    with pytest.raises(StructureContractError, match="精度预算|耗尽"):
        verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])


def test_rotation_relation_uses_full_outline_continuous_hausdorff(monkeypatch):
    boundary = _fake_tooth_boundary(_gear_polygon(), position_bound=0.05)
    monkeypatch.setattr(
        path_acceptance, "measure_closed_boundary", lambda geometries: boundary
    )
    result = verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])
    rotation = next(
        check for check in result["checks"] if check["name"] == "齿形旋转重复关系"
    )
    measurements = rotation["measurements"]
    assert measurements["method"] == "full_outline_continuous_hausdorff_rotation"
    assert measurements["hausdorff_role"] == "continuous_upper_bound"
    assert measurements["center_source"] == "outer_tip_vertex_mean_candidate"
    assert measurements["center_status"] == "candidate_measured_center"
    assert measurements["center_error_bound_mm"] is None
    assert measurements["three_state_verdict"] == "verified"
    assert (
        measurements["hausdorff_upper_bound_mm"] + measurements["propagation_error_mm"]
        <= measurements["distance_epsilon_mm"]
    )
    assert measurements["period_degrees"] == pytest.approx(45.0)


def test_endpoint_snap_error_is_part_of_closed_boundary_evidence():
    geometries = [
        {
            "id": 1,
            "type": "line",
            "start": {"x": 0.0, "y": 0.0},
            "end": {"x": 10.0, "y": 0.0},
        },
        {
            "id": 2,
            "type": "line",
            "start": {"x": 10.2, "y": 0.0},
            "end": {"x": 10.2, "y": 10.0},
        },
        {
            "id": 3,
            "type": "line",
            "start": {"x": 10.2, "y": 10.0},
            "end": {"x": 0.0, "y": 10.0},
        },
        {
            "id": 4,
            "type": "line",
            "start": {"x": 0.0, "y": 10.0},
            "end": {"x": 0.0, "y": 0.0},
        },
    ]
    measurement = measure_closed_boundary(geometries)
    evidence = measurement.evidence()
    assert evidence["endpoint_snap_error_mm"] == pytest.approx(0.2)
    assert evidence["position_error_bound_mm"] == pytest.approx(0.2)
    assert evidence["length_error_bound_mm"] is None
    assert evidence["verification_level"] != "exact"


def test_path_relation_endpoint_budget_fails_closed(monkeypatch):
    bound_mm = 0.6
    evidence = {
        "method": "exact_vertices",
        "verification_level": "exact",
        "certified": True,
        "position_error_bound_mm": bound_mm,
        "length_error_bound_mm": 0.0,
        "area_error_bound_mm2": 0.0,
        "topology_uncertainty_mm": bound_mm,
    }

    def fake_points(geometry, tolerance_mm):
        if geometry["id"] == 1:
            return [(0.0, 0.0), (1000.0, 0.0)], dict(evidence)
        return [(1000.0, 0.0), (1000.0, 1000.0)], dict(evidence)

    monkeypatch.setattr(
        path_acceptance, "_boundary_points_mm_with_evidence", fake_points
    )
    geometries = [
        {"id": 1, "type": "polyline", "closed": False},
        {"id": 2, "type": "polyline", "closed": False},
    ]
    with pytest.raises(StructureContractError, match="精度预算"):
        path_acceptance.verify_path_relations("画一条S形曲线", geometries)


def test_mirror_symmetry_reports_a_certified_continuous_upper_bound():
    points = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
    result = mirror_symmetry(points, 50.0, tolerance_mm=0.5)
    assert result["status"] == "verified"
    assert result["hausdorff_bound_method"] == "uniform_sampling_with_lipschitz_margin"
    assert result["hausdorff_upper_bound_mm"] <= 0.5
    assert result["hausdorff_lower_bound_mm"] == pytest.approx(0.0)
    assert result["max_error_mm"] == pytest.approx(
        result["hausdorff_upper_bound_mm"]
    )


def test_rejected_exact_composite_area_is_not_certified(monkeypatch):
    from app import cad_topology_facts

    monkeypatch.setattr(
        semantic_dispatch,
        "_outline_points_with_evidence",
        lambda g: (
            [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0)],
            {
                "method": "certified_exact_member_sampling",
                "certified": True,
                "position_error_bound_mm": 0.01,
            },
        ),
    )
    monkeypatch.setattr(cad_topology_facts, "has_exact_composite", lambda g: True)
    monkeypatch.setattr(
        cad_topology_facts,
        "exact_composite_facts",
        lambda g: {"status": "rejected", "area_mm2": 100.0},
    )
    _, evidence = semantic_dispatch._closed_outline_with_evidence(
        [{"id": 1, "type": "polyline", "closed": True}]
    )
    assert evidence["area_certified"] is False
    assert evidence["area_error_bound_mm2"] is None
    assert evidence["verification_level"] == "unsupported"
    assert evidence["certified"] is True


def test_area_certification_does_not_override_point_certification(monkeypatch):
    from app.cad_construction import execute_construction_plan

    plan = {
        "schema_version": "cad.construction-plan.v1",
        "units": "m",
        "steps": [{
            "op": "add_composite_path",
            "step_id": "s",
            "output_ref": "s",
            "closed": True,
            "samples_per_curve": 16,
            "semantic": {"object_type": "drawing_part", "label": "square"},
            "segments": [
                {"kind": "line", "start": {"x": 0, "y": 0}, "end": {"x": 2, "y": 0}},
                {"kind": "line", "start": {"x": 2, "y": 0}, "end": {"x": 2, "y": 2}},
                {"kind": "line", "start": {"x": 2, "y": 2}, "end": {"x": 0, "y": 2}},
                {"kind": "line", "start": {"x": 0, "y": 2}, "end": {"x": 0, "y": 0}},
            ],
        }],
    }
    geometry = execute_construction_plan(plan)["geometries"][0]
    monkeypatch.setattr(
        semantic_dispatch,
        "_outline_points_with_evidence",
        lambda g: (
            [(0.0, 0.0), (2000.0, 0.0), (2000.0, 2000.0), (0.0, 2000.0)],
            {
                "method": "sampled_diagnostic",
                "verification_level": "sampled_diagnostic",
                "certified": False,
                "position_error_bound_mm": None,
            },
        ),
    )
    _, evidence = semantic_dispatch._closed_outline_with_evidence([geometry])
    assert evidence["area_certified"] is True
    assert evidence["certified"] is False
    assert evidence["selection_scope"] == "area_only"
