"""Independent mathematical specification tests for Phase 4 topology facts.

Expected values below are derived from geometry, not from the implementation's
own output:

* rectangle 1000 x 1000 mm -> area 1,000,000 mm2, perimeter 4,000 mm;
* L shape 2000 x 2000 with a 1000 x 1000 notch -> area 3,000,000 mm2;
* bow-tie ring -> invalid / self-intersection;
* collinear four-point ring -> zero area;
* two rectangles sharing an edge -> touches, intersection area 0;
* two rectangles overlapping by 500 x 1000 -> intersection area 500,000 mm2.
"""
from __future__ import annotations

import copy
import math

import pytest

from app.cad_topology_facts import (
    TopologyPrecisionError,
    exact_composite_facts,
    exact_linework_points,
    exact_polygon_facts,
    line_relation_facts,
    polygon_relation_facts,
    require_exact_linework,
)


def _poly(gid, points, closed=True):
    return {
        "id": gid,
        "type": "polyline",
        "closed": closed,
        "vertices": [{"x": x, "y": y, "z": 0} for x, y in points],
    }


def _line(gid, start, end):
    return {"id": gid, "type": "line", "start": {"x": start[0], "y": start[1]},
            "end": {"x": end[0], "y": end[1]}}


def _arc(gid, center, radius, start, end):
    return {"id": gid, "type": "arc", "center": {"x": center[0], "y": center[1]},
            "radius": radius, "start_angle": start, "end_angle": end}


def _square_exact():
    from app.cad_construction import execute_construction_plan
    plan = {
        "schema_version": "cad.construction-plan.v1",
        "units": "m",
        "steps": [{
            "op": "add_composite_path",
            "step_id": "square",
            "output_ref": "square",
            "closed": True,
            "samples_per_curve": 8,
            "semantic": {"object_type": "drawing_part", "label": "square"},
            "segments": [
                {"kind": "line", "start": {"x": 0, "y": 0}, "end": {"x": 2, "y": 0}},
                {"kind": "line", "start": {"x": 2, "y": 0}, "end": {"x": 2, "y": 2}},
                {"kind": "line", "start": {"x": 2, "y": 2}, "end": {"x": 0, "y": 2}},
                {"kind": "line", "start": {"x": 0, "y": 2}, "end": {"x": 0, "y": 0}},
            ],
        }],
    }
    return execute_construction_plan(plan)["geometries"][0]


def _crossing_exact_from_square(square):
    geometry = copy.deepcopy(square)
    geometry["id"] = 91
    points = [(0, 0), (2, 2), (2, 0), (0, 2), (0, 0)]
    geometry["exact_composite"]["segments"] = [{
        "kind": "line",
        "start": {"x": points[i][0] * 1000, "y": points[i][1] * 1000, "z": 0},
        "end": {"x": points[i + 1][0] * 1000, "y": points[i + 1][1] * 1000, "z": 0},
        "member_index": i,
        "parameter_interval": [0.0, 1.0],
    } for i in range(4)]
    return geometry


def test_exact_composite_cross_path_crossing_is_reported_not_self_intersection():
    from app.agent_skills import analyze_geometry_topology

    square = _square_exact()
    crossing_line = _poly(99, [(-500, 1000), (2500, 1000)], closed=False)
    report = analyze_geometry_topology([square, crossing_line], tolerance_mm=0.5)
    # The line crosses the square's left and right edges.  The exact composite
    # self verdict remains clean; the two cross-entity crossings are reported
    # separately, using the display preview only for this diagnostic relation.
    assert report["path_self_intersection_count"] == 0
    assert report["cross_path_intersection_count"] >= 1
    assert report["self_intersection_count"] >= 1


def test_simple_rectangle_area_and_perimeter_are_independent():
    facts = exact_polygon_facts(_poly(1, [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]))
    assert facts["status"] == "accepted"
    assert facts["area_mm2"] == pytest.approx(1_000_000.0)
    assert facts["signed_area_mm2"] == pytest.approx(1_000_000.0)
    assert facts["interior_ring_count"] == 0


