"""Recorded production failures exercise measurement, feedback and save gates."""
from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.cad_construction_interpreter import interpret_construction_request
from app.cad_generation_recovery import (
    bounded_repair_available, measured_repair_checks, repair_preservation_state,
    recovery_record,
)

FIXTURES=Path(__file__).parent/'fixtures'
RECORDED=json.loads((FIXTURES/'recorded_heart_repair_20261201.json').read_text(encoding='utf-8'))


def interpret(plan, source=None):
    source=source or RECORDED['source']
    result=interpret_construction_request(source,lambda *_:{
        'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,
        'evidence_text':[source],'plan':deepcopy(plan)},force_structured_model=True)
    result['provider_attempted']=True
    return result


@pytest.fixture(scope='module')
def replayed():
    return [interpret(plan) for plan in RECORDED['plans']]


def test_measurements_do_not_disappear_behind_the_first_failure(replayed):
    states=[measured_repair_checks(r) for r in replayed]
    assert states[0]['heart.center_notch']=='passed'
    assert states[0]['heart.sampled_sharp_turn_screen']=='failed'
    assert states[1]['heart.center_notch']=='failed'
    assert states[1]['heart.sampled_sharp_turn_screen']=='passed'
    assert states[2]['heart.lower_tip']=='failed'
    assert states[2]['heart.sampled_sharp_turn_screen']=='failed'
    for state in states:
        assert state['heart.left_right_symmetry']=='passed'
        assert state['heart.simple_closed_outline']=='passed'
    assert all(r['status']=='invalid' for r in replayed)


def test_repairs_retain_union_of_measured_requirements_and_record_regressions(replayed):
    before=deepcopy(replayed)
    state=repair_preservation_state(replayed[:2])
    assert state['regressed_requirements']==['heart.center_notch']
    assert 'heart.center_notch' in state['preserve_requirements']
    assert 'heart.sampled_sharp_turn_screen' in state['preserve_requirements']
    assert bounded_repair_available(replayed[:2])
    record=recovery_record(RECORDED['source'],replayed,max_repairs=2)
    final=record['attempts'][-1]['requirement_preservation']
    assert set(final['regressed_requirements'])=={
        'heart.center_notch','heart.lower_tip','heart.sampled_sharp_turn_screen'}
    assert record['repair_count']==2
    assert replayed==before


def test_different_error_text_and_worse_features_are_not_progress(replayed):
    worse=deepcopy(replayed[2])
    worse['plan']['steps'][0]['step_id']='different-plan'
    assert not bounded_repair_available([replayed[1],worse])


def test_unmeasured_features_are_not_invented_or_treated_as_passed(replayed):
    unknown={'status':'invalid','confidence':1,'plan':{'assertions':[{'kind':'closed'}]}}
    assert measured_repair_checks(unknown)=={}
    state=repair_preservation_state([replayed[0],unknown])
    assert 'heart.center_notch' in state['unverified_requirements']
    assert state['measured_current']=={}
    assert state['geometry_coordinates_locked'] is False


def test_smoothness_screen_is_not_mislabelled_as_an_analytic_c1_proof(replayed):
    details=replayed[0]['construction_error']['details']
    screen=details['measurements']['smoothness_definition']
    assert screen['maximum_allowed_degrees']==60
    assert screen['proves_analytic_c1'] is False
    assert details['maximum_sample_turn_degrees']>170
    # An ordinary pointed heart and a smooth heart are different contracts.
    result=interpret(RECORDED['plans'][0],RECORDED['source'].replace('平滑',''))
    assert result['status']=='ready',result.get('construction_error')


