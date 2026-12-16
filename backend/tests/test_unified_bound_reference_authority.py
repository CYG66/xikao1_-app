import json
from copy import deepcopy
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup
from tests.test_unified_edit_authority import base,envelope,step
from app.cad_edit_interpreter import parse_structured_cad_interpretation


def test_rectangle_copy_is_available_for_reviewed_followup_after_reload(setup, monkeypatch):
    from tests.test_unified_cad_entry import creation
    from app.cad_candidate_state import candidate_is_accepted
    from app.creative_projects import CreativeProjectStore
    service, store = setup
    text = '画一个矩形，左下角(0,0)，宽5米高3米，坐标单位米'
    plan = creation(text)
    plan['construction']['plan']['steps'] = [dict(op='add_rectangle', step_id='rect',
        output_ref='rect', origin={'x': 0, 'y': 0}, width=5, height=3, semantic={'label':'矩形'})]
    with patch.object(service, '_structured_review_text', return_value=json.dumps(plan)):
        created = service.chat(text, [], mode='advanced')
    assert created['ok'], created
    project = store.get(created['project_id'])
    parent = project['variants'][-1]
    assert candidate_is_accepted(parent), parent['acceptance_summary']
    route = dict(name='drawing_design', operation='modify', selected_project_id=project['id'],
                 selected_variant_id=parent['id'], drawing_selection=dict(scope='logical_object',
                 project_id=project['id'], variant_id=parent['id'],
                 object_id=parent['logical_objects'][0]['object_id'],
                 geometry_ids=[g['id'] for g in parent['geometries']]))
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW', '1')
    def run(source, edit):
        with patch.object(service, '_structured_review_text', side_effect=[
                json.dumps(envelope(source, [edit])), json.dumps({
                    'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
            result = service.chat(source, [], mode='advanced', route=dict(route))
        assert result['ok'] and not result.get('clarification_required'), result
        child = store.get(project['id'])['variants'][-1]
        assert candidate_is_accepted(child)
        return child
    source = 'Copy the selected rectangle six metres east.'
    child = run(source, step('duplicate', dict(direction='right', distance_mm=6000, placement='offset'), source))
    route.pop('drawing_selection')
    route['selected_variant_id'] = child['id']
    fresh = CreativeProjectStore(store.path)
    with patch('app.agent_service.get_creative_project_store', return_value=fresh):
        store = fresh
        scene = service._cad_planning_scene(route)
        assert scene['recent_copy']['geometry_ids'] == [child['geometries'][-1]['id']]
        source = 'Shift only that duplicate north by a metre.'
        move = step('translate', dict(dx_mm=0, dy_mm=1000, coordinate_frame='drawing'), source)
        move['target'] = dict(scope='reference', reference='recent_copy')
        final = run(source, move)
    assert len(final['geometries']) == 2
    assert final['geometries'][0] == parent['geometries'][0]
    expected = deepcopy(child['geometries'][1])
    for vertex in expected['vertices']:
        vertex['y'] += 1000
    assert final['geometries'][1] == expected


def copied_base(setup,monkeypatch):
    service,store,project,parent,route=base(setup)
    route['drawing_selection'].update(scope='logical_object',object_id=parent['logical_objects'][0]['object_id'])
    monkeypatch.setenv('XLINE_CAD_SEMANTIC_ENTRY','current')
    route.update(decision_source='incremental_cad_edit',resolved_edit={
        'operation':'duplicate','direction':'上','distance_mm':3000,'placement':'offset'})
    copied=service.chat('复制选中的圆到上方3米',[],mode='advanced',route=route)
    assert copied['ok'],copied
    child=store.get(project['id'])['variants'][-1]
    assert len(child['geometries'])==2
    monkeypatch.setenv('XLINE_CAD_SEMANTIC_ENTRY','unified')
    route={'name':'drawing_design','operation':'modify','selected_project_id':project['id'],'selected_variant_id':child['id']}
    return service,store,project,parent,child,route


def test_copy_reference_is_interpreted_by_model_and_bound_from_real_history(setup,monkeypatch):
    service,store,project,parent,copied,route=copied_base(setup,monkeypatch)
    source='Take the duplicate from the previous operation and set its radius to half a metre without moving its centre.'
    payload=envelope(source,[step('resize',{'dimension':'radius','value_mm':500,'resize_anchor':'center'},source)])
    payload['edit']['target']={'scope':'reference','reference':'recent_copy'}
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    final=store.get(project['id'])['variants'][-1]
    original_id=parent['geometries'][0]['id']
    for g in final['geometries']:
        before=next(x for x in copied['geometries'] if x['id']==g['id'])
        assert g['center']==before['center']
        if g['id']==original_id:assert g==before
        else:assert g['radius']==500


def test_recent_copy_chain_preserves_original_and_copy_identity_after_reload(setup,monkeypatch):
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    service,store,project,parent,copied,route=copied_base(setup,monkeypatch)
    source='只把刚才的副本半径改为500毫米，圆心不变，然后把副本往右平移200毫米。'
    steps=[step('resize',dict(dimension='radius',value_mm=500,resize_anchor='center'),source),
           step('translate',dict(dx_mm=200,dy_mm=0,coordinate_frame='drawing'),source)]
    for item in steps:item['target']={'scope':'reference','reference':'recent_copy'}
    payload=envelope(source,steps)
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'] and not result.get('clarification_required'),result
    if result.get('pending_action'):result=service.confirm(next(iter(service.pending)),True)
    versions=CreativeProjectStore(store.path).get(project['id'])['variants']
    assert len(versions)==3 and versions[-1]['parent_variant_id']==copied['id'],result
    assert candidate_is_accepted(versions[-1])
    assert versions[-2]['geometries']==copied['geometries']
    original=parent['geometries'][0]['id']
    expected=deepcopy(copied['geometries'])
    duplicate=next(g for g in expected if g['id']!=original)
    duplicate['radius']=500
    duplicate['center']['x']+=200
    assert versions[-1]['geometries']==expected


@pytest.mark.parametrize('reference',['recent_copy','active'])
def test_unavailable_reference_is_not_replaced_with_similar_geometry(reference):
    source='Change its radius to half a metre'
    payload=step('resize',{'dimension':'radius','value_mm':500},source)
    payload['target']={'scope':'reference','reference':reference}
    scene=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':1000}]
    assert parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,
        target_geometries=scene,reference_targets={}) is None


def test_explicit_selection_conflicting_with_reference_is_rejected():
    source='Change the duplicate radius to half a metre'
    payload=step('resize',{'dimension':'radius','value_mm':500},source)
    payload['target']={'scope':'reference','reference':'recent_copy'}
    scene=[{'id':i,'type':'circle','center':{'x':i*3000,'y':0},'radius':1000} for i in (1,2)]
    assert parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,target_geometries=scene,
        canvas_target={'geometry_ids':[1],'target_resolution':{'status':'resolved','reason':'canvas_selection','geometry_ids':[1]}},
        reference_targets={'recent_copy':{'status':'resolved','scope':'geometry','geometry_ids':[2]}}) is None


@pytest.mark.parametrize('scope',['geometry','logical_object'])
@pytest.mark.parametrize('stale',[False,True])
def test_active_reference_requires_exact_project_and_version(setup,monkeypatch,stale,scope):
    service,store,project,parent,route=base(setup)
    route.pop('drawing_selection')
    route['object_memory']={'active_cad_context':{'project_id':project['id'],
        'variant_id':'stale' if stale else parent['id'],
        'active_target':{'scope':scope,'ids':([1] if scope=='geometry' else [parent['logical_objects'][0]['object_id']])}}}
    source='Move the object we were working on upwards by half a metre.'
    payload=envelope(source,[step('translate',{'dx_mm':0,'dy_mm':500,'coordinate_frame':'drawing'},source)])
    payload['edit']['target']={'scope':'reference','reference':'active'}
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    if stale:
        assert not result['ok']
        assert len(store.get(project['id'])['variants'])==1
    else:
        assert result['ok'],result
        assert store.get(project['id'])['variants'][-1]['geometries'][0]['center']['y']==500


@pytest.mark.parametrize('invalid',['missing_object','stale_member','wrong_membership'])
def test_logical_reference_requires_actual_identity_and_complete_members(invalid):
    source='Move that object upwards by half a metre'
    payload=step('translate',{'dx_mm':0,'dy_mm':500},source)
    payload['target']={'scope':'reference','reference':'active'}
    scene=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':1000}]
    objects=[{'object_id':'o1','geometry_refs':[1]}]
    reference={'status':'resolved','scope':'logical_object','object_ids':['o1'],'geometry_ids':[1]}
    if invalid=='missing_object':reference['object_ids']=['other']
    elif invalid=='stale_member':objects[0]['geometry_refs']=[999]
    else:reference['geometry_ids']=[999]
    assert parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,
        target_geometries=scene,logical_objects=objects,reference_targets={'active':reference}) is None


def test_active_logical_reference_chain_preserves_object_scope(setup,monkeypatch):
    service,store,project,parent,route=base(setup)
    route.pop('drawing_selection')
    object_id=parent['logical_objects'][0]['object_id']
    route['object_memory']={'active_cad_context':{'project_id':project['id'],'variant_id':parent['id'],
        'active_target':{'scope':'logical_object','ids':[object_id]}}}
    source='Move the object we were working on upwards by half a metre, then double its size about its centre.'
    steps=[step('translate',{'dx_mm':0,'dy_mm':500,'coordinate_frame':'drawing'},source),
           step('scale',{'factor':2,'pivot':'instance_center'},source)]
    for item in steps:item['target']={'scope':'reference','reference':'active'}
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(envelope(source,steps)),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'] and not result.get('clarification_required'),result
    child=store.get(project['id'])['variants'][-1]
    assert child['geometries'][0]['center']['y']==500
    assert child['geometries'][0]['radius']==2000
    assert result['cad_edit_contract']['target']['scope']=='logical_object'


def test_active_logical_group_rebinds_all_members_without_spatial_reselection():
    from app.cad_target_resolver import resolve_cad_target
    scene=[{'id':i,'type':'circle','center':{'x':i*1000,'y':0},'radius':100} for i in (1,2,3)]
    objects=[{'object_id':f'o{i}','geometry_refs':[i]} for i in (1,2,3)]
    binding=resolve_cad_target({'logical_object_ids':['o1','o3']},scene,logical_objects=objects)
    assert binding['geometry_ids']==[1,3]
    source='Move those same objects upwards by half a metre'
    payload=step('translate',{'dx_mm':0,'dy_mm':500},source)
    payload['target']={'scope':'reference','reference':'active'}
    edit,intent=parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,
        target_geometries=scene,logical_objects=objects,reference_targets={'active':binding})
    assert edit['logical_object_ids']==['o1','o3']
    assert edit['geometry_ids']==[1,3]
    assert intent['grounding']['reference_binding']['scope']=='logical_object'


