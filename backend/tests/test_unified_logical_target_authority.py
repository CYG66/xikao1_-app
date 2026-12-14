import pytest
from app.cad_edit_interpreter import parse_structured_cad_interpretation
from app.cad_target_resolver import resolve_cad_target
from tests.test_unified_edit_authority import step
from tests.test_unified_cad_entry import setup
from tests.test_unified_edit_authority import base,envelope
from unittest.mock import patch
import json


def objects(xs):
    geometries=[{'id':i,'type':'circle','template_instance':i,'center':{'x':x,'y':0},'radius':100} for i,x in enumerate(xs,1)]
    logical=[{'object_id':f'o{i}','object_type':'room','confirmed':True,'label':f'Room {i}',
        'geometry_refs':[i],'bounds':{'min_x':x-100,'max_x':x+100,'min_y':-100,'max_y':100}} for i,x in enumerate(xs,1)]
    return geometries,logical


@pytest.mark.parametrize('position,xs,ok,ids',[
    ('left',[0,3000,6000],True,[1]),('middle',[0,3000,6000],True,[2]),
    ('middle',[0,3000],False,[]),('left',[0,0],False,[])])
def test_reviewed_spatial_language_uses_real_logical_objects(position,xs,ok,ids):
    scene,logical=objects(xs)
    source='Move the relevant room upwards by half a metre.'
    payload=step('translate',{'dx_mm':0,'dy_mm':500,'coordinate_frame':'drawing'},source)
    payload['target']={'scope':'logical_object','position':position,'object_type':'room'}
    result=parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,
        target_geometries=scene,logical_objects=logical)
    if not ok:assert result is None
    else:
        edit,intent=result
        assert intent['confidence']>=.75
        observed=intent['grounding']['checks'][0]['observed']
        assert observed['geometry_ids']==ids
        assert edit['logical_object_selector']['position']==position


def test_model_review_does_not_make_even_middle_unique():
    scene,_=objects([0,3000])
    result=resolve_cad_target({'position':'middle'},scene)
    assert result['status']!='resolved'


def test_stale_logical_geometry_membership_is_not_executable():
    scene,logical=objects([0]);logical[0]['geometry_refs']=[999]
    source='Move the room upwards by half a metre'
    payload=step('translate',{'dx_mm':0,'dy_mm':500},source)
    payload['target']={'scope':'logical_object','position':'left','object_type':'room'}
    assert parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,
        target_geometries=scene,logical_objects=logical) is None


def test_unified_logical_target_reaches_existing_writer_without_canvas(setup,monkeypatch):
    service,store,project,parent,route=base(setup)
    route.pop('drawing_selection')
    source='Move the leftmost object upwards by half a metre, preserving its size.'
    payload=envelope(source,[step('translate',{'dx_mm':0,'dy_mm':500,'coordinate_frame':'drawing'},source)])
    payload['edit']['target']={'scope':'logical_object','position':'left','count':1}
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    child=store.get(project['id'])['variants'][-1]
    assert child['id']!=parent['id']
    assert child['geometries'][0]['center']['y']==500
    assert child['geometries'][0]['radius']==parent['geometries'][0]['radius']


def test_reviewed_logical_chain_reuses_target_and_persists_only_final_child(setup,monkeypatch):
    service,store,project,parent,route=base(setup)
    route.pop('drawing_selection')
    source='Move the leftmost object upwards by half a metre, then double its size about its centre.'
    steps=[step('translate',{'dx_mm':0,'dy_mm':500,'coordinate_frame':'drawing'},source),
           step('scale',{'factor':2,'pivot':'instance_center'},source)]
    for item in steps:
        item['target']={'scope':'logical_object','position':'left','count':1}
    payload=envelope(source,steps)
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'] and not result.get('clarification_required'),result
    variants=store.get(project['id'])['variants']
    assert len(variants)==2
    assert variants[0]['geometries']==parent['geometries']
    circle=variants[-1]['geometries'][0]
    assert circle['center']['x']==0
    assert circle['center']['y']==500
    assert circle['radius']==2000
    assert len(result['chain_replay'])==2


def test_logical_binding_preserves_identity_in_existing_contract_adapter():
    from app.cad_target_resolver import bind_resolved_target
    edit={'instance':9,'logical_object_selector':{'position':'left'}}
    bind_resolved_target(edit,{'status':'resolved','scope':'logical_object',
        'object_ids':['o1'],'geometry_ids':[1,2]})
    assert edit=={'logical_object_id':'o1','geometry_ids':[1,2]}


def test_logical_chain_keeps_shared_boundary_clarification_and_saves_nothing(setup):
    from copy import deepcopy
    service,store,project,parent,route=base(setup)
    route.pop('drawing_selection')
    parent=deepcopy(parent)
    object_id=parent['logical_objects'][0]['object_id']
    parent['topology']={'shared_geometries':[{'geometry_id':1,'object_ids':[object_id,'neighbour']}]}
    route.update(decision_source='incremental_cad_edit_chain',edit_chain=[
        {'operation':'translate','logical_object_selector':{'position':'left','count':1},
         'dx_mm':0,'dy_mm':500},
        {'operation':'scale','logical_object_selector':{'position':'left','count':1},'factor':2}])
    with patch.object(service,'_activate_preview_variant_for_edit',return_value=(project,parent,None)):
        result=service._apply_incremental_candidate_chain('Move and enlarge the left object',route)
    assert result['clarification_required']
    assert result['topology_conflict']['reason']=='shared_topology_conflict'
    assert len(store.get(project['id'])['variants'])==1
