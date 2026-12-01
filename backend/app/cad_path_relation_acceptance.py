"""Measure source-requested path relations; never synthesize or repair CAD."""
from dataclasses import dataclass
import math
import re

from .cad_structure_contract import StructureContractError


@dataclass(frozen=True)
class ClosedBoundaryMeasurement:
    """A measured boundary plus the authority behind every vertex."""

    polygon: object
    verification: tuple[str, ...]
    precision: dict
    geometry_ids: tuple
    tolerance_mm: float
    certified: bool
    verification_level: str

    def evidence(self) -> dict:
        return {
            **self.precision,
            "verification": list(self.verification),
            "geometry_ids": list(self.geometry_ids),
            "tolerance_mm": self.tolerance_mm,
            "certified": self.certified,
            "verification_level": self.verification_level,
        }


def _boundary_points_mm_with_evidence(geometry, tolerance_mm):
    """Boundary points plus the evidence for how they were obtained.

    Straight vertices are exact.  A circle/arc is tessellated with a proven
    chord-height bound.  An exact composite is sampled adaptively from its
    exact members with a proven chord-height bound.  The returned mapping
    distinguishes position error, length error, area error and the clearance
    below which a topological relation is not certified.
    """
    from .arc_semantics import arc_spec_from_mapping
    from .cad_topology_facts import (
        TopologyPrecisionError,
        exact_linework_points,
        exact_shape_points_with_evidence,
        has_exact_composite,
    )
    kind = str(geometry.get("type") or "").lower()
    if kind in {"line", "polyline"}:
        if has_exact_composite(geometry):
            try:
                points, evidence = exact_shape_points_with_evidence(
                    geometry, max_chord_error_mm=max(1e-9, min(tolerance_mm / 4.0, 0.05))
                )
            except Exception as exc:
                raise TopologyPrecisionError(
                    "certified_exact_member_sampling_failed",
                    f"精确复合成员无法在给定容差内生成有界采样：{exc}",
                    geometry_id=geometry.get("id"), geometry_type=kind,
                ) from exc
            return points, evidence
        return exact_linework_points(geometry, context="assemble_closed_boundary"), {
            "method": "exact_vertices",
            "source": "exact_vertices",
            "certified": True,
            "position_error_bound_mm": 0.0,
            "length_error_bound_mm": 0.0,
            "area_error_bound_mm2": 0.0,
            "topology_uncertainty_mm": 0.0,
            "verification_level": "exact",
            "exact_length": True,
            "exact_area": True,
        }
    if kind not in {"arc", "circle"}:
        raise TopologyPrecisionError(
            "exact_curve_not_linework", f"{kind} 不能转换为边界折线",
            geometry_id=geometry.get("id"), geometry_type=kind,
        )
    center = geometry.get("center") or {}
    try:
        cx, cy = float(center["x"]), float(center["y"])
        radius = float(geometry["radius"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TopologyPrecisionError(
            "invalid_curve_parameters", "圆/圆弧中心或半径无效",
            geometry_id=geometry.get("id"),
        ) from exc
    if radius <= 0 or not (math.isfinite(cx) and math.isfinite(cy) and math.isfinite(radius)):
        raise TopologyPrecisionError(
            "invalid_curve_parameters", "圆/圆弧半径必须为正的有限值",
            geometry_id=geometry.get("id"),
        )
    max_sagitta = max(1e-9, min(tolerance_mm / 4.0, 0.05))
    if kind == "circle":
        sweep = 2.0 * math.pi
        sweep_deg = 360.0
        sample = None
    else:
        try:
            sample = arc_spec_from_mapping(
                geometry, strict=geometry.get("clockwise") is not None,
                source="assemble_closed_boundary",
            )
        except Exception as exc:
            raise TopologyPrecisionError(
                "invalid_arc_parameters", f"圆弧参数无效：{exc}",
                geometry_id=geometry.get("id"),
            ) from exc
        sweep = abs(sample.sweep_rad)
        sweep_deg = abs(float(sample.sweep_deg))
    if radius <= max_sagitta:
        count = 8
    else:
        ratio = max_sagitta / radius
        # Same stable identity as the certified member sampler:
        # acos(1 - x) -> 2*asin(sqrt(x/2)) avoids catastrophic cancellation.
        step = 4.0 * math.asin(min(1.0, math.sqrt(ratio / 2.0)))
        if step <= 0.0:
            raise TopologyPrecisionError(
                "bounded_tessellation_step_underflow",
                "圆弧弦高步长下溢，无法给出有界结果",
                geometry_id=geometry.get("id"),
            )
        count = max(8, int(math.ceil(sweep / step)))
    if count > 4096:
        raise TopologyPrecisionError(
            "bounded_tessellation_budget_exceeded",
            "圆弧在给定容差下所需分段超过上限，无法给出有界结果",
            geometry_id=geometry.get("id"), required_pieces=count,
        )
    if sample is None:
        points = [
            (cx + radius * math.cos(2 * math.pi * index / count),
             cy + radius * math.sin(2 * math.pi * index / count))
            for index in range(count)
        ]
        points.append(points[0])
    else:
        points = sample.sample_points((cx, cy), radius, count=count, include_end=True)
    sagitta = radius * (1.0 - math.cos(math.radians(sweep_deg) / (2.0 * count)))
    return points, {
        "method": "arc_chord_tessellation",
        "source": "exact_curve_parameters",
        "certified": sagitta <= max_sagitta + 1e-12,
        "piece_count": count,
        "requested_chord_height_mm": max_sagitta,
        "chord_height_bound_mm": sagitta,
        "position_error_bound_mm": sagitta,
        "length_error_bound_mm": radius * math.radians(sweep_deg) ** 3 / (24.0 * count * count),
        "area_error_bound_mm2": radius ** 2 * math.radians(sweep_deg) ** 3 / (12.0 * count * count),
        "topology_uncertainty_mm": sagitta,
        "verification_level": "bounded_measurement",
        "exact_length": False,
        "exact_area": False,
    }


def _boundary_points_mm(geometry, tolerance_mm):
    """Backward-compatible label view of :func:`_boundary_points_mm_with_evidence`."""
    points, evidence = _boundary_points_mm_with_evidence(geometry, tolerance_mm)
    method = str(evidence.get("method") or "unknown")
    if method == "arc_chord_tessellation":
        method = "bounded_arc_tessellation"
    elif method == "certified_exact_member_sampling":
        method = "bounded_exact_member_sampling"
    return points, method


def measure_closed_boundary(geometries, tolerance_mm=.5):
    """Measure an existing boundary and retain its precision evidence."""
    from .cad_topology_facts import TopologyPrecisionError
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    nodes=[];degrees=[];lines=[];verification=[]; precision_items=[];snap_errors=[]
    def node(point):
        index=next((i for i,p in enumerate(nodes) if math.dist(p,point)<=tolerance_mm),None)
        if index is None:index=len(nodes);nodes.append(point);degrees.append(0)
        else:snap_errors.append(math.dist(point,nodes[index]))
        degrees[index]+=1
        return nodes[index]
    for g in geometries:
        try:
            raw,evidence=_boundary_points_mm_with_evidence(g,tolerance_mm)
            verification.append(str(evidence.get("method") or "unknown"))
            precision_items.append(evidence)
            points=[(p[0],p[1]) for p in raw]
        except TopologyPrecisionError as exc:
            raise StructureContractError('图元不是可精确判定的直线闭合边界',{
                'geometry_id':g.get('id'),'precision_error':exc.code,
                'verification':'exact_curve_members_required'}) from exc
        if len(points)<2:continue
        if g.get('closed') and math.dist(points[0],points[-1])>tolerance_mm:
            points.append(points[0])
        points[0]=node(points[0]);points[-1]=node(points[-1])
        lines.append(LineString(points))
    polygons=list(polygonize(unary_union(lines))) if lines else []
    if (len(lines)!=len(geometries) or not degrees or any(d!=2 for d in degrees)
            or len(polygons)!=1 or polygons[0].interiors
            or abs(sum(line.length for line in lines)-polygons[0].length)>tolerance_mm):
        raise StructureContractError('图元未组成唯一、无重复边的闭合边界',{
            'geometry_ids':[g['id'] for g in geometries],
            'endpoint_degrees':degrees,'closed_region_count':len(polygons),
            'verification':sorted(set(verification)),
            'requires_structural_replan':True,
            'repair_instruction':'保持用户部件和尺寸，将现有线段/圆弧首尾连接成唯一边界；不得用重复边、补画整圆或丢弃不相连片段绕过检查。'})
    position_known = all(
        item.get("position_error_bound_mm") is not None
        for item in precision_items
    )
    certified = (
        bool(precision_items)
        and position_known
        and all(bool(item.get("certified")) for item in precision_items)
    )
    max_snap = max(snap_errors, default=0.0)
    max_item_position = max(
        ((item.get("position_error_bound_mm") or 0.0) for item in precision_items),
        default=0.0,
    )
    position_bound = max_item_position + max_snap
    length_known = all(item.get("length_error_bound_mm") is not None for item in precision_items)
    area_known = all(item.get("area_error_bound_mm2") is not None for item in precision_items)
    length_bound = (
        sum(item.get("length_error_bound_mm") or 0.0 for item in precision_items)
        if certified and length_known and max_snap <= 0.0 else None
    )
    area_bound = (
        sum(item.get("area_error_bound_mm2") or 0.0 for item in precision_items)
        if certified and area_known and max_snap <= 0.0 else None
    )
    level = (
        "exact" if certified and max_snap <= 0.0
        and all(item.get("verification_level") == "exact" for item in precision_items)
        else "bounded_measurement" if certified
        else "sampled_measurement"
    )
    aggregate = {
        "schema": "cad.boundary-measurement.v1",
        "certified": certified,
        "position_certified": certified,
        "length_certified": bool(certified and length_bound is not None),
        "area_certified": bool(certified and area_bound is not None),
        "position_error_bound_mm": position_bound,
        "endpoint_snap_error_mm": max_snap,
        "endpoint_snap_count": sum(1 for value in snap_errors if value > 0.0),
        "length_error_bound_mm": length_bound,
        "area_error_bound_mm2": area_bound,
        "topology_uncertainty_mm": max(
            ((item.get("topology_uncertainty_mm") or 0.0) for item in precision_items),
            default=0.0,
        ) + max_snap,
        "scope": (
            "position includes certified member sampling and endpoint snapping; "
            "length/area only where reported; relations closer than "
            "topology_uncertainty_mm are not certified"
        ),
        "items": precision_items,
    }
    return ClosedBoundaryMeasurement(
        polygon=polygons[0],
        verification=tuple(sorted(set(verification))),
        precision=aggregate,
        geometry_ids=tuple(g.get("id") for g in geometries),
        tolerance_mm=float(tolerance_mm),
        certified=certified,
        verification_level=level,
    )


def assemble_closed_boundary(geometries, tolerance_mm=.5):
    """Compatibility wrapper; production callers use the measurement object."""
    return measure_closed_boundary(geometries, tolerance_mm).polygon


def path_relation_requirements(text):
    from .cad_source_acceptance import source_texts
    source = '\n'.join(source_texts(text))
    return bool(re.search(r'[sSＳｓ]\s*[形型]\s*(?:分割线|分界线|曲线|路径)', source))


def verify_path_relations(text, geometries):
    arms = verify_perpendicular_arm_dimensions(text, geometries)
    if arms is not None:
        return arms
    if not path_relation_requirements(text):
        return {'status':'not_checked','coverage':'partial','checks':[]}
    from .cad_topology_facts import TopologyPrecisionError
    from shapely.geometry import LineString, Point
    from .cad_source_acceptance import source_texts
    source='\n'.join(source_texts(text))
    pair_checks=[]
    active=[g for g in geometries if g.get('role') not in {'reference','annotation','ignored'}
            and g.get('selected') is not False]
    paths=[]
    ids=[]
    path_bounds=[]
    path_position_bounds=[]
    precision_evidence=[]
    for g in active:
        if g['type'] in {'circle','text'} or g.get('closed'):
            continue
        try:
            raw,evidence=_boundary_points_mm_with_evidence(g,.5)
        except TopologyPrecisionError as exc:
            raise StructureContractError('S形分割路径包含无法认证的曲线图元',{
                'geometry_id':g.get('id'),'precision_error':exc.code,
                'verification':'exact_curve_members_required'}) from exc
        if not evidence.get('certified') or evidence.get('position_error_bound_mm') is None:
            raise StructureContractError('S形分割路径的曲线采样缺少可证明的误差界',{
                'geometry_id':g.get('id'),'precision':evidence,
                'verification':'curve_precision_unverified'})
        points=[(p[0]/1000.0,p[1]/1000.0) for p in raw]
        precision_evidence.append({'geometry_id':g.get('id'), **evidence})
        if len(points)>1 and math.dist(points[0],points[-1])>.0005:
            paths.append(points)
            ids.append(g['id'])
            position_bound=float(evidence['position_error_bound_mm'])
            topology_bound=float(evidence.get('topology_uncertainty_mm') or position_bound)
            path_position_bounds.append(position_bound)
            path_bounds.append(max(position_bound,topology_bound)/1000.0)
    def fail(message, **measurements):
        raise StructureContractError(message,{'authority':'backend_measured_geometry',
            'geometry_ids':ids,'required_relation':'continuous_open_s_path',
            'measurements':measurements,
            'instruction':'保留外边界与独立闭合部件，只修正开放分割路径的坐标或圆弧角度；相邻端点须重合，整条路径须连续且弯曲方向发生一次反转。'})
    if not paths:
        fail('缺少用户要求的开放S形路径。')
    nodes=[];edges=[];node_bounds=[]
    for points,bound in zip(paths,path_bounds):
        edge=[]
        for point in (points[0],points[-1]):
            index=next((i for i,p in enumerate(nodes) if math.dist(point,p)<=.0005),None)
            if index is None:
                index=len(nodes);nodes.append(point);node_bounds.append(bound)
            else:
                gap=math.dist(point,nodes[index])
                allowed=.0005-bound-node_bounds[index]
                if allowed<=0.0 or gap>allowed:
                    fail('S形路径端点连接超出可认证精度预算。',
                         endpoint_gap_m=gap,
                         endpoint_position_bound_m=bound,
                         existing_endpoint_bound_m=node_bounds[index],
                         remaining_connection_tolerance_m=max(0.0,allowed))
                node_bounds[index]=max(node_bounds[index],bound)
            edge.append(index)
        edges.append(edge)
    degrees=[sum(edge.count(i) for edge in edges) for i in range(len(nodes))]
    ends=[i for i,d in enumerate(degrees) if d==1]
    if len(ends)!=2 or any(d not in {1,2} for d in degrees):
        fail('S形路径端点未连接为一条无分叉开放链。',endpoint_degrees=degrees)
    current=ends[0];used=set();chain=[];chain_bounds=[]
    while len(used)<len(edges):
        index=next((i for i,e in enumerate(edges) if i not in used and current in e),None)
        if index is None:fail('S形路径包含互不连接的片段。')
        forward=edges[index][0]==current
        points=paths[index] if forward else list(reversed(paths[index]))
        new_count=len(points) if not chain else len(points)-1
        chain.extend(points if not chain else points[1:])
        chain_bounds.extend([path_bounds[index]] * new_count)
        current=edges[index][1] if forward else edges[index][0]
        used.add(index)
    shape=LineString(chain)
    if not shape.is_simple:fail('S形路径自相交或回走。')
    signs=[]
    for a,b,c in zip(chain,chain[1:],chain[2:]):
        ux,uy=b[0]-a[0],b[1]-a[1];vx,vy=c[0]-b[0],c[1]-b[1]
        angle=math.atan2(ux*vy-uy*vx,ux*vx+uy*vy)
        if abs(angle)>.001:
            sign=1 if angle>0 else -1
            if not signs or signs[-1]!=sign:signs.append(sign)
    if len(signs)!=2:fail('路径不符合S形的两个相反弯曲段。',curvature_sign_sequence=signs)
    outer=None
    if '外圆' in source and re.search(r'分割线|分界线',source):
        circles=[g for g in active if g['type']=='circle']
        if not circles:fail('缺少分割路径所属的外圆。')
        outer=max(circles,key=lambda g:g['radius'])
        center=[outer['center']['x']/1000,outer['center']['y']/1000];radius=outer['radius']/1000
        endpoint_bound=max(chain_bounds[0],chain_bounds[-1])
        errors=[abs(math.dist(p,center)-radius) for p in (chain[0],chain[-1])]
        if max(errors)+endpoint_bound>.0005:
            fail('分割路径两端未连接外圆。',boundary_errors_m=errors,
                 endpoint_position_bound_m=endpoint_bound,
                 remaining_connection_tolerance_m=max(0.0,.0005-endpoint_bound))
        if any(math.dist(p,center)+bound>radius+.0005 for p,bound in zip(chain,chain_bounds)):
            fail('分割路径超出外圆或超界量无法与外圆误差分离。',
                 maximum_radius_overrun_m=max(math.dist(p,center)-radius for p in chain),
                 position_error_bound_m=max(chain_bounds))
        if re.search(r'经过(?:圆心|中心)|穿过(?:圆心|中心)',source):
            center_distance=shape.distance(Point(center))
            center_bound=max(chain_bounds)
            if center_distance+center_bound>.0005:
                fail('分割路径未经过用户指定的圆心。',center_distance_m=center_distance,
                     position_error_bound_m=center_bound,
                     remaining_tolerance_m=max(0.0,.0005-center_bound))
        if re.search(r'(?:两个|2个)对称小圆',source):
            inner=[g for g in circles if g['id']!=outer['id']]
            circle_ids=[g['id'] for g in inner]
            if len(inner)!=2:
                raise StructureContractError('对称小圆数量不符合要求',{'geometry_ids':circle_ids,
                    'required_count':2,'observed_count':len(inner)})
            centers=[(g['center']['x']/1000,g['center']['y']/1000) for g in inner]
            radii=[g['radius']/1000 for g in inner]
            measured={'center_symmetry_error_m':math.hypot(centers[0][0]+centers[1][0]-2*center[0],
                centers[0][1]+centers[1][1]-2*center[1]),
                'radius_difference_m':abs(radii[0]-radii[1]),
                'outer_clearance_m':[radius-math.dist(c,center)-r for c,r in zip(centers,radii)],
                'divider_clearance_m':[shape.distance(Point(c))-r for c,r in zip(centers,radii)],
                'divider_position_bound_m':max(chain_bounds),
                'divider_clearance_after_precision_m':[
                    shape.distance(Point(c))-r-max(chain_bounds) for c,r in zip(centers,radii)]}
            if (measured['center_symmetry_error_m']>.0005 or measured['radius_difference_m']>.0005
                    or min(measured['outer_clearance_m'])<=.0005
                    or min(measured['divider_clearance_after_precision_m'])<=.0005):
                raise StructureContractError('对称小圆未位于分割区域内部，或与边界重合相交',{
                    'geometry_ids':circle_ids,'authority':'backend_measured_geometry','measurements':measured,
                    'repair_instruction':'仅修复两个小圆的位置或半径，保留已正确的外圆及开放S形分割线。小圆须等半径、关于外圆中心对称，并严格位于各自分割区域内部，不得与外圆或分割线重合。用户未给出小圆半径时可声明建模假设，不能将分割线的半圆当成小圆。'})
            pair_checks.append({'name':'symmetric_contained_circles','status':'passed',
                'geometry_ids':circle_ids,'measurements':measured,'authority':'backend_measured_geometry'})
    return {'status':'partial','coverage':'explicit_open_s_path_relations_only',
        'checks':[{'name':'continuous_open_s_path','status':'passed','authority':'backend_measured_geometry',
                   'geometry_ids':ids,'tolerance_mm':.5,
                   'precision':{'schema':'cad.path-precision.v1',
                                'items':precision_evidence,
                                'position_error_bound_mm':max(path_position_bounds),
                                'topology_uncertainty_mm':max(path_bounds)*1000.0,
                                'topology_uncertainty_m':max(path_bounds),
                                'verification_level':(
                                    'exact' if all(i.get('verification_level')=='exact' for i in precision_evidence)
                                    else 'bounded_measurement'),
                                'scope':'curve position bound; length/area only where reported; relation comparisons use both-side position bounds; topological clearance below item topology_uncertainty_mm is not certified'}}]+pair_checks}


def perpendicular_arm_requirements(text):
    """Measure a constant-width, two-arm right-angle boundary from source.

    This is an acceptance rule, not a geometry constructor. Arm lengths refer
    to the two outer extents; an explicit inner/centreline length convention
    is left to its own verifier rather than silently reinterpreted.
    """
    from .cad_source_acceptance import source_texts
    source = '\n'.join(source_texts(text))
    if not re.search(r'直角连接', source) or re.search(r'内侧长|中心线长|净长', source):
        return None
    number = r'(\d+(?:\.\d+)?)\s*(毫米|厘米|米|mm|cm|m)'
    arms = re.search(r'(?:两|2)条臂分别长\s*' + number + r'\s*(?:和|与|、)\s*' + number, source, re.I)
    width = re.search(r'宽\s*' + number, source, re.I)
    if not arms or not width:
        return None
    factors = {'米':1, 'm':1, '厘米':.01, 'cm':.01, '毫米':.001, 'mm':.001}
    a,b = [float(arms[i])*factors[arms[i+1].lower()] for i in (1,3)]
    w = float(width[1])*factors[width[2].lower()]
    if min(a,b) <= w:
        return None
    return {'arm_extents_m':[a,b],'width_m':w,
        'boundary_lengths_m':sorted([a,b,a-w,b-w,w,w]),
        'instruction':'两臂外侧总长分别使用所给长度，通道宽度是横截面宽度，不能作为整图宽度。直角连接后表达一条连续边界，内凹转角也是该边界的一部分，不是另一个闭合内框。只使用通用构造原语，坐标由模型规划；后端独立测量长度、直角和重复边界。'}


def verify_perpendicular_arm_dimensions(text, geometries):
    requirement=perpendicular_arm_requirements(text)
    if requirement is None:
        return None
    a,b=requirement['arm_extents_m'];w=requirement['width_m']
    from .cad_topology_facts import TopologyPrecisionError, exact_linework_points
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    from .cad_semantic_acceptance import _corners
    lines=[]
    for geometry in geometries:
        try:
            points=[(p[0]/1000.0,p[1]/1000.0) for p in exact_linework_points(
                geometry, context="verify_perpendicular_arm_dimensions")]
        except TopologyPrecisionError as exc:
            raise StructureContractError('两臂边界包含无法精确判定的曲线图元',{
                'geometry_id':geometry.get('id'),'precision_error':exc.code,
                'verification':'exact_curve_members_required'}) from exc
        if geometry.get('closed') and points and points[0]!=points[-1]:
            points=points+[points[0]]
        if len(points)>1:
            lines.append(LineString(points))
    polygons=list(polygonize(unary_union(lines))) if lines else []
    expected=sorted([a,b,a-w,b-w,w,w])
    actual=[];orthogonal=False
    if len(polygons)==1 and not polygons[0].interiors:
        corners=_corners(list(polygons[0].exterior.coords),tolerance=.0005)
        vectors=[(q[0]-p[0],q[1]-p[1]) for p,q in zip(corners,corners[1:]+corners[:1])]
        actual=sorted(math.hypot(*v) for v in vectors)
        orthogonal=(len(vectors)==6 and all(abs(u[0]*v[0]+u[1]*v[1])
            <= .0005*max(math.hypot(*u),math.hypot(*v))
            for u,v in zip(vectors,vectors[1:]+vectors[:1])))
    passed=(orthogonal and len(actual)==6
        and all(abs(x-y)<=.0005 for x,y in zip(actual,expected))
        and abs(sum(line.length for line in lines)-polygons[0].length)<=.0005)
    evidence={'geometry_ids':[g['id'] for g in geometries],
        'required_arm_extents_m':[a,b],'required_width_m':w,
        'expected_boundary_lengths_m':expected,'actual_boundary_lengths_m':actual,
        'orthogonal':orthogonal,'polygon_count':len(polygons),
        'authority':'backend_measured_geometry'}
    if not passed:
        raise StructureContractError('两臂直角连接的长度、通道宽度或边界数量不符合原始要求。',{
            **evidence,'requires_structural_replan':True,
            'repair_instruction':'以原始需求的两条臂外侧长度和通道宽度约束边界；保留一个连续无自交的边界，不得再叠加相同轮廓，不得将通道宽度当成整图宽度。错误部件可合并或删除，其错误断言须一并重新编译，不能把旧模型假设当成用户要求。'})
    return {'status':'passed','coverage':'explicit_perpendicular_arm_extents_and_width',
        'checks':[{'name':'perpendicular_arm_dimensions','status':'passed',**evidence}]}
