import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch
import pytest
from app.cad_independent_acceptance import run, parse_plan, measure
from app.cad_requirement_ledger import project_requirement_ledger
from tests.test_unified_cad_entry import setup, creation, SOURCE

def data():
    source='坐标单位毫米：画矩形，左下角(-850,-450)，宽620毫米高280毫米；画圆，圆心(380,120)，半径115毫米；再画线段，从(-400,600)到(650,600)。'
    gs=[{'id':1,'type':'polyline','closed':True,'vertices':[{'x':x,'y':y} for x,y in [(-850,-450),(-230,-450),(-230,-170),(-850,-170)]]},
        {'id':2,'type':'circle','center':{'x':380,'y':120},'radius':115},
        {'id':3,'type':'line','start':{'x':-400,'y':600},'end':{'x':650,'y':600}}]
    values=[('rectangle',dict(min_x=-850,min_y=-450,width=620,height=280)),
            ('circle',dict(center_x=380,center_y=120,radius=115)),
            ('line',dict(start_x=-400,start_y=600,end_x=650,end_y=600))]
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':str(i),'source_id':'user-1','quote':source,'tool':tool,'expected_mm':v} for i,(tool,v) in enumerate(values)]}
    return project_requirement_ledger(source),gs,payload

def test_planner_sees_original_requirements_and_catalog_but_no_candidate_or_generation_plan():
    ledger,gs,payload=data();before=deepcopy(gs);seen=[]
    def model(messages):seen.extend(messages);return payload
    report=run(ledger,gs,model)
    content=json.loads(seen[-1]['content'])
    assert set(content)=={'sources','measurement_tools','output_schema'}
    assert content['measurement_tools']['automatic_checks']['inventory']
    assert report['status']=='compiled_checks_satisfied'
    assert not report['formal_delivery_authorized'] and gs==before
    assert {c['authority'] for c in report['checks']}=={'backend_measured_geometry'}

@pytest.mark.parametrize('mutation',['radius','position','missing','extra','missing_obligation','unknown','bad_quote'])
def test_wrong_geometry_or_incomplete_obligations_do_not_satisfy_checks(mutation):
    ledger,gs,payload=data()
    if mutation=='radius':gs[1]['radius']+=10
    if mutation=='position':gs[0]['vertices'][0]['x']+=30
    if mutation=='missing':gs.pop()
    if mutation=='extra':gs.append({**deepcopy(gs[1]),'id':4})
    if mutation=='missing_obligation':payload['obligations'].pop()
    if mutation=='unknown':payload['unsupported_requirements']=['相切关系尚未测量']
    if mutation=='bad_quote':payload['obligations'][0]['quote']='用户没有说过'
    report=run(ledger,gs,lambda _:payload)
    assert report['status']!='compiled_checks_satisfied'
    assert not report['formal_delivery_authorized']

def test_shadow_evidence_survives_real_candidate_commit_without_changing_acceptance(setup,monkeypatch):
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','shadow')
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':'circle','source_id':'user-1','quote':SOURCE,'tool':'circle',
                        'expected_mm':{'center_x':0,'center_y':0,'radius':1000}}]}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(creation()),json.dumps(payload)]) as model:
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'] and model.call_count==2
    v=store.get(result['project_id'])['variants'][-1]
    report=v['construction_record']['independent_verification']
    assert report['status']=='compiled_checks_satisfied'
    assert v['requirement_ledger']['independent_verification']==report
    assert v['acceptance_summary']['status']=='passed'  # original gate, independently passed

def test_model_fault_does_not_break_existing_gate(setup,monkeypatch):
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','shadow')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(creation()),RuntimeError('offline provider')]):
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok']
    assert store.get(result['project_id'])['variants'][-1]['construction_record']['independent_verification']['status']=='unavailable'


def nested():
    source='画内外两个独立闭合矩形，均以(1.2,-0.4)米为中心。外框宽2.4米高1.6米，内框宽1.4米高0.6米。'
    values=[dict(min_x=0,min_y=-1200,width=2400,height=1600),dict(min_x=500,min_y=-700,width=1400,height=600)]
    gs=[]
    for i,v in enumerate(values):
        x,y,w,h=[v[k] for k in FIELDS_FOR_RECT]
        gs.append({'id':i+1,'type':'polyline','closed':True,'vertices':[{'x':a,'y':b} for a,b in [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]]})
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':str(i),'source_id':'user-1','quote':source,'tool':'rectangle','expected_mm':v} for i,v in enumerate(values)],
        'relations':[{'source_id':'user-1','quote':source,'kind':k,'subjects':s} for k,s in
                     [('inside',['1','0']),('concentric',['1','0']),('separate_closed',['1','0'])]]}
    return project_requirement_ledger(source),gs,payload


FIELDS_FOR_RECT=['min_x','min_y','width','height']


