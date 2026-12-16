"""Whole-network adapter reuses the existing kernel, not a shape producer."""
import json
import math
from copy import deepcopy
from unittest.mock import patch
import pytest
from app.cad_independent_acceptance import run, parse_plan, audit_coverage, adjudicate, tool_capabilities
from app.cad_requirement_ledger import project_requirement_ledger
from app.cad_construction import execute_construction_plan
from app.cad_candidate_state import candidate_is_accepted
from app.creative_projects import CreativeProjectStore
from tests.test_unified_cad_entry import setup

SOURCE='生成一个图案，3条对称分支，每条分支带2个侧枝，最大半径2米'


def construction():
    steps=[]
    for i in range(3):
        c,s=math.cos(i*math.tau/3),math.sin(i*math.tau/3)
        def point(x,y):return {'x':x*c-y*s,'y':x*s+y*c}
        for a,b in [((0,0),(2000,0)),((1200,0),(1450,250*math.sqrt(3))),((1200,0),(1450,-250*math.sqrt(3)))]:
            key=f'line{len(steps)}'
            steps.append({'op':'add_line','step_id':key,'output_ref':key,
                'semantic':{'label':key,'assembly_id':'pattern','assembly_label':'图案'},
                'start':point(*a),'end':point(*b)})
    return {'units':'mm','steps':steps}


def payload():
    return {'schema_version':'cad.independent-verification.v1','obligations':[],
        'unsupported_requirements':[],'semantic_coverage':'complete',
        'repetitions':[{'requirement_id':'network','family':'radial_branches','full_source_id':'user-1',
            'main_count':3,'sides_per_main':2,'maximum_radius_mm':2000}]}


def complete():
    return {'verdict':'complete','missing_requirements':[],'unsupported_claims':[],'required_relations':[]}


def data():
    return project_requirement_ledger(SOURCE),execute_construction_plan(construction())


def mixed_case():
    source='Make three rotationally symmetric arms, two side branches per arm, maximum radius 2 m. Also draw two externally tangent circles of radii 100 and 200 mm.'
    plan=payload()
    plan['repetitions'][0]['scope']='remaining_geometry'
    recipe=construction()
    for key,r,x in [('small',100,3000),('large',200,3300)]:
        plan['obligations'].append(dict(requirement_id=key,tool='circle',full_source_id='user-1',expected_mm={'radius':r}))
        recipe['steps'].append(dict(step_id=key,output_ref=key,op='add_circle',semantic={'label':key},radius=r,center=dict(x=x,y=0)))
    audit={**complete(),'required_relations':[dict(kind='externally_tangent',subjects=['small','large'],full_source_id='user-1')]}
    return source,recipe,plan,audit


@pytest.mark.parametrize('change',['reverse','gap','duplicate','missing','extra'])
def test_mixed_group_binding_and_supplemental_evidence(change):
    source,recipe,plan,audit=mixed_case()
    ledger=project_requirement_ledger(source)
    trial=execute_construction_plan(recipe)
    gs=trial['geometries']
    members={g['id'] for g in gs[:-2]}
    if change=='reverse':gs.reverse()
    if change=='gap':gs[-1]['center']['x']+=5
    if change=='duplicate':gs[-1]['id']=gs[0]['id']
    if change=='missing':gs.pop(0)
    if change=='extra':gs.append({**gs[0],'id':100})
    report=run(ledger,gs,lambda _:plan)
    report=audit_coverage(report,ledger,lambda _:audit,geometries=gs)
    if change=='reverse':
        assert report['supplemental_evidence_aliases']=={'required_relation:0':'check:3'},report
        assert set(report['checks'][2]['geometry_ids'])==members
        assert report['checks'][3]['tool']=='externally_tangent'
        assert adjudicate({'status':'ready','trial_result':trial},report)
    else:
        assert not adjudicate({'status':'ready','trial_result':trial},report)
        if change=='gap':assert report['checks'][3]['status']=='failed'


def test_audit_source_id_matches_existing_quote_without_repeating_the_check():
    source,recipe,plan,audit=mixed_case()
    ledger=project_requirement_ledger(source)
    gs=execute_construction_plan(recipe)['geometries']
    plan['relations']=[dict(kind='externally_tangent',subjects=['small','large'],source_id='user-1',quote=source)]
    report=run(ledger,gs,lambda _:plan)
    result=audit_coverage(report,ledger,lambda _:audit,geometries=gs)
    assert len(result['checks'])==4 and result['supplemental_evidence_aliases']=={'required_relation:0':'check:3'}
    audit['required_relations'][0]['full_source_id']='unknown'
    assert audit_coverage(report,ledger,lambda _:audit,geometries=gs)['status']=='coverage_incomplete'


