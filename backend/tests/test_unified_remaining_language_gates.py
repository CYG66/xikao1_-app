"""Migration regressions; injected semantics are not live-model scores."""
import json
from copy import deepcopy
from unittest.mock import patch
import pytest
from app.cad_edit_interpreter import parse_structured_cad_interpretation
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_unified_planning import parse_unified_planning
from app.cad_candidate_state import candidate_is_accepted
from tests.test_unified_cad_entry import setup
from tests.test_unified_edit_authority import base, envelope, step
from tests.test_unified_junction_source_contract import rectangle_payload


@pytest.mark.parametrize('operation,parameters',[
    ('delete',{}),('retain',{}),
    ('mirror',{'mirror_axis':'vertical','mirror_coordinate_mm':3000,'keep_source':True}),
    ('offset',{'offset_side':'outside','distance_mm':200}),
    ('array',{'array_mode':'rectangular','rows':1,'columns':3,'row_spacing_mm':3000,'column_spacing_mm':3000}),
    ('constraint',{'constraint_type':'concentric','reference_instance':2})])
def test_all_existing_operations_share_reviewed_source_authority(operation,parameters):
    source='Apply the specified change to the selected feature, preserving all other objects.'
    payload=step(operation,parameters,source)
    canvas={'geometry_ids':[1],'target_resolution':{'status':'resolved','reason':'canvas_selection','geometry_ids':[1]}}
    with patch('app.cad_edit_interpreter._ground_interpretation',side_effect=AssertionError('legacy language gate')):
        edit,intent=parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,canvas_target=canvas)
    assert edit['operation']==operation
    assert intent['grounding']['verified']
    assert intent['grounding']['authority']=='unified_model_semantic_review'
    assert parse_structured_cad_interpretation(payload,source,canvas_target=canvas) is None
    assert parse_structured_cad_interpretation(payload,source,semantic_reviewed=True) is None


@pytest.mark.parametrize('stream',[False,True])
@pytest.mark.parametrize('operation,parameters,expected',[
    ('mirror',{'mirror_axis':'vertical','mirror_coordinate_mm':3000,'keep_source':True},(2,1000,6000)),
    ('offset',{'offset_side':'outside','distance_mm':200},(2,1200,0)),
    ('array',{'array_mode':'rectangular','rows':1,'columns':3,'row_spacing_mm':3000,'column_spacing_mm':3000},(3,1000,6000))])
def test_migrated_operations_reach_existing_writer_and_reload(setup,monkeypatch,operation,parameters,expected,stream):
    service,store,project,parent,route=base(setup)
    route['drawing_selection'].update(scope='logical_object',object_id=parent['logical_objects'][0]['object_id'])
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    source='Apply the specified change to the selected feature, preserving the original.'
    payload=envelope(source,[step(operation,parameters,source)])
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
        'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=(list(service.chat_stream(source,[],mode='advanced',route=route))[-1] if stream
                else service.chat(source,[],mode='advanced',route=route))
    assert result['ok'] and not result.get('clarification_required'),result
    if result.get('pending_action'):
        with patch.object(service,'_structured_review_text',side_effect=AssertionError('confirmation must reuse contract')):
            result=service.confirm(next(iter(service.pending)),True)
        assert result['ok'],result
    from app.creative_projects import CreativeProjectStore
    variants=CreativeProjectStore(store.path).get(project['id'])['variants']
    assert len(variants)==2,result
    child=variants[-1]
    assert candidate_is_accepted(child)
    assert variants[0]['geometries']==parent['geometries']
    assert len(child['geometries'])==expected[0]
    original=parent['geometries'][0]
    assert next(g for g in child['geometries'] if g['id']==original['id'])==original
    added=[g for g in child['geometries'] if g['id']!=original['id']]
    assert all(g['radius']==expected[1] for g in added)
    assert max(g['center']['x'] for g in added)==expected[2]