def test_nested_regions_and_separate_closed_use_existing_geometry_tools():
    ledger,gs,payload=nested();report=run(ledger,gs,lambda _:payload)
    assert report['status']=='compiled_checks_satisfied'
    assert len(report['checks'])==5
    assert next(c for c in report['checks'] if c['tool']=='separate_closed')['measurements']['closed_loop_count']==2


@pytest.mark.parametrize('mutation',['outside','off_center','open','reverse_roles'])
def test_relations_and_topology_do_not_accept_wrong_binding(mutation):
    ledger,gs,payload=nested()
    if mutation in {'outside','off_center'}:
        for p in gs[1]['vertices']:p['x']+=2000 if mutation=='outside' else 10
    elif mutation=='open':gs[1]['closed']=False
    else:payload['relations'][0]['subjects']=['0','1']
    assert run(ledger,gs,lambda _:payload)['status']!='compiled_checks_satisfied'


def test_omitted_relation_is_detected_by_source_only_audit_and_blocks_adjudication():
    from app.cad_independent_acceptance import audit_coverage,adjudicate
    ledger,gs,payload=nested();payload['relations']=[]
    report=run(ledger,gs,lambda _:payload)
    # Literal quotes and correct dimensions alone do not prove relation coverage.
    assert report['status']=='compiled_checks_satisfied'
    seen=[]
    def audit(messages):
        seen.append(json.loads(messages[-1]['content']))
        return {'verdict':'incomplete','missing_requirements':['内外包含、同心与独立闭合'],'unsupported_claims':[], 'required_relations':[]}
    report=audit_coverage(report,ledger,audit)
    assert 'geometries' not in seen[0] and 'candidate' not in seen[0]
    assert report['status']=='coverage_incomplete'
    assert not adjudicate({'status':'ready'},report)


def test_audit_can_use_measured_inventory_and_primitive_properties_without_candidate_numbers():
    from app.cad_independent_acceptance import audit_coverage
    ledger,gs,payload=data()
    report=run(ledger,gs,lambda _:payload)
    seen=[]
    def audit(messages):
        seen.append(json.loads(messages[-1]['content']))
        return {'verdict':'complete','missing_requirements':[],'unsupported_claims':[], 'required_relations':[]}
    result=audit_coverage(report,ledger,audit)
    evidence=seen[0]['compiled_evidence']
    assert result['status']=='compiled_checks_satisfied'
    assert evidence==result['coverage_evidence']
    inventory=next(e for e in evidence if e['evidence_id']=='inventory')
    assert inventory['counts_by_tool']=={'circle':1,'rectangle':1,'line':1}
    assert inventory['requirement_ids']==['0','1','2']
    rect=next(e for e in evidence if e['tool']=='rectangle')
    assert {'axis_aligned','closed','min_x','min_y','width','height'}<=set(rect['verified_properties'])
    assert all('actual_mm' not in e and 'geometry_ids' not in e for e in evidence)
    assert 'geometries' not in seen[0]


@pytest.mark.parametrize('mutation',['wrong_size','missing_object','extra_object','omitted_relation'])
def test_compiled_audit_evidence_never_invents_missing_or_failed_tool_guarantees(mutation):
    from app.cad_independent_acceptance import audit_coverage
    ledger,gs,payload=nested()
    if mutation=='wrong_size':
        for point in gs[1]['vertices']:point['x']+=10
    elif mutation=='missing_object':gs.pop()
    elif mutation=='extra_object':gs.append({'id':3,'type':'circle','center':{'x':0,'y':0},'radius':1})
    else:payload['relations']=[]
    report=run(ledger,gs,lambda _:payload)
    if mutation!='omitted_relation':
        # The real audit returns before calling the model on failed geometry.
        with patch('app.cad_independent_acceptance.CoverageAudit.model_validate') as validate:
            result=audit_coverage(report,ledger,lambda _:pytest.fail('No model audit for failed tools'))
        validate.assert_not_called()
        assert result['status']=='not_satisfied_or_incomplete'
    else:
        result=audit_coverage(report,ledger,lambda _:{'verdict':'incomplete',
            'missing_requirements':['没有关系实测证据'],'unsupported_claims':[], 'required_relations':[]})
        assert not any(e['tool'] in {'inside','concentric','separate_closed'} for e in result['coverage_evidence'])
        assert result['status']=='coverage_incomplete'


def test_experimental_gate_survives_commit_and_checks_geometry_and_source_identity(setup,monkeypatch):
    from app.cad_candidate_state import candidate_is_accepted
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':'circle','source_id':'user-1','quote':SOURCE,'tool':'circle',
                        'expected_mm':{'center_x':0,'center_y':0,'radius':1000}}]}
    audit={'verdict':'complete','missing_requirements':[],'unsupported_claims':[], 'required_relations':[]}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(creation()),json.dumps(payload),json.dumps(audit)]):
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'],result
    v=store.get(result['project_id'])['variants'][-1]
    assert v['acceptance_summary']['source']=='independent_agent_measured_and_audited' and candidate_is_accepted(v)
    bad=deepcopy(v);bad['geometries'][0]['radius']+=5;assert not candidate_is_accepted(bad)
    bad=deepcopy(v);bad['requirement_ledger']['sources'][0]['text']+='额外条件';assert not candidate_is_accepted(bad)


