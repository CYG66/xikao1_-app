"""Conservative source-bound relations over independently matched primitives.

No model labels, geometry generation or geometric repair is performed here.
"""
import math
import re

from .cad_structure_contract import StructureContractError


def extract_named_relations(text, subjects):
    from .cad_source_acceptance import source_texts
    subjects=set(subjects)
    aliases={s:s for s in subjects}
    for group in ({'圆','圆形'},{'矩形','长方形'}):
        present=subjects&group
        if len(present)==1:
            canonical=next(iter(present))
            aliases.update({name:canonical for name in group})
    names='|'.join(re.escape(s) for s in sorted(aliases,key=len,reverse=True))
    if not names:return []
    pair=rf'(?P<a>{names})(?:与|和)(?P<b>{names})'
    patterns=[(pair+r'(?:的)?端点相接','endpoint_connected'),
        (pair+r'(?:内部)?不重叠','interiors_disjoint'),(pair+r'外切','externally_tangent'),
        (rf'(?P<a>{names})位于(?P<b>{names})内部','inside')]
    for phrase,kind in [('左(?:侧|方)','left_of'),('右(?:侧|方)','right_of'),('上方','above'),('下方','below')]:
        patterns.append((rf'(?P<a>{names})完全位于(?P<b>{names})(?:的)?{phrase}',kind))
        patterns.append((rf'(?P<a>{names})(?:在|位于)(?P<b>{names})(?:的)?正{phrase}','direct_'+kind))
    result=[]
    for i,source in enumerate(source_texts(text)):
        for match in re.finditer(r'[^，,。；;\n]+',source):
            clause=match[0].strip()
            for pattern,kind in patterns:
                parsed=re.fullmatch(pattern,clause)
                if parsed and aliases[parsed['a']]!=aliases[parsed['b']]:
                    start=match.start()+len(match[0])-len(match[0].lstrip())
                    result.append({'subjects':[aliases[parsed['a']],aliases[parsed['b']]],'kind':kind,
                        'source_id':f'source-{i+1}',
                        'evidence':{'start':start,'end':start+len(clause),'text':clause}})
                    break
    return result


def _region(g, *, evidence_context=None):
    from .cad_structure_contract import _frame
    from .cad_geometry_measurements import measured,circle_facts
    if g.get('type')=='circle':
        fact=measured(circle_facts,g,evidence_context=evidence_context)
        return ('circle',fact['center_mm'],fact['radius_mm'])
    frame=_frame(g,evidence_context=evidence_context)
    return ('rectangle',frame) if frame else None


def _corners(region):
    x,y,w,h=region[1]
    return [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]


def _inside(a,b,tolerance):
    if b[0]=='rectangle':
        x,y,w,h=b[1]
        if a[0]=='circle':
            (cx,cy),r=a[1:]
            points=[(cx-r,cy-r),(cx+r,cy+r)]
        else:points=_corners(a)
        return all(x-tolerance<=px<=x+w+tolerance and y-tolerance<=py<=y+h+tolerance for px,py in points)
    if a[0]=='circle':return math.dist(a[1],b[1])+a[2]<=b[2]+tolerance
    return all(math.dist(p,b[1])<=b[2]+tolerance for p in _corners(a))


def _disjoint(a,b,tolerance):
    if a[0]==b[0]=='circle':return math.dist(a[1],b[1])>=a[2]+b[2]-tolerance
    if a[0]==b[0]=='rectangle':
        x,y,w,h=a[1];xx,yy,ww,hh=b[1]
        return min(x+w,xx+ww)-max(x,xx)<=tolerance or min(y+h,yy+hh)-max(y,yy)<=tolerance
    if a[0]=='rectangle':a,b=b,a
    return _circle_rectangle_gap(a,b)>=-tolerance


def _circle_rectangle_gap(a,b):
    (cx,cy),r=a[1:];x,y,w,h=b[1]
    closest=(min(max(cx,x),x+w),min(max(cy,y),y+h))
    return math.dist((cx,cy),closest)-r


def _member_relation(kind,a,b,tolerance,evidence_context):
    """Test real closed members. Empty space between strips is not material."""
    sides=[g if isinstance(g,list) else [g] for g in (a,b)]
    details={'subject_geometry_ids':[[g['id'] for g in side] for side in sides]}
    left,right=[[_region(g,evidence_context=evidence_context) for g in side] for side in sides]
    if not left or not right or not all(left+right):return None,details
    if kind=='inside':
        if isinstance(b,list):return None,details
        outside=[g['id'] for g,r in zip(sides[0],left) if not _inside(r,right[0],tolerance)]
        return not outside,{**details,'outside_geometry_ids':outside}
    if kind=='interiors_disjoint':
        for i,x in enumerate(left):
            for j,y in enumerate(right):
                if not _disjoint(x,y,tolerance):
                    return False,{**details,'overlapping_pair':[sides[0][i]['id'],sides[1][j]['id']]}
        return True,{**details,'checked_pairs':len(left)*len(right)}
    # A circle is externally tangent to a union only if no member
    # intersects its interior and at least one boundary touches.
    if left[0][0]=='rectangle':left,right=right,left
    if len(left)!=1 or left[0][0]!='circle' or any(r[0]!='rectangle' for r in right):
        return None,details
    gaps=[_circle_rectangle_gap(left[0],r) for r in right]
    return abs(min(gaps))<=tolerance,{**details,'minimum_gap_mm':min(gaps),'member_gaps_mm':gaps}


