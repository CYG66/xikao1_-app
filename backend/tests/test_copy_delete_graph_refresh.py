from copy import deepcopy
from unittest.mock import patch
import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract
from app.logical_topology import evolve_logical_graph_for_edit, validate_logical_object_continuity
from app.cad_target_resolver import resolve_logical_object_target
from app.cad_revision import build_cad_revision_contract


def evolve(source,objects,topology,edit):
    target,error = edit_candidate_geometries(source,edit)
    assert error is None, error
    contract = build_cad_edit_contract(edit)
    updated,graph = evolve_logical_graph_for_edit(source,target,objects,topology,contract)
    revision = build_cad_revision_contract(source,target,parent_variant_id='p',variant_id='v',edit_contract=contract,
        source_logical_objects=objects,target_logical_objects=updated,source_topology=topology,target_topology=graph)
    return target,contract,updated,graph,revision


def test_copied_circle_bounds_drive_next_spatial_selection():
    source = [{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':500,'template_instance':1}]
    objects = [{'object_id':'c','label':'圆','object_type':'circle','geometry_refs':[1],'confirmed':True,
                'bounds':{'min_x':-500,'max_x':500,'min_y':-500,'max_y':500}}]
    target,contract,updated,graph,revision = evolve(source,objects,{}, {'operation':'duplicate',
        'geometry_ids':[1],'direction':'右','distance_mm':3000,'placement':'offset'})
    assert updated[1]['bounds'] == {'min_x':2500,'max_x':3500,'min_y':-500,'max_y':500}
    assert revision['status'] == 'verified'
    resolved = resolve_logical_object_target({'position':'right','object_type':'circle'},updated)
    assert resolved['status'] == 'resolved' and resolved['geometry_ids'] == [target[-1]['id']]


def test_partial_delete_recomputes_remaining_bounds():
    source = [{'id':i,'type':'polyline','closed':True,'template_instance':1,
        'vertices':[{'x':x+a,'y':b} for a,b in ((0,0),(1000,0),(1000,1000),(0,1000))]} for i,x in ((1,0),(2,3000))]
    objects = [{'object_id':'pair','geometry_refs':[1,2],
                'bounds':{'min_x':0,'max_x':4000,'min_y':0,'max_y':1000}}]
    *_,updated,graph,revision = evolve(source,objects,{}, {'operation':'delete','geometry_ids':[2]})
    assert updated[0]['geometry_refs'] == [1]
    assert updated[0]['bounds']['max_x'] == 1000
    assert revision['status'] == 'verified'


@pytest.mark.parametrize('scope',['instance','geometry'])
def test_shared_copy_has_proven_new_owners_and_preserves_old(scope):
    source = [{'id':i+1,'type':'line','template_instance':1,'start':{'x':i*1000,'y':0},
               'end':{'x':i*1000,'y':1000}} for i in range(3)]
    objects = [{'object_id':name,'object_type':'room','geometry_refs':refs,'assembly_id':'whole','assembly_label':'整体',
        'bounds':{'min_x':x,'max_x':x+1000,'min_y':0,'max_y':1000}}
        for name,refs,x in [('a',[1,2],0),('b',[2,3],1000)]]
    topology = {'shared_geometries':[{'geometry_id':2,'object_ids':['a','b'],'relation':'shared_boundary'}],
                'relations':[{'source_object_id':'a','target_object_id':'b','relation':'adjacent'}]}
    before = deepcopy((source,objects,topology))
    edit = {'operation':'duplicate','direction':'右','distance_mm':4000,'placement':'offset',
            **({'instance':1} if scope=='instance' else {'geometry_ids':[1,2,3]})}
    target,contract,updated,graph,revision = evolve(source,objects,topology,edit)
    assert revision['status'] == 'verified', revision['logical_object_validation']
    assert len(updated)==4 and len(graph['shared_geometries'])==2 and len(graph['relations'])==2
    assert graph['shared_geometries'][0] == topology['shared_geometries'][0]
    assert before == (source,objects,topology)
    for corrupt in ('old_owner','new_owner','proof'):
        bad_graph = deepcopy(graph)
        bad_contract = deepcopy(contract)
        if corrupt=='old_owner': bad_graph['shared_geometries'][0]['object_ids']=['a']
        elif corrupt=='new_owner': bad_graph['shared_geometries'][1]['object_ids']=['a','b']
        else: bad_contract['execution_identity']['result_hash']='wrong'
        check = validate_logical_object_continuity(source,target,objects,updated,topology,bad_graph,
            target_object_ids=['a','b'],edit_contract=bad_contract)
        assert not check['verified']


def test_divider_region_copy_is_translated_not_collapsed():
    source = [{'id':1,'type':'line','template_instance':1,'start':{'x':0,'y':0},'end':{'x':0,'y':1000}}]
    objects = [{'object_id':'room','object_type':'room','geometry_refs':[1],
                'bounds':{'min_x':-500,'max_x':500,'min_y':0,'max_y':1000}}]
    _,_,updated,_,_ = evolve(source,objects,{}, {'operation':'duplicate','geometry_ids':[1],
        'direction':'右','distance_mm':3000,'placement':'offset'})
    assert updated[1]['bounds'] == {'min_x':2500,'max_x':3500,'min_y':0,'max_y':1000}


@pytest.mark.parametrize('save_fails',[False,True])
def test_service_copy_graph_persists_or_rejects_atomically(tmp_path,save_fails):
    import app.agent_service as module
    from app.agent_service import RobotAgentService
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    store = CreativeProjectStore(tmp_path/'projects.json')
    text = '画一个圆，圆心(0,0)，半径1米，坐标单位米'
    interpreted = interpret_construction_request(text)
    assert interpreted['status']=='ready'
    committed = commit_construction_interpretation(text,interpreted,store=store)
    project,parent = committed['project'],committed['recommended_variant']
    store.begin_design_iteration(project['id'],parent['id'])
    before = store.get(project['id'])
    edit = {'operation':'duplicate','geometry_ids':[g['id'] for g in parent['geometries']],
            'direction':'右','distance_mm':3000,'placement':'offset'}
    route = {'name':'drawing_design','tool_family':'cad','operation':'modify',
        'edit_domain':'candidate_variant','decision_source':'incremental_cad_edit',
        'selected_project_id':project['id'],'selected_variant_id':parent['id'],'resolved_edit':edit}
    service = RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'get_creative_project_store',return_value=store):
        if save_fails:
            with patch.object(store,'add_variant',side_effect=OSError('injected storage failure')):
                result = service._apply_incremental_candidate_edit('将选中的圆向右复制3米',route)
        else:
            result = service._apply_incremental_candidate_edit('将选中的圆向右复制3米',route)
    reloaded = CreativeProjectStore(store.path).get(project['id'])
    if save_fails:
        assert result['ok'] is False
        assert reloaded == before
    else:
        assert result['ok'],result
        assert len(reloaded['variants'])==2
        child = reloaded['variants'][-1]
        resolved = resolve_logical_object_target({'position':'right','object_type':'circle'},child['logical_objects'])
        assert resolved['status']=='resolved'
        copied = next(g for g in child['geometries'] if g['id'] in resolved['geometry_ids'])
        assert copied['center']['x']==3000
        assert child['revision_contract']['status']=='verified'
