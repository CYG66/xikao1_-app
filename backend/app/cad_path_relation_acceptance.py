"""Measure source-requested path relations; never synthesize or repair CAD."""
from .cad_length_units import length_factors
import math
import re

from .cad_structure_contract import StructureContractError


def line_arc_source_requirements(source):
    """Consume endpoint-relative line/arc facts, without constructing geometry."""
    from .cad_source_acceptance import N, P, source_texts
    from .cad_source_intent import partition_preview_intent
    text,intents=partition_preview_intent('\n'.join(source_texts(source)))
    partial={'status':'not_checked','coverage':'partial','checks':[]}
    unit=r'(毫米|厘米|米|mm|cm|m)(?![a-zA-Z])'
    patterns={
        'units':r'坐标单位(?:为|是)?\s*'+unit,
        'line':r'从\s*'+P+r'\s*画长度\s*('+N+r')\s*'+unit+r'的直线[，,]\s*与x轴正向夹角\s*('+N+r')\s*度',
        'anchor':r'以直线(?:末点|终点)为圆弧起点',
        'offset':r'圆心在该点正(左|右|上|下)方\s*('+N+r')\s*'+unit,
        'radius':r'半径\s*('+N+r')\s*'+unit,
        'sweep':r'从起点(逆时针|顺时针)扫过\s*('+N+r')\s*度',
        'scope':r'只画相接的这条直线与圆弧[，,]\s*保持开放[，,]\s*不增加其他图形'}
    matches={}
    rest=text
    for key,pattern in patterns.items():
        found=list(re.finditer(pattern,rest,re.I))
        if len(found)!=1:return partial
        matches[key]=found[0]
        rest=re.sub(pattern,' ',rest,flags=re.I)
    if rest.strip(' \t\n，,。；;'):return {**partial,'unconsumed_text':rest.strip()}
    factors=length_factors('mm');m=matches['line'];coordinate=factors[matches['units'][1].lower()]
    length=float(m[3])*factors[m[4].lower()];angle=float(m[5])
    offset=matches['offset'];distance=float(offset[2])*factors[offset[3].lower()]
    radius=matches['radius'];radius=float(radius[1])*factors[radius[2].lower()]
    sweep=matches['sweep'];degrees=float(sweep[2])
    if not (length>0 and distance>0 and radius>0 and 0<degrees<360):return partial
    if abs(distance-radius)>.5:return {**partial,'reason':'arc_start_offset_inconsistent_with_radius'}
    vectors={'左':[-distance,0],'右':[distance,0],'上':[0,distance],'下':[0,-distance]}
    return {'status':'parsed','coverage':'complete','start_mm':[float(m[1])*coordinate,float(m[2])*coordinate],
            'length_mm':length,'angle_deg':angle,'center_offset_mm':vectors[offset[1]],'radius_mm':radius,
            'sweep_deg':degrees*(-1 if sweep[1]=='顺时针' else 1),
            'source_evidence':{k:v[0] for k,v in matches.items()},'intent_evidence':intents}