@pytest.mark.parametrize('reverse',[False,True])
def test_equal_primitives_use_direction_without_reassigning_branch_members(reverse):
    _,recipe,plan,audit=mixed_case()
    ledger=project_requirement_ledger('三条对称分支，每条两侧枝，最大半径2米。另画两个半径100毫米的外切圆，甲在乙正左侧。')
    recipe['steps'][-1].update(radius=100,center=dict(x=3200,y=0))
    plan['obligations'][1]['expected_mm']['radius']=100
    for o,name in zip(plan['obligations'],['a','b']):o['requirement_id']=name
    audit['required_relations']=[dict(kind=k,subjects=['a','b'],full_source_id='user-1')
                                  for k in ('externally_tangent','direct_left_of')]
    trial=execute_construction_plan(recipe)
    gs=trial['geometries']
    network={g['id'] for g in gs[:-2]}
    circles=[g['id'] for g in gs[-2:]]
    if reverse:gs.reverse()
    report=audit_coverage(run(ledger,gs,lambda _:plan),ledger,lambda _:audit,geometries=gs)
    assert adjudicate({'status':'ready','trial_result':trial},report)
    assert set(report['checks'][2]['geometry_ids'])==network
    assert report['checks'][-1]['geometry_ids']==circles


def test_mixed_group_does_not_guess_membership_or_relation_targets():
    source,gs,fields,_=network_case('parallel_strips')
    ledger=project_requirement_ledger(source+' and one more 400 by 100 mm rectangle')
    gs.append({**gs[0],'id':3,'vertices':[dict(x=p['x']+900,y=p['y']) for p in gs[0]['vertices']]})
    plan=payload()
    plan['repetitions']=[dict(requirement_id='group',full_source_id='user-1',family='parallel_strips',scope='remaining_geometry',**fields)]
    plan['obligations']=[dict(requirement_id='single',full_source_id='user-1',tool='rectangle',expected_mm=dict(width=400,height=100))]
    for order in (gs,gs[::-1]):
        assert 'ambiguous_repetition_membership' in str(run(ledger,order,lambda _:plan))
    plan['relations']=[dict(kind='inside',subjects=['single','group'],full_source_id='user-1')]
    with pytest.raises(ValueError):parse_plan(plan,ledger)
    ledger=project_requirement_ledger(source+' and one extra 400 by 100 mm rectangle right of the strips')
    plan['relations'][0]['kind']='right_of'
    for order in (gs,gs[::-1]):
        report=run(ledger,order,lambda _:plan)
        assert report['status']=='compiled_checks_satisfied',report
        assert report['checks'][0]['geometry_ids']==[3]
        assert set(report['checks'][1]['geometry_ids'])=={1,2}
    plan['relations'][0]['kind']='direct_right_of'
    assert run(ledger,gs,lambda _:plan)['status']!='compiled_checks_satisfied'


def strip_fixture():
    source,gs,fields,_=network_case('parallel_strips')
    plan=payload()
    plan['repetitions']=[dict(requirement_id='bars',full_source_id='user-1',
                              family='parallel_strips',scope='remaining_geometry',**fields)]
    return source,gs,plan


@pytest.mark.parametrize('order',[[3,1,0,2],[0,1,2,3],[2,0,3,1]])
def test_two_same_size_rectangles_outside_identical_strips(order):
    source,gs,plan=strip_fixture()
    ledger=project_requirement_ledger(source+' and two matching rectangles, one left and one right of the group.')
    plan['relations']=[]
    for name,x in [('right',900),('left',-800)]:
        gs.append(dict(gs[0],id=len(gs)+1,vertices=[dict(x=p['x']+x,y=p['y']) for p in gs[0]['vertices']]))
        plan['obligations'].append(dict(requirement_id=name,tool='rectangle',full_source_id='user-1',
                                         expected_mm=dict(width=400,height=100)))
        plan['relations'].append(dict(kind=name+'_of',subjects=[name,'bars'],full_source_id='user-1'))
    report=run(ledger,[gs[i] for i in order],lambda _:plan)
    assert report['status']=='compiled_checks_satisfied',report
    assert [c['geometry_ids'] for c in report['checks'][:2]]==[[3],[4]]
    assert set(report['checks'][2]['geometry_ids'])=={1,2}
    plan['relations'].clear()
    assert run(ledger,gs,lambda _:plan)['status']=='unavailable'


@pytest.mark.parametrize('gap,passed',[(0,True),(3,False),(-3,False)])
def test_two_equal_circles_bound_to_strip_contact_and_containment(gap,passed):
    source,gs,plan=strip_fixture()
    ledger=project_requirement_ledger(source+' within one circle of radius 300. Another circle of the same radius touches the group externally.')
    gs.extend([dict(type='circle',id=i,radius=300,center=dict(x=x,y=y))
               for i,x,y in [(3,200,175),(4,700+gap,50)]])
    plan['obligations']=[dict(requirement_id=k,tool='circle',full_source_id='user-1',
                              expected_mm=dict(radius=300)) for k in ['touch','outer']]
    plan['relations']=[dict(kind='externally_tangent',subjects=['touch','bars'],full_source_id='user-1'),
                       dict(kind='inside',subjects=['bars','outer'],full_source_id='user-1')]
    report=run(ledger,gs,lambda _:plan)
    assert (report['status']=='compiled_checks_satisfied')==passed,report
    if passed:
        assert [c['geometry_ids'] for c in report['checks'][:2]]==[[4],[3]]
        assert report['checks'][3]['measurements']['minimum_gap_mm']==0
        gs[2]['center']['y']=0
        assert run(ledger,gs,lambda _:plan)['status']!='compiled_checks_satisfied'


