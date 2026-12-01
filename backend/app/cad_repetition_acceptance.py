"""Source-grounded checks for local dimensions, tiling and rotational symmetry.

Only measures submitted geometry. No point generation or geometry repair.
"""
import math
import re
from .cad_structure_contract import StructureContractError
from .cad_creation_intent import local_creation_objects

NUMBER=r'\d+(?:\.\d+)?'
UNIT=r'(?:毫米|厘米|米|mm|cm|m)'


def mm(value,unit):
    return float(value)*{'毫米':1,'厘米':10,'米':1000,'mm':1,'cm':10,'m':1000}[unit.lower()]


def tiling_structure_requirements(source):
    grid=re.search(r'(\d+)\s*列\s*(\d+)\s*行',source)
    side=re.search(rf'边长\s*({NUMBER})\s*({UNIT})',source,re.I)
    if not (grid and side and '六边形' in source and re.search(r'无缝|共边',source)):
        return None
    length=mm(side[1],side[2])
    return {'columns':int(grid[1]),'rows':int(grid[2]),'cell_count':int(grid[1])*int(grid[2]),
        'cell_sides':6,'cell_side_mm':length,'neighbor_center_distance_mm':math.sqrt(3)*length,
        'instruction':'边长是单元局部尺寸，不是整体宽高。正多边形没有花瓣内谷，不要使用radial_pattern。所有单元同尺寸同朝向，相邻单元沿公共边法线平移两个内切圆半径，共享完整边且内部不重叠；错列排列，全部单元须通过公共边连通。坐标仍由模型规划并遵守plan.units，不能把毫米当米。'}


def parallel_strip_requirements(source):
    count=re.search(r'(\d+)条平行(?:横线|条带)',source)
    size=re.search(rf'每条长\s*({NUMBER})\s*({UNIT})\s*宽\s*({NUMBER})\s*({UNIT})',source,re.I)
    gap=re.search(rf'(中心距|净间距|间距)\s*({NUMBER})\s*({UNIT})',source,re.I)
    if not (count and size and gap):return None
    return {'count':int(count[1]),'length_mm':mm(size[1],size[2]),'width_mm':mm(size[3],size[4]),
        'spacing_mm':mm(gap[2],gap[3]),'spacing_reference':'center' if gap[1]=='中心距' else 'edge',
        'instruction':'长和宽属于每一条带，不能作为整体宽高。全部条带横向、相互平行并沿纵向排列；净间距不包含条带自身宽度，中心距才包含。不得用没有实际宽度的单条线替代有宽度的条带。'}


def tooth_boundary_requirements(source):
    count=re.search(r'(\d+)个齿',source)
    diameter=re.search(rf'外径\s*({NUMBER})\s*({UNIT})',source,re.I)
    if not (count and diameter and '轮廓' in source):return None
    if not 3<=int(count[1])<=100:return None
    root=re.search(rf'齿根圆直径\s*({NUMBER})\s*({UNIT})',source,re.I)
    width=re.search(rf'齿顶角宽\s*({NUMBER})\s*度',source)
    center=re.search(rf'(?:齿轮|齿形|共同)\s*中心\s*[（(]\s*({NUMBER})\s*[,，]\s*({NUMBER})\s*[）)]',source)
    return {'count':int(count[1]),'period_degrees':360/int(count[1]),'outer_radius_mm':mm(diameter[1],diameter[2])/2,
        'root_radius_mm':mm(root[1],root[2])/2 if root else None,
        'tip_angle_degrees':float(width[1]) if width else None,
        'center_mm':[float(center[1]),float(center[2])] if center else None,
        'instruction':'齿形近似边界须表达有宽度的齿顶和较低齿根，不是单一尖点构成的星形。各齿绕共同中心等距重复。一个周期从任意径向点开始，到该点绕同一中心旋转period_degrees后的同半径点结束；沿同一极角方向依次连接齿根、齿顶、下一齿根，不得回折交叉或把齿根起点接到齿顶终点。齿顶角宽小于整个周期角度。未给出的齿根和齿顶宽度可以选择合理值并声明假设。不要添加radial_pattern断言，它不支持齿顶平台；齿数、齿顶宽度、外径及重复关系由后端独立测量。此处只验证近似轮廓，不声明工业渐开线齿形合格。'}


