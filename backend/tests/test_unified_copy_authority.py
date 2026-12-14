import json
from copy import deepcopy
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup
from tests.test_unified_edit_authority import base,envelope,step
from app.cad_edit_interpreter import parse_structured_cad_interpretation
from app.cad_candidate_state import candidate_is_accepted


def copy_plan(source):
    payload=envelope(source,[
        step('duplicate',{'direction':'right','distance_mm':3000,'placement':'offset'},source),
        step('resize',{'dimension':'radius','value_mm':500,'resize_anchor':'center'},source),
        step('translate',{'dx_mm':0,'dy_mm':100},source)])
    ledger=payload['source_obligations']
    ledger['objects'].append({'object_ref':'copy','source_text':source,'description':'本次副本'})
    for i in (1,2):
        payload['edit_chain'][i]['target']={'scope':'reference','reference':'recent_copy'}
        ledger['obligations'][i]['object_refs']=['copy']
    return payload


@pytest.mark.parametrize('logical,confirm',[(False,False),(True,False),(True,True)])
def test_copy_chain_reloads_new_identity_and_protects_parent(setup,logical,confirm):
    from app.creative_projects import CreativeProjectStore
    from app.cad_target_resolver import resolve_created_target
    from app.cad_edit_chain import replay_cad_edit_chain
    service,store,project,parent,route=base(setup)
    if logical:
        route['drawing_selection'].update(scope='logical_object',object_id=parent['logical_objects'][0]['object_id'])
    source='Duplicate the selected circle three metres right, set only the new copy radius to 500 mm and move it 100 mm up.'
    if confirm:
        source=source.replace('move it 100 mm up','scale it threefold about its own center')
    payload=copy_plan(source)
    if confirm:
        payload['edit_chain'][2].update(operation='scale',parameters={'factor':3,'pivot':'instance_center'})
        payload['source_obligations']['obligations'][2]['interpretation']='scale'
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),
            json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    if not logical:
        assert result.get('clarification_required') and '完整图形' in result['message']
        assert len(store.get(project['id'])['variants'])==1
        return
    assert result['ok'] and not result.get('clarification_required'),str(result)[:500]
    if confirm:
        assert len(store.get(project['id'])['variants'])==1
        result=service.confirm(next(iter(service.pending)),True)
        assert result['ok'],str(result)[:500]
    variants=CreativeProjectStore(store.path).get(project['id'])['variants']
    assert len(variants)==2,str(result)[:500]
    child=variants[-1]
    assert candidate_is_accepted(child)
    assert variants[0]['geometries']==parent['geometries']
    original=parent['geometries'][0]
    by_id={g['id']:g for g in child['geometries']}
    assert len(by_id)==2 and by_id[original['id']]==original
    ref=resolve_created_target(child,project['id'],{'operation':'duplicate','type':'circle'})
    assert ref['status']=='resolved',ref
    copied=by_id[ref['geometry_ids'][0]]
    assert copied['radius']==(1500 if confirm else 500)
    assert copied['center']=={**original['center'],'x':3000,'y':0 if confirm else 100}
    contract=deepcopy(result['cad_edit_contract'])
    contract['chain_steps'][-1]['target']['geometry_ids']=[original['id']]
    assert replay_cad_edit_chain(parent['geometries'],contract)[0] is None


def test_copy_chain_requires_explicit_local_reference():
    from app.cad_unified_planning import parse_unified_planning
    source='Copy the circle and change its radius, then move it.'
    for target in [{'scope':'selection'},{'scope':'reference','reference':'active'}]:
        payload=copy_plan(source)
        payload['edit_chain'][-1]['target']=target
        with pytest.raises(ValueError,match='explicit recent_copy'):
            parse_unified_planning(payload,source)