@pytest.mark.parametrize('radius,tangent,clear',[(50,False,True),(75,True,True),(80,False,False)])
def test_union_contact_measures_empty_gap_not_bounding_box(radius,tangent,clear):
    from app.cad_relation_acceptance import measure_pair_relation
    _,group,_=strip_fixture()
    circle=dict(type='circle',id=3,radius=radius,center=dict(x=200,y=175))
    for a,b in ((circle,group),(group,circle)):
        assert measure_pair_relation('externally_tangent',a,b)[0] is tangent
        assert measure_pair_relation('interiors_disjoint',a,b)[0] is clear
    # Touching one member cannot compensate for cutting into the other one.
    circle.update(radius=100,center=dict(x=200,y=200))
    assert measure_pair_relation('externally_tangent',circle,group)[0] is False


def two_groups():
    source='Two sets of two horizontal strips each, all 100 mm wide with 150 mm clear gaps. Lengths 400 and 700 mm respectively.'
    plan=payload();plan['repetitions']=[]
    steps=[]
    for name,length,offset in [('long',700,1000),('short',400,0)]:
        plan['repetitions'].insert(0,dict(requirement_id=name,full_source_id='user-1',family='parallel_strips',
            scope='logical_group',count=2,length_mm=length,width_mm=100,spacing_mm=150,spacing_reference='edge'))
        for y in (0,250):
            key=name+str(y)
            vertices=[dict(x=offset+x,y=y+h) for x,h in [(0,0),(length,0),(length,100),(0,100)]]
            steps.append(dict(op='add_polyline',step_id=key,output_ref=key,closed=True,vertices=vertices,
                semantic=dict(label=key,assembly_id='g'+str(offset),assembly_label=name)))
    return source,dict(units='mm',steps=steps[::2]+steps[1::2]),plan,complete()


def same_groups():
    _,recipe,plan,audit=two_groups()
    source='左右各画一组2条平行条带，每条长400毫米宽100毫米，净间距150毫米。左组在右组正左方。'
    for step in recipe['steps']:
        for point in step['vertices']:
            if point['x']==1700:point['x']=1400
    for group,key in zip(plan['repetitions'],['A','B']):
        group.update(requirement_id=key,length_mm=400)
    plan['relations']=[dict(kind='direct_left_of',subjects=['A','B'],full_source_id='user-1')]
    return source,recipe,plan,audit


@pytest.mark.parametrize('reverse',[False,True])
def test_two_groups_and_two_matching_standalone_rectangles_keep_assembly_members(reverse):
    source,recipe,plan,audit=two_groups()
    ledger=project_requirement_ledger(source+' Add two separate 400 by 100 rectangles, one left of the short group and one between the groups.')
    for key,x in [('west',-500),('middle',500)]:
        recipe['steps'].append(dict(op='add_polyline',step_id=key,output_ref=key,closed=True,
            vertices=[dict(x=x+dx,y=y) for dx,y in [(0,0),(400,0),(400,100),(0,100)]],semantic={'label':key}))
    if reverse:recipe['steps'].reverse()
    plan['obligations']=[dict(requirement_id=k,tool='rectangle',full_source_id='user-1',
                              expected_mm=dict(width=400,height=100)) for k in ['middle','west']]
    plan['relations']=[dict(kind='left_of',subjects=pair,full_source_id='user-1')
                       for pair in (['west','short'],['short','middle'],['middle','long'])]
    trial=execute_construction_plan(recipe);gs=trial['geometries']
    result=run(ledger,gs,lambda _:plan,execution_evidence=trial['execution_evidence'])
    assert result['status']=='compiled_checks_satisfied',result
    assert [c['actual_mm']['min_x'] for c in result['checks'][:2]]==[500,-500]
    assert [c['logical_group_id'] for c in result['checks'][2:4]]==['assembly:g0','assembly:g1000']
    assert adjudicate({'status':'ready','trial_result':trial},audit_coverage(result,ledger,lambda _:audit,geometries=gs))


@pytest.mark.parametrize('overlap',[False,True])
def test_strip_groups_disjoint_check_uses_every_actual_pair(overlap):
    source,recipe,plan,_=two_groups()
    for step in recipe['steps']:
        if step['vertices'][0]['x']>=1000:
            for p in step['vertices']:
                p['x']-=605 if overlap else 600
    ledger=project_requirement_ledger(source+' No interiors of the two sets may overlap.')
    plan['relations']=[dict(kind='interiors_disjoint',subjects=['short','long'],full_source_id='user-1')]
    trial=execute_construction_plan(recipe)
    report=run(ledger,trial['geometries'],lambda _:plan,execution_evidence=trial['execution_evidence'])
    assert (report['status']=='compiled_checks_satisfied') is not overlap,report
    if not overlap:assert report['checks'][-1]['measurements']['checked_pairs']==4