def _angular_error_bound_deg(radius_mm, position_bound_mm):
    """Conservative angular error for two sampled directions from the centre.

    ``position_bound_mm`` is the outline point bound.  A separately bounded
    centre error may be included by a caller that has such a bound; it must not
    be inferred from the outline bound.  When a candidate centre is used as the
    reference for a rotation hypothesis, both outlines are rotated about that
    same reference, so its deviation from a theoretical centre is not added to
    the outline position error.
    """
    radius = float(radius_mm)
    bound = float(position_bound_mm or 0.0)
    if bound <= 0.0:
        return 0.0
    if radius <= 2.0 * bound:
        return 180.0
    ratio = min(1.0, (2.0 * bound) / (radius - 2.0 * bound))
    return math.degrees(2.0 * math.asin(ratio))


def branch_structure_requirements(source):
    source=source.split('\n后端试算反馈：',1)[0]
    if len(local_creation_objects(source))>1 or re.search(r'曲线|圆弧|贝塞尔|样条',source):return None
    if re.search(r'(?:生成|画|绘制|创建)\s*(?:[2-9]\d*|两|二|三|四|五|六|七|八|九|十)\s*(?:个|幅|朵|组)',source):return None
    radial=re.search(r'(\d+)\s*条对称分支',source)
    sides=re.search(r'每条分支带\s*(\d+)\s*个侧枝',source)
    if not radial or not sides:return None
    count,per=int(radial[1]),int(sides[1])
    if not 2<=count<=50 or not 1<=per<=8 or count*(per+1)>100:return None
    return {'main_count':count,'sides_per_main':per,'entity_count':count*(per+1)}


def validate_repetition_plan(source, plan):
    """Preflight branch inventory before executing coordinates."""
    if hasattr(plan,'model_dump'):
        plan=plan.model_dump(mode='json')
    requirement=branch_structure_requirements(source)
    if not requirement:
        return None
    from .cad_structure_contract import StructureContractError
    steps=plan.get('steps') or []
    if any(step.get('op')!='add_line' for step in steps):
        return {'status':'unverified','phase':'preflight_structure',
                'reason':'branch_inventory_requires_expansion','review_required':True}
    if len(steps)!=requirement['entity_count']:
        raise StructureContractError('分支计划数量与原文不一致', {
            'phase':'preflight_structure','expected_count':requirement['entity_count'],
            'observed_steps':len(steps),'main_count':requirement['main_count'],
            'sides_per_main':requirement['sides_per_main']})
    if any(step.get('op')!='add_line' for step in steps):
        raise StructureContractError('分支计划必须保留主枝和侧枝的独立线段',
            {'phase':'preflight_structure','expected_op':'add_line'})
    return {'status':'passed','phase':'preflight_structure',**requirement}