def _endpoints(g, *, evidence_context=None):
    if g.get('type')=='line':return [(g[k]['x'],g[k]['y']) for k in ('start','end')]
    if g.get('type')=='arc':
        return [(g['center']['x']+g['radius']*math.cos(math.radians(g[k])),
                 g['center']['y']+g['radius']*math.sin(math.radians(g[k]))) for k in ('start_angle','end_angle')]
    region=_region(g,evidence_context=evidence_context)
    if region and region[0]=='rectangle':return _corners(region)
    return None


def measure_pair_relation(kind,a,b,*,evidence_context=None):
    """Use bound geometries in declared order, independent of source syntax."""
    from .cad_precision import ACCEPTANCE_MM
    from .cad_construction import construction_geometry_bounds
    from .cad_geometry_measurements import measured
    tolerance=ACCEPTANCE_MM;valid=None;measurements={}
    grouped=isinstance(a,list) or isinstance(b,list)
    if grouped and kind in {'inside','interiors_disjoint','externally_tangent'}:
        return _member_relation(kind,a,b,tolerance,evidence_context)
    directional=kind.removeprefix('direct_') in {'left_of','right_of','above','below'}
    regions=[None,None] if grouped or directional else [_region(g,evidence_context=evidence_context) for g in (a,b)]
    if kind=='inside' and all(regions):valid=_inside(*regions,tolerance)
    elif kind in {'concentric','center_above','center_below','center_left_of','center_right_of'} and all(regions):
        centers=[r[1] if r[0]=='circle' else (r[1][0]+r[1][2]/2,r[1][1]+r[1][3]/2) for r in regions]
        measurements['center_distance_mm']=math.dist(*centers)
        if kind=='concentric':
            valid=measurements['center_distance_mm']<=tolerance
        else:
            axis=1 if kind in {'center_above','center_below'} else 0
            sign=1 if kind in {'center_above','center_right_of'} else -1
            delta=centers[0][axis]-centers[1][axis]
            measurements.update(axis='xy'[axis],center_delta_mm=delta)
            valid=sign*delta>tolerance
    elif kind=='interiors_disjoint' and all(regions):valid=_disjoint(*regions,tolerance)
    elif kind in {'externally_tangent','internally_tangent'} and all(r and r[0]=='circle' for r in regions):
        distance=math.dist(regions[0][1],regions[1][1])
        ra,rb=regions[0][2],regions[1][2]
        internal=kind=='internally_tangent'
        expected=abs(ra-rb) if internal else ra+rb
        measurements.update(center_distance_mm=distance,expected_distance_mm=expected,
                            residual_mm=distance-expected)
        valid=abs(distance-expected)<=tolerance and (not internal or min(expected,distance)>tolerance)
    elif kind=='externally_tangent' and all(regions) and {r[0] for r in regions}=={'circle','rectangle'}:
        circle,rectangle=regions if regions[0][0]=='circle' else regions[::-1]
        gap=_circle_rectangle_gap(circle,rectangle)
        valid=abs(gap)<=tolerance
        measurements={'minimum_gap_mm':gap}
    elif kind=='endpoint_connected':
        aa,bb=[_endpoints(g,evidence_context=evidence_context) for g in (a,b)]
        if aa and bb:valid=min(math.dist(x,y) for x in aa for y in bb)<=tolerance
    elif directional:
        aa,bb=[measured(construction_geometry_bounds,g if isinstance(g,list) else [g],
                        evidence_context=evidence_context) for g in (a,b)]
        direction=kind.removeprefix('direct_')
        if direction=='left_of':valid=aa['max_x']<=bb['min_x']+tolerance
        elif direction=='right_of':valid=aa['min_x']>=bb['max_x']-tolerance
        elif direction=='above':valid=aa['min_y']>=bb['max_y']-tolerance
        else:valid=aa['max_y']<=bb['min_y']+tolerance
        if kind.startswith('direct_'):
            axis='x' if direction in {'above','below'} else 'y'
            error=abs((aa['min_'+axis]+aa['max_'+axis]-bb['min_'+axis]-bb['max_'+axis])/2)
            valid=valid and error<=tolerance
            measurements={'alignment_axis':axis,'center_alignment_error_mm':error}
        if grouped:
            measurements.update(bounds_mm=[aa,bb],subject_geometry_ids=[
                [item['id'] for item in g] if isinstance(g,list) else [g['id']] for g in (a,b)])
    return valid,measurements


def verify_named_relations(text, geometries, bindings, *, evidence_context=None,relations=None):
    from .cad_precision import ACCEPTANCE_MM as tolerance
    by_id={g['id']:g for g in geometries}
    subjects={b['subject']:b['geometry_ids'] for b in bindings}
    checks=[]
    if relations is None:relations=extract_named_relations(text,subjects)
    for relation in relations:
        ids=[subjects[s][0] for s in relation['subjects']]
        a,b=[by_id[i] for i in ids]
        valid,measurements=measure_pair_relation(relation['kind'],a,b,evidence_context=evidence_context)
        check={**relation,'geometry_ids':ids,'status':'passed' if valid else 'unverified' if valid is None else 'failed',
            'authority':'backend_measured_geometry','tolerance_mm':tolerance}
        if measurements:check['measurements']=measurements
        if valid is False:
            raise StructureContractError('原文部件关系不满足：'+relation['evidence']['text'],{'relation_check':check})
        if valid is None:check['reason']='unsupported_primitive_pair'
        checks.append(check)
    return {'status':'partial' if checks else 'not_checked','coverage':'explicit_named_relations_only',
        'checks':checks,'review_required':any(c['status']=='unverified' for c in checks)}