def complete_audit(relations=(),**extra):
    return {'verdict':'complete','missing_requirements':[],'unsupported_claims':[],
            'required_relations':list(relations),**extra}


def ready_trial(gs):
    return {'status':'ready','trial_result':{'geometries':gs,'feasibility':{'ok':True},
        'assertions':{'ok':True},'constraint_solve':{'verified':True}},'acceptance_summary':{}}


def test_generator_verifier_and_auditor_read_the_same_tool_capability_declaration():
    from app.cad_unified_planning import planning_messages as generation_messages
    from app.cad_independent_acceptance import planning_messages,audit_coverage,tool_capabilities
    ledger,gs,payload=data()
    generator=json.loads(generation_messages(ledger['sources'][0]['text'],{},[])[-1]['content'])
    verifier=json.loads(planning_messages(ledger)[-1]['content'])
    seen=[]
    report=run(ledger,gs,lambda _:payload)
    audit_coverage(report,ledger,lambda messages:(seen.append(json.loads(messages[-1]['content'])) or complete_audit()))
    assert generator['read_only_verification_tools']==verifier['measurement_tools']==seen[0]['measurement_tools']==tool_capabilities()
    assert set(verifier['measurement_tools']['relations'])=={'inside','concentric','independent_closed','separate_closed','interiors_disjoint','creation_before'}
    catalog=tool_capabilities();catalog['primitives']['circle']['fields'].clear()
    assert tool_capabilities()['primitives']['circle']['fields']


def test_audit_supplements_missing_relation_with_existing_topology_measurement():
    from app.cad_independent_acceptance import audit_coverage,adjudicate
    ledger,gs,payload=nested();required=payload['relations'].pop()
    report=run(ledger,gs,lambda _:payload)
    from app.agent_skills import analyze_geometry_topology
    with patch('app.agent_skills.analyze_geometry_topology',wraps=analyze_geometry_topology) as topology:
        result=audit_coverage(report,ledger,lambda _:complete_audit([required]),geometries=gs)
    topology.assert_called_once()
    assert result['status']=='compiled_checks_satisfied'
    assert result['supplemental_relations']==[required]
    assert report['plan']['relations']==payload['relations']  # original evidence untouched
    assert result['verification_plan_before_supplement']==report['plan']
    assert result['checks'][-1]['measurements']['closed_loop_count']==2
    assert result['checks'][-1]['geometry_ids']==[2,1]
    assert adjudicate(ready_trial(gs),result)


def test_new_relation_can_fail_even_when_all_original_object_measurements_pass():
    from app.cad_independent_acceptance import audit_coverage,adjudicate
    ledger,gs,payload=nested()
    required=payload['relations'].pop(1)  # no concentric check in original plan
    for point in gs[0]['vertices']:point['x']-=.4
    for point in gs[1]['vertices']:point['x']+=.4
    report=run(ledger,gs,lambda _:payload)
    assert report['status']=='compiled_checks_satisfied'
    result=audit_coverage(report,ledger,lambda _:complete_audit([required]),geometries=gs)
    relation=result['checks'][-1]
    assert relation['tool']=='concentric' and relation['status']=='failed'
    assert relation['measurements']['center_distance_mm']==pytest.approx(.8)
    assert result['status']=='not_satisfied_or_incomplete'
    assert not adjudicate(ready_trial(gs),result)


@pytest.mark.parametrize('fault',['unknown_subject','invented_quote','unsupported_kind','stale_geometry','no_geometry','stale_source'])
def test_relation_supplement_requires_real_sources_objects_and_current_snapshot(fault):
    from app.cad_independent_acceptance import audit_coverage,adjudicate
    ledger,gs,payload=nested();required=payload['relations'].pop()
    report=run(ledger,gs,lambda _:payload);actual=deepcopy(gs)
    if fault=='unknown_subject':required['subjects'][0]='invented-object'
    if fault=='invented_quote':required['quote']='原文没有这条关系'
    if fault=='unsupported_kind':required['kind']='externally_tangent'
    if fault=='stale_geometry':actual[0]['vertices'][0]['x']+=10
    if fault=='no_geometry':actual=None
    if fault=='stale_source':ledger=project_requirement_ledger(ledger['sources'][0]['text']+'，另有新要求')
    result=audit_coverage(report,ledger,lambda _:complete_audit([required]),geometries=actual)
    assert result['status']=='coverage_incomplete'
    assert result['coverage_audit']['verdict']=='unavailable'
    assert not adjudicate(ready_trial(gs),result)