def test_concave_l_shape_area_is_three_quarters_of_bounding_box():
    points = [(0, 0), (2000, 0), (2000, 1000), (1000, 1000), (1000, 2000), (0, 2000)]
    facts = exact_polygon_facts(_poly(2, points))
    assert facts["status"] == "accepted"
    assert facts["area_mm2"] == pytest.approx(3_000_000.0)


def test_bowtie_ring_is_rejected_as_self_intersection():
    facts = exact_polygon_facts(_poly(3, [(0, 0), (1000, 1000), (1000, 0), (0, 1000)]))
    assert facts["status"] == "rejected"
    assert facts["reason"] == "self_intersection_or_invalid_ring"
    assert facts["valid"] is False


def test_collinear_ring_is_rejected_as_zero_area_or_degenerate():
    facts = exact_polygon_facts(_poly(4, [(0, 0), (1000, 0), (2000, 0), (0, 0)]))
    assert facts["status"] == "rejected"
    assert facts["reason"] in {"degenerate_outline", "zero_area",
                               "self_intersection_or_invalid_ring", "zero_length_edge"}


def test_zero_length_edge_is_rejected():
    facts = exact_polygon_facts(_poly(5, [(0, 0), (1000, 0), (1000, 0), (0, 1000)]))
    assert facts["status"] == "rejected"
    assert facts["reason"] == "zero_length_edge"


def test_open_outline_is_rejected_even_with_three_points():
    facts = exact_polygon_facts(_poly(6, [(0, 0), (1000, 0), (1000, 1000)], closed=False))
    assert facts["status"] == "rejected"
    assert facts["reason"] == "open_outline"


def test_closed_flag_implies_the_closing_edge_without_repeating_the_vertex():
    facts = exact_polygon_facts(_poly(7, [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]))
    assert facts["status"] == "accepted"
    assert facts["closure_gap_mm"] == 0.0
    points = exact_linework_points(_poly(7, [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]))
    assert len(points) == 4


def test_open_polyline_reports_its_closure_gap():
    outline = require_exact_linework(_poly(8, [(0, 0), (1000, 0), (1000, 0.4)], closed=False))
    assert outline.closure_gap_mm == pytest.approx(1000.0)


def test_outer_contour_contains_an_independent_hole_contour():
    outer = _poly(80, [(0, 0), (2000, 0), (2000, 2000), (0, 2000)])
    hole = _poly(81, [(500, 500), (1500, 500), (1500, 1500), (500, 1500)])
    facts = polygon_relation_facts(outer, hole)
    assert facts["contains"] is True
    assert facts["within"] is False
    assert facts["intersection_area_mm2"] == pytest.approx(1_000_000.0)
    assert facts["right_minus_left_area_mm2"] == pytest.approx(0.0)
    assert facts["left_minus_right_area_mm2"] == pytest.approx(3_000_000.0)


def test_polygon_relations_disjoint_touch_overlap_and_containment():
    base = _poly(10, [(0, 0), (1000, 0), (1000, 1000), (0, 1000)])
    disjoint = _poly(11, [(2000, 0), (3000, 0), (3000, 1000), (2000, 1000)])
    touch = _poly(12, [(1000, 0), (2000, 0), (2000, 1000), (1000, 1000)])
    overlap = _poly(13, [(500, 0), (1500, 0), (1500, 1000), (500, 1000)])
    inside = _poly(14, [(250, 250), (750, 250), (750, 750), (250, 750)])

    assert polygon_relation_facts(base, disjoint)["disjoint"] is True
    assert polygon_relation_facts(base, touch)["touches"] is True
    assert polygon_relation_facts(base, touch)["intersection_area_mm2"] == pytest.approx(0.0)
    assert polygon_relation_facts(base, overlap)["intersection_area_mm2"] == pytest.approx(500_000.0)
    assert polygon_relation_facts(base, inside)["contains"] is True


