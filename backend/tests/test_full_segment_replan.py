from copy import deepcopy
import json
from pathlib import Path
import pytest
from app.cad_plan_component_repair import normalize_component_repair_context,merge_component_repair

DATA=json.loads((Path(__file__).parent/'fixtures/recorded_full_segment_conflict.json').read_text(encoding='utf-8'))


def recorded_context():
    from app.cad_construction_interpreter import interpret_construction_request
    return interpret_construction_request(DATA['source'],lambda *_:deepcopy(DATA['payload']),force_structured_model=True)


def test_recorded_whole_conflict_is_forwarded_without_guessing_references():
    context=recorded_context();before=deepcopy(context)
    assert context['construction_error']['code']=='self_intersecting_composite_path'
    result=normalize_component_repair_context(context)
    details=result['construction_error']['details']
    assert details['requires_structural_replan'] is True
    assert details['structural_replan_evidence']['segment_indices']==[0,1,2,3]
    assert context==before and normalize_component_repair_context(result)==result


@pytest.mark.parametrize('mutation',['subset','protected','other_step','wrong_id','wrong_code','invalid_indices'])
def test_local_or_unproven_failures_cannot_escape_scope(mutation):
    context=recorded_context();details=context['construction_error']['details']
    if mutation=='subset':details['affected_segment_indices']=[0,1]
    elif mutation=='protected':details['local_repair_scope']={'editable_fields_by_ref':{}}
    elif mutation=='other_step':
        plan=context.get('plan') or context['rejected_plan']
        plan['steps'].append({'step_id':'protected','output_ref':'protected','op':'add_line'})
    elif mutation=='wrong_id':context['construction_error']['step_id']='missing'
    elif mutation=='wrong_code':context['construction_error']['code']='assertion_failed'
    else:details['affected_segment_indices']=[0,1,2,3,99]
    result=normalize_component_repair_context(context)
    assert not result['construction_error']['details'].get('requires_structural_replan')


def test_local_merger_still_rejects_decomposition_into_new_refs():
    context=recorded_context()
    payload={'plan':{'units':(context.get('plan') or context['rejected_plan'])['units'],
        'steps':[{'step_id':'new','output_ref':'new','op':'add_line'}]}}
    with pytest.raises(ValueError,match='原输出引用'):merge_component_repair(context,payload)


def test_production_repair_can_change_representation_and_commit(monkeypatch,tmp_path):
    import math
    from app.agent_service import RobotAgentService
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    a=math.radians(17)
    def p(x,y):return {'x':210+x*math.cos(a)-y*math.sin(a),'y':-370+x*math.sin(a)+y*math.cos(a)}
    parts=[{'op':'add_arc','center':p(-1270,0),'radius':465,'start_angle':107,'end_angle':287},
           {'op':'add_line','start':p(-1270,-465),'end':p(1270,-465)},
           {'op':'add_arc','center':p(1270,0),'radius':465,'start_angle':287,'end_angle':467},
           {'op':'add_line','start':p(1270,465),'end':p(-1270,465)}]
    for i,s in enumerate(parts):
        s.update(step_id=f'new-{i}',output_ref=f'new-{i}',semantic={'label':f'part-{i}','object_id':f'new-{i}','assembly_id':'replacement','assembly_label':'整体'})
    good={'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
          'confidence':.99,'evidence_text':[DATA['source']],'assumptions':[],
          'plan':{'units':'mm','steps':parts}}
    calls=[]
    def callback(text,schema):
        calls.append(text)
        return deepcopy(DATA['payload'] if len(calls)==1 else good)
    service=RobotAgentService(restore_pending_actions=False)
    service.mode='deepseek'
    monkeypatch.setattr(service,'_cad_construction_model_callback',lambda **kw:(callback,{'provider_attempted':True,'request_attempts':1}))
    store=CreativeProjectStore(tmp_path/'projects.json')
    monkeypatch.setattr('app.agent_service.get_creative_project_store',lambda:store)
    result=service._formal_cad_construction(DATA['source'],{'name':'drawing_design','operation':'create'},mode='advanced')
    assert len(calls)==2 and '后端部件合并协议' not in calls[1]
    assert 'all_segments_and_all_plan_outputs_measured_in_conflict' in calls[1]
    assert result['ok'] and candidate_is_accepted(result['variant']),result


def test_failed_complete_request_without_clarification_returns_failure(monkeypatch,tmp_path):
    from app.agent_service import RobotAgentService
    from app.creative_projects import CreativeProjectStore
    service=RobotAgentService(restore_pending_actions=False)
    monkeypatch.setattr(service,'_interpret_cad_construction_plan',lambda *a,**kw:{
        'status':'invalid','provider_attempted':True,'error':{'code':'invalid_plan','message':'invalid geometry'}})
    store=CreativeProjectStore(tmp_path/'projects.json')
    monkeypatch.setattr('app.agent_service.get_creative_project_store',lambda:store)
    result=service._formal_cad_construction(DATA['source'],{'name':'drawing_design','operation':'create'},mode='advanced')
    assert result['ok'] is False and result['error_code']=='candidate_generation_failed'
    assert not result.get('variant') and not result.get('clarification')


