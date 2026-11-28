from copy import deepcopy

from app.cad_source_acceptance import build_requirement_coverage_evidence


def _final_width_check(source_id, text, start, end, actual_mm=1948.4269441632714,
                       expected_mm=3000.0):
    return {
        "field": "width", "actual_mm": actual_mm, "expected_mm": expected_mm,
        "operator": "lte", "tolerance_mm": 0.5,
        "source_requirement_id": source_id,
        "source_evidence": {"start": start, "end": end, "text": text},
        "status": "passed", "geometry_ids": [1],
    }


def _cardioid_report():
    return {
        "status": "passed",
        "coverage": "cardioid_shape_and_declared_direction",
        "checks": [{
            "name": "cardioid_polar_identity", "status": "passed",
            "measurements": {
                "max_relative_radial_residual": 1.04e-05,
                "tolerance_relative_to_extent": 0.005,
                "cusp_pointing_unit_vector": [2.7e-09, -1.0],
                "cusp_mm": [-5.4e-06, -0.000722],
            },
        }],
        "review_required": False,
        "applicable_requirement_kinds": ["cardioid_identity"],
    }


def _path_report():
    return {
        "status": "passed",
        "coverage": "explicit_perpendicular_arm_extents_and_width",
        "checks": [{
            "name": "perpendicular_arm_dimensions", "status": "passed",
            "geometry_ids": [1], "required_arm_extents_m": [3.0, 2.0],
            "required_width_m": 1.0,
            "expected_boundary_lengths_m": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0],
            "actual_boundary_lengths_m": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0],
            "orthogonal": True, "polygon_count": 1,
            "authority": "backend_measured_geometry",
        }],
    }


def _path_source_acceptance():
    return {
        "status": "not_checked", "coverage": "partial", "checks": [],
        "final_source_acceptance": {"status": "not_checked", "coverage": "partial",
                                    "checks": [], "unknown_requirements": []},
        "semantic_acceptance": {"status": "not_checked", "coverage": "partial",
                                "checks": [], "review_required": True,
                                "applicable_requirement_kinds": []},
        "path_relation_acceptance": _path_report(),
    }


def test_circular_corridor_is_not_verified_by_l_shaped_path_measurements():
    """L-path dimensions must not stand in for an explicitly circular corridor."""
    coverage = build_requirement_coverage_evidence(
        "画一个圆形走廊，宽1米，两条臂分别长3米和2米，直角连接",
        _path_source_acceptance())
    assert coverage["state"] == "partial"
    clauses = {item["requirement"]: item for item in coverage["clauses"]}
    assert clauses["画一个圆形走廊"]["status"] == "unverified"
    assert clauses["宽1米"]["status"] == "verified"
    assert clauses["两条臂分别长3米和2米"]["status"] == "verified"
    assert coverage["blocking_requirements"][0]["requirement"] == "画一个圆形走廊"


def test_attached_door_cannot_inherit_verified_l_path_clause():
    """An attached door is a separate requirement even without a comma."""
    coverage = build_requirement_coverage_evidence(
        "画一个L形走廊，宽1米，两条臂分别长3米和2米，直角连接并在墙上加一扇门",
        _path_source_acceptance())
    assert coverage["state"] == "partial"
    clauses = {item["requirement"]: item for item in coverage["clauses"]}
    assert clauses["直角连接"]["status"] == "verified"
    assert clauses["并在墙上加一扇门"]["status"] == "unverified"
    assert coverage["verified_requirement_count"] == 4
    assert coverage["blocking_requirements"][0]["requirement"] == "并在墙上加一扇门"


def test_cardioid_each_source_clause_is_bound_to_backend_measurement():
    source = "生成一个心形线（cardioid），尖点朝下，最大宽度3米"
    coverage = build_requirement_coverage_evidence(source, {
        "status": "partial", "coverage": "partial", "checks": [],
        "final_source_acceptance": {
            "status": "partial", "coverage": "partial",
            "checks": [_final_width_check(
                "user:0:scalar-1:width:心形线", "最大宽度3米", 23, 29)],
            "unknown_requirements": [], "review_required": False,
        },
        "semantic_acceptance": _cardioid_report(),
    })
    assert coverage["state"] == "complete"
    assert coverage["verified_requirement_count"] == 3
    clauses = {item["requirement"]: item for item in coverage["clauses"]}
    assert clauses["生成一个心形线（cardioid）"]["status"] == "verified"
    assert clauses["尖点朝下"]["status"] == "verified"
    assert clauses["最大宽度3米"]["status"] == "verified"
    assert all(item["authority"] == "backend_measured_geometry"
               for item in coverage["clauses"])
    assert any(e["verifier"] == "verify_final_source_contract"
               for e in clauses["最大宽度3米"]["evidence"])


