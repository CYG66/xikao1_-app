import json
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup
from tests.test_unified_edit_authority import base,envelope,step
from app.cad_edit_interpreter import parse_structured_cad_interpretation


def test_reviewed_unique_attribute_uses_real_scene_not_language_aliases(setup,monkeypatch):
    service,store,project,parent,route=base(setup,center_x=2)
    route.pop('drawing_selection')
    source='把那条闭合的圆形边界的半径改成半米，圆心原地不动'
    payload=envelope(source,[step('resize',{'dimension':'radius','value_mm':500,'resize_anchor':'center'},source)])
    payload['edit']['target']={'scope':'attribute','attribute':'geometry_type','value':'circle'}
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    child=store.get(project['id'])['variants'][-1]
    assert child['geometries'][0]['radius']==500
    assert child['geometries'][0]['center']==parent['geometries'][0]['center']
    assert result['cad_edit_contract']['intent_grounding']['authority']=='unified_model_semantic_review'


@pytest.mark.parametrize('target,geometry',[({'scope':'instance','instance_ids':[999]},
    [{'id':1,'type':'circle','template_instance':1,'center':{'x':0,'y':0},'radius':1000}]),
    ({'scope':'attribute','attribute':'geometry_type','value':'circle'},[
        {'id':1,'type':'circle','center':{'x':0,'y':0},'radius':1000},
        {'id':2,'type':'circle','center':{'x':3000,'y':0},'radius':1000}])])
def test_review_cannot_authorize_missing_or_nonunique_scene_target(target,geometry):
    payload=step('resize',{'dimension':'radius','value_mm':500},'改成半米')
    payload['target']=target
    assert parse_structured_cad_interpretation(payload,'改成半米',semantic_reviewed=True,target_geometries=geometry) is None


def test_reviewed_plural_attribute_requires_count_without_legacy_reinterpretation():
    source='把所有圆的半径修改为500毫米'
    payload=step('resize',{'dimension':'radius','value_mm':500},source)
    payload['target']={'scope':'attribute','attribute':'geometry_type','value':'circle'}
    geometries=[{'id':i,'type':'circle','center':{'x':i*3000,'y':0},'radius':1000} for i in (1,2)]
    result=parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,target_geometries=geometries)
    assert result is None
    payload['target']['count']=2
    edit,intent=parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,target_geometries=geometries)
    assert edit['geometry_ids']==[1,2]
    assert intent['grounding']['authority']=='unified_model_semantic_review'


@pytest.mark.parametrize('scope', ['instance', 'reference'])
@pytest.mark.parametrize('picked', [[2, 1], [1], [3]])
def test_reviewed_instance_and_active_reference_share_canvas_membership(scope, picked):
    source = 'Move that group east by a metre'
    payload = step('translate', {'dx_mm': 1000, 'dy_mm': 0}, source)
    payload['target'] = ({'scope': 'instance', 'instance_ids': [4]} if scope == 'instance'
                         else {'scope': 'reference', 'reference': 'active'})
    scene = [{'id': i, 'type': 'circle', 'template_instance': group,
              'center': {'x': i*500, 'y': 0}, 'radius': 100}
             for i, group in [(1, 4), (2, 4), (3, 8)]]
    canvas = {'geometry_ids': picked, 'target_resolution': {
        'status': 'resolved', 'reason': 'canvas_selection', 'geometry_ids': picked}}
    parsed = parse_structured_cad_interpretation(payload, source, semantic_reviewed=True,
        target_geometries=scene, canvas_target=canvas,
        reference_targets={'active': {'status': 'resolved', 'scope': 'instance', 'instance_ids': [4]}})
    if set(picked) != {1, 2}:
        assert parsed is None
    else:
        edit, intent = parsed
        assert edit['geometry_ids'] == picked and not edit.get('instance')
        assert intent['grounding']['verified']


def test_reviewed_instance_count_cannot_disagree_with_bound_instances():
    source = 'Move both groups east'
    payload = step('translate', {'dx_mm': 1000, 'dy_mm': 0}, source)
    payload['target'] = {'scope': 'instance', 'instance_ids': [4], 'count': 2}
    assert parse_structured_cad_interpretation(payload, source, semantic_reviewed=True,
        target_geometries=[{'id': 1, 'template_instance': 4}]) is None