def test_interleaved_copy_batches_bind_step_and_replay_original_changes(setup):
    from app.creative_projects import CreativeProjectStore
    from app.cad_edit_chain import replay_cad_edit_chain
    from app.cad_target_resolver import resolve_created_target
    service,store,project,parent,route=base(setup)
    route['drawing_selection'].update(scope='logical_object',object_id=parent['logical_objects'][0]['object_id'])
    source=('Copy the selected circle 3 m right. Set the original radius to 750 mm. '
            'Copy the original 4 m left. Move the first copy 100 mm up and the latest copy 200 mm down.')
    steps=[step('duplicate',{'dx_mm':3000,'dy_mm':0},source),
           step('resize',{'dimension':'radius','value_mm':750,'resize_anchor':'center'},source),
           step('duplicate',{'dx_mm':-4000,'dy_mm':0},source),
           step('translate',{'dx_mm':0,'dy_mm':100},source),
           step('translate',{'dx_mm':0,'dy_mm':-200},source)]
    steps[1]['target']={'scope':'reference','reference':'original_selection'}
    steps[3]['target']={'scope':'reference','reference':'copy_step','step_index':0}
    steps[4]['target']={'scope':'reference','reference':'recent_copy'}
    payload=envelope(source,steps)
    ledger=payload['source_obligations']
    for i,name in [(3,'first'),(4,'latest')]:
        ledger['objects'].append({'object_ref':name,'source_text':source,'description':name+' copy'})
        ledger['obligations'][i]['object_refs']=[name]
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),
            json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'] and not result.get('clarification_required'),str(result)[:650]
    versions=CreativeProjectStore(store.path).get(project['id'])['variants']
    assert len(versions)==2 and versions[0]['geometries']==parent['geometries']
    child=versions[-1]
    assert candidate_is_accepted(child)
    events=child['reference_mapping']['creation_events']
    assert len(events)==2
    a,b=[event['members'][0]['geometry_id'] for event in events]
    assert resolve_created_target(child,project['id'],{})['geometry_ids']==[b]
    assert {g['id']:(g['center']['x'],g['center']['y'],g['radius']) for g in child['geometries']}=={
        1:(0,0,750),a:(3000,100,1000),b:(-4000,-200,750)}
    contract=deepcopy(result['cad_edit_contract'])
    from app.cad_candidate_state import bind_creation_history,geometry_evidence_hash
    reordered=deepcopy(child)
    reordered['geometries'].reverse()
    contract['execution_identity']['result_hash']=geometry_evidence_hash(reordered['geometries'])
    assert bind_creation_history(parent,reordered,project['id'],contract)['creation_events']==events
    contract=deepcopy(result['cad_edit_contract'])
    del contract['chain_steps'][3]['intent_grounding']['reference_binding']['step_index']
    assert replay_cad_edit_chain(parent['geometries'],contract)[0] is None
    contract=deepcopy(result['cad_edit_contract'])
    contract['chain_steps'][3]['target']['geometry_ids']=[b]
    assert replay_cad_edit_chain(parent['geometries'],contract)[0] is None


@pytest.mark.parametrize('index',[1,2,5])
def test_copy_step_must_be_a_previous_creation(index):
    from app.cad_unified_planning import parse_unified_planning
    source='Copy then resize then move the duplicate.'
    payload=copy_plan(source)
    payload['edit_chain'][2]['target']={'scope':'reference','reference':'copy_step','step_index':index}
    with pytest.raises(ValueError,match='earlier duplicate'):
        parse_unified_planning(payload,source)


