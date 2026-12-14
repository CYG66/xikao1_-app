"""Bind a counted circle group to measured radii and pair relations.

No geometry construction or model-label matching is performed here. Unknown
clauses remain unconsumed so a partial proof never becomes full acceptance.
"""
from .cad_length_units import length_factors
import math
import re

from .cad_source_acceptance import N, P, source_texts, nested_circle_roles
from .cad_structure_contract import StructureContractError, circle_intersection_requested
from .cad_precision import ACCEPTANCE_MM


def circle_relation_source(source):
    """One source fact view for planning and measurement; never creates geometry.

    Named circle definitions may omit a centre when source relations position
    them. Every unrecognised clause survives in unconsumed_text.
    """
    from .cad_source_intent import partition_preview_intent, partition_outline_scope
    text='\n'.join(source_texts(source));rest,intents=partition_preview_intent(text)
    unit=r'(毫米|厘米|米|mm|cm|m)(?![a-zA-Z])';factors=length_factors('mm')
    units=re.findall(r'坐标单位(?:为|是|[:：])?\s*'+unit,rest,re.I)
    if not units or len({u.lower() for u in units})!=1:return None
    scale=factors[units[0].lower()];specs={};definitions=[];relations=[]
    label=r'[\u4e00-\u9fffA-Za-z_][\u4e00-\u9fffA-Za-z0-9_]{0,15}圆'
    pattern=(r'(?P<label>'+label+r')(?:的)?(?:(?:圆心|中心)(?:是|取|为|在|位于)?\s*'+P+r'[，,\s]+)?'
             r'(?P<field>半径|直径)(?:为|是)?\s*(?P<value>'+N+r')\s*(?P<unit>毫米|厘米|米|mm|cm|m)(?![a-zA-Z])')
    def erase(start,end):
        nonlocal rest
        rest=rest[:start]+' '*(end-start)+rest[end:]
    for m in list(re.finditer(pattern,rest,re.I)):
        subject=m['label'];radius=float(m['value'])*factors[m['unit'].lower()]/(2 if m['field']=='直径' else 1)
        if subject in specs or not math.isfinite(radius) or radius<=0:return None
        center=[float(m[2])*scale,float(m[3])*scale] if m[2] is not None else None
        specs[subject]={'subject':subject,'kind':'圆','radius':radius,'center':center,'evidence':m[0]}
        definitions.append((m.end(),subject));erase(*m.span())
    # Ordered name/value lists share the same primitive facts as individual
    # definitions. Each scalar retains its own source span for the ledger.
    enumeration=re.compile(r'名称分别为(?P<names>'+label+r'(?:[、，,]'+label+r')+)[，,]'
                           r'(?:半径|直径)分别为(?P<values>'+N+unit+r'(?:[、，,]'+N+unit+r')+)')
    for m in list(enumeration.finditer(rest)):
        labels=re.split('[、，,]',m['names']);values=list(re.finditer(N+unit,m['values']))
        if len(labels)!=len(values) or len(set(labels))!=len(labels):return None
        for subject,v in zip(labels,values):
            radius=float(re.match(N,v[0])[0])*factors[v[1].lower()]/(2 if '直径分别为' in m[0] else 1)
            if subject in specs or not math.isfinite(radius) or radius<=0:return None
            start=m.start('values')+v.start()
            specs[subject]={'subject':subject,'kind':'圆','radius':radius,'center':None,'evidence':m[0],
                           'scalar_field':'diameter' if '直径分别为' in m[0] else 'radius',
                           'scalar_evidence':{'start':start,'end':start+len(v[0]),'text':v[0]}}
        erase(*m.span())
    if len(specs)<2:return None
    candidates={}
    for subject in specs:
        for alias in {subject,re.sub(r'^基准','',subject),subject.removesuffix('圆')}:
            candidates.setdefault(alias,set()).add(subject)
    aliases={alias:next(iter(owners)) for alias,owners in candidates.items() if len(owners)==1 and alias}
    names='|'.join(re.escape(s) for s in sorted(aliases,key=len,reverse=True))
    # Explicit centres may follow an ordered radius list rather than the
    # initial definition. They remain fixed facts, never solver guesses.
    for m in list(re.finditer(r'(?P<name>'+names+r')(?:的)?(?:圆心|中心)(?:固定在|位于|在|是|为|取)\s*'+P,rest)):
        spec=specs[aliases[m['name']]];center=[float(m[2])*scale,float(m[3])*scale]
        if spec['center'] is not None and spec['center']!=center:return None
        spec['center']=center;spec.setdefault('position_evidence',[]).append(m[0]);erase(*m.span())
    # Relations are extracted from the source, not asserted by the model.
    centre=r'(?:的)?(?:圆心|中心)'
    relation_pattern=(r'(?P<a>'+names+r')(?P<ac>'+centre+r')?(?:到|距|离)(?P<b>'+names+r')(?P<bc>'+centre+r')?'
                      r'(?:的)?(?:距离|相距|距)?(?:为|是)?\s*(?P<value>'+N+r')\s*(?P<unit>毫米|厘米|米|mm|cm|m)(?![a-zA-Z])')
    anchors=[]
    for m in list(re.finditer(relation_pattern,rest,re.I)):
        prefix=re.split('[。；;\n]',text[:m.start()])[-1]
        if not (m['ac'] and m['bc']) and not re.search(r'圆心距离[^。；;\n]*[：:]',prefix):continue
        value=float(m['value'])*factors[m['unit'].lower()]
        if not math.isfinite(value) or value<0:return None
        a,b=aliases[m['a']],aliases[m['b']]
        relations.append({'subjects':[a,b],'kind':'center_distance','distance_mm':value,'evidence':{'text':m[0]}})
        anchors.append((m.end(),a))
        erase(*m.span())
    # A repeated subject can be elided only inside the same sentence. A new
    # definition or a preceding explicit relation supplies its antecedent.
    continuation=(r'(?:它的(?:圆心|中心))?(?:到|距|离)(?P<b>'+names+r')'+centre+
                  r'(?:距离|相距|距)?(?:为|是)?\s*(?P<value>'+N+r')\s*(?P<unit>毫米|厘米|米|mm|cm|m)(?![a-zA-Z])')
    for m in list(re.finditer(continuation,rest,re.I)):
        prior=[(end,s) for end,s in [*definitions,*anchors] if end<=m.start()
               and not re.search('[。；;\n]',text[end:m.start()])]
        if not prior:continue
        a=max(prior)[1];b=aliases[m['b']];value=float(m['value'])*factors[m['unit'].lower()]
        if a==b or not math.isfinite(value) or value<0:continue
        relations.append({'subjects':[a,b],'kind':'center_distance','distance_mm':value,'evidence':{'text':m[0]}})
        anchors.append((m.end(),a));erase(*m.span())
    for m in list(re.finditer(r'(?:(?P<a>'+names+r')(?:与|和)|与|和)?(?P<b>'+names+r')同心',rest)):
        a=aliases[m['a']] if m['a'] else None
        if a is None:
            # Implicit subject only within the same definition clause.
            previous=[(end,s) for end,s in definitions if end<=m.start() and not re.search(r'[；;。\n]',text[end:m.start()])]
            if not previous:continue
            a=previous[-1][1]
        if a==aliases[m['b']]:continue
        relations.append({'subjects':[a,aliases[m['b']]],'kind':'concentric','distance_mm':0,'evidence':{'text':m[0]}})
        erase(*m.span())
    if not relations:return None
    rest=re.sub(r'(?:全部|所有)?坐标单位(?:为|是|[:：])?\s*'+unit,' ',rest,flags=re.I)
    from .cad_creation_intent import CREATION_COMMAND_PREFIX
    declarations=list(re.finditer(r'(?:'+CREATION_COMMAND_PREFIX+r'|只保留)([二三四五六七八九十]|两|\d+)个(?:独立)?圆(?:形轮廓)?',rest))
    number=lambda s:int(s) if s.isdigit() else 2 if s=='两' else '零一二三四五六七八九十'.index(s)
    inventory=bool(declarations) and all(number(m[1])==len(specs) for m in declarations)
    for m in reversed(declarations):rest=rest[:m.start()]+' '+rest[m.end():]
    # Consume complete coordinated declarations before their unary suffixes.
    # Otherwise "甲圆、乙圆中心固定" can lose only its last member.
    rest,permissions=_circle_layout_scope(rest,text,specs,relations,aliases,number)
    for subject,spec in specs.items():
        if spec['center'] is not None:rest=re.sub(re.escape(subject)+r'(?:圆心|中心)固定',' ',rest)
        else:rest=re.sub(re.escape(subject)+r'(?:位置|方向)任意',' ',rest)
    summary=(r'(?P<a>'+names+r')(?P<ak>同心|中心距离)(?:和|与)'
             r'(?P<b>'+names+r')(?P<bk>同心|中心距离)(?:应|必须)?同时满足')
    def consume_summary(m):
        known=lambda s,k:any(s in r['subjects'] and r['kind']=={'同心':'concentric','中心距离':'center_distance'}[k] for r in relations)
        return ' ' if known(m['a'],m['ak']) and known(m['b'],m['bk']) else m[0]
    rest=re.sub(summary,consume_summary,rest)
    # These restrictions have exact inventory/type measurements below.
    rest=re.sub(r'(?:不加|不要增加|不添加)(?:连线或标注|其他线条和标注|尺寸标注和辅助线|(?:三角形)?边线或标注)',' ',rest)
    rest,scope=partition_outline_scope(rest,tuple(specs),source=text)
    if len(relations)>1:rest=re.sub('同时',' ',rest)
    rest=re.sub(r'请|在同一张图中?|仅|只|的轮廓',' ',rest)
    return {'specs':list(specs.values()),'relations':relations,'inventory_complete':inventory,
            'unconsumed_text':rest.strip(' \t\r\n，,、。；;：:'),'intent_evidence':intents+scope,'layout_permissions':permissions,'text':text}