def test_cardioid_semantic_partial_never_promotes_shape_or_direction():
    report = _cardioid_report()
    report["status"] = "partial"
    coverage = build_requirement_coverage_evidence(
        "生成一个心形线（cardioid），尖点朝下，最大宽度3米",
        {"status": "partial", "coverage": "partial", "checks": [],
         "final_source_acceptance": {"status": "partial", "coverage": "partial",
                                     "checks": [], "unknown_requirements": []},
         "semantic_acceptance": report})
    assert coverage["state"] == "partial"
    clauses = {item["requirement"]: item for item in coverage["clauses"]}
    assert clauses["生成一个心形线（cardioid）"]["status"] == "partial"
    assert clauses["尖点朝下"]["status"] == "partial"
    assert coverage["blocking_requirements"]


def test_path_measurement_closes_all_four_clauses_without_new_rule():
    source = "画一个L形走廊，宽1米，两条臂分别长3米和2米，直角连接"
    check = {
        "name": "perpendicular_arm_dimensions", "status": "passed",
        "geometry_ids": [1], "required_arm_extents_m": [3.0, 2.0],
        "required_width_m": 1.0,
        "expected_boundary_lengths_m": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0],
        "actual_boundary_lengths_m": [1.0, 1.0, 1.0, 2.0, 2.0, 3.0],
        "orthogonal": True, "polygon_count": 1,
        "authority": "backend_measured_geometry",
    }
    coverage = build_requirement_coverage_evidence(source, {
        "status": "not_checked", "coverage": "partial", "checks": [],
        "final_source_acceptance": {"status": "not_checked", "coverage": "partial",
                                    "checks": [], "unknown_requirements": []},
        "semantic_acceptance": {"status": "not_checked", "coverage": "partial",
                                "checks": [], "review_required": True,
                                "applicable_requirement_kinds": []},
        "path_relation_acceptance": {
            "status": "passed",
            "coverage": "explicit_perpendicular_arm_extents_and_width",
            "checks": [check],
        },
    })
    assert coverage["state"] == "complete"
    assert coverage["verified_requirement_count"] == 4
    width = next(item for item in coverage["clauses"] if item["requirement"] == "宽1米")
    assert len(width["evidence"]) == 1
    assert width["evidence"][0]["measurement"]["actual_mm"] == 1000.0


def test_unresolved_dimensions_remain_unbound_negative_protection():
    source = "画一个矩形宽4米高2米，在四个角各放一个半径0.5米的圆"
    coverage = build_requirement_coverage_evidence(source, {
        "status": "not_checked", "coverage": "partial", "checks": [],
        "final_source_acceptance": {"status": "not_checked", "coverage": "partial",
                                    "checks": [], "unknown_requirements": []},
        "semantic_acceptance": {"status": "not_checked", "coverage": "partial",
                                "checks": [], "review_required": True,
                                "applicable_requirement_kinds": []},
    })
    assert coverage["state"] == "partial"
    assert coverage["verified_requirement_count"] == 0
    assert {item["status"] for item in coverage["clauses"]} == {"unbound"}
    assert all(item["reason"] == "无法唯一绑定验证对象"
               for item in coverage["blocking_requirements"])


def test_semantic_partial_with_all_checks_passed_stays_blocking():
    source = "生成一个房子轮廓，宽4米高3米，屋顶是三角形，下面加一个门"
    semantic = {
        "status": "partial",
        "coverage": "triangle_roof_house_structural_relations_only",
        "requirements": [{
            "kind": "triangle_roof_house",
            "source_evidence": ["房子轮廓", "屋顶是三角", "门"],
        }],
        "checks": [
            {"name": "墙体与三角屋顶", "status": "passed"},
            {"name": "门位置", "status": "passed"},
        ],
        "review_required": False,
        "applicable_requirement_kinds": ["triangle_roof_house"],
    }
    coverage = build_requirement_coverage_evidence(source, {
        "status": "partial", "coverage": "partial", "checks": [],
        "final_source_acceptance": {"status": "not_checked", "coverage": "partial",
                                    "checks": [], "unknown_requirements": []},
        "semantic_acceptance": semantic,
    })
    assert coverage["state"] == "partial"
    clauses = {item["requirement"]: item for item in coverage["clauses"]}
    assert clauses["屋顶是三角形"]["status"] == "partial"
    assert clauses["下面加一个门"]["status"] == "partial"
    assert any(item["reason"] == "semantic_report_status_partial"
               for item in coverage["blocking_requirements"])