@pytest.mark.parametrize('chain',[False,True])
def test_active_logical_reference_retains_shared_topology_check(setup,monkeypatch,chain):
    service,store,project,parent,route=base(setup)
    route.pop('drawing_selection')
    object_id=parent['logical_objects'][0]['object_id']
    route['object_memory']={'active_cad_context':{'project_id':project['id'],'variant_id':parent['id'],
        'active_target':{'scope':'logical_object','ids':[object_id]}}}
    parent=deepcopy(parent)
    parent['topology']={'shared_geometries':[{'geometry_id':1,'object_ids':[object_id,'neighbour']}]}
    source='Move that object upwards by half a metre'+(', then double its size.' if chain else '.')
    steps=[step('translate',{'dx_mm':0,'dy_mm':500,'coordinate_frame':'drawing'},source)]
    if chain:steps.append(step('scale',{'factor':2,'pivot':'instance_center'},source))
    for item in steps:item['target']={'scope':'reference','reference':'active'}
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_activate_preview_variant_for_edit',return_value=(project,parent,None)),patch.object(
            service,'_structured_review_text',side_effect=[json.dumps(envelope(source,steps)),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['clarification_required'],result
    assert result['topology_conflict']['reason']=='shared_topology_conflict'
    assert len(store.get(project['id'])['variants'])==1