def _circle_layout_scope(rest,text,specs,relations,aliases,number):
    """Consume fixed/free scope only when it refers to known source facts."""
    names='|'.join(re.escape(s) for s in sorted(aliases,key=len,reverse=True));permissions=[]
    fixed={s for s,v in specs.items() if v['center'] is not None}
    free=set(specs)-fixed
    def consume(pattern,predicate):
        nonlocal rest
        def replace(m):
            if not predicate(m):return m[0]
            permissions.append({'text':m[0]});return ' '
        rest=re.sub(pattern,replace,rest)
    token=r'(?:'+names+r')'
    def subjects(value):
        parts=re.findall(token,value)
        return {aliases[s] for s in parts} if re.sub(token,'',value).strip('、，,和与')=='' else set()
    count=r'([二三四五六七八九十]|两|\d+)'
    consume(r'('+token+r'(?:[、，,和与]?'+token+r')*)(?:圆心|中心)固定',lambda m:bool(subjects(m[1])) and subjects(m[1])<=fixed)
    consume(r'保持'+count+r'个([\u4e00-\u9fff]{1,8})中心不动',
            lambda m:len([s for s in fixed if s.startswith(m[2])])==number(m[1]))
    consume(r'('+token+r'(?:[、，,和与]'+token+r')*)(?:的)?中心位置由(?:这些|上述)关系确定',
            lambda m:bool(subjects(m[1])) and subjects(m[1])<=free and all(any(s in r['subjects'] for r in relations) for s in subjects(m[1])))
    consume(count+r'(?:项|组)(?:圆心)?距离(?:必须|应)?同时满足',lambda m:number(m[1])==sum(r['kind']=='center_distance' for r in relations))
    consume(r'(?:整体)?朝向和镜像均不限',lambda m:bool(free))
    consume(r'('+token+r')取任一满足条件的位置即可',lambda m:aliases[m[1]] in free)
    consume(r'不限制('+token+r')在上方还是下方',lambda m:aliases[m[1]] in free)
    def two_intersections(m):
        for target in free:
            distances={b if a==target else a:r['distance_mm'] for r in relations if r['kind']=='center_distance'
                       for a,b in [r['subjects']] if target in (a,b) and (b if a==target else a) in fixed}
            if len(distances)!=2:continue
            a,b=list(distances);d=math.dist(specs[a]['center'],specs[b]['center'])
            if abs(distances[a]-distances[b])<d<distances[a]+distances[b]:return True
        return False
    consume(r'两个交点位置任选一个',two_intersections)
    return rest,permissions