@pytest.mark.parametrize('final_valid',[False,True])
def test_production_repair_feedback_and_formal_save_require_full_reverification(tmp_path,replayed,final_valid):
    from app.agent_service import RobotAgentService
    from app.creative_projects import CreativeProjectStore
    source=RECORDED['source']
    store=CreativeProjectStore(tmp_path/'projects.json')
    project=store.create('heart',source,requirements={
        'shape':'generic_2d_cad','dimensions':{'width_m':4,'height_m':4}},missing_parameters=[])
    service=RobotAgentService(restore_pending_actions=False)
    results=deepcopy(replayed)
    if final_valid:
        good=json.loads((FIXTURES/'smooth_heart_reference_profile.json').read_text(encoding='utf-8'))
        results[-1]=interpret(good['plan'])
        assert results[-1]['status']=='ready'
    calls=[]
    def model(text,**kwargs):
        calls.append(text)
        if len(calls)==3:
            assert 'regressed_requirements' in text
            assert 'heart.center_notch' in text and 'heart.sampled_sharp_turn_screen' in text
            assert '旧坐标锁' in text
        return deepcopy(results[len(calls)-1])
    with patch('app.agent_service.get_creative_project_store',return_value=store),patch.object(
            service,'_interpret_cad_construction_plan',side_effect=model):
        result=service._formal_cad_construction(source,{
            'name':'drawing_design','operation':'create','stage':'candidate_generation',
            'selected_project_id':project['id']},mode='advanced')
    assert len(calls)==3
    assert result['ok'] is final_valid
    saved=CreativeProjectStore(tmp_path/'projects.json').get(project['id'])['variants']
    assert bool(saved) is final_valid
    recovery=(saved[0]['construction_record']['recovery'] if final_valid else
              result['construction_interpretation']['recovery'])
    records=recovery['attempts']
    assert 'heart.center_notch' in records[1]['requirement_preservation']['regressed_requirements']
    if final_valid:
        assert saved[0]['acceptance_summary']['status']=='passed'
        final=records[-1]['requirement_preservation']
        assert recovery['final_reverification']==final
        assert not final['regressed_requirements'] and not final['unverified_requirements']
        assert all(v=='passed' for v in final['measured_current'].values())


@pytest.mark.parametrize('prior',['passed','failed'])
@pytest.mark.parametrize('alternative',[False,True])
def test_missing_remeasurement_blocks_delivery_even_with_complete_independent_audit(prior,alternative):
    from app.cad_generation_recovery import finalize_recovery
    from app.cad_independent_acceptance import run,audit_coverage,adjudicate
    from tests.test_independent_acceptance_agent import data,ready_trial,complete_audit
    ledger,gs,plan=data()
    check={'check_id':'layout.fixed_origin','status':prior,'authority':'backend_measured_geometry'}
    before={'status':'invalid','construction_error':{'details':{'requirement_checks':[check]}}}
    for restored in (False,True):
        result=ready_trial(gs)
        result['acceptance_summary']={'status':'passed','review_required':False}
        if restored:
            result['source_acceptance']={'semantic_acceptance':{'checks':[
                {'requirement_checks':[dict(check,status='passed')]}]}}
        if alternative:result['alternative_selection']={'candidate_id':'other'}
        attempts=[before] if alternative else [before,deepcopy(result)]
        finalize_recovery(ledger['sources'][0]['text'],attempts,result)
        assert result['recovery']['repair_count']==int(not alternative)
        assert result['acceptance_summary']['review_required'] is not restored
        report=audit_coverage(run(ledger,gs,lambda _:plan),ledger,lambda _:complete_audit(),geometries=gs)
        assert adjudicate(result,report) is restored
        if not restored:
            assert result['acceptance_summary']['unresolved_repair_checks']==['layout.fixed_origin']


def test_preservation_protocol_is_not_tied_to_shape_names_or_model_assertions():
    def observation(status):
        return {'construction_error':{'details':{'requirement_checks':[
            {'check_id':'layout.concentric_centers','status':status,
             'authority':'backend_measured_geometry'}]}}}
    state=repair_preservation_state([observation('passed'),observation('failed')])
    assert state['regressed_requirements']==['layout.concentric_centers']
    fake=observation('passed')
    fake['construction_error']['details']['requirement_checks'][0]['authority']='model'
    assert measured_repair_checks(fake)=={}