def reviewed_rectangle():
    source='Create a 4 m by 2 m closed rectangular outline; every meeting of adjacent edges makes a square turn.'
    payload=rectangle_payload()
    for item in payload['requirements']+payload['source_obligations']['objects']+payload['source_obligations']['obligations']:
        item['source_text']=source
    payload['construction']['evidence_text']=[source]
    plan=parse_unified_planning(payload,source,require_obligations=True)
    plan.update(original_request=source,semantic_review={'status':'accept'})
    return source,plan


def test_reviewed_junctions_do_not_require_old_corner_vocabulary():
    source,plan=reviewed_rectangle()
    result=interpret_construction_request(source,lambda *_:deepcopy(plan['construction']),
        force_structured_model=True,unified_planning=plan)
    assert result['status']=='ready',result
    legacy=interpret_construction_request(source,lambda *_:deepcopy(plan['construction']),force_structured_model=True)
    assert legacy['construction_error']['code']=='invalid_junction_source_refs'


@pytest.mark.parametrize('tamper',['source','missing_relation','wrong_path','changed_step','unknown_ref'])
def test_reviewed_junction_authority_cannot_leak_to_other_sources_or_steps(tamper):
    source,plan=reviewed_rectangle();construction=deepcopy(plan['construction'])
    if tamper=='source':plan['original_request']='A different task'
    elif tamper=='missing_relation':plan['source_obligations']['obligations']=plan['source_obligations']['obligations'][:1]
    elif tamper=='wrong_path':plan['source_obligations']['obligations'][1]['contract_paths']=['construction.plan.steps.0']
    elif tamper=='changed_step':construction['plan']['steps'][0]['semantic']['label']='changed'
    else:construction['plan']['steps'][0]['junction_constraints'][0]['source_requirement_refs']=['invented']
    result=interpret_construction_request(source,lambda *_:construction,force_structured_model=True,unified_planning=plan)
    assert result['status']=='invalid',result
    if tamper in {'changed_step','unknown_ref'}:
        assert result['error']['code']=='invalid_model_output',result
    else:
        assert result['construction_error']['code']=='invalid_junction_source_refs'


def test_reviewed_creation_does_not_run_source_driven_parameter_rewrites():
    from contextlib import ExitStack
    source,plan=reviewed_rectangle()
    functions=[
        'app.cad_construction_interpreter._legacy_planning_request',
        'app.cad_construction_interpreter.clarify_construction_request',
        'app.agent_skills.recognize_drawing_template',
        'app.agent_skills.recognize_drawing_template_set',
        'app.cad_circle_group_acceptance.bind_circle_relation_plan',
        'app.cad_construction_interpreter.bind_sector_winding',
        'app.cad_construction_interpreter.compile_composition_plan',
        'app.cad_construction_interpreter.normalize_composite_path_connections_once',
        'app.cad_connection_direction.bind_native_arc_storage',
        'app.cad_construction_interpreter.normalize_explicit_area_once',
        'app.cad_construction_interpreter.normalize_explicit_outline_size_once',
        'app.cad_construction_interpreter.bind_explicit_outline_center',
        'app.cad_assertion_authority.reconcile_model_endpoint_constraints',
        'app.cad_assertion_authority.reconcile_model_assertions',
        'app.cad_construction_interpreter.bind_outline_requirements']
    with ExitStack() as stack:
        for name in functions:stack.enter_context(patch(name,side_effect=AssertionError('source reinterpretation')))
        result=interpret_construction_request(source,lambda *_:deepcopy(plan['construction']),
            force_structured_model=True,unified_planning=plan)
    assert result['status']=='ready',result
    assert not result['deterministic_repairs']