def _circle_candidates(spec, candidates, radius, center):
    """A fixed source centre may distinguish equal radii. Never use list order."""
    matches=[item for item in candidates if abs(radius(item)-spec['radius'])<=ACCEPTANCE_MM]
    if len(matches)>1 and spec['center'] is not None:
        matches=[item for item in matches if (point:=center(item)) is not None
                 and math.dist(point,spec['center'])<=ACCEPTANCE_MM]
    return matches


def bind_circle_relation_plan(payload, source):
    """Compile source relations into existing constraints, without coordinates."""
    from copy import deepcopy
    contract=circle_relation_source(source);plan=payload.get('plan')
    if not contract or not isinstance(plan,dict):return payload,[]
    scale=1000 if plan.get('units','m')=='m' else 1
    def plan_center(step):
        point=step.get('center')
        if isinstance(point,dict) and all(isinstance(point.get(k),(int,float)) for k in ('x','y')):
            return [point[k]*scale for k in ('x','y')]
    circles=[s for s in plan.get('steps',[]) if s.get('op')=='add_circle'
             and isinstance(s.get('radius'),(int,float))]
    bindings={};used=set()
    for spec in contract['specs']:
        options=_circle_candidates(spec,circles,lambda s:s['radius']*scale,plan_center)
        if len(options)!=1 or options[0]['output_ref'] in used:return payload,[]
        bindings[spec['subject']]=options[0]['output_ref'];used.add(options[0]['output_ref'])
    fixed={s['subject'] for s in contract['specs'] if s['center'] is not None}
    result=deepcopy(payload);changes=[]
    for spec in contract['specs']:
        if spec['center'] is None:continue
        step=next(s for s in result['plan']['steps'] if s['output_ref']==bindings[spec['subject']])
        center=dict(zip(('x','y'),[v/scale for v in spec['center']]))
        if step.get('center')!=center:
            changes.append({'kind':'source_fixed_circle_center','output_ref':step['output_ref'],
                            'before':step.get('center'),'after':center,'source_evidence':spec.get('position_evidence',spec['evidence'])})
            step['center']=center
    constraints=result['plan'].setdefault('constraints',[])
    if contract['inventory_complete'] and not contract['unconsumed_text']:
        from .cad_plan_references import plan_reference_catalog
        catalog,_=plan_reference_catalog(result['plan']['steps'])
        pairs={frozenset(bindings[s] for s in r['subjects']) for r in contract['relations']}
        def sourced_pair(c):
            if c.get('kind') not in {'concentric','center_distance'}:return False
            refs=[catalog.get(c.get(k),[]) for k in ('target_ref','reference_ref')]
            return all(len(r)==1 for r in refs) and frozenset(r[0] for r in refs) in pairs
        removed=[c for c in constraints if sourced_pair(c)]
        constraints[:]=[c for c in constraints if not sourced_pair(c)]
        if removed:changes.append({'kind':'source_center_scope_replaces_model_constraints','constraints':removed})
    targeted=set()
    for index,relation in enumerate(contract['relations']):
        a,b=relation['subjects']
        if a in fixed and b in fixed:continue
        if a in fixed:a,b=b,a
        elif b not in fixed and a in targeted and b not in targeted:a,b=b,a
        targeted.add(a)
        c={'constraint_id':f'source-center-{index+1}','kind':relation['kind'],
           'target_ref':bindings[a],'reference_ref':bindings[b],'tolerance':ACCEPTANCE_MM/scale}
        if c['kind']=='center_distance':c['distance']=relation['distance_mm']/scale
        if any(x.get('constraint_id')==c['constraint_id'] for x in constraints):continue
        # Existing equivalent constraints need no duplicate solve operations.
        if any(all(x.get(k)==c.get(k) for k in ('kind','target_ref','reference_ref','distance')) for x in constraints):continue
        constraints.append(c);changes.append({'kind':'source_center_relation_constraint','constraint':c,'source_evidence':relation['evidence']})
    return (payload,[]) if result==payload else (result,changes)