@pytest.mark.parametrize('resolved',[False,True])
def test_supported_inventory_unknown_needs_explicit_source_and_measured_evidence_resolution(resolved):
    from app.cad_independent_acceptance import audit_coverage
    ledger,gs,payload=data()
    unknown='无额外辅助图元不能检验'
    payload.update(semantic_coverage='partial',unsupported_requirements=[unknown])
    report=run(ledger,gs,lambda _:payload)
    assert report['status']=='not_satisfied_or_incomplete' and all(c['status']=='passed' for c in report['checks'])
    resolutions=[{'requirement':unknown,'source_id':'user-1','quote':ledger['sources'][0]['text'],
                  'evidence_refs':['inventory']}] if resolved else []
    result=audit_coverage(report,ledger,lambda _:complete_audit(resolved_unknowns=resolutions),geometries=gs)
    assert (result['status']=='compiled_checks_satisfied') is resolved
    assert bool(result['plan']['unsupported_requirements']) is not resolved


@pytest.mark.parametrize('classification,passes',[('not_requested',True),('requested_unverified',False)])
def test_unknown_source_review_distinguishes_unrequested_from_unverified(classification,passes):
    from app.cad_independent_acceptance import audit_coverage
    ledger,gs,payload=data();unknown='未指定三个对象的相互创建顺序'
    payload.update(semantic_coverage='partial',unsupported_requirements=[unknown])
    report=run(ledger,gs,lambda _:payload)
    audit=complete_audit();audit['unknown_reviews']=[{'requirement':unknown,'classification':classification,
        'source_id':'user-1','quote':ledger['sources'][0]['text'],'rationale':'本项为来源解释，未将几何正确当作原文未要求的证据。'}]
    result=audit_coverage(report,ledger,lambda _:audit,geometries=gs)
    assert (result['status']=='compiled_checks_satisfied') is passes
    assert result['plan']['obligations']==report['plan']['obligations']
    assert result['plan']['relations']==report['plan']['relations']
    assert result['coverage_audit']['unknown_reviews'][0]['authority']=='independent_model_source_interpretation'
    assert report['plan']['unsupported_requirements']==[unknown]


@pytest.mark.parametrize('fault',['invented_unknown','bad_quote','duplicate','conflicting_resolution','failed_geometry','omitted_review'])
def test_unknown_source_review_cannot_silently_clear_or_override_failed_checks(fault):
    from app.cad_independent_acceptance import audit_coverage,adjudicate
    ledger,gs,payload=data();unknown='创建顺序待核验';payload.update(semantic_coverage='partial',unsupported_requirements=[unknown])
    if fault=='failed_geometry':gs[1]['radius']+=10
    report=run(ledger,gs,lambda _:payload)
    review={'requirement':unknown,'classification':'not_requested','source_id':'user-1',
        'quote':ledger['sources'][0]['text'],'rationale':'检查完整原文。'}
    audit=complete_audit();audit['unknown_reviews']=[review]
    if fault=='invented_unknown':review['requirement']='计划中不存在的未知项'
    if fault=='bad_quote':review['quote']='用户没说过'
    if fault=='duplicate':audit['unknown_reviews'].append(deepcopy(review))
    if fault=='conflicting_resolution':audit['resolved_unknowns']=[{'requirement':unknown,'source_id':'user-1','quote':review['quote'],'evidence_refs':['inventory']}]
    if fault=='omitted_review':audit['unknown_reviews']=[]
    result=audit_coverage(report,ledger,lambda _:audit,geometries=gs)
    assert result['status']!='compiled_checks_satisfied'
    assert not adjudicate(ready_trial(gs),result)


def test_resolution_cannot_cite_unexecuted_guarantees_and_audit_cannot_skip_relation_inventory():
    from app.cad_independent_acceptance import audit_coverage
    ledger,gs,payload=data();unknown='未知属性'
    payload.update(semantic_coverage='partial',unsupported_requirements=[unknown])
    report=run(ledger,gs,lambda _:payload)
    resolution={'requirement':unknown,'source_id':'user-1','quote':ledger['sources'][0]['text'],
                'evidence_refs':['not-executed']}
    result=audit_coverage(report,ledger,lambda _:complete_audit(resolved_unknowns=[resolution]),geometries=gs)
    assert result['status']=='coverage_incomplete'
    result=audit_coverage(report,ledger,lambda _:{'verdict':'complete','missing_requirements':[],
                                                'unsupported_claims':[]},geometries=gs)
    assert result['status']=='coverage_incomplete'


