"""Phase 4-R precision acceptance tests.

The expected values are derived independently from the analytic geometry:

* a circular arc of radius R and sweep S sampled into n equal chords has
  sagitta ``R * (1 - cos(S / (2n)))``;
* the same arc has length error ``R * S**3 / (24 * n**2)`` and area error
  ``R**2 * S**3 / (12 * n**2)`` for the chord polygon;
* a 1000 mm radius circle has circumference ``2*pi*1000`` and area
  ``pi*1000**2``.

These tests do not read the implementation's own labels to decide what the
expected precision should be.  They assert that sampling is never promoted to
an exact or certified acceptance verdict when the geometry does not support it.
"""
from __future__ import annotations

import copy
import math

import pytest

from app.agent_skills import analyze_geometry_topology, check_drawing_feasibility
from app.cad_construction import execute_construction_plan
from app.cad_path_relation_acceptance import (
    assemble_closed_boundary,
    measure_closed_boundary,
)
from app.cad_geometric_predicates import measure_geometry
from app.cad_semantic_dispatch import classify_profile
from app.cad_topology_facts import (
    exact_composite_facts,
    exact_geometry_signature,
    exact_shape_points_with_evidence,
)
from app.exact_composite import (
    SamplingBudgetExceeded,
    sample_exact_composite,
    sample_exact_composite_certified,
    sample_exact_segment_certified,
    translate_exact,
)


def _plan(segments, *, closed=True, samples=16, label="shape"):
    return {
        "schema_version": "cad.construction-plan.v1",
        "units": "m",
        "steps": [{
            "op": "add_composite_path",
            "step_id": "shape",
            "output_ref": "shape",
            "closed": closed,
            "samples_per_curve": samples,
            "semantic": {"object_type": "drawing_part", "label": label},
            "segments": segments,
        }],
    }


def _square_exact():
    return execute_construction_plan(_plan([
        {"kind": "line", "start": {"x": 0, "y": 0}, "end": {"x": 2, "y": 0}},
        {"kind": "line", "start": {"x": 2, "y": 0}, "end": {"x": 2, "y": 2}},
        {"kind": "line", "start": {"x": 2, "y": 2}, "end": {"x": 0, "y": 2}},
        {"kind": "line", "start": {"x": 0, "y": 2}, "end": {"x": 0, "y": 0}},
    ], label="square"))["geometries"][0]


def _circle_exact(radius_m=1.0):
    return execute_construction_plan(_plan([
        {"kind": "arc", "center": {"x": 0, "y": 0}, "radius": radius_m,
         "start_angle": 0, "end_angle": 180},
        {"kind": "arc", "center": {"x": 0, "y": 0}, "radius": radius_m,
         "start_angle": 180, "end_angle": 360},
    ], label="circle"))["geometries"][0]


def _arc_exact_large_radius():
    """One exact 1 degree arc with R = 1e9 mm."""
    exact = copy.deepcopy(_square_exact()["exact_composite"])
    exact["closed"] = False
    exact["junctions"] = []
    exact["segment_count"] = 1
    exact["segments"] = [{
        "kind": "arc",
        "center": {"x": 0, "y": 0, "z": 0},
        "radius": 1_000_000_000.0,
        "start_angle": 0,
        "end_angle": 1,
        "sweep_deg": 1,
        "clockwise": False,
        "full_circle": False,
        "member_index": 0,
        "parameter_interval": [0.0, 1.0],
    }]
    return exact


def _crossing_exact_from_square(square):
    geometry = copy.deepcopy(square)
    points = [(0, 0), (2, 2), (2, 0), (0, 2), (0, 0)]
    geometry["exact_composite"]["segments"] = [{
        "kind": "line",
        "start": {"x": points[i][0] * 1000, "y": points[i][1] * 1000, "z": 0},
        "end": {"x": points[i + 1][0] * 1000, "y": points[i + 1][1] * 1000, "z": 0},
        "member_index": i,
        "parameter_interval": [0.0, 1.0],
    } for i in range(4)]
    return geometry


def _sagitta(radius_mm, sweep_rad, pieces):
    return radius_mm * (1.0 - math.cos(sweep_rad / (2.0 * pieces)))