def verify_line_arc_source(source,geometries,*,evidence_context=None):
    """Bind the actual line endpoint, arc circle centre and directed sweep.

    Native primitives and a sampled open polyline use the same source facts.
    This reads existing paths only; it never builds or repairs a candidate.
    """
    from .cad_geometry_measurements import ordered_straight_path, measured, arc_facts
    from .cad_precision import ACCEPTANCE_MM
    parsed=line_arc_source_requirements(source)
    if parsed['coverage']!='complete':return parsed
    checks=[];ids=[g['id'] for g in geometries]
    def check(field,actual,expected,tolerance=ACCEPTANCE_MM):
        error=math.dist(actual,expected) if isinstance(expected,list) else abs(actual-expected)
        checks.append({'field':field,'actual':actual,'expected':expected,'error':error,
                       'status':'passed' if error<=tolerance else 'failed','geometry_ids':ids})
    try:
        arcs=[g for g in geometries if g.get('type')=='arc']
        lines=[g for g in geometries if g.get('type') in {'line','polyline'}]
        if len(arcs)>1 or len(arcs)+len(lines)!=len(geometries):raise ValueError('unexpected_geometry')
        facts=measured(ordered_straight_path,lines,parsed['start_mm'],evidence_context=evidence_context)
        points=facts['points_mm'];junction=points[1]
        if arcs and len(facts['lengths_mm'])!=1:raise ValueError('line_is_not_one_straight_span')
        if not arcs and len(points)<4:raise ValueError('missing_sampled_arc')
        check('line_length_mm',facts['lengths_mm'][0],parsed['length_mm'])
        delta=(facts['directions_deg'][0]-parsed['angle_deg']+180)%360-180
        check('line_angle_error_deg',delta,0,.01)
        expected_center=[p+v for p,v in zip(junction,parsed['center_offset_mm'])]
        if arcs:
            arc=arcs[0];af=measured(arc_facts,arc,evidence_context=evidence_context)
            check('arc_radius_mm',af['radius_mm'],parsed['radius_mm'])
            check('arc_center_from_line_endpoint_mm',list(af['center_mm']),expected_center)
            a,b=af['endpoints_mm'];forward=math.dist(junction,a)<=ACCEPTANCE_MM
            if not forward and math.dist(junction,b)>ACCEPTANCE_MM:raise ValueError('disconnected_arc')
            raw=arc['end_angle']-arc['start_angle']
            sweep=-((-raw)%360 or 360) if arc.get('clockwise') else (raw%360 or 360)
            actual_sweep=sweep if forward else -sweep
            if math.dist(b if forward else a,parsed['start_mm'])<=ACCEPTANCE_MM:
                raise ValueError('closed_path')
        else:
            center=expected_center;radius=parsed['radius_mm'];curve=points[1:]
            radial=max(abs(math.dist(p,center)-radius) for a,b in zip(curve,curve[1:])
                       for p in (a,b,[(a[0]+b[0])/2,(a[1]+b[1])/2]))
            check('arc_boundary_residual_mm',radial,0)
            angles=[math.degrees(math.atan2(p[1]-center[1],p[0]-center[0])) for p in curve]
            increments=[(b-a+180)%360-180 for a,b in zip(angles,angles[1:])]
            if any(value*parsed['sweep_deg']<=0 for value in increments):raise ValueError('reversed_or_backtracking_arc')
            actual_sweep=sum(increments)
        check('directed_arc_sweep_deg',actual_sweep,parsed['sweep_deg'],.01)
    except ValueError as exc:
        raise StructureContractError('线弧未形成来源指定的开放连接路径',
            {'reason':str(exc),'geometry_ids':ids,'checks':checks}) from exc
    report={'checks':checks,'geometry_ids':ids,'authority':'backend_measured_geometry',
            'source_evidence':parsed['source_evidence'],'intent_evidence':parsed['intent_evidence'],
            'measurement_scope':'endpoint_relative_line_arc_source'}
    if any(c['status']=='failed' for c in checks):raise StructureContractError('线弧长度、方向或端点关系不符合原文',report)
    return {**report,'status':'passed','coverage':'complete'}