def test_copy_chain_failed_last_step_never_saves_intermediate_copy(setup):
    from app.incremental_cad import edit_candidate_geometries
    service,store,project,parent,route=base(setup)
    route['drawing_selection'].update(scope='logical_object',object_id=parent['logical_objects'][0]['object_id'])
    source='Copy right by 3000 mm, set the duplicate radius to 500 mm then move it up by 100 mm.'
    def fail_last(geometry,edit):
        if edit['operation']=='translate':
            assert len(geometry)==2
            return None,'injected translation failure'
        return edit_candidate_geometries(geometry,edit)
    with patch('app.cad_edit_chain.edit_candidate_geometries',side_effect=fail_last), patch.object(
            service,'_structured_review_text',side_effect=[json.dumps(copy_plan(source)),
            json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert not result['ok'] and 'injected translation failure' in result['message']
    assert len(result['chain_replay'])==2 and result['rollback_evidence']
    variants=store.get(project['id'])['variants']
    assert len(variants)==1 and variants[0]['geometries']==parent['geometries']


@pytest.mark.parametrize('parameters,placement',[
    ({'direction':'right','distance_mm':3000,'placement':'offset'},'offset'),
    ({'direction':'right','distance_mm':3000,'placement':'gap'},'gap'),
    ({'dx_mm':3000,'dy_mm':0},'offset'),
    ({'dx_mm':3000,'dy_mm':0,'direction':'right','distance_mm':3000,'placement':'offset'},'offset')])
def test_reviewed_copy_normalizes_math_without_reparsing_language(parameters,placement):
    source='Place a duplicate as specified while retaining the original.'
    payload=step('duplicate',parameters,source);payload['target']={'scope':'instance','instance_ids':[1]}
    geometry=[{'id':1,'type':'circle','template_instance':1,'center':{'x':0,'y':0},'radius':1000}]
    with patch('app.incremental_cad.parse_incremental_edit',side_effect=AssertionError('must not reinterpret source')):
        edit,intent=parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,target_geometries=geometry)
    assert (edit['direction'],edit['distance_mm'],edit['placement'])==('右',3000,placement)
    assert intent['grounding']['authority']=='unified_model_semantic_review'


@pytest.mark.parametrize('parameters',[
    {'direction':'right','distance_mm':3000},
    {'dx_mm':3000},
    {'dx_mm':3000,'dy_mm':100},
    {'dx_mm':3000,'dy_mm':0,'placement':'gap'},
    {'dx_mm':3000,'dy_mm':0,'direction':'left'},
    {'dx_mm':3000,'dy_mm':0,'distance_mm':2500},
    {'direction':'right','distance_mm':3000,'placement':'offset','coordinate_frame':'vehicle'}])
def test_reviewed_copy_cannot_invent_or_discard_parameters(parameters):
    source='Place a duplicate beside the original.'
    payload=step('duplicate',parameters,source);payload['target']={'scope':'instance','instance_ids':[1]}
    assert parse_structured_cad_interpretation(payload,source,semantic_reviewed=True,
        target_geometries=[{'id':1,'type':'circle','template_instance':1,'center':{'x':0,'y':0},'radius':1000}]) is None


@pytest.mark.parametrize('placement,expected_x',[('offset',3000),('gap',5000)])
def test_reviewed_copy_preserves_basis_identity_and_formal_delivery(setup,monkeypatch,placement,expected_x):
    service,store,project,parent,route=base(setup)
    route['drawing_selection'].update(scope='logical_object',object_id=parent['logical_objects'][0]['object_id'])
    source=('Duplicate the selected circle to its right with a three-metre centre displacement. Retain the original.'
        if placement=='offset' else 'Make a duplicate to the right of the selected circle, leaving a clear three-metre gap between their boundaries. Retain the original.')
    payload=envelope(source,[step('duplicate',{'direction':'right','distance_mm':3000,'placement':placement},source)])
    payload['edit']['target']={'scope':'selection'}
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'] and not result.get('clarification_required'),result
    child=store.get(project['id'])['variants'][-1]
    assert candidate_is_accepted(child)
    original=parent['geometries'][0]
    assert next(g for g in child['geometries'] if g['id']==original['id'])==original
    copied=[g for g in child['geometries'] if g['id']!=original['id']]
    assert len(copied)==1
    assert copied[0]['center']['x']==expected_x and copied[0]['center']['y']==0
    assert copied[0]['radius']==1000
    mapping=child['reference_mapping']['creation_events'][-1]['members'][0]
    assert mapping['source_geometry_id']==original['id'] and mapping['geometry_id']==copied[0]['id']
    assert result['cad_edit_contract']['parameters']['placement']==placement
    # Persisted creation identity must also feed the existing follow-up path.
    followup='Set the radius of the duplicate from the previous operation to half a metre without moving it.'
    next_payload=envelope(followup,[step('resize',{'dimension':'radius','value_mm':500,'resize_anchor':'center'},followup)])
    next_payload['edit']['target']={'scope':'reference','reference':'recent_copy'}
    next_route={'name':'drawing_design','operation':'modify','selected_project_id':project['id'],'selected_variant_id':child['id']}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(next_payload),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        followup_result=service.chat(followup,[],mode='advanced',route=next_route)
    assert followup_result['ok'],followup_result
    final=store.get(project['id'])['variants'][-1]
    assert next(g for g in final['geometries'] if g['id']==original['id'])==original
    resized=next(g for g in final['geometries'] if g['id']==copied[0]['id'])
    assert resized['radius']==500 and resized['center']==copied[0]['center']