def test_large_radius_arc_fixed_sampling_has_no_certified_bound():
    exact = _arc_exact_large_radius()
    fixed = sample_exact_composite(exact, 512)
    fixed_pieces = len(fixed) - 1
    # 512 is clamped by the preview compatibility path to at most 500 samples.
    assert len(fixed) == 501
    assert fixed_pieces == 500
    assert _sagitta(1e9, math.radians(1.0), fixed_pieces) > 0.05

    certified, evidence = sample_exact_composite_certified(exact, 0.05)
    assert evidence["certified"] is True
    assert evidence["members"][0]["piece_count"] == 873
    assert len(certified) == 874
    assert evidence["members"][0]["piece_count"] > fixed_pieces
    assert evidence["chord_height_bound_mm"] <= 0.05
    # The analytic upper bound is not the measured sagitta.
    assert evidence["chord_height_bound_mm"] == pytest.approx(
        _sagitta(1e9, math.radians(1.0), 873), rel=1e-12
    )


def test_near_tangent_boundaries_are_not_relation_certified():
    left = {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 1000.0}
    right = {"id": 2, "type": "circle", "center": {"x": 2000.01, "y": 0},
             "radius": 1000.0}
    first = measure_closed_boundary([left])
    second = measure_closed_boundary([right])
    gap_mm = 0.01
    assert first.certified and second.certified
    # Position of each boundary is certified to a bound, but a relation whose
    # verdict depends on the 0.01 mm gap cannot be certified by that bound.
    uncertainty = first.precision["topology_uncertainty_mm"]
    assert uncertainty == pytest.approx(0.04973304405697654, rel=1e-9)
    assert uncertainty > gap_mm
    assert first.precision["scope"].endswith(
        "relations closer than topology_uncertainty_mm are not certified"
    )


def test_chord_height_bound_does_not_certify_length_or_area():
    _, arc = sample_exact_segment_certified({
        "kind": "arc", "center": {"x": 0, "y": 0, "z": 0},
        "radius": 1e9, "start_angle": 0, "end_angle": 1,
        "sweep_deg": 1, "clockwise": False, "full_circle": False,
    }, 0.05)
    assert arc["chord_height_bound_mm"] <= 0.05
    # The chord polygon is not the exact arc: length and area remain bounds,
    # with the area bound many orders of magnitude larger than the sagitta.
    assert arc["length_error_bound_mm"] > 0.0
    assert arc["area_error_bound_mm2"] > 1e5
    assert arc["exact_length"] is False
    assert arc["exact_area"] is False
    assert arc["area_error_bound_mm2"] > arc["chord_height_bound_mm"] ** 2


def test_exact_member_is_correct_while_display_preview_is_corrupt():
    square = _square_exact()
    square["vertices"] = [
        {"x": 0, "y": 0}, {"x": 2000, "y": 2000},
        {"x": 2000, "y": 0}, {"x": 0, "y": 2000},
    ]
    report = analyze_geometry_topology([square], tolerance_mm=0.5)
    assert report["ok"] is True
    assert report["path_self_intersection_count"] == 0
    assert report["precision"]["exact_composite_geometry_ids"] == [square["id"]]
    facts = exact_composite_facts(square)
    assert facts["area_mm2"] == pytest.approx(4_000_000.0)


def test_display_preview_is_correct_while_exact_member_is_crossing():
    square = _square_exact()
    crossing = _crossing_exact_from_square(square)
    assert crossing["vertices"] == square["vertices"]
    report = analyze_geometry_topology([crossing], tolerance_mm=0.5)
    assert report["ok"] is False
    assert report["path_self_intersection_count"] == 1
    assert report["precision"]["exact_composite_geometry_ids"] == [crossing["id"]]
    assert report["precision"]["field_evidence"]["self_intersection_count"]["level"].startswith(
        "mixed_including_sampled_diagnostic"
    )


def test_uncertified_curve_never_claims_verified_topology():
    spline = {
        "id": 7, "type": "spline", "degree": 3, "closed": False,
        "control_points": [
            {"x": 0, "y": 0}, {"x": 1000, "y": 1000},
            {"x": 0, "y": 1000}, {"x": 1000, "y": 0},
        ],
    }
    points, evidence = exact_shape_points_with_evidence(spline)
    assert points == []
    assert evidence["certified"] is False
    assert evidence["verification_level"] == "unsupported"
    report = analyze_geometry_topology([spline], tolerance_mm=0.5)
    assert report["precision"]["preview_curve_geometry_ids"] == [7]
    assert report["precision"]["curve_preview_is_acceptance_evidence"] is False
    # No topology attribute was requested by the user; the unsupported curve
    # is reported as a diagnostic limitation and does not create a fake pass.
    assert report["precision"]["field_evidence"]["preview_curve_self_intersection_count"][
        "acceptance"
    ] is False