@pytest.mark.parametrize('source_style',['legacy','fragments'])
def test_supplemental_relation_proof_survives_production_commit(setup,monkeypatch,source_style):
    from app.cad_candidate_state import candidate_is_accepted
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    source='创建两个独立闭合的同心圆，圆心(0,0)，半径分别为1米和2米'
    envelope=creation(source)
    envelope['construction']['plan']['steps'].append({'step_id':'outer','output_ref':'outer','op':'add_circle',
        'semantic':{'label':'外圆'},'center':{'x':0,'y':0},'radius':2})
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':str(i),'source_id':'user-1','quote':source,'tool':'circle',
            'expected_mm':{'center_x':0,'center_y':0,'radius':r}} for i,r in enumerate([1000,2000])], 'relations':[]}
    relations=[{'source_id':'user-1','quote':source,'kind':k,'subjects':['0','1']} for k in ['concentric','separate_closed']]
    if source_style=='fragments':
        for item in [*payload['obligations'],*relations]:
            item.pop('source_id');item.pop('quote')
            item['source_refs']=[{'source_id':'user-1','quote':'圆心(0,0)'},
                                 {'source_id':'user-1','quote':'半径分别为1米和2米'}]
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(envelope),json.dumps(payload),
            json.dumps(complete_audit(relations))]) as model:
        result=service.chat(source,[],mode='advanced')
    assert result['ok'],result
    assert model.call_count==3  # supplemental measurements add no model stage
    saved=store.get(result['project_id'])['variants'][-1]
    proof=saved['construction_record']['independent_verification']
    assert proof['formal_delivery_authorized'] and candidate_is_accepted(saved)
    assert proof['supplemental_relations']==relations
    assert saved['requirement_ledger']['independent_verification']==proof
    if source_style=='fragments':
        assert proof['checks'][0]['source_ids']==['user-1']
        assert len(proof['checks'][0]['source_evidence']['fragments'])==2


@pytest.mark.parametrize('repeat',[0,1])
def test_recorded_noncontiguous_reference_requires_explicit_fragments_and_preserves_geometry_plan(repeat):
    fixture=json.loads((Path(__file__).parent/'fixtures/recorded_independent_source_spans.json').read_text(encoding='utf8'))
    row=fixture['records'][repeat];ledger=project_requirement_ledger(fixture['source'])
    raw=deepcopy(row['plan'])
    rejected=run(ledger,fixture['geometries'],lambda _:raw)
    assert rejected['status']=='unavailable'
    diagnostic=rejected['error']['source_diagnostic']
    assert diagnostic['reason']=='nonliteral_source_fragment'
    assert diagnostic['requirement_id']=='outer_circle'
    raw['obligations'][1].pop('source_id');raw['obligations'][1].pop('quote')
    raw['obligations'][1]['source_refs']=fixture['outer_source_refs']
    report=run(ledger,fixture['geometries'],lambda _:raw)
    assert report['status']=='compiled_checks_satisfied'
    assert [o['expected_mm'] for o in report['plan']['obligations']]==[o['expected_mm'] for o in row['plan']['obligations']]
    spans=report['checks'][1]['source_evidence']['fragments']
    assert len(spans)==2 and spans[0]['end']<spans[1]['start']
    assert all(fixture['source'][s['start']:s['end']]==s['text'] for s in spans)
    assert 'text' not in report['checks'][1]['source_evidence']  # no fabricated combined quote


@pytest.mark.parametrize('fault',['invented_number','crossed_source','unknown_source','both_forms','empty_refs','wrong_radius'])
def test_multifragment_sources_do_not_authorize_fabricated_references_or_wrong_geometry(fault):
    from app.cad_independent_acceptance import audit_coverage
    original='画一个圆，圆心(0,0)。';followup='半径100毫米。'
    ledger=project_requirement_ledger(original,[followup]);before=deepcopy(ledger)
    gs=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':100}]
    obligation={'requirement_id':'round','source_refs':[{'source_id':'user-1','quote':'圆心(0,0)'},
        {'source_id':'user-2','quote':'半径100毫米'}],'tool':'circle','expected_mm':{'center_x':0,'center_y':0,'radius':100}}
    if fault=='invented_number':obligation['source_refs'][1]['quote']='半径200毫米'
    if fault=='crossed_source':obligation['source_refs'][1]['source_id']='user-1'
    if fault=='unknown_source':obligation['source_refs'][1]['source_id']='user-99'
    if fault=='both_forms':obligation.update(source_id='user-1',quote='圆心(0,0)')
    if fault=='empty_refs':obligation['source_refs']=[]
    if fault=='wrong_radius':gs[0]['radius']=101
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete',
        'unsupported_requirements':[],'obligations':[obligation],'relations':[]}
    report=run(ledger,gs,lambda _:payload)
    assert report['status']!='compiled_checks_satisfied' and not report['formal_delivery_authorized']
    assert ledger==before
    audit_coverage(report,ledger,lambda _:pytest.fail('No audit of a failed source or geometry'))