def test_cross_group_direction_resolves_equal_groups_by_measurement():
    source,recipe,plan,audit=same_groups()
    ledger=project_requirement_ledger(source)
    for dy in (0,50):
        for step in recipe['steps']:
            for point in step['vertices']:
                if point['x']>=1000:point['y']+=dy
        trial=execute_construction_plan(recipe);gs=trial['geometries']
        report=run(ledger,gs,lambda _:plan,execution_evidence=trial['execution_evidence'])
        if dy:
            assert report['status']!='compiled_checks_satisfied'
            continue
        assert report['status']=='compiled_checks_satisfied',report
        assert report['checks'][-1]['measurements']['subject_geometry_ids']==[[2,4],[1,3]]
        report=audit_coverage(report,ledger,lambda _:audit,geometries=gs)
        assert adjudicate({'status':'ready','trial_result':trial},report)


def test_ambiguous_groups_need_actual_relation_and_same_snapshot_for_audit():
    source,recipe,plan,audit=same_groups()
    trial=execute_construction_plan(recipe);gs=trial['geometries']
    ledger=project_requirement_ledger(source)
    relation=plan.pop('relations')
    r=run(ledger,gs,lambda _:plan,execution_evidence=trial['execution_evidence'])
    assert r['binding_pending'] and not r['checks']
    missing=audit_coverage(r,ledger,lambda _:audit,geometries=gs)
    assert not adjudicate({'status':'ready','trial_result':trial},missing)
    audit['required_relations']=relation
    stale=audit_coverage(r,ledger,lambda _:audit,geometries=gs[::-1])
    assert not adjudicate({'status':'ready','trial_result':trial},stale)
    reviewed=audit_coverage(r,ledger,lambda _:audit,geometries=gs)
    assert reviewed['supplemental_evidence_aliases']=={'required_relation:0':'check:2'}
    assert adjudicate({'status':'ready','trial_result':trial},reviewed)


def test_group_scope_cannot_override_wrong_geometry_or_authorize_delivery():
    from app.cad_repetition_acceptance import source_repetition_contracts,measure_source_repetitions
    from app.cad_structure_contract import StructureContractError
    source,recipe,plan,audit=same_groups()
    trial=execute_construction_plan(recipe);gs=trial['geometries']
    groups=trial['execution_evidence']['geometry_memberships']
    contracts=source_repetition_contracts(source)
    with pytest.raises(StructureContractError):
        measure_source_repetitions(contracts,gs)
    proof=measure_source_repetitions(contracts,gs,memberships=groups)
    assert proof['status']=='unverified'
    interpretation={'status':'ready','trial_result':trial,'source_acceptance':{'repetition_acceptance':proof}}
    assert not adjudicate(interpretation,{'status':'unavailable'})
    gs[0]['vertices'][1]['x']+=10
    with pytest.raises(StructureContractError):
        measure_source_repetitions(contracts,gs,memberships=groups)


@pytest.mark.parametrize('reverse',[False,True])
def test_audit_remeasures_direction_of_unequal_groups(reverse):
    source,recipe,plan,audit=two_groups()
    ledger=project_requirement_ledger(source+' The short set is to the left of the long set.')
    trial=execute_construction_plan(recipe);gs=trial['geometries']
    report=run(ledger,gs,lambda _:plan,execution_evidence=trial['execution_evidence'])
    audit['required_relations']=[dict(kind='left_of',subjects=['long','short'] if reverse else ['short','long'],full_source_id='user-1')]
    result=audit_coverage(report,ledger,lambda _:audit,geometries=gs)
    assert (result['status']=='compiled_checks_satisfied') is not reverse
    assert bool(adjudicate({'status':'ready','trial_result':trial},result)) is not reverse


def test_different_groups_with_independent_circles_remeasure_supplemental_relation():
    source,recipe,plan,audit=mixed_case()
    description,stairs,fields,_=network_case('stairs')
    ledger=project_requirement_ledger(source+' '+description)
    vertices=[dict(x=p['x']+4000,y=p['y']) for p in stairs[0]['vertices']]
    recipe['steps'].append(dict(op='add_polyline',step_id='steps',output_ref='steps',
                                closed=False,vertices=vertices,semantic={'label':'steps'}))
    plan['repetitions'][0]['scope']='logical_group'
    plan['repetitions'].insert(0,dict(requirement_id='stairs',family='stairs',scope='logical_group',
                                      full_source_id='user-1',**fields))
    trial=execute_construction_plan(recipe);gs=trial['geometries']
    r=run(ledger,gs,lambda _:plan,execution_evidence=trial['execution_evidence'])
    r=audit_coverage(r,ledger,lambda _:audit,geometries=gs)
    assert r['status']=='compiled_checks_satisfied',r
    assert r['checks'][2]['geometry_ids']==[gs[-1]['id']]
    assert r['supplemental_evidence_aliases']=={'required_relation:0':'check:4'}
    assert adjudicate({'status':'ready','trial_result':trial},r)