def test_unrequested_topology_does_not_reject_valid_curve_drawing():
    arc = {
        "id": 3, "type": "arc", "center": {"x": 0, "y": 0},
        "radius": 1000.0, "start_angle": 0, "end_angle": 90,
    }
    line = {"id": 4, "type": "line", "start": {"x": -500, "y": 500},
            "end": {"x": 1500, "y": 500}}
    feasibility = check_drawing_feasibility([arc, line])
    assert feasibility["ok"] is True
    assert feasibility["errors"] == []
    # There is a diagnostic crossing, but the user did not ask for a topology
    # restriction, so it is not promoted to a delivery refusal.
    assert feasibility["topology"]["cross_path_intersection_count"] == 1
    assert feasibility["topology"]["precision"]["field_evidence"][
        "cross_path_intersection_count"
    ]["acceptance"] is False


def test_correct_circle_arc_and_exact_composite_keep_bounded_measurement():
    circle = {"id": 5, "type": "circle", "center": {"x": 0, "y": 0},
              "radius": 1000.0}
    measured = measure_closed_boundary([circle])
    assert measured.certified is True
    assert measured.verification_level == "bounded_measurement"
    assert measured.precision["position_error_bound_mm"] <= 0.05
    assert measured.polygon.area == pytest.approx(math.pi * 1000.0 ** 2, rel=2e-4)

    composite = _circle_exact()
    composite_measured = measure_closed_boundary([composite])
    assert composite_measured.certified is True
    assert composite_measured.verification_level == "bounded_measurement"
    assert composite_measured.polygon.area == pytest.approx(
        math.pi * 1000.0 ** 2, rel=2e-4
    )
    assert exact_composite_facts(composite)["area_mm2"] == pytest.approx(
        math.pi * 1000.0 ** 2, rel=1e-9
    )

    feasibility = check_drawing_feasibility([composite])
    assert feasibility["ok"] is True
    assert feasibility["errors"] == []
    assert feasibility["printing_length_m"] == pytest.approx(2 * math.pi, rel=2e-4)


def test_production_feasibility_entry_uses_exact_composite_evidence():
    square = _square_exact()
    result = check_drawing_feasibility([square])
    assert result["ok"] is True
    assert result["errors"] == []
    precision = result["topology"]["precision"]
    assert precision["schema"] == "cad.topology-precision.v1"
    assert precision["curve_preview_is_acceptance_evidence"] is False
    assert precision["ok_semantics"].startswith("no blocking evidence found")
    assert precision["field_evidence"]["path_self_intersection_count"][
        "acceptance"
    ] is True
    assert precision["field_evidence"]["self_intersection_count"]["acceptance"] is False
    assert result["boundary_check"]["precision"]["display_preview_used"] is False


def test_closed_boundary_returns_legacy_polygon_but_measure_returns_evidence():
    square = _square_exact()
    polygon = assemble_closed_boundary([square])
    measured = measure_closed_boundary([square])
    assert polygon.area == pytest.approx(measured.polygon.area)
    assert measured.evidence()["schema"] == "cad.boundary-measurement.v1"
    assert measured.certified is True
    assert measured.precision["position_error_bound_mm"] == 0.0


def test_formal_outline_measurement_uses_exact_bounds_not_preview():
    circle = _circle_exact()
    circle["vertices"] = [
        {"x": -500, "y": -500}, {"x": 500, "y": -500},
        {"x": 500, "y": 500}, {"x": -500, "y": 500},
    ]
    measured = measure_geometry(circle)
    assert measured["width_mm"] == pytest.approx(2000.0, abs=1e-9)
    assert measured["height_mm"] == pytest.approx(2000.0, abs=1e-9)
    assert measured["precision"]["bounds_method"] == "exact_member_extents"
    assert measured["precision"]["certified"] is True


def test_profile_classification_is_not_acceptance_evidence():
    square = _square_exact()
    result = classify_profile([square])
    precision = result["precision"]
    assert precision["is_acceptance_evidence"] is False
    assert precision["purpose"] == "intent_routing_and_candidate_ranking_only"
    assert precision["certified"] is True
    # A successful heuristic classification must not be read as proof that a
    # user's dimension or shape requirement was verified.
    assert result["measurements"]["corner_count"] == 4