def verify_named_circle_group(source, geometries):
    contract=circle_relation_source(source)
    if not contract:return None
    from .cad_geometry_measurements import circle_facts
    from .cad_source_intent import verify_output_restrictions
    gs=[g for g in geometries if g.get('selected') is not False and g.get('role') not in {'reference','annotation','ignored'}]
    bindings={};checks=[];used=set()
    for spec in contract['specs']:
        matches=_circle_candidates(spec,(g for g in gs if g.get('type')=='circle'),
            lambda g:circle_facts(g)['radius_mm'],lambda g:circle_facts(g)['center_mm'])
        if len(matches)!=1 or matches[0]['id'] in used:
            return {'status':'not_checked','coverage':'partial','checks':[],'reason':'circle_binding_not_unique'}
        g=matches[0];used.add(g['id']);bindings[spec['subject']]=g
        if spec['center'] is not None and math.dist(circle_facts(g)['center_mm'],spec['center'])>ACCEPTANCE_MM:
            raise StructureContractError('原文固定圆心不符合要求',{'subject':spec['subject'],'geometry_ids':[g['id']]})
        checks.append({'subject':spec['subject'],'source_requirement':spec,'geometry_ids':[g['id']],
                       'status':'passed','authority':'backend_measured_geometry'})
    relation_checks=[]
    for relation in contract['relations']:
        a,b=[bindings[s] for s in relation['subjects']];distance=math.dist(circle_facts(a)['center_mm'],circle_facts(b)['center_mm'])
        check={**relation,'geometry_ids':[a['id'],b['id']],'actual_mm':distance,'expected_mm':relation['distance_mm'],
               'tolerance_mm':ACCEPTANCE_MM,'status':'passed','authority':'backend_measured_geometry'}
        if abs(distance-relation['distance_mm'])>ACCEPTANCE_MM:
            raise StructureContractError('原文中心关系不满足',{'relation_check':{**check,'status':'failed'}})
        relation_checks.append(check)
    complete=contract['inventory_complete'] and not contract['unconsumed_text'] and len(gs)==len(bindings)
    if complete:
        verify_output_restrictions(geometries,[{'kind':'no_annotations'}])
    return {'status':'passed' if complete else 'partial','coverage':'complete' if complete else 'partial',
            'checks':checks,'relation_acceptance':{'checks':relation_checks,'review_required':False},
            'unconsumed_text':contract['unconsumed_text'],'unverified_geometry_ids':[g['id'] for g in gs if g['id'] not in used],
            'review_required':len(gs)!=len(bindings),
            'authority':'backend_measured_geometry'}