def verify_repetition_requirements(source,geometries):
    source=source.split('\n后端试算反馈：',1)[0]
    checks=[]
    objects=local_creation_objects(source)
    teeth=tooth_boundary_requirements(source)
    strips=parallel_strip_requirements(source)
    stair=re.search(rf'(\d+)\s*级.*?每级\s*宽\s*({NUMBER})\s*({UNIT})\s*高\s*({NUMBER})\s*({UNIT})',source,re.I)
    grid=re.search(r'(\d+)\s*列\s*(\d+)\s*行',source)
    side=re.search(rf'边长\s*({NUMBER})\s*({UNIT})',source,re.I)
    grid_match=bool(grid and side and re.search(r'六边形',source) and re.search(r'无缝|共边',source))
    branch_clause=bool(re.search(r'(\d+)\s*条对称分支',source)
        and re.search(r'每条分支带\s*(\d+)\s*个侧枝',source))
    recognized=[]
    if teeth:
        recognized.append(('tooth_boundary',[m.group(0) for m in
            (re.search(r'(\d+)个齿',source),re.search(rf'外径\s*({NUMBER})\s*({UNIT})',source,re.I)) if m]))
    if strips:
        recognized.append(('parallel_strip',[m.group(0) for m in
            (re.search(r'(\d+)条平行(?:横线|条带)',source),
             re.search(rf'每条长\s*({NUMBER})\s*({UNIT})\s*宽\s*({NUMBER})\s*({UNIT})',source,re.I),
             re.search(rf'(中心距|净间距|间距)\s*({NUMBER})\s*({UNIT})',source,re.I)) if m]))
    if stair:
        recognized.append(('stair_step',[stair.group(0)]))
    if grid_match:
        recognized.append(('hexagonal_tiling',[grid.group(0),side.group(0)]))
    if branch_clause:
        recognized.append(('branch_network',[
            re.search(r'(\d+)\s*条对称分支',source).group(0),
            re.search(r'每条分支带\s*(\d+)\s*个侧枝',source).group(0)]))
    # B. The source carries a recognized repetition/tiling/branch clause, but
    # multiple creation objects leave the check scope unresolved. Keep the
    # clause auditable as unverified instead of dropping it as not_checked.
    # Scope comes from source objects only; geometry appearance never adds a
    # requirement, and no new requirement is synthesized here.
    if recognized and len(objects)>1:
        return {'status':'unverified','coverage':'unscoped_multiple_objects',
            'review_required':True,'checks':[],
            'unknown_requirements':[{
                'source_requirement_id':'repetition_'+kind,
                'reason':'unscoped_multiple_objects',
                'evidence':evidence,
                'object_count':len(objects)} for kind,evidence in recognized]}
    gs=[g for g in geometries if g.get('selected') is not False
        and g.get('role') not in {'reference','annotation','ignored'}]
    def require(ok,name,measurements=None):
        if not ok:raise StructureContractError('重复结构验收失败：'+name,
            {'authority':'backend_measured_geometry','check':name,'measurements':measurements,
             **({'geometry_ids':[gs[i]['id'] for i in measurements['cells']],
                 'repair_instruction':'按原文局部尺寸和关系修正相关部件，保留无关正确部件；不得改变用户尺寸来绕过关系验收。'}
                if isinstance(measurements,dict) and 'cells' in measurements else {})})
        checks.append({'name':name,'status':'passed','authority':'backend_measured_geometry',
                       **({'measurements':measurements} if measurements is not None else {})})
    if teeth:
        from .cad_path_relation_acceptance import measure_closed_boundary
        from .cad_geometric_predicates import _segment_set_hausdorff_bounds
        boundary=measure_closed_boundary(gs)
        if not boundary.certified:
            raise StructureContractError('齿形边界包含无法认证的曲线采样',{
                'authority':'backend_measured_geometry',
                'check':'tooth_boundary_precision',
                'precision':boundary.evidence(),
                'limitation':'曲线采样没有可证明的位置误差界，不能作为齿形尺寸验收证据',
                'repair_instruction':'保留用户齿形，改用可认证的圆弧/精确复合构造或等待精确曲线验收能力；不得降低容差。'})
        polygon=boundary.polygon
        precision=boundary.evidence()
        position_bound=float(precision.get('position_error_bound_mm') or 0.0)
        if position_bound>=.5:
            raise StructureContractError('齿形边界位置误差已耗尽径向容差',{
                'authority':'backend_measured_geometry','check':'tooth_boundary_precision_budget',
                'precision':precision,'tolerance_mm':.5,
                'limitation':'位置误差不小于径向容差，无法区分合格与不合格齿形',
                'repair_instruction':'保留用户齿形，改用可认证的精确构造或提高采样精度；不得降低容差。'})
        radial_tolerance=.5-2*position_bound
        if radial_tolerance<=0:
            return {'status':'unverified','coverage':'explicit_repetition_relations_only',
                'checks':checks,'unknown_requirements':[{
                    'source_requirement_id':'repetition_tooth_boundary',
                    'reason':'radial_precision_budget_exhausted',
                    'position_error_bound_mm':position_bound,
                    'tolerance_mm':.5,
                    'limitation':'轮廓位置误差已耗尽径向与旋转重复的联合预算'}]}
        tooth_cells=list(range(len(gs)))
        checks.append({'name':'单一闭合齿形边界','status':'passed','authority':'backend_measured_geometry',
                       'precision':boundary.evidence()})
        xy=list(polygon.exterior.coords)
        if len(xy)>1 and math.dist(xy[0],xy[-1])<=.5:xy.pop()
        require(len(xy)>=3 and polygon.is_valid,'齿形边界有效')
        # Centre authority is explicit.  A user-specified centre is exact for
        # this acceptance.  Analytic outer-arc centres count as a proven common
        # centre only when their spread is exactly zero; otherwise their mean is
        # a measured candidate.  A measured hull mean is always a candidate.
        # A candidate is the exact reference for the rotation hypothesis under
        # test, not a claim about the true geometric centre; its deviation from
        # that centre is deliberately not assigned the outline position bound.
        outer_arc_centres=[]
        radius=teeth['outer_radius_mm']
        for geometry in gs:
            if geometry.get('type')!='arc':
                continue
            try:
                arc_radius=float(geometry.get('radius'))
                arc_centre=geometry.get('center') or {}
                arc_x=float(arc_centre['x']);arc_y=float(arc_centre['y'])
            except (KeyError,TypeError,ValueError):
                continue
            if abs(arc_radius-radius)<=radial_tolerance:
                outer_arc_centres.append((arc_x,arc_y))
        user_center=teeth.get('center_mm')
        center_error=0.0
        center_error_bound=None
        if user_center:
            cx,cy=float(user_center[0]),float(user_center[1])
            center_source='user_specified_center'
            center_status='user_specified'
            center_error_bound=0.0
            center_error_basis=(
                'user explicitly supplied the gear/teeth centre; it is exact for '
                'this acceptance and is not inferred from the measured outline')
        elif len(outer_arc_centres)>=2:
            cx=sum(point[0] for point in outer_arc_centres)/len(outer_arc_centres)
            cy=sum(point[1] for point in outer_arc_centres)/len(outer_arc_centres)
            spread=max(math.hypot(x-cx,y-cy) for x,y in outer_arc_centres)
            if spread<=1e-9:
                center_source='outer_arc_centers_exact'
                center_status='proven_analytic_common_center'
                center_error_bound=0.0
                center_error_basis=(
                    'all outer-radius arcs have the same analytic centre within '
                    'floating-point equality; spread %.6g mm' % spread)
            else:
                center_source='outer_arc_centers_mean_candidate'
                center_status='candidate_measured_center'
                center_error_basis=(
                    'outer-radius arc centres have non-zero spread %.6g mm; their '
                    'mean is used as a candidate rotation reference, not claimed '
                    'as a proven common centre' % spread)
        else:
            # No user centre and no usable analytic centre: the measured
            # outer-tip convex-hull mean is only a candidate.  A polygon
            # position bound does not bound the error of this mean; no such
            # bound is claimed.
            hull=list(polygon.convex_hull.exterior.coords)
            if len(hull)>1 and math.dist(hull[0],hull[-1])<=.5:hull.pop()
            if len(hull)<3:
                return {'status':'unverified','coverage':'explicit_repetition_relations_only',
                    'checks':checks,'unknown_requirements':[{
                        'source_requirement_id':'repetition_tooth_boundary',
                        'reason':'outer_tip_vertices_not_identifiable',
                        'position_error_bound_mm':position_bound,
                        'tolerance_mm':.5}]}
            cx=sum(point[0] for point in hull)/len(hull)
            cy=sum(point[1] for point in hull)/len(hull)
            center_source='outer_tip_vertex_mean_candidate'
            center_status='candidate_measured_center'
            center_error_basis=(
                'mean of measured outer-tip convex-hull vertices; used as a '
                'candidate rotation reference; no bound on its deviation from a '
                'true centre is claimed')
        radii=[math.hypot(x-cx,y-cy) for x,y in xy]
        require(abs(max(radii)-radius)<=radial_tolerance,'齿形外径',{'cells':tooth_cells,'actual_mm':2*max(radii),'expected_mm':2*radius,'precision_margin_mm':position_bound})
        outer=[abs(r-radius)<=radial_tolerance for r in radii]
        starts=[i for i,value in enumerate(outer) if value and not outer[i-1]]
        widths=[]
        for start in starts:
            run=[start];i=(start+1)%len(xy)
            while outer[i] and i!=start:run.append(i);i=(i+1)%len(xy)
            a,b=xy[run[0]],xy[run[-1]]
            angle=abs((math.atan2(b[1]-cy,b[0]-cx)-math.atan2(a[1]-cy,a[0]-cx)+math.pi)%math.tau-math.pi)
            widths.append(math.degrees(angle) if len(run)>=2 else 0)
        require(len(starts)==teeth['count'] and all(w>0 for w in widths),'有宽度齿顶的数量',
            {'cells':tooth_cells,'expected':teeth['count'],'actual':len(starts),'tip_width_degrees':widths})
        period=360.0/teeth['count']
        # The candidate/user/proven centre is the exact reference of this
        # rotation hypothesis.  Only the measured outline is uncertain on both
        # sides of the comparison, so the propagated distance error is 2b.
        propagation_error=2.0*position_bound
        rotation_budget=.5-propagation_error
        if rotation_budget<=1e-12:
            return {'status':'unverified','coverage':'explicit_repetition_relations_only',
                'checks':checks,'unknown_requirements':[{
                    'source_requirement_id':'repetition_tooth_boundary',
                    'reason':'rotation_precision_budget_exhausted',
                    'tolerance_mm':.5,
                    'position_error_bound_mm':position_bound,
                    'center_source':center_source,
                    'center_status':center_status,
                    'center_error_bound_mm':center_error_bound,
                    'propagation_error_mm':propagation_error,
                    'remaining_budget_mm':rotation_budget,
                    'limitation':'轮廓位置误差的双方传播已耗尽旋转重复容差'}]}
        angular_margin=_angular_error_bound_deg(radius, 2*position_bound)
        if angular_margin>=.05:
            raise StructureContractError('齿形角宽的位置误差已耗尽角度容差',{
                'authority':'backend_measured_geometry','check':'tooth_angle_precision_budget',
                'precision':precision,'position_angle_margin_degrees':angular_margin,
                'center_error_bound_mm':center_error_bound,'tolerance_degrees':.05,
                'limitation':'齿顶角宽不能在该位置误差下认证',
                'repair_instruction':'保留用户齿形，改用可认证的精确构造或提高采样精度；不得降低角度容差。'})
        angle_tolerance=.05-angular_margin
        if teeth['tip_angle_degrees'] is not None:
            require(all(abs(w-teeth['tip_angle_degrees'])<=angle_tolerance for w in widths),'齿顶角宽',
                {'cells':tooth_cells,'actual_degrees':widths,'expected_degrees':teeth['tip_angle_degrees'],
                 'tolerance_degrees':angle_tolerance,
                 'position_angle_margin_degrees':angular_margin,
                 'angular_margin_basis':'outline_position_bound_plus_candidate_center_uncertainty',
                 'position_error_bound_mm':position_bound,
                 'center_error_bound_mm':center_error_bound})
        else:
            require(max(widths)-min(widths)<=2*angle_tolerance,'齿顶角宽重复一致',
                {'cells':tooth_cells,'actual_degrees':widths,
                 'tolerance_degrees':2*angle_tolerance,
                 'position_angle_margin_degrees':angular_margin})
        if teeth['root_radius_mm'] is not None:
            require(abs(min(radii)-teeth['root_radius_mm'])<=radial_tolerance,'齿根圆半径',{'cells':tooth_cells,'actual_mm':min(radii),'expected_mm':teeth['root_radius_mm'],'precision_margin_mm':position_bound})
        start_angles=sorted((math.degrees(math.atan2(xy[index][1]-cy,xy[index][0]-cx))%360.0)
                            for index in starts)
        spacing=[(b-a)%360.0 for a,b in zip(start_angles,start_angles[1:]+[start_angles[0]+360.0])]
        require(len(start_angles)==teeth['count'] and
                all(abs(value-period)<=angle_tolerance for value in spacing),
            '齿顶起始角等距（补充）',{
                'cells':tooth_cells,'method':'tooth_start_angle_repetition',
                'period_degrees':period,'actual_spacing_degrees':spacing,
                'start_angles_degrees':start_angles,
                'tolerance_degrees':angle_tolerance,
                'position_angle_margin_degrees':angular_margin,
                'scope':'supplementary tip-start spacing only; the full outline rotation check is authoritative'})
        segments=list(zip(xy,xy[1:]+[xy[0]]))
        angle=math.radians(period);cosine,sine=math.cos(angle),math.sin(angle)
        rotated_xy=[(cx+(x-cx)*cosine-(y-cy)*sine,
                     cy+(x-cx)*sine+(y-cy)*cosine) for x,y in xy]
        rotated_segments=list(zip(rotated_xy,rotated_xy[1:]+[rotated_xy[0]]))
        bounds=_segment_set_hausdorff_bounds(segments,rotated_segments,rotation_budget)
        lower=bounds['lower_bound_mm'];upper=bounds['upper_bound_mm']
        if upper is not None and upper+propagation_error<=.5+1e-12:
            verdict='verified'
        elif lower-propagation_error>.5+1e-12:
            verdict='failed'
        else:
            verdict='unverified'
        measurements={
            'cells':tooth_cells,'method':'full_outline_continuous_hausdorff_rotation',
            'period_degrees':period,
            'center_source':center_source,'center_status':center_status,
            'center_mm':[cx,cy],
            'center_error_bound_mm':center_error_bound,
            'center_error_basis':center_error_basis,
            'position_error_bound_mm':position_bound,
            'propagation_error_mm':propagation_error,
            'distance_epsilon_mm':.5,
            'remaining_budget_mm':rotation_budget,
            'hausdorff_lower_bound_mm':lower,
            'hausdorff_upper_bound_mm':upper,
            'hausdorff_bound_method':bounds['method'],
            'hausdorff_evaluation_count':bounds.get('evaluation_count'),
            'hausdorff_role':'continuous_upper_bound',
            'three_state_verdict':verdict,
            'three_state_rule':'upper+propagation<=epsilon verified; lower-propagation>epsilon failed; otherwise unverified',
            'scope':'full closed outline compared with its period rotation about the declared or candidate reference centre; tip width and start spacing are supplementary checks'}
        if verdict=='verified':
            require(True,'齿形旋转重复关系',measurements)
        elif verdict=='failed':
            raise StructureContractError('重复结构验收失败：齿形完整轮廓旋转重复关系',{
                'authority':'backend_measured_geometry','check':'齿形完整轮廓旋转重复关系',
                'measurements':measurements,
                'geometry_ids':[gs[i]['id'] for i in tooth_cells],
                'repair_instruction':'修正齿根、齿侧或各齿局部轮廓，使整个闭合齿形按周期旋转后一致；不得只对齐齿顶起始角。'})
        else:
            reason=('continuous_rotation_sampling_budget_exceeded'
                    if bounds['method']=='sampling_budget_exceeded'
                    else 'continuous_rotation_distance_unresolved')
            return {'status':'unverified','coverage':'explicit_repetition_relations_only',
                'checks':checks,'unknown_requirements':[{
                    'source_requirement_id':'repetition_tooth_boundary',
                    'reason':reason,
                    'measurements':measurements,
                    'limitation':'连续距离下界尚未超过真实容差，上界或采样预算又不足以证明合格；不得判为几何失败'}]}
    if strips:
        from .cad_semantic_acceptance import _corners
        require(len(gs)==strips['count'],'平行条带数量',{'actual':len(gs),'expected':strips['count']})
        boxes=[]
        for i,g in enumerate(gs):
            points=_corners([(p['x'],p['y']) for p in g.get('vertices',[])])
            require(g.get('closed') and len(points)==4,'条带闭合矩形',{'cells':[i]})
            xs,ys=zip(*points);x,y,X,Y=min(xs),min(ys),max(xs),max(ys)
            require(all(any(math.dist(p,q)<=.5 for p in points) for q in [(x,y),(X,y),(X,Y),(x,Y)])
                and abs(X-x-strips['length_mm'])<=.5 and abs(Y-y-strips['width_mm'])<=.5,
                '每条横向条带长宽',{'cells':[i],'actual_mm':[X-x,Y-y],'expected':strips})
            boxes.append((x,y,X,Y,i))
        boxes.sort(key=lambda b:b[1])
        require(all(abs(b[0]-boxes[0][0])<=.5 and abs(b[2]-boxes[0][2])<=.5 for b in boxes),
            '条带横向对齐',{'cells':list(range(len(gs)))})
        for a,b in zip(boxes,boxes[1:]):
            actual=(b[1]+b[3]-a[1]-a[3])/2 if strips['spacing_reference']=='center' else b[1]-a[3]
            require(abs(actual-strips['spacing_mm'])<=.5,'平行条带间距',{
                'cells':[a[4],b[4]],'actual_mm':actual,'expected_mm':strips['spacing_mm'],
                'spacing_reference':strips['spacing_reference']})
    # Width/height scoped by “每级” cannot be interpreted as whole bounds.
    if stair:
        count=int(stair[1]);width=mm(stair[2],stair[3]);height=mm(stair[4],stair[5])
        require(len(gs)==1 and gs[0].get('type')=='polyline','单一台阶轮廓')
        points=gs[0]['vertices'];segments=[(b['x']-a['x'],b['y']-a['y']) for a,b in zip(points,points[1:])]
        if gs[0].get('closed') and math.dist((points[0]['x'],points[0]['y']),(points[-1]['x'],points[-1]['y']))>.5:
            segments.append((points[0]['x']-points[-1]['x'],points[0]['y']-points[-1]['y']))
        valid=False
        for start in range(len(segments)) if gs[0].get('closed') else [0]:
            ordered=segments[start:]+segments[:start];steps=ordered[:count*2];base=ordered[count*2:]
            horizontal=[abs(dy)<=.5 and abs(abs(dx)-width)<=.5 for dx,dy in steps]
            vertical=[abs(dx)<=.5 and abs(abs(dy)-height)<=.5 for dx,dy in steps]
            valid_steps=(len(steps)==count*2 and sum(horizontal)==count and sum(vertical)==count
                and all(horizontal[i]!=horizontal[i-1] for i in range(1,len(steps)))
                and abs(abs(sum(dx for dx,dy in steps))-count*width)<=.5
                and abs(abs(sum(dy for dx,dy in steps))-count*height)<=.5)
            valid_base=(not base and not gs[0].get('closed')) or (len(base)==2
                and any(abs(base[i][0])<=.5 and abs(abs(base[i][1])-count*height)<=.5
                    and abs(base[1-i][1])<=.5 and abs(abs(base[1-i][0])-count*width)<=.5
                    for i in (0,1)))
            valid=valid or (valid_steps and valid_base)
        require(valid,
            '每级尺寸及交替数量',{'segments_mm':segments,'step_width_mm':width,'step_height_mm':height})
    if grid_match:
        from shapely.geometry import Polygon
        count=int(grid[1])*int(grid[2]);length=mm(side[1],side[2]);polygons=[]
        require(len(gs)==count,'阵列单元数量',{'expected':count,'actual':len(gs)})
        for g in gs:
            points=g.get('vertices') or []
            if len(points)>1 and points[0]==points[-1]:points=points[:-1]
            require(g.get('type')=='polyline' and g.get('closed') and len(points)==6,'闭合六边形单元')
            xy=[(p['x'],p['y']) for p in points];polygon=Polygon(xy)
            cx=sum(x for x,y in xy)/6;cy=sum(y for x,y in xy)/6
            require(polygon.is_valid and all(abs(math.dist(a,b)-length)<=.5 for a,b in zip(xy,xy[1:]+xy[:1]))
                and all(abs(math.dist((cx,cy),p)-length)<=.5 for p in xy),'正六边形局部边长')
            polygons.append(polygon)
        adjacency={i:set() for i in range(count)}
        conflicts=[]
        for i in range(count):
            for j in range(i):
                overlap=polygons[i].intersection(polygons[j]).area
                if overlap>1:
                    conflicts.append({'cells':[i,j],'geometry_ids':[gs[i]['id'],gs[j]['id']],
                        'overlap_area_mm2':overlap,
                        'centers_mm':[[polygons[k].centroid.x,polygons[k].centroid.y] for k in (i,j)]})
                # Permit sub-millimetre coordinate rounding at a shared edge.
                shared=polygons[i].boundary.intersection(polygons[j].boundary.buffer(.25)).length
                if shared>=length-.5:adjacency[i].add(j);adjacency[j].add(i)
        if conflicts:
            require(False,'单元内部不得重叠',{
                'cells':sorted({k for pair in conflicts for k in pair['cells']}),
                'overlap_pairs':conflicts,'maximum_overlap_area_mm2':1,
                'required_neighbor_center_distance_mm':math.sqrt(3)*length,
                'instruction':'同时修复全部列出的冲突对；不能只修第一对后把重叠转移给其他邻居。边长和六边形形状保持不变，只调整重复单元的整体位置。'})
        visited=set();pending=[0] if count else []
        while pending:
            node=pending.pop()
            if node not in visited:visited.add(node);pending.extend(adjacency[node]-visited)
        require(len(visited)==count,'全部单元通过完整公共边连通')
    network=branch_structure_requirements(source)
    if network:
        count=network['main_count'];per=network['sides_per_main']
        require(count>=2 and len(gs)==count*(per+1) and all(g.get('type')=='line' for g in gs),'主枝及侧枝总数量')
        edges=[tuple((g[k]['x'],g[k]['y']) for k in ('start','end')) for g in gs]
        # Centroid of all endpoints is rotation invariant, including when
        # branches share a center but their endpoints are not unique.
        cx=sum(p[0] for e in edges for p in e)/(2*len(edges));cy=sum(p[1] for e in edges for p in e)/(2*len(edges))
        center=(cx,cy);main=[];sides=[]
        for a,b in edges:
            if math.dist(a,center)<=.5:main.append((a,b))
            elif math.dist(b,center)<=.5:main.append((b,a))
            else:sides.append((a,b))
        require(len(main)==count and len(sides)==count*per,'主枝必须连接共同中心')
        side_lengths=re.findall(rf'侧枝[^，。；;\n]{{0,8}}(?:长度|长)\s*({NUMBER})\s*({UNIT})|(?:长度|长)\s*({NUMBER})\s*({UNIT})[^；;。\n]{{0,30}}?侧枝',source,re.I)
        side_length=next((mm(a or c,b or d) for a,b,c,d in reversed(side_lengths)),None)
        anchors=re.findall(rf'在半径\s*({NUMBER})\s*({UNIT})\s*处',source,re.I)
        anchor_radius=mm(*anchors[-1]) if anchors else None
        angles=re.findall(rf'与主枝夹角\s*({NUMBER})\s*度',source)
        branch_angle=float(angles[-1]) if angles else None
        assigned=set()
        for _,end in main:
            length=math.dist(end,center)
            require(length>.5,'主枝不得退化')
            ux=(end[0]-cx)/length;uy=(end[1]-cy)/length
            attached=[]
            for index,edge in enumerate(sides):
                if index in assigned:continue
                for anchor,tip in (edge,edge[::-1]):
                    x,y=anchor[0]-cx,anchor[1]-cy;along=x*ux+y*uy;cross=x*uy-y*ux
                    if .5<along<length-.5 and abs(cross)<=.5:
                        attached.append(((tip[0]-anchor[0])*ux+(tip[1]-anchor[1])*uy,
                                         -(tip[0]-anchor[0])*uy+(tip[1]-anchor[1])*ux,along))
                        assigned.add(index);break
            require(len(attached)==per,'每条主枝连接指定数量侧枝')
            if side_length is not None:
                require(all(abs(math.hypot(a,b)-side_length)<=.5 for a,b,_ in attached),'侧枝原文长度')
            if anchor_radius is not None:
                require(all(abs(position-anchor_radius)<=.5 for _,_,position in attached),'侧枝原文连接位置')
            if branch_angle is not None:
                require(all(abs(a/max(math.hypot(a,b),1e-9)-math.cos(math.radians(branch_angle)))<=.001
                            for a,b,_ in attached),'侧枝原文夹角')
            if per==2:
                a,b=attached
                require(abs(a[0]-b[0])<=.5 and abs(a[1]+b[1])<=.5
                    and abs(a[2]-b[2])<=.5 and abs(a[1])>.5,'同一主枝两侧枝镜面对称')
        require(len(assigned)==len(sides),'不得存在游离侧枝')
        radius=re.search(rf'最大半径\s*({NUMBER})\s*({UNIT})',source,re.I)
        if radius:
            target=mm(radius[1],radius[2]);actual=max(math.dist(center,p) for edge in edges for p in edge)
            require(abs(actual-target)<=.5,'整体最大半径',{'expected_mm':target,'actual_mm':actual})
        angle=math.tau/count;c,s=math.cos(angle),math.sin(angle)
        remaining=list(edges)
        for edge in edges:
            rotated=[(cx+(x-cx)*c-(y-cy)*s,cy+(x-cx)*s+(y-cy)*c) for x,y in edge]
            index=next((i for i,(a,b) in enumerate(remaining) if
                (math.dist(a,rotated[0])<=.5 and math.dist(b,rotated[1])<=.5)
                or (math.dist(b,rotated[0])<=.5 and math.dist(a,rotated[1])<=.5)),None)
            require(index is not None,'各分支旋转对应一致，侧枝长度与位置对称')
            remaining.pop(index)
    return {'status':'partial' if checks else 'not_checked','coverage':'explicit_repetition_relations_only','checks':checks}