def test_reviewed_wrong_dimensions_are_rejected_instead_of_silently_rewritten():
    from tests.test_unified_cad_entry import creation
    source='画一个圆，圆心(0,0)，半径2米'
    p=creation(source)
    # A source review is not a mathematical verdict, even if it accepted a
    # wrong value. The old size binder must not hide that planning failure.
    p['source_obligations']={'objects':[], 'obligations':[{'requirement_id':'radius',
        'source_text':source,'kind':'parameter','interpretation':'半径2米','object_refs':[],
        'depends_on':[],'disposition':'represented','contract_paths':['construction.plan.steps.0.radius']}]}
    p=parse_unified_planning(p,source,require_obligations=True)
    p.update(original_request=source,semantic_review={'status':'accept'})
    result=interpret_construction_request(source,lambda *_:deepcopy(p['construction']),
        force_structured_model=True,unified_planning=p)
    assert result['status']=='invalid',result


def test_reviewed_resize_replay_does_not_reinterpret_anchor_but_keeps_effect_check():
    from app.cad_edit_gate import validate_declared_edit_effect
    from app.cad_edit_contract import build_cad_edit_contract
    source=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':100}]
    edit={'operation':'resize','geometry_ids':[1],'dimension':'半径','value_mm':150,'resize_anchor':'center',
          'intent_grounding':{'authority':'unified_model_semantic_review','verified':True}}
    contract=build_cad_edit_contract(edit,source_text='Keep the centre fixed and change the radius.')
    target=deepcopy(source);target[0]['radius']=150
    with patch('app.cad_edit_intent.resize_anchor_from_text',side_effect=AssertionError('legacy anchor lexer')):
        assert validate_declared_edit_effect(source,target,contract)['verified'] is True
        target[0]['center']['x']=10
        assert validate_declared_edit_effect(source,target,contract)['verified'] is False


def circle_envelope(source,radius):
    from tests.test_unified_cad_entry import creation
    p=creation(source);p['construction']['plan']['steps'][0]['radius']=radius
    p['source_obligations']={'objects':[], 'obligations':[{'requirement_id':'radius',
        'source_text':source,'kind':'parameter','interpretation':'requested radius','object_refs':[],
        'depends_on':[],'disposition':'represented','contract_paths':['construction.plan.steps.0.radius']}]}
    return p