def verify_circle_group_source(source, geometries, *, evidence_context=None):
    from .cad_geometry_measurements import measured
    named=measured(verify_named_circle_group,source,geometries,evidence_context=evidence_context)
    if named is not None:return named
    partial={'status':'not_checked','coverage':'partial','checks':[]}
    from .cad_source_intent import partition_preview_intent, partition_outline_scope, verify_output_restrictions
    text='\n'.join(source_texts(source));rest,intents=partition_preview_intent(text);checks=[]
    gs=[g for g in geometries if g.get('selected') is not False
        and g.get('role') not in {'reference','annotation','ignored'}]
    # Pair relations below have a unique binding only for exactly two circles.
    if len(gs)!=2 or any(g.get('type')!='circle' for g in gs):return partial
    if not re.search(r'两个(?:相交|同心)?圆|两圆',text):return partial
    # Bind output scope to this measured pair, not an arbitrary named object.
    # The declaration/count and all dimensions still need independent proof.
    rest,output_intents=partition_outline_scope(rest,('内外两个圆','两个圆','两圆'),source=text)
    checks.extend(verify_output_restrictions(geometries,output_intents))
    unit=r'(毫米|厘米|米|mm|cm|m)(?![a-zA-Z])'
    factors=length_factors('mm')

    def consume(pattern, verify):
        nonlocal rest
        matches=list(re.finditer(pattern,rest,re.I))
        if not matches:return False
        for match in matches:
            actual,expected,ok=verify(match)
            check={'name':'circle_group_source_clause','status':'passed' if ok else 'failed',
                   'source_evidence':match[0],'actual':actual,'expected':expected,
                   'geometry_ids':[g['id'] for g in gs]}
            if not ok:raise StructureContractError('圆组尺寸或关系不符合原文',check)
            checks.append(check)
        rest=re.sub(pattern,' ',rest,flags=re.I)
        return True

    def radii(m):
        expected=float(m[1])*factors[m[2].lower()]
        actual=[g['radius'] for g in gs]
        return actual,expected,expected>0 and all(abs(r-expected)<=.5 for r in actual)

    if '同心圆' in rest:
        if '不加其他线条' in rest and any(g.get('selected') is not False and g.get('role')=='annotation' for g in geometries):
            raise StructureContractError('原文要求仅两个圆但存在额外标注')
        roles=nested_circle_roles(gs)
        if set(roles)!={'内圆','外圆'}:
            raise StructureContractError('同心圆缺少唯一内外包含关系')
        def role_radius(m):
            expected=float(m[2])*factors[m[3].lower()];actual=roles[m[1]]['radius']
            return actual,expected,expected>0 and abs(actual-expected)<=.5
        matched=list(re.finditer(r'(内圆|外圆)(?:的)?半径(?:为|是)?\s*('+N+r')\s*'+unit,rest))
        if {m[1] for m in matched}=={'内圆','外圆'}:
            consume(r'(内圆|外圆)(?:的)?半径(?:为|是)?\s*('+N+r')\s*'+unit,role_radius)
        else:
            # An unnamed pair is bound by the measured radius multiset,
            # never by generation order or model-provided labels.
            def radius_list(m):
                values=[float(v[1])*factors[v[2].lower()] for v in re.finditer('('+N+r')\s*'+unit,m[1],re.I)]
                actual=sorted(g['radius'] for g in gs);expected=sorted(values)
                ok=len(expected)==2 and all(v>0 and math.isfinite(v) for v in expected)
                return actual,expected,ok and all(abs(a-b)<=ACCEPTANCE_MM for a,b in zip(actual,expected))
            if not consume(r'半径分别(?:为|是)?\s*('+N+r'\s*'+unit+r'(?:\s*[、，,和与]\s*'+N+r'\s*'+unit+r')+)',radius_list):return partial
        units=re.findall(r'坐标单位(?:为|是)?\s*'+unit,rest,re.I)
        if len(set(u.lower() for u in units))>1:return partial
        def shared_center(m):
            coordinate_unit=m[3] or (units[0] if units else None)
            if coordinate_unit is None:return [],[],False
            expected=[float(m[i])*factors[coordinate_unit.lower()] for i in (1,2)]
            actual=[[g['center']['x'],g['center']['y']] for g in gs]
            return actual,expected,all(math.dist(p,expected)<=.5 for p in actual)
        center_pattern=(r'(?:(?:共同|共用|共享|公共)圆心(?:为|在)?|圆心(?:都|均)(?:为|在))\s*'+P+r'\s*(?:'+unit+r')?')
        center_matches=list(re.finditer(center_pattern,rest,re.I))
        if not center_matches or any(not m[3] and not units for m in center_matches):return partial
        if not consume(center_pattern,shared_center):return partial
        consume('两个同心圆',lambda m:(len(gs),2,len(gs)==2))
        rest=re.sub(r'只保留内外两个圆|不加其他线条',' ',rest)
    else:
        # This verifier only proves one common radius. Multiple values need
        # individual bindings or a source revision, not first-match semantics.
        from .cad_source_acceptance import source_requirement_contract
        contract=measured(source_requirement_contract,source,evidence_context=evidence_context)
        radius_values={f['value_mm'] for f in contract['facts']
                       if f['field']=='radius' and f['operator']=='eq' and f['status']!='invalid'}
        if len(radius_values)>1:return partial
        if not consume(r'(?:两个圆|两圆)(?:的)?半径(?:均|都)?(?:为|是)?\s*('+N+r')\s*'+unit,radii):return partial
    a,b=gs;distance=math.dist([a['center']['x'],a['center']['y']],[b['center']['x'],b['center']['y']])
    if '同心圆' not in text and not consume(r'(?:两个圆的|两圆心|两个圆心|圆心)(?:之间的)?(?:相距|距离|距)\s*('+N+r')\s*'+unit,
        lambda m:(distance,float(m[1])*factors[m[2].lower()],
                  float(m[1])>0 and abs(distance-float(m[1])*factors[m[2].lower()])<=.5)):return partial
    if re.search('水平排列',rest):
        consume('水平排列',lambda m:(abs(a['center']['y']-b['center']['y']),0,
                                    abs(a['center']['y']-b['center']['y'])<=.5))
    if circle_intersection_requested(text):
        consume('相交',lambda m:(distance,'two distinct intersections',
                                abs(a['radius']-b['radius'])+.5<distance<a['radius']+b['radius']-.5))
    # The object name is covered only when the source explicitly defines its
    # composition; "眼镜" alone does not license ignoring missing parts.
    rest=re.sub(r'由两个\s*圆组成的眼镜轮廓',' ',rest)
    # Radii and pair relations have already been measured above. Account for
    # the plain inventory declaration too, without using model labels as proof.
    consume(r'(?:两个|两)\s*圆(?!心|弧|角)',
        lambda m:(len(gs),2,len(gs)==2))
    rest=re.sub(r'(?:全部|所有)?坐标单位\s*(?:为|是|[:：])?\s*'+unit,' ',rest,flags=re.I)
    rest=re.sub(r'生成|创建|绘制|画出|画|请|一个',' ',rest)
    if rest.strip(' \t\r\n，,、。；;：:'):
        return {**partial,'unconsumed_text':rest.strip(),'checks':checks}
    return {'status':'passed','coverage':'complete','checks':checks,
            'intent_evidence':intents,
            'output_intent_evidence':output_intents,
            'authority':'backend_measured_geometry','source_evidence':source_texts(source),
            'measurement_scope':'fully_consumed_counted_circle_group'}
