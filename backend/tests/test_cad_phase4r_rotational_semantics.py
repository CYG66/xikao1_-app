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


def _gear_geometries(root_radii=None):
    roots = root_radii or [750.0] * 8
    geometries = []
    for index in range(8):
        angle = index * 45.0
        root = roots[index]
        geometries.extend([
            {"type": "arc", "center": {"x": 0.0, "y": 0.0}, "radius": 1000.0,
             "start_angle": angle - 7.5, "end_angle": angle + 7.5},
            {"type": "line", "start": _point(1000.0, angle + 7.5),
             "end": _point(root, angle + 15.0)},
            {"type": "arc", "center": {"x": 0.0, "y": 0.0}, "radius": root,
             "start_angle": angle + 15.0, "end_angle": angle + 30.0},
            {"type": "line", "start": _point(root, angle + 30.0),
             "end": _point(1000.0, angle + 37.5)},
        ])
    for index, geometry in enumerate(geometries):
        geometry["id"] = index + 1
    return geometries


def _gear_polygon(*, bulge_first_root=False):
    points = []
    for index in range(8):
        angle = index * 45.0
        points.extend([(math.cos(math.radians(angle - 7.5)) * 1000.0,
                        math.sin(math.radians(angle - 7.5)) * 1000.0),
                       (math.cos(math.radians(angle + 7.5)) * 1000.0,
                        math.sin(math.radians(angle + 7.5)) * 1000.0),
                       (math.cos(math.radians(angle + 15.0)) * 750.0,
                        math.sin(math.radians(angle + 15.0)) * 750.0)])
        if bulge_first_root and index == 0:
            points.append((math.cos(math.radians(angle + 18.0)) * 900.0,
                           math.sin(math.radians(angle + 18.0)) * 900.0))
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


def test_a_full_outline_rotation_accepts_true_gear():
    result = verify_repetition_requirements(
        TOOTH_TEXT, _polygon_geometries(_gear_polygon())
    )
    rotation = next(
        check for check in result["checks"] if check["name"] == "齿形旋转重复关系"
    )
    assert rotation["measurements"]["method"] == "full_outline_continuous_hausdorff_rotation"
    assert rotation["measurements"]["hausdorff_lower_bound_mm"] < 0.01
    assert (
        rotation["measurements"]["hausdorff_upper_bound_mm"]
        <= rotation["measurements"]["remaining_budget_mm"]
    )


def test_b_alternating_root_radii_are_rejected():
    roots = [750.0 if index % 2 == 0 else 870.0 for index in range(8)]
    with pytest.raises(StructureContractError, match="齿形完整轮廓旋转重复关系") as excinfo:
        verify_repetition_requirements(TOOTH_TEXT, _gear_geometries(roots))
    measurements = excinfo.value.details["measurements"]
    assert measurements["center_source"] == "outer_arc_centers"
    assert measurements["center_error_bound_mm"] == 0.0
    assert measurements["hausdorff_lower_bound_mm"] > measurements["remaining_budget_mm"]
    assert measurements["hausdorff_upper_bound_mm"] is None
    assert measurements["hausdorff_bound_method"] == "sampled_lower_exceeds_tolerance"


def test_c_different_side_profile_is_rejected():
    with pytest.raises(StructureContractError, match="齿形完整轮廓旋转重复关系") as excinfo:
        verify_repetition_requirements(
            TOOTH_TEXT,
            _polygon_geometries(_gear_polygon(bulge_first_root=True)),
        )
    measurements = excinfo.value.details["measurements"]
    assert measurements["hausdorff_lower_bound_mm"] > measurements["remaining_budget_mm"]


def test_d_proven_bounded_measurement_within_tolerance_is_accepted(monkeypatch):
    _bounded_polygon(monkeypatch, _gear_polygon(), 0.05)
    result = verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])
    rotation = next(
        check for check in result["checks"] if check["name"] == "齿形旋转重复关系"
    )
    measurements = rotation["measurements"]
    assert measurements["position_error_bound_mm"] == pytest.approx(0.05)
    assert measurements["center_error_bound_mm"] == pytest.approx(0.05)
    assert measurements["hausdorff_upper_bound_mm"] <= measurements["remaining_budget_mm"]
    assert result["status"] == "partial"


def test_e_center_error_exhausting_budget_is_unverified_not_passed(monkeypatch):
    _bounded_polygon(monkeypatch, _gear_polygon(), 0.2)
    result = verify_repetition_requirements(TOOTH_TEXT, [{"id": 1}])
    assert result["status"] == "unverified"
    unknown = result["unknown_requirements"][0]
    assert unknown["reason"] == "rotation_precision_budget_exhausted"
    assert unknown["center_error_bound_mm"] == pytest.approx(0.2)
    assert unknown["remaining_budget_mm"] <= 0.0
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