def test_unknown_requirement_is_preserved_not_silently_completed():
    source = "生成一个齿轮轮廓，外径2米，8个齿"
    coverage = build_requirement_coverage_evidence(source, {
        "status": "not_checked", "coverage": "partial", "checks": [],
        "final_source_acceptance": {
            "status": "not_checked", "coverage": "partial", "checks": [],
            "unknown_requirements": [{
                "source_requirement_id": "user:0:scalar-1:diameter:齿轮轮廓",
                "reason": "当前测量器不支持此要求",
            }],
            "review_required": True,
        },
        "semantic_acceptance": {"status": "not_checked", "coverage": "partial",
                                "checks": [], "review_required": True,
                                "applicable_requirement_kinds": []},
    })
    assert coverage["state"] == "partial"
    assert any("当前测量器不支持此要求" == item["reason"]
               for item in coverage["blocking_requirements"])
    diameter = next(item for item in coverage["clauses"]
                    if item["requirement"] == "外径2米")
    assert diameter["status"] == "unverified"
    assert diameter["authority"] == "backend_measured_geometry"


def test_complete_scope_evidence_is_reused_without_new_authority():
    coverage = build_requirement_coverage_evidence("完整部件清单：\n外圆：圆，圆心(0,0)，半径1米，坐标单位米", {
        "status": "passed", "coverage": "complete", "checks": [{
            "status": "passed", "authority": "backend_measured_geometry",
            "source_requirement": {"subject": "外圆", "evidence": "外圆：圆，圆心(0,0)，半径1米，坐标单位米"},
        }],
        "scope_evidence": {
            "state": "complete",
            "entries": [{
                "requirement_id": "source-scope:外圆",
                "evidence": "外圆：圆，圆心(0,0)，半径1米，坐标单位米",
                "measurement": {"kind": "圆", "center": [0, 0], "radius": 1000},
            }],
        },
    })
    assert coverage["state"] == "complete"
    assert coverage["verified_requirement_count"] == 1
    assert coverage["clauses"][0]["verifier"] == "verify_scoped_primitives"
    assert coverage["clauses"][0]["authority"] == "backend_measured_geometry"


def test_width_with_attached_door_cannot_verify_whole_width_clause():
    """A passing width measurement must not absorb an attached door."""
    coverage = build_requirement_coverage_evidence(
        "画一个L形走廊，宽1米并设一扇门，两条臂分别长3米和2米，直角连接",
        _path_source_acceptance())
    assert coverage["state"] == "partial"
    clauses = {item["requirement"]: item for item in coverage["clauses"]}
    assert clauses["画一个L形走廊"]["status"] == "verified"
    assert clauses["宽1米并设一扇门"]["status"] == "partial"
    assert "并设一扇门" in clauses["宽1米并设一扇门"]["reason"]
    assert clauses["两条臂分别长3米和2米"]["status"] == "verified"
    assert clauses["直角连接"]["status"] == "verified"
    assert coverage["verified_requirement_count"] == 3
    assert coverage["partial_requirement_count"] == 1
    assert coverage["blocking_requirements"][0]["requirement"] == "宽1米并设一扇门"


def test_cardioid_with_hole_cannot_be_verified_by_shape_identity_only():
    """Cardioid identity does not measure an additional circular hole."""
    source = "生成一个心形线（cardioid）含一个圆孔，尖点朝下，最大宽度3米"
    width_start = source.index("最大宽度3米")
    width_end = width_start + len("最大宽度3米")
    coverage = build_requirement_coverage_evidence(source, {
        "status": "partial", "coverage": "partial", "checks": [],
        "final_source_acceptance": {
            "status": "partial", "coverage": "partial",
            "checks": [_final_width_check(
                "user:0:scalar-1:width:心形线含一个圆孔",
                "最大宽度3米", width_start, width_end)],
            "unknown_requirements": [], "review_required": False,
        },
        "semantic_acceptance": _cardioid_report(),
    })
    assert coverage["state"] == "partial"
    clauses = {item["requirement"]: item for item in coverage["clauses"]}
    shape = clauses["生成一个心形线（cardioid）含一个圆孔"]
    assert shape["status"] == "partial"
    assert "含一个圆孔" in shape["reason"]
    assert clauses["尖点朝下"]["status"] == "verified"
    assert clauses["最大宽度3米"]["status"] == "verified"
    assert coverage["verified_requirement_count"] == 2
    assert coverage["partial_requirement_count"] == 1
    assert coverage["blocking_requirements"][0]["requirement"] == \
        "生成一个心形线（cardioid）含一个圆孔"


