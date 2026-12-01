"""Phase 4-R rotational-semantics regression matrix.

Every case goes through the production ``verify_repetition_requirements``
entry.  Synthetic precision evidence only supplies a declared measurement
bound; it never supplies the acceptance verdict.
"""
from __future__ import annotations

import math

import pytest
from shapely.geometry import Polygon

from app import cad_path_relation_acceptance as path_acceptance
from app.cad_geometric_predicates import mirror_symmetry
from app.cad_repetition_acceptance import verify_repetition_requirements
from app.cad_structure_contract import StructureContractError


TOOTH_TEXT = "生成一个齿轮轮廓，外径2米，8个齿，齿根圆直径1.5米，各齿齿顶角宽15度"


def _point(radius, angle):
    return {"x": radius * math.cos(math.radians(angle)),
            "y": radius * math.sin(math.radians(angle))}


def _gear_geometries(root_radii=None, *, arc_offsets=None):
    roots = root_radii or [750.0] * 8
    offsets = arc_offsets or [(0.0, 0.0)] * 8
    geometries = []
    for index in range(8):
        angle = index * 45.0
        root = roots[index]
        ox, oy = offsets[index]

        def at(radius, theta):
            return {"x": ox + radius * math.cos(math.radians(theta)),
                    "y": oy + radius * math.sin(math.radians(theta))}

        geometries.extend([
            {"type": "arc", "center": {"x": ox, "y": oy}, "radius": 1000.0,
             "start_angle": angle - 7.5, "end_angle": angle + 7.5},
            {"type": "line", "start": at(1000.0, angle + 7.5),
             "end": at(root, angle + 15.0)},
            {"type": "arc", "center": {"x": ox, "y": oy}, "radius": root,
             "start_angle": angle + 15.0, "end_angle": angle + 30.0},
            {"type": "line", "start": at(root, angle + 30.0),
             "end": at(1000.0, angle + 37.5)},
        ])
    for index, geometry in enumerate(geometries):
        geometry["id"] = index + 1
    return geometries


def _gear_polygon(*, bulge_first_root=False, flank_bulge_mm=0.0):
    points = []
    for index in range(8):
        angle = index * 45.0
        tip_start = (math.cos(math.radians(angle - 7.5)) * 1000.0,
                     math.sin(math.radians(angle - 7.5)) * 1000.0)
        tip_end = (math.cos(math.radians(angle + 7.5)) * 1000.0,
                   math.sin(math.radians(angle + 7.5)) * 1000.0)
        root_start = (math.cos(math.radians(angle + 15.0)) * 750.0,
                      math.sin(math.radians(angle + 15.0)) * 750.0)
        points.extend([tip_start, tip_end])
        if flank_bulge_mm and index == 0:
            mx = (tip_end[0] + root_start[0]) / 2.0
            my = (tip_end[1] + root_start[1]) / 2.0
            dx = root_start[0] - tip_end[0]
            dy = root_start[1] - tip_end[1]
            length = math.hypot(dx, dy)
            points.append((mx - dy / length * flank_bulge_mm,
                           my + dx / length * flank_bulge_mm))
        if bulge_first_root and index == 0:
            points.append((math.cos(math.radians(angle + 18.0)) * 900.0,
                           math.sin(math.radians(angle + 18.0)) * 900.0))
        points.append(root_start)
        points.append((math.cos(math.radians(angle + 30.0)) * 750.0,
                       math.sin(math.radians(angle + 30.0)) * 750.0))
    return Polygon(points)


class _Boundary:
    certified = True

    def __init__(self, polygon, position_bound):
        self.polygon = polygon
        self._evidence = {
            "schema": "cad.boundary-measurement.v1",
            "certified": True,
            "position_certified": True,
            "position_error_bound_mm": position_bound,
            "endpoint_snap_error_mm": position_bound,
            "topology_uncertainty_mm": position_bound,
            "verification_level": "bounded_measurement" if position_bound else "exact",
        }

    def evidence(self):
        return dict(self._evidence)


def _bounded_polygon(monkeypatch, polygon, position_bound):
    boundary = _Boundary(polygon, position_bound)
    monkeypatch.setattr(
        path_acceptance, "measure_closed_boundary", lambda geometries: boundary
    )


def _polygon_geometries(polygon):
    coordinates = list(polygon.exterior.coords)[:-1]
    geometries = []
    for index, start in enumerate(coordinates):
        end = coordinates[(index + 1) % len(coordinates)]
        geometries.append({
            "id": index + 1,
            "type": "line",
            "start": {"x": start[0], "y": start[1]},
            "end": {"x": end[0], "y": end[1]},
        })
    return geometries


def _rotation_measurements(result):
    rotation = next(
        check for check in result["checks"] if check["name"] == "齿形旋转重复关系"
    )
    return rotation["measurements"]


def test_a_full_outline_rotation_accepts_true_gear():
    result = verify_repetition_requirements(
        TOOTH_TEXT, _polygon_geometries(_gear_polygon())
    )
    measurements = _rotation_measurements(result)
    assert measurements["method"] == "full_outline_continuous_hausdorff_rotation"
    assert measurements["center_status"] == "candidate_measured_center"
    assert measurements["center_error_bound_mm"] is None
    assert measurements["hausdorff_lower_bound_mm"] < 0.01
    assert measurements["three_state_verdict"] == "verified"
    assert (
        measurements["hausdorff_upper_bound_mm"] + measurements["propagation_error_mm"]
        <= measurements["distance_epsilon_mm"]
    )