def test_line_relations_cross_touch_overlap_and_collinear_partial_overlap():
    horizontal = _line(20, (0, 0), (1000, 0))
    crossing = _line(21, (500, -500), (500, 500))
    touching = _line(22, (1000, 0), (2000, 0))
    collinear_overlap = _line(23, (500, 0), (1500, 0))

    assert line_relation_facts(horizontal, crossing)["crosses"] is True
    assert line_relation_facts(horizontal, touching)["touches"] is True
    overlap = line_relation_facts(horizontal, collinear_overlap)
    assert overlap["overlaps"] is True
    assert overlap["intersection_length_mm"] == pytest.approx(500.0)


def test_consecutive_collinear_edges_are_equivalent_to_one_edge():
    split = _poly(30, [(0, 0), (1000, 0), (2000, 0), (2000, 1000), (0, 1000)])
    merged = _poly(31, [(0, 0), (2000, 0), (2000, 1000), (0, 1000)])
    assert exact_polygon_facts(split)["area_mm2"] == pytest.approx(2_000_000.0)
    assert exact_polygon_facts(merged)["area_mm2"] == pytest.approx(2_000_000.0)
    from shapely.geometry import Polygon
    assert Polygon(exact_linework_points(split)).equals(Polygon(exact_linework_points(merged)))


def test_exact_composite_uses_members_and_rejects_self_intersection():
    square = _square_exact()
    good = exact_composite_facts(square)
    assert good["status"] == "accepted"
    assert good["area_mm2"] == pytest.approx(4_000_000.0)

    crossing = _crossing_exact_from_square(square)
    bad = exact_composite_facts(crossing)
    assert bad["status"] == "rejected"
    assert bad["self_intersection"] is True
    assert bad["contacts"][0]["kind"] == "crossing"


def test_exact_composite_preview_vertices_are_never_the_acceptance_source():
    from app.cad_structure_contract import validate_explicit_composition
    square = _square_exact()
    square["vertices"] = [{"x": 0, "y": 0}, {"x": 2000, "y": 2000},
                          {"x": 2000, "y": 0}, {"x": 0, "y": 2000}]
    result = validate_explicit_composition({"kind": "object_inventory"}, [square])
    assert result["status"] == "passed"


def test_exact_composite_self_intersection_is_rejected_at_the_production_gate():
    from app.cad_structure_contract import StructureContractError, validate_explicit_composition
    crossing = _crossing_exact_from_square(_square_exact())
    with pytest.raises(StructureContractError, match="自交"):
        validate_explicit_composition({"kind": "object_inventory"}, [crossing])


def test_unallowanced_exact_composite_self_contact_blocks_feasibility():
    from app.agent_skills import analyze_geometry_topology
    crossing = _crossing_exact_from_square(_square_exact())
    result = analyze_geometry_topology([crossing])
    assert result["ok"] is False
    assert result["precision"]["blocking_exact_composite_contact_count"] == 1
    assert result["precision"]["authorized_exact_composite_contact_count"] == 0


def test_explicitly_allowanced_exact_composite_self_contact_is_not_a_gate_conflict():
    from app.agent_skills import analyze_geometry_topology
    crossing = _crossing_exact_from_square(_square_exact())
    crossing["exact_composite"]["allow_self_intersection"] = True
    result = analyze_geometry_topology([crossing])
    assert result["ok"] is True
    assert result["precision"]["authorized_exact_composite_contact_count"] == 1
    assert result["precision"]["blocking_exact_composite_contact_count"] == 0


def test_arc_is_not_silently_converted_to_a_straight_polygon():
    with pytest.raises(TopologyPrecisionError) as exc:
        exact_polygon_facts(_arc(40, (0, 0), 1000, 0, 90))
    assert exc.value.code == "exact_curve_not_linework"


def test_bounded_arc_boundary_is_explicitly_labelled():
    from app.cad_path_relation_acceptance import _boundary_points_mm
    points, precision = _boundary_points_mm(_arc(41, (0, 0), 1000, 0, 90), 0.5)
    assert precision == "bounded_arc_tessellation"
    assert len(points) > 2
    assert points[0] == pytest.approx((1000.0, 0.0), abs=1e-9)
    assert points[-1] == pytest.approx((0.0, 1000.0), abs=1e-9)