def assemble_closed_boundary(geometries, tolerance_mm=.5):
    """Inspect an existing boundary, independent of primitive segmentation.

    Endpoints may share their measured tolerance; no missing edges are added.
    Return a polygon for measurement only, never replacement CAD geometry.
    """
    from .drawing_store import _geometry_points
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    if not math.isfinite(tolerance_mm) or tolerance_mm <= 0:
        raise ValueError('endpoint tolerance must be finite and positive')
    nodes=[];degrees=[];lines=[]
    def reject(reason):
        raise StructureContractError('图元未组成唯一、无重复边的闭合边界', {
            'geometry_ids':[g.get('id') for g in geometries], 'reason':reason,
            'endpoint_tolerance_mm':tolerance_mm, 'requires_structural_replan':True})
    def node(point):
        matches=[i for i,cluster in enumerate(nodes) if any(math.dist(p,point)<=tolerance_mm for p in cluster)]
        if len(matches)>1:reject('ambiguous_endpoint_cluster')
        index=matches[0] if matches else None
        if index is None:index=len(nodes);nodes.append([point]);degrees.append(0)
        elif not all(math.dist(p,point)<=tolerance_mm for p in nodes[index]):reject('ambiguous_endpoint_cluster')
        else:nodes[index].append(point)
        degrees[index]+=1
        return nodes[index][0]
    for g in geometries:
        if any(p.get('bulge',0) for p in g.get('vertices',[])):
            reject('unsupported_bulge')
        if g.get('type')=='arc':
            radius=float(g['radius']);delta=float(g['end_angle'])-float(g['start_angle'])
            if not math.isfinite(radius) or radius<=0 or not math.isfinite(delta) or abs(delta)<1e-12:
                reject('invalid_arc')
            sweep=(-((-delta)%360 or 360)) if g.get('clockwise') else (delta%360 or 360)
            # Measurement samples are bounded independently of preview resolution.
            step=2*math.acos(max(-1,min(1,1-min(.05,radius*.1)/radius)))
            count=max(2,math.ceil(abs(math.radians(sweep))/max(step,1e-12)))
            if count>20000:reject('sampling_budget_exceeded')
            points=[(g['center']['x']+radius*math.cos(math.radians(g['start_angle']+sweep*i/count)),
                     g['center']['y']+radius*math.sin(math.radians(g['start_angle']+sweep*i/count)))
                    for i in range(count+1)]
        elif g.get('type')=='polyline':
            points=[(p['x'],p['y']) for p in g.get('vertices',[])]
        else:
            points=[(p[0]*1000,p[1]*1000) for p in _geometry_points(g)]
        if len(points)<2:continue
        if not all(math.isfinite(v) for p in points for v in p):reject('invalid_coordinates')
        if any(math.dist(a,b)<1e-9 for a,b in zip(points,points[1:])):reject('zero_length_edge')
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
            'requires_structural_replan':True,
            'repair_instruction':'保持用户部件和尺寸，将现有线段/圆弧首尾连接成唯一边界；不得用重复边、补画整圆或丢弃不相连片段绕过检查。'})
    return polygons[0]


def path_relation_requirements(text):
    from .cad_source_acceptance import source_texts
    source = '\n'.join(source_texts(text))
    return bool(re.search(r'[sSＳｓ]\s*[形型]\s*(?:分割线|分界线|曲线|路径)', source))