def test_cross_turn_fragments_keep_individual_sources_and_survive_semantic_audit():
    from app.cad_independent_acceptance import audit_coverage
    ledger=project_requirement_ledger('画一个圆，圆心(0,0)。',['半径100毫米。'])
    refs=[{'source_id':'user-1','quote':'圆心(0,0)'},{'source_id':'user-2','quote':'半径100毫米'}]
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':'round','source_refs':refs,'tool':'circle',
            'expected_mm':{'center_x':0,'center_y':0,'radius':100}}]}
    gs=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':100}]
    report=run(ledger,gs,lambda _:payload);seen=[]
    result=audit_coverage(report,ledger,lambda messages:(seen.append(json.loads(messages[-1]['content'])) or complete_audit()))
    assert result['status']=='compiled_checks_satisfied'
    check=report['checks'][0]
    assert check['source_ids']==['user-1','user-2'] and 'source_id' not in check
    assert [s['source_id'] for s in check['source_evidence']['fragments']]==['user-1','user-2']
    assert seen[0]['compiled_evidence'][0]['source_evidence']==check['source_evidence']


@pytest.mark.parametrize('strict',[False,True])
def test_touching_closed_objects_are_independent_but_not_topologically_separated(strict):
    from app.cad_construction import execute_construction_plan
    source='两个独立闭合矩形，内部不重叠，边界可以接触。'
    ledger=project_requirement_ledger(source)
    params=[dict(min_x=-100,min_y=0,width=100,height=100),dict(min_x=0,min_y=0,width=100,height=100)]
    gs=[]
    for i,v in enumerate(params):
        x,y,w,h=v.values()
        gs.append({'id':i+1,'type':'polyline','closed':True,'vertices':[{'x':a,'y':b} for a,b in [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]]})
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':str(i),'source_id':'user-1','quote':source,'tool':'rectangle','expected_mm':v} for i,v in enumerate(params)],
        'relations':[{'source_id':'user-1','quote':source,'kind':k,'subjects':['0','1']} for k in
            ['separate_closed' if strict else 'independent_closed','interiors_disjoint']]}
    report=run(ledger,gs,lambda _:payload)
    assert (report['status']=='compiled_checks_satisfied') is not strict
    assert report['checks'][-1]['status']=='passed'
    if strict:assert report['checks'][-2]['measurements']['disconnected_component_count']==1
    else:assert report['checks'][-2]['measurements']['contact_allowed']


def ordered_circle_trial(reverse=False):
    from app.cad_construction import execute_construction_plan
    source='先创建外圆，再创建内圆，圆心均为(0,0)，半径分别为200毫米和80毫米。'
    steps=[{'step_id':name,'output_ref':name,'op':'add_circle','semantic':{'label':name},
        'center':{'x':0,'y':0},'radius':radius} for name,radius in [('outer',200),('inner',80)]]
    trial=execute_construction_plan({'units':'mm','steps':list(reversed(steps)) if reverse else steps})
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':name,'source_id':'user-1','quote':source,'tool':'circle',
            'expected_mm':{'center_x':0,'center_y':0,'radius':radius}} for name,radius in [('outer',200),('inner',80)]],
        'relations':[{'source_id':'user-1','quote':source,'kind':'creation_before','subjects':['outer','inner']}]}
    return project_requirement_ledger(source),trial,payload


@pytest.mark.parametrize('reverse',[False,True])
def test_creation_order_is_measured_from_completed_backend_steps(reverse):
    ledger,trial,payload=ordered_circle_trial(reverse)
    trace=trial['execution_evidence']
    assert trace['authority']=='deterministic_construction_executor'
    assert len(trace['completed_steps'])==2
    report=run(ledger,trial['geometries'],lambda _:payload,execution_evidence=trace)
    check=report['checks'][-1]
    assert check['measurements']['creation_ordinals']==([1,0] if reverse else [0,1])
    assert (check['status']=='passed') is not reverse


@pytest.mark.parametrize('fault',['missing','stale','duplicate_origin','same_step','numeric_id_order'])
def test_creation_order_requires_trace_identity_and_does_not_infer_from_geometry_ids(fault):
    from app.cad_candidate_state import geometry_evidence_hash
    ledger,trial,payload=ordered_circle_trial()
    gs=trial['geometries'];trace=trial['execution_evidence']
    if fault=='missing':trace=None
    if fault=='stale':gs[0]['radius']+=.1
    if fault=='duplicate_origin':trace['completed_steps'][1]['created_geometry_ids'].append(gs[0]['id'])
    if fault=='same_step':trace['completed_steps'][1]['ordinal']=0
    if fault=='numeric_id_order':
        gs[0]['id']=40;gs[1]['id']=3
        trace['completed_steps'][0]['created_geometry_ids']=[40];trace['completed_steps'][1]['created_geometry_ids']=[3]
        trace['geometry_hash']=geometry_evidence_hash(gs)
    report=run(ledger,gs,lambda _:payload,execution_evidence=trace)
    assert (report['checks'][-1]['status']=='passed') is (fault=='numeric_id_order')