def test_b_alternating_root_radii_are_rejected():
    roots = [750.0 if index % 2 == 0 else 870.0 for index in range(8)]
    with pytest.raises(StructureContractError, match="齿形完整轮廓旋转重复关系") as excinfo:
        verify_repetition_requirements(TOOTH_TEXT, _gear_geometries(roots))
    measurements = excinfo.value.details["measurements"]
    assert measurements["center_source"] == "outer_arc_centers_exact"
    assert measurements["center_status"] == "proven_analytic_common_center"
    assert measurements["center_error_bound_mm"] == 0.0
    assert measurements["three_state_verdict"] == "failed"
    assert (
        measurements["hausdorff_lower_bound_mm"]
        - measurements["propagation_error_mm"]
        > measurements["distance_epsilon_mm"]
    )
    assert measurements["hausdorff_upper_bound_mm"] is None


def test_c_different_side_profile_is_rejected():
    with pytest.raises(StructureContractError, match="齿形完整轮廓旋转重复关系") as excinfo:
        verify_repetition_requirements(
            TOOTH_TEXT,
            _polygon_geometries(_gear_polygon(bulge_first_root=True)),
        )
    measurements = excinfo.value.details["measurements"]
    assert measurements["three_state_verdict"] == "failed"
    assert (
        measurements["hausdorff_lower_bound_mm"]
        - measurements["propagation_error_mm"]
        > measurements["distance_epsilon_mm"]
    )


def test_d_bounded_measurement_is_accepted_with_candidate_centre(monkeypatch):
    _bounded_polygon(monkeypatch, _gear_polygon(), 0.05)
    result = verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])
    measurements = _rotation_measurements(result)
    assert measurements["position_error_bound_mm"] == pytest.approx(0.05)
    assert measurements["propagation_error_mm"] == pytest.approx(0.1)
    assert measurements["center_status"] == "candidate_measured_center"
    assert measurements["center_error_bound_mm"] is None
    assert (
        measurements["hausdorff_upper_bound_mm"] + measurements["propagation_error_mm"]
        <= measurements["distance_epsilon_mm"]
    )
    assert result["status"] == "partial"


def test_e_outline_error_exhausts_joint_budget_without_false_failure(monkeypatch):
    _bounded_polygon(monkeypatch, _gear_polygon(), 0.26)
    result = verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])
    assert result["status"] == "unverified"
    unknown = result["unknown_requirements"][0]
    assert unknown["reason"] == "radial_precision_budget_exhausted"
    assert unknown["position_error_bound_mm"] == pytest.approx(0.26)
    assert not any(
        check["name"] == "齿形旋转重复关系" and check["status"] == "passed"
        for check in result["checks"]
    )


def test_f_existing_mirror_symmetry_still_verified():
    points = [(-10.0, -5.0), (10.0, -5.0), (10.0, 5.0), (-10.0, 5.0)]
    result = mirror_symmetry(points, 0.0, tolerance_mm=0.5,
                             axis_source="test_centerline")
    assert result["status"] == "verified"
    assert result["hausdorff_upper_bound_mm"] <= 0.5


def test_g_distance_band_is_unverified_not_failed(monkeypatch):
    """0.52 mm geometric deviation with 0.1 mm propagation is the middle band."""
    _bounded_polygon(monkeypatch, _gear_polygon(flank_bulge_mm=0.52), 0.05)
    result = verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])
    assert result["status"] == "unverified"
    unknown = result["unknown_requirements"][0]
    assert unknown["reason"] == "continuous_rotation_distance_unresolved"
    measurements = unknown["measurements"]
    assert measurements["three_state_verdict"] == "unverified"
    assert (
        measurements["hausdorff_lower_bound_mm"]
        - measurements["propagation_error_mm"]
        <= measurements["distance_epsilon_mm"]
    )
    assert not any(
        check["name"] == "齿形旋转重复关系" and check["status"] == "passed"
        for check in result["checks"]
    )


def test_h_user_specified_centre_is_not_relabelled_as_measured():
    source = TOOTH_TEXT + "，齿轮中心(0,0)"
    result = verify_repetition_requirements(
        source, _polygon_geometries(_gear_polygon())
    )
    measurements = _rotation_measurements(result)
    assert measurements["center_source"] == "user_specified_center"
    assert measurements["center_status"] == "user_specified"
    assert measurements["center_error_bound_mm"] == 0.0
    assert result["status"] == "partial"


def test_i_nonzero_arc_centre_spread_is_only_a_candidate():
    offsets = [(0.02, 0.0) if index % 2 == 0 else (-0.02, 0.0)
               for index in range(8)]
    result = verify_repetition_requirements(
        TOOTH_TEXT, _gear_geometries(arc_offsets=offsets)
    )
    measurements = _rotation_measurements(result)
    assert measurements["center_source"] == "outer_arc_centers_mean_candidate"
    assert measurements["center_status"] == "candidate_measured_center"
    assert measurements["center_error_bound_mm"] is None
    assert "not claimed" in measurements["center_error_basis"]
    assert result["status"] == "partial"