def test_non_target_geometry_identity_survives_an_edit():
    target = _square_exact()
    other = {"id": 12, "type": "line", "start": {"x": 5000, "y": 0},
             "end": {"x": 6000, "y": 0}}
    before = exact_geometry_signature(target)
    before_other = exact_geometry_signature(other)
    moved = copy.deepcopy(target["exact_composite"])
    translate_exact(moved, 1000.0, 0.0)
    after = exact_geometry_signature({**target, "exact_composite": moved})
    assert after != before
    assert exact_geometry_signature(other) == before_other
    assert moved["logical_object_id"] == target["exact_composite"]["logical_object_id"]


def test_certified_sampling_budget_is_explicit():
    exact = _arc_exact_large_radius()
    with pytest.raises(SamplingBudgetExceeded):
        sample_exact_composite_certified(exact, 1e-9)


def test_bezier_chord_bound_does_not_claim_length_or_area():
    segment = {
        "kind": "bezier",
        "degree": 3,
        "control_points": [
            {"x": 0.0, "y": 0.0, "z": 0.0},
            {"x": 1000.0, "y": 3000.0, "z": 0.0},
            {"x": 3000.0, "y": -1000.0, "z": 0.0},
            {"x": 4000.0, "y": 0.0, "z": 0.0},
        ],
    }
    points, evidence = sample_exact_segment_certified(segment, 0.05)
    assert len(points) > 2
    assert evidence["certified"] is True
    assert evidence["chord_height_bound_mm"] <= 0.05
    # A chord/position bound is not a length or area proof.
    assert evidence["length_error_bound_mm"] is None
    assert evidence["area_error_bound_mm2"] is None
    assert evidence["exact_length"] is False
    assert evidence["exact_area"] is False


def test_high_resolution_confirmed_curve_self_intersection_fails_closed():
    """A sampled curve crossing is rejected only after 2048-piece confirmation.

    The 64-piece display preview is not an acceptance authority.  At the same
    time, a closed spline whose crossing persists at 2048 pieces cannot be
    waved through as a false pass merely because it is "only" a curve.
    """
    spline = {
        "id": 31, "type": "spline", "degree": 3, "closed": True,
        "periodic": True,
        "control_points": [
            {"x": x, "y": y} for x, y in
            [(0, 0), (1000, 2000), (2000, -1000), (3000, 2000), (4000, 0)]
        ],
    }
    report = analyze_geometry_topology([spline], tolerance_mm=0.5)
    assert report["ok"] is False
    # It is not promoted into the exact path self-intersection total.
    assert report["path_self_intersection_count"] == 0
    assert report["confirmed_curve_self_intersection_count"] >= 1
    evidence = report["precision"]["field_evidence"][
        "confirmed_curve_self_intersection_count"
    ]
    assert evidence["acceptance"] is False
    assert evidence["rejection"] is True
    assert evidence["resolution_pieces"] == 2048
    assert any("曲线路径自交" in error for error in report["errors"])


def test_acceptance_confusion_matrix_is_explicit():
    square = _square_exact()
    crossing = _crossing_exact_from_square(square)
    circle = {"id": 21, "type": "circle", "center": {"x": 0, "y": 0},
              "radius": 1000.0}
    spline = {
        "id": 22, "type": "spline", "degree": 3, "closed": False,
        "control_points": [{"x": 0, "y": 0}, {"x": 1000, "y": 1000}],
    }
    outcomes = {
        "correct_accept": analyze_geometry_topology([square], 0.5)["ok"] is True,
        "correct_reject": analyze_geometry_topology([crossing], 0.5)["ok"] is False,
        "false_accept": analyze_geometry_topology([crossing], 0.5)["ok"] is True,
        "false_reject": analyze_geometry_topology([square], 0.5)["ok"] is False,
        "bounded_accept": measure_closed_boundary([circle]).certified is True,
        "capability_limit": exact_shape_points_with_evidence(spline)[1][
            "verification_level"
        ] == "unsupported",
    }
    assert outcomes == {
        "correct_accept": True,
        "correct_reject": True,
        "false_accept": False,
        "false_reject": False,
        "bounded_accept": True,
        "capability_limit": True,
    }
    # A rejection is not automatically a correct result.
    assert outcomes["correct_reject"] and not outcomes["false_accept"]