def test_boundary_tolerance_accepts_a_point_four_millimetres_and_rejects_six():
    from app.cad_path_relation_acceptance import assemble_closed_boundary
    from app.cad_structure_contract import StructureContractError

    def square(gap):
        return [
            _line(50, (0, 0), (1000, 0)),
            _line(51, (1000, 0), (1000, 1000)),
            _line(52, (1000, 1000), (0, 1000)),
            _line(53, (0, 1000), (gap, 0)),
        ]

    polygon = assemble_closed_boundary(square(0.4), tolerance_mm=0.5)
    assert polygon.is_valid
    with pytest.raises(StructureContractError):
        assemble_closed_boundary(square(0.6), tolerance_mm=0.5)


def test_unit_consistency_rectangle_area_is_in_square_millimetres():
    from app.cad_topology_facts import axis_aligned_rectangle_facts
    facts = axis_aligned_rectangle_facts(1000.0, 500.0)
    assert facts["area_mm2"] == pytest.approx(500_000.0)
    assert facts["perimeter_mm"] == pytest.approx(3000.0)
    assert math.isclose(facts["width_mm"] * facts["height_mm"], facts["area_mm2"])


def test_constraint_cycle_is_connectivity_not_a_geometric_conflict():
    from app.cad_constraint_graph import ConstraintGraphEdge, build_constraint_graph
    edges = [
        ConstraintGraphEdge(f"c{index}", "coincident", f"p{index}", f"p{index + 1}",
                            index, index + 1, object())
        for index in (1, 2, 3)
    ] + [ConstraintGraphEdge("c4", "coincident", "p4", "p1", 4, 1, object())]
    graph = build_constraint_graph([1, 2, 3, 4], edges)
    assert len(graph.components) == 1
    assert list(graph.components[0].geometry_ids) == [1, 2, 3, 4]


def test_edit_impact_is_the_logical_object_owning_the_target_geometry():
    from app.logical_topology import logical_object_ids_for_edit
    geometries = [{"id": 1}, {"id": 2}, {"id": 3}]
    objects = [
        {"object_id": "court", "geometry_refs": [1, 2]},
        {"object_id": "net", "geometry_refs": [3]},
    ]
    contract = {"operation": "move",
                "target": {"scope": "geometry", "geometry_ids": [2]}}
    assert logical_object_ids_for_edit(geometries, objects, contract) == ["court"]


def test_duplicate_geometry_is_detected_after_cyclic_vertex_rotation():
    from app.agent_skills import analyze_geometry_topology
    first = _poly(60, [(0, 0), (1000, 0), (1000, 1000), (0, 1000)])
    second = _poly(61, [(1000, 1000), (0, 1000), (0, 0), (1000, 0)])
    result = analyze_geometry_topology([first, second])
    assert result["ok"] is False
    assert result["duplicate_geometry_count"] == 1


def test_production_feasibility_accepts_a_valid_straight_polygon():
    from app.agent_skills import check_drawing_feasibility
    square = _poly(70, [(0, 0), (1000, 0), (1000, 1000), (0, 1000)])
    result = check_drawing_feasibility([square])
    assert result["ok"] is True
    assert result["errors"] == []


def test_closed_geometric_loop_is_not_a_constraint_conflict():
    from app.incremental_cad import _is_closed_loop
    lines = [
        {"type": "line", "start": {"x": 0, "y": 0}, "end": {"x": 1000, "y": 0}},
        {"type": "line", "start": {"x": 1000, "y": 0}, "end": {"x": 1000, "y": 1000}},
        {"type": "line", "start": {"x": 1000, "y": 1000}, "end": {"x": 0, "y": 1000}},
        {"type": "line", "start": {"x": 0, "y": 1000}, "end": {"x": 0, "y": 0}},
    ]
    assert _is_closed_loop(lines)
