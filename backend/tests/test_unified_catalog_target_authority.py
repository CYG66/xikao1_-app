import json
from copy import deepcopy
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup
from tests.test_unified_edit_authority import base,envelope,step
from app.cad_edit_interpreter import parse_structured_cad_interpretation


def scene():
    return [{'id':i,'type':'circle','template_instance':i,'semantic':'中心圆',
             'center':{'x':i*3000,'y':0},'radius':100,'layer_id':7 if i<3 else 9,
             'path_semantic':'DRAW' if i<3 else 'TRAVEL','role':'printing' if i<3 else 'reference'}
            for i in (1,2,3)]


@pytest.mark.parametrize('target,ids',[
    ({'scope':'semantic','semantic':'center_circle','instance_ids':[2]},[2]),
    ({'scope':'semantic','semantic':'center_circle','instance_ids':[1,2]},[1,2]),
    ({'scope':'attribute','attribute':'layer_id','value':7,'count':2},[1,2]),
    ({'scope':'attribute','attribute':'layer_id','value':7,'instance_ids':[2],'count':1},[2]),
    ({'scope':'attribute','attribute':'path_semantic','value':'DRAW','count':2},[1,2]),
    ({'scope':'attribute','attribute':'geometry_type','value':'circle','count':3},[1,2,3])])
def test_reviewed_catalog_selection_reuses_existing_membership(target,ids):
    source='Shift the specified features upwards by half a metre, leaving everything else untouched.'
    payload=step('translate',{'dx_mm':0,'dy_mm':500},source);payload['target']=target
    edit,intent=parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,target_geometries=scene())
    assert edit['geometry_ids']==ids
    assert 'selector' not in edit
    assert intent['grounding']['authority']=='unified_model_semantic_review'
    assert parse_structured_cad_interpretation(payload,source,
        target_geometries=scene()) is None


@pytest.mark.parametrize('invalid',['missing','ambiguous','wrong_count','canvas_conflict','missing_attribute_instance'])
def test_review_does_not_invent_catalog_members(invalid):
    geometries=scene();source='Shift the specified feature upwards by half a metre.'
    payload=step('translate',{'dx_mm':0,'dy_mm':500},source)
    payload['target']={'scope':'semantic','semantic':'center_circle','instance_ids':[2]}
    canvas=None
    if invalid=='missing':payload['target']['instance_ids']=[99]
    elif invalid=='ambiguous':
        extra=deepcopy(geometries[1]);extra['id']=4;geometries.append(extra)
    elif invalid=='wrong_count':payload['target']={'scope':'attribute','attribute':'layer_id','value':7,'count':1}
    elif invalid=='missing_attribute_instance':payload['target']={'scope':'attribute','attribute':'layer_id','value':7,'instance_ids':[99],'count':1}
    else:canvas={'geometry_ids':[1],'target_resolution':{'status':'resolved','reason':'canvas_selection','geometry_ids':[1]}}
    assert parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,
        target_geometries=geometries,canvas_target=canvas) is None


def test_reviewed_path_role_selection_reaches_existing_writer(setup,monkeypatch):
    service,store,project,parent,route=base(setup)
    route.pop('drawing_selection')
    source='Move the printable boundary upwards by half a metre without changing its size.'
    payload=envelope(source,[step('translate',{'dx_mm':0,'dy_mm':500,'coordinate_frame':'drawing'},source)])
    payload['edit']['target']={'scope':'attribute','attribute':'path_semantic','value':'DRAW','count':1}
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'] and not result.get('clarification_required'),result
    child=store.get(project['id'])['variants'][-1]
    assert child['id']!=parent['id']
    assert child['geometries'][0]['center']['y']==500
    assert child['geometries'][0]['radius']==parent['geometries'][0]['radius']


def test_scene_catalog_distinguishes_total_members_from_prompt_limit(setup):
    service,store,project,parent,route=base(setup)
    route.pop('drawing_selection')
    project=deepcopy(project);parent=project['variants'][-1]
    template=parent['geometries'][0]
    parent['geometries']=[{**deepcopy(template),'id':i} for i in range(1,152)]
    with patch.object(store,'get',return_value=project):
        context=service._cad_planning_scene(route)
    assert context['semantic_catalog']['total_count']==151
    assert len(context['semantic_catalog']['elements'])==50
    assert context['semantic_catalog']['truncated'] is True