def test_multiple_groups_measure_interleaved_members_and_recheck_identity():
    source,recipe,plan,audit=two_groups()
    trial=execute_construction_plan(recipe);gs=trial['geometries']
    ledger=project_requirement_ledger(source)
    r=run(ledger,gs,lambda _:plan,execution_evidence=trial['execution_evidence'])
    r=audit_coverage(r,ledger,lambda _:audit,geometries=gs)
    assert r['status']=='compiled_checks_satisfied',r
    assert [c['logical_group_id'] for c in r['checks']]==['assembly:g0','assembly:g1000']
    assert [c['geometry_ids'] for c in r['checks']]==[[2,4],[1,3]]
    assert r['coverage_evidence'][-1]['counts_by_tool']['parallel_strips']==2
    assert adjudicate({'status':'ready','trial_result':trial},deepcopy(r))
    trial['logical_objects'][0]['assembly_id']='different'
    assert not adjudicate({'status':'ready','trial_result':trial},r)


@pytest.mark.parametrize('change',['missing','stale','overlap','wrong_size','ambiguous','wrong_scope','mixed_members'])
def test_groups_cannot_pass_by_label_or_geometry_order(change):
    source,recipe,plan,_=two_groups()
    if change=='ambiguous':
        plan['repetitions'][1]['length_mm']=400
        for step in recipe['steps']:
            for p in step['vertices']:
                if p['x']==1700:p['x']=1400
    trial=execute_construction_plan(recipe);gs=trial['geometries'];ev=trial['execution_evidence']
    groups=ev['geometry_memberships']
    if change=='missing':ev=None
    if change=='stale':ev['geometry_hash']='old'
    if change=='overlap':groups['assembly:g0'].append(1)
    if change=='wrong_size':plan['repetitions'][1]['length_mm']=705
    if change=='wrong_scope':plan['repetitions'][1]['scope']='whole_drawing'
    if change=='mixed_members':groups.update({'assembly:g0':[1,4],'assembly:g1000':[2,3]})
    r=run(project_requirement_ledger(source),gs,lambda _:plan,execution_evidence=ev)
    assert r['status']=='unavailable',r
    if change=='ambiguous':assert r['error']['message']=='ambiguous_measured_group_binding'


def test_adapter_measures_existing_graph_and_compiles_only_actual_guarantees():
    ledger,trial=data();before=deepcopy(trial)
    report=run(ledger,trial['geometries'],lambda _:payload())
    assert report['status']=='compiled_checks_satisfied',report
    seen=[]
    def audit(messages):seen.append(json.loads(messages[-1]['content']));return complete()
    report=audit_coverage(report,ledger,audit,geometries=trial['geometries'])
    facts=seen[0]['compiled_evidence'];network=facts[0];inventory=facts[1]
    assert {'main_count','sides_per_main','maximum_radius_mm','rotation_and_attachment_verified'}<=set(network['verified_properties'])
    assert 'center_mm' not in network['verified_properties']
    assert {'straight_line_network','common_center','paired_side_mirror_symmetry'}<=set(network['verified_properties'])
    assert network['rotation_step_degrees']==120
    assert inventory['raw_geometry_count']==9 and inventory['raw_type_counts']=={'line':9}
    assert inventory['requirement_ids']==['network']
    interpretation={'status':'ready','trial_result':trial,'acceptance_summary':{}}
    assert adjudicate(interpretation,report)
    assert trial==before


@pytest.mark.parametrize('mutation',['main_count','sides_per_main','maximum_radius_mm','attachment','rotation','mirror','missing','extra','annotation','unselected'])
def test_wrong_graph_expectations_and_filtered_extras_never_pass(mutation):
    ledger,trial=data();gs=trial['geometries'];plan=payload()
    if mutation in {'main_count','sides_per_main','maximum_radius_mm'}:plan['repetitions'][0][mutation]+=1
    elif mutation=='attachment':gs[1]['start']['y']+=25
    elif mutation=='rotation':gs[1]['end']['y']+=25
    elif mutation=='mirror':
        # Preserve rotation between branches while breaking every local mirror pair.
        for i in range(3):
            angle=i*math.tau/3
            gs[3*i+2]['end']['x']+=25*math.cos(angle)
            gs[3*i+2]['end']['y']+=25*math.sin(angle)
    elif mutation=='missing':gs.pop()
    else:
        extra=deepcopy(gs[0]);extra['id']=100
        if mutation=='annotation':extra['role']='annotation'
        if mutation=='unselected':extra['selected']=False
        gs.append(extra)
    report=run(ledger,gs,lambda _:plan)
    assert report['status']!='compiled_checks_satisfied',report
    assert not adjudicate({'status':'ready','trial_result':trial},report)