@pytest.mark.parametrize('reverse',[False,True])
def test_order_unknown_is_resolved_only_after_supplemental_measurement_passes(reverse):
    from app.cad_independent_acceptance import audit_coverage,adjudicate
    ledger,trial,payload=ordered_circle_trial(reverse)
    relation=payload['relations'].pop();unknown='创建先后还没有检查'
    payload.update(semantic_coverage='partial',unsupported_requirements=[unknown])
    report=run(ledger,trial['geometries'],lambda _:payload,execution_evidence=trial['execution_evidence'])
    resolved={'requirement':unknown,'source_id':'user-1','quote':ledger['sources'][0]['text'],
        'evidence_refs':['required_relation:0']}
    result=audit_coverage(report,ledger,lambda _:complete_audit([relation],resolved_unknowns=[resolved]),geometries=trial['geometries'])
    interpretation={'status':'ready','trial_result':trial,'acceptance_summary':{}}
    assert adjudicate(interpretation,result) is not reverse
    assert result['checks'][-1]['status']==('failed' if reverse else 'passed')
    if not reverse:
        assert result['supplemental_evidence_aliases']['required_relation:0'].startswith('check:')
        without_trace=deepcopy(interpretation);without_trace['trial_result'].pop('execution_evidence')
        assert not adjudicate(without_trace,result)


def test_order_evidence_survives_production_commit_and_cannot_be_detached_from_candidate(setup,monkeypatch):
    from app.cad_candidate_state import candidate_is_accepted
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    ledger,trial,payload=ordered_circle_trial()
    source=ledger['sources'][0]['text'];envelope=creation(source)
    envelope['construction']['plan']=trial['plan']
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(envelope),json.dumps(payload),json.dumps(complete_audit(payload['relations']))]) as model:
        result=service.chat(source,[],mode='advanced')
    assert result['ok'],result
    assert model.call_count==3
    saved=store.get(result['project_id'])['variants'][-1]
    record=saved['construction_record'];proof=record['independent_verification']
    assert record['execution_evidence']==proof['execution_evidence']
    assert saved['requirement_ledger']['independent_verification']==proof
    assert candidate_is_accepted(saved)
    bad=deepcopy(saved);bad['construction_record']['execution_evidence']['completed_steps'].reverse()
    assert not candidate_is_accepted(bad)


@pytest.mark.parametrize('fault',['alias','duplicate','same_subject'])
def test_model_corrects_reference_errors_with_explicit_diagnostic_only(fault):
    ledger,gs,valid=nested();bad=deepcopy(valid);calls=[]
    if fault=='alias':bad['relations'][0]['subjects']=['inner','outer']
    elif fault=='duplicate':bad['obligations'][1]['requirement_id']='0'
    else:bad['relations'][0]['subjects']=['0','0']
    def model(messages):
        calls.append(messages)
        return bad if len(calls)==1 else valid
    report=run(ledger,gs,model)
    assert len(calls)==2 and report['status']=='compiled_checks_satisfied'
    assert report['reference_correction']['status']=='references_validated'
    feedback=json.loads(calls[1][-1]['content'])
    assert feedback['reference_diagnostic']['declared_requirement_ids']
    assert json.loads(calls[1][-2]['content'])==bad
    assert set(json.loads(calls[1][1]['content']))=={'sources','measurement_tools','output_schema'}
    assert set(feedback)=={'error','reference_diagnostic','instruction'}
    assert not report['formal_delivery_authorized']


@pytest.mark.parametrize('fault',['unchanged','remove_relation','change_dimension','change_quote','reverse_obligations'])
def test_reference_correction_cannot_retry_forever_or_change_checks(fault):
    ledger,gs,valid=nested();bad=deepcopy(valid);bad['relations'][0]['subjects']=['inner','outer']
    repaired=deepcopy(valid)
    if fault=='unchanged':repaired=bad
    if fault=='remove_relation':repaired['relations'].pop()
    if fault=='change_dimension':repaired['obligations'][0]['expected_mm']['width']+=1
    if fault=='change_quote':repaired['relations'][0]['quote']='不存在的原文'
    if fault=='reverse_obligations':repaired['obligations'].reverse()
    model=Mock(side_effect=[bad,repaired])
    report=run(ledger,gs,model)
    assert model.call_count==2 and report['status']=='unavailable'
    assert not report['formal_delivery_authorized']
    assert report['reference_correction']['status']=='failed'
    assert report['error']['message']==('unbound_relation' if fault=='unchanged' else 'reference_correction_changed_checks')


