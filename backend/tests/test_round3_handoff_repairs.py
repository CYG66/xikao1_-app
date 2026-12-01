import json
from pathlib import Path
from copy import deepcopy
import pytest
from app.cad_counterfactual_guard import validate_counterfactual_followup
from app.cad_assertion_authority import reconcile_model_endpoint_constraints


@pytest.mark.parametrize('mutation',[None,'same_target','unresolved','project','missing_metric'])
def test_corner_is_not_inherited_into_explicit_radius_of_another_object(mutation):
    before={'schema':'cad.edit.v2','operation':'resize','project_id':'p','target':{'scope':'logical_object','object_ids':['rect'],'geometry_ids':[3]},'parameters':{'dimension':'宽度','value_mm':1810,'resize_anchor':'upper_right'}}
    after={'schema':'cad.edit.v2','operation':'resize','project_id':'p','target':{'scope':'logical_object','object_ids':['circle'],'geometry_ids':[2]},'parameters':{'dimension':'半径','value_mm':470}}
    resolution={'status':'resolved','label':'右圆','object_ids':['circle'],'geometry_ids':[2]}
    source='将右圆的半径改为470毫米，其他图形保持不变。'
    if mutation=='same_target':after['target']=deepcopy(before['target'])
    if mutation=='unresolved':resolution['status']='needs_clarification'
    if mutation=='project':after['project_id']='q'
    if mutation=='missing_metric':source='将右圆改为470毫米。'
    result=validate_counterfactual_followup(before,after,source,target_resolution=resolution)
    assert result['verified']==(mutation is None)


FIXTURE=json.loads((Path(__file__).parent/'fixtures/recorded_closed_rectangle_endpoint_constraint.json').read_text(encoding='utf-8'))


def test_recorded_model_constraint_replaced_by_complete_measured_relation_and_committed(tmp_path):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    original=deepcopy(FIXTURE['payload'])
    corrected,repairs=reconcile_model_endpoint_constraints(original,FIXTURE['source'])
    assert original==FIXTURE['payload']
    assert corrected['plan']['steps']==original['plan']['steps']
    assert not corrected['plan']['constraints'] and len(repairs)==1
    result=interpret_construction_request(FIXTURE['source'],lambda *_:deepcopy(original),force_structured_model=True)
    assert result['status']=='ready' and result['acceptance_summary']['status']=='passed',result
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(FIXTURE['source'],result,store=store)
    assert candidate_is_accepted(CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])['variants'][0])


@pytest.mark.parametrize('mutation',['gap','unknown_source','unknown_reference'])
def test_inapplicable_constraint_is_not_waived_without_complete_matched_source(mutation):
    payload=deepcopy(FIXTURE['payload']);source=FIXTURE['source']
    if mutation=='gap':payload['plan']['steps'][1]['start']['y']+=10
    if mutation=='unknown_source':source+='图案必须关于y轴对称。'
    if mutation=='unknown_reference':payload['plan']['constraints'][0]['reference_ref']='missing'
    corrected,repairs=reconcile_model_endpoint_constraints(payload,source)
    assert corrected==payload and not repairs