def _empty_acceptance():
    return {
        "status": "not_checked", "coverage": "partial", "checks": [],
        "final_source_acceptance": {"status": "not_checked", "coverage": "partial",
                                    "checks": [], "unknown_requirements": []},
        "semantic_acceptance": {"status": "not_checked", "coverage": "partial",
                                "checks": [], "review_required": True,
                                "applicable_requirement_kinds": []},
    }


def test_negative_centerline_clause_is_proven_by_measured_entity_types() -> None:
    text = "做一个边长850毫米的正方形检测平台外轮廓，只要这一圈闭合轮廓，不要中心线、尺寸标注或其它图形。"
    evidence = build_requirement_coverage_evidence(
        text,
        _empty_acceptance(),
        geometries=[{
            "id": "g1", "type": "polyline", "role": "outer_boundary",
            "vertices": [{"x": 0, "y": 0}, {"x": 850, "y": 0},
                         {"x": 850, "y": 850}, {"x": 0, "y": 850}],
            "closed": True,
        }],
    )

    clause = next(item for item in evidence["clauses"]
                  if "不要中心线" in item["requirement"])
    assert clause["status"] == "verified", clause
    roles = {item.get("role") for item in clause["evidence"]}
    assert {"absence_centerline", "absence_dimension", "absence_extra_geometry"} <= roles


def test_negative_centerline_fails_when_a_line_is_present() -> None:
    text = "只画一个圆，不要加十字中心线。"
    evidence = build_requirement_coverage_evidence(
        text,
        _empty_acceptance(),
        geometries=[
            {"id": "g1", "type": "circle", "center": {"x": 0, "y": 0}, "radius": 500},
            {"id": "g2", "type": "line", "role": "centerline",
             "start": {"x": -500, "y": 0}, "end": {"x": 500, "y": 0}},
        ],
    )

    clause = next(item for item in evidence["clauses"] if "中心线" in item["requirement"])
    assert clause["status"] != "verified"


def test_outer_and_inner_radius_clauses_bind_to_measured_circles() -> None:
    text = "画一个法兰盘平面：圆心在原点，外圆半径900毫米，内孔半径480毫米，在半径720毫米的圆周上均布6个半径60毫米的螺栓孔。"
    circles = [
        {"id": "outer", "type": "circle", "center": {"x": 0, "y": 0}, "radius": 900},
        {"id": "inner", "type": "circle", "center": {"x": 0, "y": 0}, "radius": 480},
    ] + [
        {"id": f"bolt-{i}", "type": "circle",
         "center": {"x": 720, "y": 0}, "radius": 60}
        for i in range(6)
    ]
    evidence = build_requirement_coverage_evidence(
        text, _empty_acceptance(), geometries=circles,
    )

    outer = next(item for item in evidence["clauses"] if item["requirement"] == "外圆半径900毫米")
    inner = next(item for item in evidence["clauses"] if item["requirement"] == "内孔半径480毫米")
    assert outer["status"] == "verified", outer
    assert inner["status"] == "verified", inner
    assert outer["evidence"][0]["measurement"]["geometry_id"] == "outer"
    assert inner["evidence"][0]["measurement"]["geometry_id"] == "inner"


def test_radial_identity_uses_logical_object_when_radii_are_equal() -> None:
    """Equal radii must not make the requested inner hole interchangeable."""
    text = "外圆半径480毫米，内孔半径480毫米。"
    geometries = [
        {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 480},
        {"id": 2, "type": "circle", "center": {"x": 100, "y": 0}, "radius": 480},
    ]
    logical_objects = [
        {"object_id": "outer", "label": "法兰盘外圆", "geometry_refs": [1]},
        {"object_id": "inner", "label": "法兰盘内孔", "geometry_refs": [2]},
    ]
    evidence = build_requirement_coverage_evidence(
        text, _empty_acceptance(), geometries=geometries,
        logical_objects=logical_objects,
    )
    outer = next(item for item in evidence["clauses"] if item["requirement"] == "外圆半径480毫米")
    inner = next(item for item in evidence["clauses"] if item["requirement"] == "内孔半径480毫米")
    assert outer["evidence"][0]["measurement"]["geometry_id"] == 1
    assert inner["evidence"][0]["measurement"]["geometry_id"] == 2

    from app.cad_source_acceptance import _radial_claims, _source_segments
    claims = _radial_claims(geometries, _source_segments(text), logical_objects)
    by_requirement = {claim["requirement"]: claim for claim in claims}
    assert by_requirement["外圆半径480毫米"]["measurement"]["object_id"] == "outer"
    assert by_requirement["外圆半径480毫米"]["measurement"]["geometry_id"] == 1
    assert by_requirement["内孔半径480毫米"]["measurement"]["object_id"] == "inner"
    assert by_requirement["内孔半径480毫米"]["measurement"]["geometry_id"] == 2