GEOMETRY=json.loads((Path(__file__).parent/'fixtures/recorded_geometry_repair_feedback.json').read_text(encoding='utf-8'))


def replay_geometry(key):
    from app.cad_construction_interpreter import interpret_construction_request
    payload=deepcopy(GEOMETRY[key]);original=deepcopy(payload)
    result=interpret_construction_request(GEOMETRY['source'],lambda *_:payload,force_structured_model=True)
    assert payload==original
    return result


def test_wrong_shape_reports_source_dimensions_without_hiding_shape_failure():
    result=replay_geometry('shape_failure_payload')
    assert result['status']=='invalid'
    details=result['construction_error']['details']
    assert details['measurements']['passed'] is False
    checks={c['field']:c for c in details['checks']}
    assert checks['length_mm']['expected']==4310
    assert checks['length_mm']['actual']==pytest.approx(3040)
    assert checks['length_mm']['status']=='failed'
    assert checks['center_mm']['status']=='passed'
    assert not result.get('trial_result')


def test_model_assertion_does_not_hide_local_axis_source_failure():
    result=replay_geometry('assertion_failure_payload')
    assert result['status']=='invalid'
    assert result['construction_error']['code']=='assertion_failed'
    details=result['construction_error']['details']
    source=details['independent_source_failure']
    checks={c['field']:c for c in source['details']['checks']}
    assert checks['length_mm']['status']=='failed'
    assert checks['length_mm']['expected']==4310
    assert source['diagnostic_only'] and source['candidate_accepted'] is False
    assert details['affected_output_refs']==['capsule_body']


def test_intersection_reports_existing_joint_measurements_in_plan_frame():
    result=replay_geometry('intersection_payload')
    assert result['status']=='invalid'
    assert result['construction_error']['code']=='self_intersecting_composite_path'
    details=result['construction_error']['details']
    assert details['conflicts'] and len(details['joint_diagnostics'])==4
    assert any(not j['continuity_passed'] for j in details['joint_diagnostics'])
    assert all(j['coordinate_unit']=='plan.units' for j in details['joint_diagnostics'])


def test_recorded_bad_geometry_hands_source_checks_to_bounded_repair_and_saves(monkeypatch,tmp_path):
    from app.agent_service import RobotAgentService
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    service=RobotAgentService(restore_pending_actions=False)
    service.mode='deepseek'
    calls=[]
    def callback(text,schema):
        calls.append(text)
        return deepcopy(GEOMETRY['shape_failure_payload'] if len(calls)==1 else GEOMETRY['accepted_payload'])
    monkeypatch.setattr(service,'_cad_construction_model_callback',lambda **kw:(callback,{'provider_attempted':True,'request_attempts':1}))
    store=CreativeProjectStore(tmp_path/'projects.json')
    monkeypatch.setattr('app.agent_service.get_creative_project_store',lambda:store)
    result=service._formal_cad_construction(GEOMETRY['source'],{'name':'drawing_design','operation':'create'},mode='advanced')
    assert len(calls)==2
    assert '后端部件合并协议' in calls[1]
    assert '"expected": 4310.0' in calls[1] and '"status": "failed"' in calls[1]
    assert result['ok'] and candidate_is_accepted(result['variant']),result
    reloaded=store.get(result['project']['id']) if result.get('project') else store.list()[0]
    assert reloaded['variants']


def test_repair_binds_renamed_output_by_unique_existing_object_identity():
    context=replay_geometry('shape_failure_payload')
    payload=deepcopy(GEOMETRY['accepted_payload']);before=deepcopy(payload)
    merged=merge_component_repair(context,payload)['plan']
    assert merged['steps'][0]['output_ref']=='capsule_body'
    from app.cad_shared_points import resolve_shared_points
    assert merged['steps'][0]['segments']==resolve_shared_points(payload['plan'])['steps'][0]['segments']
    assert payload==before


@pytest.mark.parametrize('mutation',['unknown_identity','ambiguous_identity','protected_ref','identity_only'])
def test_renamed_output_cannot_bypass_component_identity_boundary(mutation):
    context=replay_geometry('shape_failure_payload')
    payload=deepcopy(GEOMETRY['accepted_payload'])
    step=payload['plan']['steps'][0]
    if mutation=='unknown_identity':step['semantic']['object_id']='new-object'
    elif mutation=='ambiguous_identity':
        extra=deepcopy(step);extra['output_ref']='second';extra['step_id']='second'
        payload['plan']['steps'].append(extra)
    elif mutation=='protected_ref':
        context['plan']['steps'].append({**deepcopy(step),'output_ref':step['output_ref']})
    else:context['construction_error']['details']['identity_only_repair']=True
    with pytest.raises(ValueError):merge_component_repair(context,payload)