def test_reference_correction_does_not_mask_actual_geometry_failure():
    ledger,gs,valid=nested();bad=deepcopy(valid);bad['relations'][0]['subjects']=['inner','outer']
    gs[0]['vertices'][0]['x']+=50
    replies=iter([bad,valid]);report=run(ledger,gs,lambda _:next(replies))
    assert report['status']!='compiled_checks_satisfied'
    assert not report['formal_delivery_authorized']


def test_bad_source_is_not_retried_as_a_reference_problem():
    ledger,gs,valid=nested();valid['relations'][0]['quote']='不存在的原文'
    model=Mock(return_value=valid);report=run(ledger,gs,model)
    assert model.call_count==1 and report['status']=='unavailable'
    assert 'reference_correction' not in report


def test_inventory_scope_and_raw_counts_are_actual_snapshot_facts():
    from app.cad_independent_acceptance import _coverage_evidence
    from app.cad_candidate_state import geometry_evidence_hash
    ledger,gs,plan=data();report=run(ledger,gs,lambda _:plan)
    inventory=next(e for e in _coverage_evidence(report) if e['evidence_id']=='inventory')
    assert inventory['scope']=='candidate.geometries'
    assert inventory['geometry_hash']==geometry_evidence_hash(gs)
    assert inventory['raw_geometry_count']==inventory['bound_geometry_count']==3
    assert inventory['raw_type_counts']=={'polyline':1,'circle':1,'line':1}
    assert inventory['counts_by_tool']=={'rectangle':1,'circle':1,'line':1}
    assert inventory['unexplained_geometry_ids']==inventory['unsupported_geometry_ids']==[]
    assert inventory['excluded_geometry_count']==0


@pytest.mark.parametrize('kind',['text','dimension','UNKNOWN','circle'])
@pytest.mark.parametrize('hidden',[False,True])
def test_inventory_never_filters_extra_or_hidden_annotation_records(kind,hidden):
    from app.cad_independent_acceptance import _coverage_evidence,audit_coverage
    ledger,gs,plan=data();extra={'id':90,'type':kind,'selected':not hidden,'role':'annotation'}
    if kind=='circle':extra.update(center={'x':0,'y':0},radius=20)
    gs.append(extra);report=run(ledger,gs,lambda _:plan);facts=report['inventory_snapshot']
    assert facts['raw_geometry_count']==4 and facts['bound_geometry_count']==3
    assert facts['unexplained_geometry_ids']==[90]
    assert facts['raw_type_counts'][kind]>=1
    assert facts['unsupported_geometry_ids']==([] if kind=='circle' else [90])
    assert not any(e['evidence_id']=='inventory' for e in _coverage_evidence(report))
    model=Mock(side_effect=AssertionError('Failed inventory must not be authorized by model'))
    assert audit_coverage(report,ledger,model,geometries=gs)['status']!='compiled_checks_satisfied'
    model.assert_not_called()


def test_corrected_reference_evidence_survives_formal_production_commit(setup,monkeypatch):
    from app.cad_candidate_state import candidate_is_accepted
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    ledger,trial,valid=ordered_circle_trial();source=ledger['sources'][0]['text']
    bad=deepcopy(valid);bad['relations'][0]['subjects']=['unbound_outer','unbound_inner']
    envelope=creation(source);envelope['construction']['plan']=trial['plan']
    replies=[envelope,bad,valid,complete_audit(valid['relations'])]
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(r) for r in replies]) as model:
        result=service.chat(source,[],mode='advanced')
    assert result['ok'] and model.call_count==4
    # Reference repair retains the planning budget; only coverage audit grows.
    assert [c.kwargs['max_tokens_override'] for c in model.call_args_list[1:]]==[8192,8192,16384]
    assert all(c.kwargs['thinking'] for c in model.call_args_list[1:])
    saved=store.get(result['project_id'])['variants'][-1]
    proof=saved['construction_record']['independent_verification']
    assert proof['reference_correction']['status']=='references_validated'
    assert saved['requirement_ledger']['independent_verification']==proof
    assert candidate_is_accepted(saved)


def test_coverage_audit_budget_does_not_turn_truncation_into_formal_delivery(setup,monkeypatch):
    from app.cad_candidate_state import candidate_is_accepted
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    ledger,trial,valid=ordered_circle_trial();source=ledger['sources'][0]['text']
    envelope=creation(source);envelope['construction']['plan']=trial['plan']
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(envelope),json.dumps(valid),
            RuntimeError('结构化模型输出被截断（max_tokens=16384），未获得完整 CAD JSON。')]) as model:
        result=service.chat(source,[],mode='advanced')
    assert model.call_count==3
    assert model.call_args_list[-1].kwargs['max_tokens_override']==16384
    saved=store.get(result['project_id'])['variants'][-1]
    proof=saved['construction_record']['independent_verification']
    assert proof['coverage_audit']['verdict']=='unavailable'
    assert not candidate_is_accepted(saved)