def test_bounded_repair_stays_in_unified_entry_and_saves_final_review(setup,monkeypatch):
    from app.creative_projects import CreativeProjectStore
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','1')
    source='画一个圆，圆心(0,0)，半径2米'
    wrong=circle_envelope(source,1);correct=circle_envelope(source,2)
    accepted={'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(p) for p in [wrong,accepted,correct,accepted]]) as model, \
         patch.object(service,'_cad_construction_model_callback',side_effect=AssertionError('legacy model callback')):
        result=service.chat(source,[],mode='advanced')
    assert result['ok'],result
    assert model.call_count==4
    saved=CreativeProjectStore(store.path).get(result['project_id'])['variants']
    assert len(saved)==1
    assert saved[0]['geometries'][0]['radius']==2000
    assert candidate_is_accepted(saved[0])
    final=saved[0]['construction_record']['unified_planning']
    assert final['construction']['plan']['steps'][0]['radius']==2
    assert result['unified_planning']==final
    assert final['original_request']==source
    for call in model.call_args_list[2:]:
        body=json.loads(call.args[0][-1]['content'])
        assert body['original_request']==source
        assert body['scene']['construction_repair']['original_source_obligations']==final['original_source_obligations']
    assert final['original_source_obligations']['obligations'][0]['requirement_id']=='radius'
    assert 'scene_binding' in final


def test_reviewed_assertion_repair_replays_without_returning_to_legacy_planner():
    from pathlib import Path
    row=json.loads((Path(__file__).parent/'fixtures/recorded_branch_wrong_bounds.json').read_text(encoding='utf8'))
    source=row['source']
    payload=dict(schema_version='cad.construction-interpretation.v1',is_construction_request=True,
                 confidence=.99,evidence_text=[row['original']],plan=deepcopy(row['plan']))
    envelope=dict(original_request=source,task='create',semantic_review={'status':'accept'},
                  source_obligations={'obligations':[{'requirement_id':'network'}]},construction=deepcopy(payload))
    before=deepcopy(envelope)
    with patch('app.cad_construction_interpreter._legacy_planning_request',side_effect=AssertionError('legacy planning')):
        result=interpret_construction_request(source,lambda *_:payload,unified_planning=envelope)
    assert result['status']=='ready',result
    assert envelope==before
    assert any(c['kind']=='source_branch_acceptance_replaces_unrequested_bounds'
               and c['all_acceptance_reexecuted'] for c in result['deterministic_repairs'])
    assert result['acceptance_summary']['status']=='passed'


def test_later_repair_keeps_first_obligations_but_uses_latest_geometry(setup):
    service,_=setup
    source='画一个圆，圆心(0,0)，半径2米'
    first=circle_envelope(source,1)
    second=circle_envelope(source,1.5)
    second['source_obligations']['obligations'][0]['requirement_id']='replanned'
    second.update(original_request=source,original_source_obligations=deepcopy(first['source_obligations']),
                  scene_binding={'project_id':'project-a'})
    accepted={'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]}
    with patch.object(service,'_structured_review_text',side_effect=[
            json.dumps(circle_envelope(source,2)),json.dumps(accepted)]) as model:
        result=service._interpret_cad_construction_plan(source+'\n后端试算反馈：半径不符',unified_planning=second)
    assert result['status']=='ready',result
    for call in model.call_args_list:
        body=json.loads(call.args[0][-1]['content'])
        repair=body['scene']['construction_repair']
        assert repair['original_source_obligations']==first['source_obligations']
        assert repair['previous_construction']==second['construction']
        assert body['original_request']==source and repair['feedback']=='半径不符'
    assert result['unified_planning']['scene_binding']==second['scene_binding']
    assert result['trial_result']['geometries'][0]['radius']==2000


@pytest.mark.parametrize('revision',[False,True])
def test_component_repair_keeps_source_paths_on_the_correct_circle(setup,revision):
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    service,store=setup
    source='画两个圆，圆心(0,0)半径1米，圆心(6,0)半径2米'
    first=circle_envelope(source,1)
    steps=first['construction']['plan']['steps']
    steps.append(dict(deepcopy(steps[0]),step_id='second',output_ref='second',center={'x':6,'y':0}))
    first['source_obligations']['obligations'].append(dict(
        deepcopy(first['source_obligations']['obligations'][0]),requirement_id='right',
        contract_paths=['construction.plan.steps.1.radius']))
    context={'plan':deepcopy(first['construction']['plan']),
             'construction_error':{'details':{'affected_output_refs':['second']}}}
    proposal=deepcopy(first)
    proposal['construction']['plan']['steps'].reverse()
    proposal['construction']['plan']['steps'][0]['radius']=2
    proposal['requirements'][0]['source_text']='圆心(6,0)半径2米'
    proposal['source_obligations']['obligations'].reverse()
    for i,item in enumerate(proposal['source_obligations']['obligations']):
        item['contract_paths']=[f'construction.plan.steps.{i}.radius']
    review={'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]}
    if revision:review.update(verdict='revise',findings=['按原文复核两圆'],revised_plan=proposal)
    first.update(original_request=source)
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(proposal),json.dumps(review)]) as model:
        result=service._interpret_cad_construction_plan(source+'\n后端试算反馈：第二个圆半径错误',
            component_repair_context=context,unified_planning=first)
    candidate=json.loads(model.call_args_list[1].args[0][-1]['content'])['candidate']
    assert candidate['requirements'][0]['contract_paths']==['construction.plan.steps.1']
    assert result['status']=='ready',result.get('error')
    from app.cad_independent_acceptance import run,audit_coverage,adjudicate
    from app.cad_requirement_ledger import project_requirement_ledger
    from tests.test_independent_acceptance_agent import complete_audit
    assert result['acceptance_summary']['status']=='review_required'
    ledger=project_requirement_ledger(source)
    def verify(trial,radii,positions=True):
        gs=trial['trial_result']['geometries']
        plan={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete',
              'unsupported_requirements':[],'obligations':[dict(requirement_id=str(i),tool='circle',
              full_source_id='user-1',expected_mm=dict(center_x=i*6000,center_y=0,radius=r))
              for i,r in enumerate(radii)]}
        if not positions:
            for o in plan['obligations']:o['expected_mm']={'radius':o['expected_mm']['radius']}
        report=audit_coverage(run(ledger,gs,lambda _:plan),ledger,lambda _:complete_audit(),geometries=gs)
        trial['independent_verification']=report
        return adjudicate(trial,report)
    wrong=deepcopy(result)
    for g,radius in zip(wrong['trial_result']['geometries'],[2000,1000]):g['radius']=radius
    assert not verify(deepcopy(wrong),[1000,2000],positions=False)
    assert not verify(wrong,[1000,2000])
    omitted=deepcopy(result)
    omitted['trial_result']['geometries'][1]['radius']=1000
    assert not verify(omitted,[1000,1000])
    assert verify(result,[1000,2000])
    saved=commit_construction_interpretation(source,result,store=store)
    v=CreativeProjectStore(store.path).get(saved['project_id'])['variants'][0]
    assert candidate_is_accepted(v)
    assert [g['radius'] for g in v['geometries']]==[1000,2000]
    final=v['construction_record']['unified_planning']
    assert final['original_source_obligations']==first['source_obligations']
    assert {o['requirement_id']:o['contract_paths'][0] for o in final['source_obligations']['obligations']}=={
        'radius':'construction.plan.steps.0.radius','right':'construction.plan.steps.1.radius'}
    assert final['requirements'][0]['contract_paths']==['construction.plan.steps.1']


def test_partial_proposal_relinks_second_step_and_assertion_or_rejects_lost_identity():
    from app.cad_unified_planning import merge_reviewed_component
    source='右圆半径2米，直径4米'
    body=circle_envelope(source,2)
    proposal=body['construction']['plan']
    first=deepcopy(proposal['steps'][0])
    proposal['steps'][0].update(step_id='right',output_ref='right',center={'x':6,'y':0})
    proposal['assertions']=[dict(kind='bounds_size',assertion_id='size',target_ref='right',width=4,height=4)]
    body['requirements'][0]['contract_paths'].append('construction.plan.assertions.0.width')
    old=deepcopy(proposal)
    old['steps'].insert(0,first)
    old['assertions'].insert(0,dict(kind='closed',assertion_id='keep',target_ref='circle'))
    context={'plan':old,'construction_error':{'assertion_id':'size','details':{'affected_output_refs':['right']}}}
    merged=merge_reviewed_component(context,parse_unified_planning(body,source),source)
    assert merged['requirements'][0]['contract_paths']==['construction.plan.steps.1','construction.plan.assertions.1.width']
    assert merged['source_obligations']['obligations'][0]['contract_paths']==['construction.plan.steps.1.radius']
    proposal['assertions'][0]['assertion_id']='invented'
    with pytest.raises(ValueError,match='preserve original assertion_id'):
        merge_reviewed_component(context,parse_unified_planning(body,source),source)


def test_explicit_shared_radius_still_checks_each_circle():
    from app.cad_structure_contract import explicit_composition,validate_explicit_composition,StructureContractError
    contract=explicit_composition('画两个圆，半径均为1米')
    assert contract['dimensions']['radius_m']==1
    with pytest.raises(StructureContractError,match='半径'):
        validate_explicit_composition(contract,[dict(type='circle',id=i,center={'x':i*5000,'y':0},
            radius=1000*i) for i in [1,2]])


def test_junction_source_links_must_be_precise_before_model_execution():
    source,plan=reviewed_rectangle()
    plan.pop('original_request');plan.pop('semantic_review')
    plan['source_obligations']['obligations']=plan['source_obligations']['obligations'][:1]
    with pytest.raises(ValueError,match='each construction junction'):
        parse_unified_planning(plan,source,require_obligations=True)