def test_single_wrong_radial_role_never_passes_on_equal_radius() -> None:
    """A sole inner hole must not satisfy an outer-circle fact."""
    from app.cad_requirement_binding import bind_construction_coverage

    text = "外圆半径480毫米。"
    geometries = [
        {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 480},
    ]
    logical_objects = [
        {"object_id": "inner", "label": "法兰盘内孔", "geometry_refs": [1]},
    ]
    coverage = build_requirement_coverage_evidence(
        text, _empty_acceptance(), geometries=geometries,
        logical_objects=logical_objects,
    )
    bound = bind_construction_coverage(
        coverage, logical_objects=logical_objects, geometries=geometries,
        plan_steps=[{
            "step_id": "inner-circle", "output_ref": "shape-1",
            "op": "add_circle", "semantic": {"label": "法兰盘内孔"},
        }],
        symbol_table={"shape-1": [1]}, source_text=text,
    )
    clause = bound["clauses"][0]
    assert clause["status"] != "verified", clause
    assert clause["status"] == "unbound", clause
    assert clause.get("unsupported_evidence"), clause

    # Simulate the post-commit rebind path: a clause promoted by an earlier
    # pass must be re-measured and cannot carry its verified status forward.
    rebound_input = deepcopy(bound)
    rebound_input["clauses"][0]["status"] = "verified"
    rebound_input["clauses"][0]["reason"] = "上一轮通过"
    rebound = bind_construction_coverage(
        rebound_input, logical_objects=logical_objects, geometries=geometries,
        plan_steps=[{
            "step_id": "inner-circle", "output_ref": "shape-1",
            "op": "add_circle", "semantic": {"label": "法兰盘内孔"},
        }],
        symbol_table={"shape-1": [1]}, source_text=text,
    )
    assert rebound["clauses"][0]["status"] != "verified"


def test_dimension_annotation_is_checked_before_absence_is_verified() -> None:
    text = "只画一个圆，不要尺寸标注。"
    evidence = build_requirement_coverage_evidence(
        text, _empty_acceptance(),
        geometries=[
            {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 500},
            {"id": 2, "type": "annotation", "role": "dimension", "text": "R500"},
        ],
    )
    clause = next(item for item in evidence["clauses"] if "尺寸标注" in item["requirement"])
    assert clause["status"] != "verified"
    dimension_claim = next(
        item for item in clause["evidence"] if item.get("role") == "absence_dimension"
    )
    assert dimension_claim["status"] == "failed"
    assert dimension_claim["measurement"]["forbidden_count"] == 1


def test_each_prohibited_category_is_recorded_separately() -> None:
    text = "只画一个圆，不要中心线、尺寸标注或其它图形。"
    evidence = build_requirement_coverage_evidence(
        text, _empty_acceptance(),
        geometries=[
            {"id": 1, "type": "circle", "center": {"x": 0, "y": 0}, "radius": 500},
            {"id": 2, "type": "annotation", "role": "dimension", "text": "R500"},
        ],
    )
    clause = next(item for item in evidence["clauses"] if "中心线" in item["requirement"])
    assert clause["status"] != "verified"
    roles = {item.get("role") for item in clause["evidence"]}
    assert {"absence_centerline", "absence_dimension", "absence_extra_geometry"} <= roles
    statuses = {
        item.get("role"): item.get("status")
        for item in clause["evidence"] if item.get("role", "").startswith("absence_")
    }
    assert statuses["absence_centerline"] == "verified"
    assert statuses["absence_dimension"] == "failed"



def test_radius_claim_rejects_a_circle_that_is_not_the_outer_one() -> None:
    text = "外圆半径900毫米。"
    evidence = build_requirement_coverage_evidence(
        text, _empty_acceptance(),
        geometries=[
            {"id": "small", "type": "circle", "center": {"x": 0, "y": 0}, "radius": 480},
        ],
    )

    clause = evidence["clauses"][0]
    assert clause["status"] != "verified"