def test_requested_extra_property_is_not_proved_by_whole_source_quote():
    _,trial=data();source=SOURCE+'，整个图案为红色'
    ledger=project_requirement_ledger(source);plan=payload()
    plan['unsupported_requirements']=['整个图案为红色'];plan['semantic_coverage']='partial'
    report=run(ledger,trial['geometries'],lambda _:plan)
    audit={**complete(),'verdict':'incomplete','missing_requirements':['整个图案为红色']}
    report=audit_coverage(report,ledger,lambda _:audit,geometries=trial['geometries'])
    assert report['status']=='coverage_incomplete'
    assert not adjudicate({'status':'ready','trial_result':trial},report)


@pytest.mark.parametrize('mutation',['mixed_scope','unknown_family','unknown_source'])
def test_scope_family_and_literal_source_boundary(mutation):
    ledger,_=data();plan=payload()
    if mutation=='mixed_scope':
        plan['obligations']=[{'requirement_id':'x','tool':'circle','expected_mm':{'radius':2},'full_source_id':'user-1'}]
    elif mutation=='unknown_family':plan['repetitions'][0]['family']='generic_pattern'
    else:plan['repetitions'][0]['full_source_id']='not-in-ledger'
    with pytest.raises(ValueError):parse_plan(plan,ledger)


def test_catalog_identifies_real_executor_and_unproved_properties():
    tool=tool_capabilities()['repetitions']['radial_branches']
    assert tool['executor']=='cad_repetition_acceptance.measure_repetition_contracts'
    assert tool['required_fields']==['main_count','sides_per_main']
    assert 'No color' in tool['boundary']


def test_two_side_symmetry_guarantee_is_not_published_for_single_side_network():
    source=SOURCE.replace('2个侧枝','1个侧枝')
    trial=execute_construction_plan(construction());gs=[g for i,g in enumerate(trial['geometries']) if i%3!=2]
    plan=payload();plan['repetitions'][0]['sides_per_main']=1
    report=run(project_requirement_ledger(source),gs,lambda _:plan)
    assert report['status']=='compiled_checks_satisfied',report
    assert 'paired_side_mirror_symmetry' not in report['checks'][0]['measurements']['verified_properties']


def strips_and_circles():
    source='画2条平行条带，每条长400毫米宽100毫米，净间距150毫米。另画两个半径300毫米的圆，一个包住整组条带，另一个和条带组外切。'
    _,gs,plan=strip_fixture()
    steps=[dict(op='add_polyline',step_id=k,output_ref=k,closed=True,vertices=g['vertices'],
                semantic=dict(label=k,assembly_id='bars',assembly_label='strips')) for k,g in zip(['p','q'],gs)]
    for k,x,y in [('a',200,175),('b',700,50)]:
        steps.append(dict(op='add_circle',step_id=k,output_ref=k,center=dict(x=x,y=y),radius=300,semantic={'label':k}))
    plan['obligations']=[dict(requirement_id=k,tool='circle',full_source_id='user-1',
                              expected_mm=dict(radius=300)) for k in ['touch','outer']]
    plan['relations']=[dict(kind='inside',subjects=['bars','outer'],full_source_id='user-1'),
                       dict(kind='externally_tangent',subjects=['bars','touch'],full_source_id='user-1')]
    return source,dict(units='mm',steps=steps),plan,{**complete(),'required_relations':deepcopy(plan['relations'])}


@pytest.mark.parametrize('mutation',['missing_circle','stale_membership','wrong_group','missing_contact','penetration'])
def test_mixed_assembly_needs_independent_proof_for_every_member(mutation):
    from app.cad_repetition_acceptance import source_repetition_contracts,measure_source_repetitions
    source,recipe,plan,audit=strips_and_circles()
    if mutation=='penetration':recipe['steps'][-1]['center']['x']-=5
    trial=execute_construction_plan(recipe)
    gs=trial['geometries'];ev=trial['execution_evidence']
    proof=measure_source_repetitions(source_repetition_contracts(source),gs,memberships=ev['geometry_memberships'])
    assert set(proof['standalone_geometry_ids'])=={3,4} and proof['status']=='unverified'
    ledger=project_requirement_ledger(source)
    if mutation=='missing_circle':
        plan['obligations'].pop(0)
        plan['relations'].pop()
    if mutation=='missing_contact':
        plan['relations'].pop()
        audit.update(verdict='incomplete',missing_requirements=['外切'],required_relations=[])
    result=run(ledger,gs,lambda _:plan,execution_evidence=ev)
    result=audit_coverage(result,ledger,lambda _:audit,geometries=gs)
    if mutation=='stale_membership':trial['logical_objects'][0]['assembly_id']='other'
    if mutation=='wrong_group':next(iter(proof['group_measurements'].values()))['geometry_ids']=[1,3]
    assert not adjudicate({'status':'ready','trial_result':trial,'source_acceptance':{'repetition_acceptance':proof}},result)