def verify_path_relations(text, geometries, *, evidence_context=None):
    arms = verify_perpendicular_arm_dimensions(text, geometries)
    if arms is not None:
        return arms
    if not path_relation_requirements(text):
        return {'status':'not_checked','coverage':'partial','checks':[]}
    from .cad_geometry_measurements import measure_path_geometry,circle_facts
    from shapely.geometry import LineString, Point
    from .cad_source_acceptance import source_texts
    source='\n'.join(source_texts(text))
    pair_checks=[]
    active=[g for g in geometries if g.get('role') not in {'reference','annotation','ignored'}
            and g.get('selected') is not False]
    facts=measure_path_geometry(active,evidence_context=evidence_context)
    paths=facts['paths_m'];ids=facts['path_ids']
    def fail(message, **measurements):
        raise StructureContractError(message,{'authority':'backend_measured_geometry',
            'geometry_ids':ids,'required_relation':'continuous_open_s_path',
            'measurements':measurements,
            'instruction':'保留外边界与独立闭合部件，只修正开放分割路径的坐标或圆弧角度；相邻端点须重合，整条路径须连续且弯曲方向发生一次反转。'})
    if not paths:
        fail('缺少用户要求的开放S形路径。')
    nodes=[];edges=[]
    for points in paths:
        edge=[]
        for point in (points[0],points[-1]):
            index=next((i for i,p in enumerate(nodes) if math.dist(point,p)<=.0005),None)
            if index is None:
                index=len(nodes);nodes.append(point)
            edge.append(index)
        edges.append(edge)
    degrees=[sum(edge.count(i) for edge in edges) for i in range(len(nodes))]
    ends=[i for i,d in enumerate(degrees) if d==1]
    if len(ends)!=2 or any(d not in {1,2} for d in degrees):
        fail('S形路径端点未连接为一条无分叉开放链。',endpoint_degrees=degrees)
    current=ends[0];used=set();chain=[]
    while len(used)<len(edges):
        index=next((i for i,e in enumerate(edges) if i not in used and current in e),None)
        if index is None:fail('S形路径包含互不连接的片段。')
        points=paths[index] if edges[index][0]==current else list(reversed(paths[index]))
        chain.extend(points if not chain else points[1:])
        current=edges[index][1] if edges[index][0]==current else edges[index][0]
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
        outer_facts=facts['circle_facts'].get(outer['id'])
        if outer_facts is None:outer_facts=circle_facts(outer)
        center=[v/1000 for v in outer_facts['center_mm']];radius=outer_facts['radius_mm']/1000
        errors=[abs(math.dist(p,center)-radius) for p in (chain[0],chain[-1])]
        if max(errors)>.0005:fail('分割路径两端未连接外圆。',boundary_errors_m=errors)
        if any(math.dist(p,center)>radius+.0005 for p in chain):fail('分割路径超出外圆。')
        if re.search(r'经过(?:圆心|中心)|穿过(?:圆心|中心)',source) and shape.distance(Point(center))>.0005:
            fail('分割路径未经过用户指定的圆心。')
        if re.search(r'(?:两个|2个)对称小圆',source):
            inner=[g for g in circles if g['id']!=outer['id']]
            circle_ids=[g['id'] for g in inner]
            if len(inner)!=2:
                raise StructureContractError('对称小圆数量不符合要求',{'geometry_ids':circle_ids,
                    'required_count':2,'observed_count':len(inner)})
            inner_facts=[facts['circle_facts'].get(g['id']) or circle_facts(g) for g in inner]
            centers=[tuple(v/1000 for v in fact['center_mm']) for fact in inner_facts]
            radii=[fact['radius_mm']/1000 for fact in inner_facts]
            measured={'center_symmetry_error_m':math.hypot(centers[0][0]+centers[1][0]-2*center[0],
                centers[0][1]+centers[1][1]-2*center[1]),
                'radius_difference_m':abs(radii[0]-radii[1]),
                'outer_clearance_m':[radius-math.dist(c,center)-r for c,r in zip(centers,radii)],
                'divider_clearance_m':[shape.distance(Point(c))-r for c,r in zip(centers,radii)]}
            if (measured['center_symmetry_error_m']>.0005 or measured['radius_difference_m']>.0005
                    or min(measured['outer_clearance_m'])<=.0005
                    or min(measured['divider_clearance_m'])<=.0005):
                raise StructureContractError('对称小圆未位于分割区域内部，或与边界重合相交',{
                    'geometry_ids':circle_ids,'authority':'backend_measured_geometry','measurements':measured,
                    'repair_instruction':'仅修复两个小圆的位置或半径，保留已正确的外圆及开放S形分割线。小圆须等半径、关于外圆中心对称，并严格位于各自分割区域内部，不得与外圆或分割线重合。用户未给出小圆半径时可声明建模假设，不能将分割线的半圆当成小圆。'})
            pair_checks.append({'name':'symmetric_contained_circles','status':'passed',
                'geometry_ids':circle_ids,'measurements':measured,'authority':'backend_measured_geometry'})
    return {'status':'partial','coverage':'explicit_open_s_path_relations_only',
        'outer_circle':({'geometry_id':outer['id'],'radius_mm':outer['radius'],
                         'center_mm':[outer['center']['x'],outer['center']['y']]} if outer else None),
        'checks':[{'name':'continuous_open_s_path','status':'passed','authority':'backend_measured_geometry',
                   'geometry_ids':ids,'tolerance_mm':.5}]+pair_checks}


