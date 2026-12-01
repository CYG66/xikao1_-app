from copy import deepcopy
import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract, cad_edit_contract_to_edit
from app.logical_topology import evolve_logical_graph_for_edit, validate_logical_object_continuity
from app.cad_revision import build_cad_revision_contract


def fixture(scope):
    source=[{'id':i,'type':'circle','template_instance':1,'center':{'x':x,'y':0},'radius':100}
            for i,x in [(8,0),(2,1000)]]
    objects=[{'object_id':str(g['id']),'identity_key':str(g['id']),'object_type':'circle',
              'geometry_refs':[g['id']]} for g in source]
    edit={'operation':'duplicate','direction':'右','distance_mm':4000,'placement':'offset',
          **({'instance':1} if scope=='instance' else {'geometry_ids':[8,2]})}
    target,error=edit_candidate_geometries(source,edit)
    assert error is None
    return source,target,objects,build_cad_edit_contract(edit)


@pytest.mark.parametrize('scope',['geometry','instance'])
def test_missing_legacy_proof_is_recovered_by_execution_even_with_reordered_input(scope):
    source,target,objects,contract=fixture(scope)
    contract.pop('execution_identity')
    before=deepcopy((source,target,objects,contract))
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert len(updated)==4
    for obj in updated[2:]:
        original=next(g for g in source if str(g['id'])==obj['derived_from_object_id'])
        copy=next(g for g in target if g['id']==obj['geometry_refs'][0])
        assert copy['center']['x']==original['center']['x']+4000
    revision=build_cad_revision_contract(source,target,parent_variant_id='p',variant_id='v',edit_contract=contract,
        source_logical_objects=objects,target_logical_objects=updated,source_topology={},target_topology=graph)
    assert revision['status']=='verified',revision
    assert (source,target,objects,contract)==before


@pytest.mark.parametrize('scope',['geometry','instance'])
@pytest.mark.parametrize('corrupt',['swap','hash','partial','operation','mixed_operation_id','malformed','target','wrong_legacy_parameters'])
def test_invalid_copy_identity_never_falls_back_to_position(scope,corrupt):
    source,target,objects,contract=fixture(scope)
    valid_objects,valid_graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    proof=contract['execution_identity']
    if corrupt=='swap':
        a,b=proof['members'];a['source_geometry_id'],b['source_geometry_id']=b['source_geometry_id'],a['source_geometry_id']
    elif corrupt=='hash': proof['result_hash']='wrong'
    elif corrupt=='partial': proof['members'].pop()
    elif corrupt=='operation': proof['members'][0]['operation']='mirror'
    elif corrupt=='mixed_operation_id': proof['members'][0]['operation_id']='different'
    elif corrupt=='malformed': contract['execution_identity']={'members':7}
    elif corrupt=='target': target[-1]['center']['y']+=1
    elif corrupt=='wrong_legacy_parameters':
        contract.pop('execution_identity');contract['parameters']['distance_mm']=5000
    before=deepcopy((source,target,objects,contract))
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert len(updated)==len(objects) and not any(o.get('derived_from_object_id') for o in updated)
    # Reject even when supplied object refs own every added geometry and there
    # are no shared boundaries whose validation would otherwise catch the error.
    check=validate_logical_object_continuity(source,target,objects,valid_objects,{},valid_graph,
        target_object_ids=[o['object_id'] for o in objects],edit_contract=contract)
    assert not check['verified']
    assert 'duplicate_identity_unverified' in {e['code'] for e in check['errors']}
    assert (source,target,objects,contract)==before


@pytest.mark.parametrize('scope',['geometry','instance'])
def test_serialized_confirmation_replay_preserves_valid_copy_edges(scope):
    source,target,objects,contract=fixture(scope)
    edit=cad_edit_contract_to_edit(contract)
    replay,error=edit_candidate_geometries(source,edit)
    assert error is None and replay==target
    assert edit['execution_identity']==contract['execution_identity']
    updated,graph=evolve_logical_graph_for_edit(source,replay,objects,{},build_cad_edit_contract(edit))
    assert len(updated)==4


@pytest.mark.parametrize('bad_proof',[False,True])
def test_real_persistence_boundary_rechecks_even_supplied_complete_object_graph(tmp_path,bad_proof):
    from unittest.mock import patch
    import app.agent_service as module
    from app.agent_service import RobotAgentService
    from app.creative_projects import CreativeProjectStore
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.cad_candidate_state import candidate_is_accepted
    store=CreativeProjectStore(tmp_path/'projects.json')
    text='画一个圆，圆心(0,0)，半径1米，坐标单位米'
    interpreted=interpret_construction_request(text)
    assert interpreted['status']=='ready'
    committed=commit_construction_interpretation(text,interpreted,store=store)
    project,parent=committed['project'],committed['recommended_variant']
    store.begin_design_iteration(project['id'],parent['id'])
    project=store.get(project['id'])
    before=deepcopy(project)
    edit={'operation':'duplicate','geometry_ids':[g['id'] for g in parent['geometries']],
          'direction':'右','distance_mm':3000,'placement':'offset'}
    edit['project_id']=project['id']
    edit['parent_variant_id']=parent['id']
    target,error=edit_candidate_geometries(parent['geometries'],edit)
    assert error is None
    contract=build_cad_edit_contract(edit,source_text='将选中的圆向右复制3米')
    objects,graph=evolve_logical_graph_for_edit(parent['geometries'],target,parent['logical_objects'],parent.get('topology'),contract)
    if bad_proof: contract['execution_identity']['result_hash']='tampered'
    else:
        # Legacy contracts regain current execution evidence through the normal
        # executor before reaching formal persistence. Graph recovery alone
        # does not replace machine-assertion evidence.
        legacy=deepcopy(contract)
        legacy.pop('execution_identity')
        replay_edit=cad_edit_contract_to_edit(legacy)
        replay,error=edit_candidate_geometries(parent['geometries'],replay_edit)
        assert error is None and replay==target
        contract=build_cad_edit_contract(replay_edit,source_text=contract.get('source_text'))
    service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'get_creative_project_store',return_value=store),patch.object(store,'add_variant',wraps=store.add_variant) as writer:
        result=service._persist_candidate_edit(project,parent,target,'copy',cad_edit_contract=contract,
            logical_objects_override=objects,topology_override=graph)
        if bad_proof:
            assert not result['ok'],result
            # The existing store is the authoritative revision gate; it must
            # reject before committing, even if the persistence adapter is called.
            assert writer.call_count==1
        else:
            import json
            assert result['ok'],json.dumps(result,ensure_ascii=True,default=str)
    reloaded=CreativeProjectStore(store.path).get(project['id'])
    if bad_proof:
        assert reloaded==before
    else:
        assert len(reloaded['variants'])==2
        assert candidate_is_accepted(reloaded['variants'][-1])