def test_equal_circles_with_group_relations_supplemented_by_review():
    source,recipe,plan,audit=strips_and_circles()
    ledger=project_requirement_ledger(source)
    trial=execute_construction_plan(recipe)
    plan['relations']=[]
    gs=trial['geometries']
    result=run(ledger,gs,lambda _:plan,execution_evidence=trial['execution_evidence'])
    reviewed=audit_coverage(result,ledger,lambda _:audit,geometries=gs)
    assert adjudicate({'status':'ready','trial_result':trial},reviewed)
    assert [c['geometry_ids'] for c in reviewed['checks'][:2]]==[[4],[3]]
    assert reviewed['supplemental_evidence_aliases']=={'required_relation:0':'check:3','required_relation:1':'check:4'}


@pytest.mark.parametrize('x,ok',[(450,True),(448,False),(452,False)])
def test_circle_to_rectangle_gap_matches_strip_measurement(x,ok):
    from app.cad_relation_acceptance import measure_pair_relation
    _,gs,_=strip_fixture()
    circle=dict(type='circle',id=3,radius=50,center=dict(x=x,y=50))
    for pair in [(circle,gs[0]),(gs[0],circle),(gs,circle)]:
        valid,detail=measure_pair_relation('externally_tangent',*pair)
        assert valid is ok and detail['minimum_gap_mm']==x-450


@pytest.mark.parametrize('source',[SOURCE,'Make three rotationally symmetric arms, two side branches per arm, maximum radius 2 m.',None,'groups','same_groups','contacts'])
def test_production_entry_saves_and_reloads_independently_verified_network(setup,monkeypatch,source):
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    source,recipe,verification,audit=mixed_case() if source is None else (source,construction(),payload(),complete())
    if source=='groups':source,recipe,verification,audit=two_groups()
    if source=='same_groups':source,recipe,verification,audit=same_groups()
    if source=='contacts':source,recipe,verification,audit=strips_and_circles()
    model_plan={'schema_version':'cad.unified-planning.v1','task':'create',
        'requirements':[{'source_text':source,'contract_paths':['construction.plan.steps']}],
        'construction':{'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
            'confidence':.99,'evidence_text':[source],'plan':recipe}}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(v,ensure_ascii=False) for v in [model_plan,verification,audit]]):
        result=service.chat(source,[],mode='advanced')
    assert result['ok'],result
    saved=CreativeProjectStore(store.path).get(result['project_id'])['variants'][-1]
    assert candidate_is_accepted(saved),saved['acceptance_summary']
    proof=saved['construction_record']['independent_verification']
    assert proof['formal_delivery_authorized'] and proof['checks'][len(verification['obligations'])]['tool']=='repetition_measurement'
    assert len(saved['geometries'])==len(recipe['steps'])
    if any(c.get('scope')=='logical_group' for c in proof['checks']):
        changed=deepcopy(saved)
        changed['logical_objects'][0]['assembly_id']='reassigned'
        assert not candidate_is_accepted(changed)


def network_case(family):
    if family=='isometric_cube_edges':
        from tests.test_cad_projection_acceptance import edges
        return 'Twelve isometric cube edges, projected length 2000 mm',edges(),dict(projected_edge_length_mm=2000),'projected_edge_length_mm'
    if family=='stroke_chain_crossbar':
        from tests.test_cad_stroke_acceptance import lines
        return ('Join (-1000,0), (0,3000), (1000,0) with a horizontal bar at y=1500 mm',
                lines(),dict(chain_points_mm=[[-1000,0],[0,3000],[1000,0]],crossbar_y_mm=1500),'crossbar_y_mm')
    def polygon(gid,points):
        return dict(id=gid,type='polyline',closed=True,vertices=[dict(x=x,y=y) for x,y in points])
    if family=='stairs':
        g=polygon(1,[(0,0),(400,0),(400,300),(800,300),(800,600)])
        g['closed']=False
        return 'Two steps, run 400 mm rise 300 mm each',[g],dict(count=2,step_width_mm=400,step_height_mm=300),'step_height_mm'
    if family=='parallel_strips':
        gs=[polygon(i+1,[(0,y),(400,y),(400,y+100),(0,y+100)]) for i,y in enumerate([0,250])]
        return 'Two horizontal 400 by 100 mm strips, 150 mm clear gap',gs,dict(count=2,length_mm=400,width_mm=100,spacing_mm=150,spacing_reference='edge'),'spacing_mm'
    if family=='hexagonal_tiling':
        gs=[polygon(i+1,[(x+500*math.cos(j*math.pi/3),y+500*math.sin(j*math.pi/3)) for j in range(6)])
            for i,(x,y) in enumerate([(0,0),(750,250*math.sqrt(3))])]
        return 'Two edge-sharing regular hexagons in one row, 500 mm sides',gs,dict(columns=2,rows=1,side_length_mm=500),'side_length_mm'
    if family=='tooth_boundary':
        points=[(r*math.cos(a),r*math.sin(a)) for i in range(8)
                for delta,r in [(-7.5,1000),(7.5,1000),(15,750),(30,750)] for a in [math.radians(i*45+delta)]]
        return '8 teeth, 1000 mm outer and 750 mm root radius, 15 degree tips',[polygon(1,points)],dict(count=8,outer_radius_mm=1000,root_radius_mm=750,tip_angle_degrees=15),'tip_angle_degrees'
    return 'Three radial arms, two branches each, max radius 2 m',data()[1]['geometries'],dict(main_count=3,sides_per_main=2,maximum_radius_mm=2000),'maximum_radius_mm'