def verify_path_source_coverage(text, measured, geometries=None):
    """Associate the existing arm proof only with completely consumed prose."""
    from .cad_source_acceptance import source_texts
    partial={'status':'not_checked','coverage':'partial','checks':[]}
    if measured.get('coverage')=='explicit_open_s_path_relations_only' and geometries is not None:
        source='\n'.join(source_texts(text));rest=source
        checks=measured.get('checks') or [];outer=measured.get('outer_circle')
        if not outer or not {'continuous_open_s_path','symmetric_contained_circles'}<={c['name'] for c in checks if c['status']=='passed'}:return partial
        ids={outer['geometry_id']}|{i for c in checks for i in c.get('geometry_ids',[])}
        active=[g for g in geometries if g.get('selected') is not False and g.get('role') not in {'reference','annotation','ignored'}]
        if ids!={g['id'] for g in active}:return partial
        unit=r'(毫米|厘米|米|mm|cm|m)(?![a-zA-Z])';factors=length_factors('mm')
        pattern=r'外圆半径\s*(\d+(?:\.\d+)?)\s*'+unit
        radii=list(re.finditer(pattern,rest,re.I))
        if not radii or any(abs(float(m[1])*factors[m[2].lower()]-outer['radius_mm'])>.5 for m in radii):return partial
        rest=re.sub(pattern,' ',rest,flags=re.I)
        rest=re.sub(r'坐标单位(?:为|是)?\s*'+unit,' ',rest,flags=re.I)
        rest=re.sub(r'保持原始太极图要求|只生成预览|太极图|S形分割线|两个对称小圆|生成|创建|画|一个|和',' ',rest,flags=re.I)
        if rest.strip(' \t\r\n，,、。；;：:'):return {**partial,'unconsumed_text':rest.strip()}
        return {**measured,'status':'passed','coverage':'complete','source_evidence':source_texts(text)}
    if measured.get('status')!='passed' or measured.get('coverage')!='explicit_perpendicular_arm_extents_and_width':return partial
    from .cad_candidate_state import geometry_evidence_hash
    if measured.get('source_evidence')!=source_texts(text):return partial
    if geometries is not None and measured.get('geometry_hash')!=geometry_evidence_hash(geometries):return partial
    rest=measured.get('unconsumed_text')
    if rest is None or not measured.get('checks'):return partial
    if rest.strip(' \t\r\n，,、。；;：:'):return {**partial,'unconsumed_text':rest.strip()}
    return {**measured,'coverage':'complete','source_evidence':source_texts(text)}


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
    factors = length_factors('m')
    a,b = [float(arms[i])*factors[arms[i+1].lower()] for i in (1,3)]
    w = float(width[1])*factors[width[2].lower()]
    if min(a,b) <= w:
        return None
    # Remove only the two exact spans used in this measurement. Repeated or
    # conflicting dimensions must remain visible to coverage review.
    rest=source
    for match in sorted((arms,width),key=lambda m:m.start(),reverse=True):
        rest=rest[:match.start()]+' '+rest[match.end():]
    rest=re.sub(r'L形走廊|直角连接|生成|创建|绘制|画出|画|请|一个',' ',rest,flags=re.I)
    return {'arm_extents_m':[a,b],'width_m':w,'source_evidence':source_texts(text),'unconsumed_text':rest.strip(' \t\r\n，,、。；;：:'),
        'boundary_lengths_m':sorted([a,b,a-w,b-w,w,w]),
        'instruction':'两臂外侧总长分别使用所给长度，通道宽度是横截面宽度，不能作为整图宽度。直角连接后表达一条连续边界，内凹转角也是该边界的一部分，不是另一个闭合内框。只使用通用构造原语，坐标由模型规划；后端独立测量长度、直角和重复边界。'}


def verify_perpendicular_arm_dimensions(text, geometries):
    requirement=perpendicular_arm_requirements(text)
    if requirement is None:
        return None
    a,b=requirement['arm_extents_m'];w=requirement['width_m']
    from .drawing_store import _geometry_points
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    from .cad_semantic_acceptance import _corners
    lines=[]
    for geometry in geometries:
        points=_geometry_points(geometry)
        if geometry.get('closed') and points and points[0]!=points[-1]:
            points=points+[points[0]]
        if len(points)>1:
            lines.append(LineString(points))
    polygons=list(polygonize(unary_union(lines))) if lines else []
    expected=requirement['boundary_lengths_m']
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
    from .cad_candidate_state import geometry_evidence_hash
    return {'status':'passed','coverage':'explicit_perpendicular_arm_extents_and_width',
        'source_evidence':requirement['source_evidence'],'unconsumed_text':requirement['unconsumed_text'],
        'geometry_hash':geometry_evidence_hash(geometries),
        'checks':[{'name':'perpendicular_arm_dimensions','status':'passed',**evidence}]}
