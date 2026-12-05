from copy import deepcopy
import json
from pathlib import Path
import pytest

from app.cad_assertion_authority import reconcile_model_bounds
from app.cad_construction_interpreter import interpret_construction_request

DATA=json.loads((Path(__file__).parent/'fixtures/recorded_model_bounds_authority.json').read_text(encoding='utf-8'))
COUNT_DATA=json.loads((Path(__file__).parent/'fixtures/recorded_model_entity_count_authority.json').read_text(encoding='utf-8'))


def count_payload():
    from app.cad_construction_interpreter import normalize_composite_path_connections_once,bind_explicit_outline_center
    payload,_=normalize_composite_path_connections_once(deepcopy(COUNT_DATA['payload']),COUNT_DATA['source'])
    return bind_explicit_outline_center(payload,COUNT_DATA['source'])[0]


def test_actual_segment_entity_confusion_reuses_source_authority_and_commits(tmp_path):
    from app.cad_assertion_authority import reconcile_model_assertions
    from app.cad_construction_interpreter import _trial_plan_without_assertions
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    payload=count_payload();before=deepcopy(payload)
    trial=_trial_plan_without_assertions(payload['plan'])
    fixed,changes=reconcile_model_assertions(payload,COUNT_DATA['source'])
    assert payload==before and fixed['plan']['steps']==payload['plan']['steps']
    change=next(c for c in changes if c['kind']=='complete_source_proof_replaces_model_entity_count')
    assert change['actual_entity_count']==1 and change['model_entity_count']==4
    assert change['source_proof']['coverage']=='complete' and change['geometry_unchanged']
    assert [a for a in fixed['plan']['assertions'] if a['kind']!='entity_count']==[
        a for a in payload['plan']['assertions'] if a['kind']!='entity_count']
    result=interpret_construction_request(COUNT_DATA['source'],lambda *_:deepcopy(COUNT_DATA['payload']),force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed'
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(COUNT_DATA['source'],result,store=store)
    variant=CreativeProjectStore(store.path).get(saved['project_id'])['variants'][0]
    assert candidate_is_accepted(variant)
    assert variant['geometries']==trial['geometries']


@pytest.mark.parametrize('mutation',['user_count','unknown_requirement','wrong_size','partial_target','valid_count','wrong_geometry'])
def test_source_authority_cannot_waive_unproved_or_user_count_requirements(mutation):
    from app.cad_assertion_authority import reconcile_model_assertions
    payload=count_payload();source=COUNT_DATA['source']
    count=next(a for a in payload['plan']['assertions'] if a['kind']=='entity_count')
    if mutation=='user_count':source+='必须输出4个独立图元。'
    elif mutation=='unknown_requirement':source+='另画一个圆。'
    elif mutation=='wrong_size':source=source.replace('总长3.83米','总长3.93米')
    elif mutation=='partial_target':count['target_ref']='missing'
    elif mutation=='valid_count':count['equals']=1
    else:payload['plan']=deepcopy(COUNT_DATA['wrong_plan']);source=COUNT_DATA['wrong_source']
    before=deepcopy(payload)
    fixed,changes=reconcile_model_assertions(payload,source)
    assert not changes and fixed==before and payload==before


def test_old_bounds_api_does_not_reconcile_entity_counts():
    payload=count_payload();before=deepcopy(payload)
    assert reconcile_model_bounds(payload,COUNT_DATA['source'])==(before,[])


def area_payload():
    from app.cad_construction_interpreter import normalize_composite_path_connections_once,bind_explicit_outline_center
    payload,_=normalize_composite_path_connections_once(deepcopy(COUNT_DATA['area_payload']),COUNT_DATA['area_source'])
    return bind_explicit_outline_center(payload,COUNT_DATA['area_source'])[0]


def test_recorded_wrong_model_area_does_not_force_correct_geometry_to_be_redrawn():
    from app.cad_assertion_authority import reconcile_model_assertions
    from app.cad_construction_interpreter import _trial_plan_without_assertions
    payload=area_payload();before=deepcopy(payload)
    trial=_trial_plan_without_assertions(payload['plan'])
    fixed,changes=reconcile_model_assertions(payload,COUNT_DATA['area_source'])
    change=next(c for c in changes if c['kind']=='complete_source_proof_replaces_model_area')
    assert change['source_proof']['coverage']=='complete' and change['geometry_unchanged']
    assert change['actual_area']!=change['model_area']
    assert fixed['plan']['steps']==payload['plan']['steps'] and payload==before
    result=interpret_construction_request(COUNT_DATA['area_source'],lambda *_:deepcopy(COUNT_DATA['area_payload']),force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed'
    assert result['trial_result']['geometries']==trial['geometries']


@pytest.mark.parametrize('mutation',['explicit_user_area','unknown_source','wrong_size','partial_target','valid_area'])
def test_model_area_is_retained_without_complete_applicable_source_proof(mutation):
    from app.cad_assertion_authority import reconcile_model_assertions
    from app.cad_construction_interpreter import _trial_plan_without_assertions
    from app.cad_construction import construction_geometry_area
    payload=area_payload();source=COUNT_DATA['area_source']
    assertion=next(a for a in payload['plan']['assertions'] if a['kind']=='area')
    payload['plan']['assertions']=[assertion]
    if mutation=='explicit_user_area':source+=f"面积必须为{assertion['area']}平方米。"
    elif mutation=='unknown_source':source+='另画一个矩形。'
    elif mutation=='wrong_size':source=source.replace('总长4.27米','总长4.37米')
    elif mutation=='partial_target':assertion['target_ref']='missing'
    else:assertion['area']=construction_geometry_area(_trial_plan_without_assertions(payload['plan'])['geometries'])/1000000
    before=deepcopy(payload)
    result,changes=reconcile_model_assertions(payload,source)
    assert result==before and not changes and payload==before


def normalized_payload():
    from app.cad_construction_interpreter import normalize_composite_path_connections_once,bind_explicit_outline_center
    payload,_=normalize_composite_path_connections_once(deepcopy(DATA['payload']),DATA['source'])
    payload,_=bind_explicit_outline_center(payload,DATA['source'])
    return payload


def test_recorded_correct_geometry_reaches_formal_commit(tmp_path):
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    before=deepcopy(DATA)
    result=interpret_construction_request(DATA['source'],lambda *_:deepcopy(DATA['payload']),force_structured_model=True)
    assert result.get('acceptance_summary',{}).get('status')=='passed',result
    proof=next(c for c in result['deterministic_repairs'] if c['kind']=='complete_source_proof_replaces_model_bounds')
    assert proof['source_proof']['coverage']=='complete' and proof['geometry_unchanged']
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(DATA['source'],result,store=store)
    assert candidate_is_accepted(store.get(saved['project_id'])['variants'][0]) and DATA==before


@pytest.mark.parametrize('mutation',['unknown_source','wrong_size','partial_target','valid_bounds','other_kind'])
def test_unproved_or_unrelated_assertions_are_retained(mutation):
    from app.cad_construction import construction_geometry_bounds
    from app.cad_construction_interpreter import _trial_plan_without_assertions
    payload=normalized_payload();source=DATA['source']
    assert reconcile_model_bounds(payload,source)[1]
    bounds=next(a for a in payload['plan']['assertions'] if a['kind']=='bounds_size')
    if mutation=='unknown_source':source+='世界外包框宽度5.7米。'
    elif mutation=='wrong_size':source=source.replace('572厘米','582厘米')
    elif mutation=='partial_target':bounds['target_ref']='missing-part'
    elif mutation=='other_kind':bounds.update(kind='entity_count',equals=8);[bounds.pop(k,None) for k in ('width','height','tolerance')]
    else:
        b=construction_geometry_bounds(_trial_plan_without_assertions(payload['plan'])['geometries'])
        bounds.update(width=(b['max_x']-b['min_x'])/1000,height=(b['max_y']-b['min_y'])/1000)
    before=deepcopy(payload)
    result,changes=reconcile_model_bounds(payload,source)
    assert result==before and not changes and payload==before


def test_authority_step_does_not_change_geometry_or_other_assertions():
    payload=normalized_payload()
    result,changes=reconcile_model_bounds(payload,DATA['source'])
    assert changes and result['plan']['steps']==payload['plan']['steps']
    assert [a for a in payload['plan']['assertions'] if a['kind']!='bounds_size']==result['plan']['assertions']
    again,changes=reconcile_model_bounds(result,DATA['source'])
    assert again==result and not changes