@pytest.mark.parametrize('family',['stairs','parallel_strips','hexagonal_tiling','radial_branches','tooth_boundary',
                                   'isometric_cube_edges','stroke_chain_crossbar'])
def test_structured_network_reuses_math_without_legacy_text_matching(family):
    source,gs,fields,key=network_case(family)
    ledger=project_requirement_ledger(source)
    plan=payload()
    plan['repetitions']=[dict(family=family,full_source_id='user-1',requirement_id='group',**fields)]
    with patch('app.cad_repetition_acceptance.local_creation_objects',side_effect=AssertionError('unexpected text parse')):
        report=run(ledger,gs,lambda _:plan)
        report=audit_coverage(report,ledger,lambda _:complete(),geometries=gs)
    assert report['status']=='compiled_checks_satisfied',report
    check,inventory=report['coverage_evidence']
    assert check['family']==family and set(fields)<=set(check['verified_properties'])
    assert not inventory['unsupported_geometry_ids'] and inventory['bound_geometry_count']==len(gs)
    assert ('rotation_step_degrees' in check)==(family=='radial_branches')
    plan['repetitions'][0][key]+=5
    assert run(ledger,gs,lambda _:plan)['checks'][0]['status']=='failed'
    if family=='parallel_strips':
        plan['repetitions'][0].update(fields,spacing_reference='center')
        assert run(ledger,gs,lambda _:plan)['checks'][0]['status']=='failed'
    if family=='hexagonal_tiling':
        plan['repetitions'][0].update(fields)
        gs[0]['vertices'][1]['bulge']=.2
        assert run(ledger,gs,lambda _:plan)['checks'][0]['status']=='failed'
    if family=='isometric_cube_edges':
        # All edges remain within 0.5 mm of one another. A family mean
        # within tolerance cannot certify every edge against the target.
        plan['repetitions'][0].update(projected_edge_length_mm=1999.6)
        gs[0]['end']=dict(gs[0]['end'],y=gs[0]['end']['y']+.3)
        assert run(ledger,gs,lambda _:plan)['checks'][0]['status']=='failed'


@pytest.mark.parametrize('kind,xy',[
    ('externally_tangent',(300,0)),('left_of',(350,25)),('right_of',(-350,25)),
    ('above',(25,-350)),('below',(25,350)),('direct_left_of',(350,0)),
    ('direct_right_of',(-350,0)),('direct_above',(0,-350)),('direct_below',(0,350))])
def test_pair_measurements_use_declared_order_and_actual_geometry(kind,xy):
    ledger=project_requirement_ledger(f'Two circles with radii 100 and 200 mm, first {kind} second')
    plan=payload();plan.pop('repetitions')
    gs=[]
    for n,(radius,(x,y)) in enumerate([(100,(0,0)),(200,xy)]):
        gs.append(dict(id=n+1,type='circle',center=dict(x=x,y=y),radius=radius))
        plan['obligations'].append(dict(requirement_id=str(n),full_source_id='user-1',tool='circle',expected_mm=dict(radius=radius)))
    relation=dict(kind=kind,subjects=['0','1'],full_source_id='user-1')
    r=run(ledger,gs,lambda _:plan)
    result=audit_coverage(r,ledger,lambda _:{**complete(),'required_relations':[relation]},geometries=gs)
    assert result['checks'][-1]['tool']==kind and result['checks'][-1]['status']=='passed'
    plan['relations']=[relation]
    if kind=='externally_tangent':gs[1]['center']['x']+=5
    elif kind.startswith('direct_'):gs[1]['center']['y' if xy[0] else 'x']+=5
    else:relation['subjects'].reverse()
    assert run(ledger,gs,lambda _:plan)['checks'][-1]['status']=='failed'


@pytest.mark.parametrize('x,status',[(100,'passed'),(50,'failed')])
def test_endpoint_contact_is_stronger_than_intersection(x,status):
    ledger=project_requirement_ledger(f'Join endpoints of (0,0)-(100,0) and ({x},0)-({x},100) mm')
    plan=payload();plan.pop('repetitions')
    gs=[]
    for i,(a,b,c,d) in enumerate([(0,0,100,0),(x,0,x,100)]):
        gs.append(dict(id=i+1,type='line',start=dict(x=a,y=b),end=dict(x=c,y=d)))
        plan['obligations'].append(dict(requirement_id=str(i),full_source_id='user-1',tool='line',
            expected_mm=dict(start_x=a,start_y=b,end_x=c,end_y=d)))
    plan['relations']=[dict(kind='endpoint_connected',subjects=['0','1'],full_source_id='user-1')]
    assert run(ledger,gs,lambda _:plan)['checks'][-1]['status']==status
