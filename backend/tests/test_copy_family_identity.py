from copy import deepcopy
import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract, cad_edit_contract_to_edit
from app.logical_topology import evolve_logical_graph_for_edit, validate_logical_object_continuity
from app.cad_revision import build_cad_revision_contract


COMMANDS=[{'operation':'mirror','mirror_axis':'vertical','mirror_coordinate_mm':5000,'keep_source':True},
          {'operation':'offset','offset_side':'outside','distance_mm':200},
          {'operation':'array','array_mode':'rectangular','rows':1,'columns':3,'row_spacing_mm':3000,'column_spacing_mm':4000},
          {'operation':'array','array_mode':'polar','count':3,'angle_degrees':60}]


def fixture(scope,command):
    source=[{'id':i,'type':'circle','template_instance':1,'center':{'x':x,'y':0},'radius':r}
            for i,x,r in [(8,0,100),(2,1000,200)]]
    objects=[{'object_id':str(g['id']),'identity_key':str(g['id']),'object_type':'circle',
              'assembly_id':'pair','assembly_label':'pair','geometry_refs':[g['id']]} for g in source]
    edit={**deepcopy(command),**({'instance':1} if scope=='instance' else {'geometry_ids':[8,2]})}
    target,error=edit_candidate_geometries(source,edit)
    assert error is None,error
    return source,target,objects,build_cad_edit_contract(edit)


@pytest.mark.parametrize('scope',['geometry','instance'])
@pytest.mark.parametrize('command',COMMANDS)
@pytest.mark.parametrize('legacy',[False,True])
def test_copy_family_preserves_each_child_and_replays_without_order_pairing(scope,command,legacy):
    source,target,objects,contract=fixture(scope,command)
    actual_members=deepcopy(contract['execution_identity']['members'])
    if legacy:contract.pop('execution_identity')
    # created_geometry_ids is a set of declared additions, not an identity map.
    contract['parameters']['created_geometry_ids'].reverse()
    before=deepcopy((source,target,objects,contract))
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert len(updated)==2+len(actual_members)
    assert len({o['object_id'] for o in updated})==len(updated)
    for obj in updated[2:]:
        member=next(m for m in actual_members if m['geometry_id']==obj['geometry_refs'][0])
        assert obj['derived_from_object_id']==str(member['source_geometry_id'])
    assert len({o['assembly_id'] for o in updated})==1+len(actual_members)//2
    revision=build_cad_revision_contract(source,target,parent_variant_id='p',variant_id='v',edit_contract=contract,
        source_logical_objects=objects,target_logical_objects=updated,source_topology={},target_topology=graph)
    assert revision['status']=='verified',revision
    assert (source,target,objects,contract)==before
    replay_edit=cad_edit_contract_to_edit(contract)
    replay,error=edit_candidate_geometries(source,replay_edit)
    assert error is None and replay==target
    if not legacy:
        assert replay_edit['execution_identity']==contract['execution_identity']
    assert not any(k.startswith('_cad_') for g in target for k in g)


@pytest.mark.parametrize('scope',['geometry','instance'])
@pytest.mark.parametrize('command',COMMANDS)
@pytest.mark.parametrize('bad',['swap','hash','batch','legacy_geometry'])
def test_bad_copy_family_proof_or_legacy_replay_cannot_bind_objects(scope,command,bad):
    source,target,objects,contract=fixture(scope,command)
    good_objects,graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    proof=contract['execution_identity']
    if bad=='swap':
        a,b=proof['members'][:2]
        a['source_geometry_id'],b['source_geometry_id']=b['source_geometry_id'],a['source_geometry_id']
    elif bad=='hash':proof['result_hash']='wrong'
    elif bad=='batch':proof['members'][0]['copy_index']=99
    else:
        contract.pop('execution_identity');target[-1]['center']['y']+=1
    updated,_=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert len(updated)==2
    check=validate_logical_object_continuity(source,target,objects,good_objects,{},graph,
        target_object_ids=[o['object_id'] for o in objects],edit_contract=contract)
    assert not check['verified']
    assert 'copy_identity_unverified' in {e['code'] for e in check['errors']}


@pytest.mark.parametrize('scope',['geometry','instance'])
@pytest.mark.parametrize('command',COMMANDS[:3])
def test_shared_boundary_owners_and_relations_follow_each_proven_batch(scope,command):
    source=[{'id':i+1,'type':'line','template_instance':1,'start':{'x':i*1000,'y':0},
             'end':{'x':i*1000,'y':1000}} for i in range(3)]
    objects=[{'object_id':name,'object_type':'room','geometry_refs':refs,'assembly_id':'whole','assembly_label':'whole',
              'bounds':{'min_x':x,'max_x':x+1000,'min_y':0,'max_y':1000}}
             for name,refs,x in [('a',[1,2],0),('b',[2,3],1000)]]
    topology={'shared_geometries':[{'geometry_id':2,'object_ids':['a','b'],'relation':'shared_boundary'}],
              'relations':[{'source_object_id':'a','target_object_id':'b','relation':'adjacent'}]}
    edit={**command,**({'instance':1} if scope=='instance' else {'geometry_ids':[3,1,2]})}
    target,error=edit_candidate_geometries(source,edit)
    assert error is None,error
    contract=build_cad_edit_contract(edit)
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,topology,contract)
    batches=len(contract['execution_identity']['members'])//3
    assert len(updated)==2*(batches+1)
    assert len(graph['shared_geometries'])==len(graph['relations'])==batches+1
    check=validate_logical_object_continuity(source,target,objects,updated,topology,graph,
        target_object_ids=['a','b'],edit_contract=contract)
    assert check['verified'],check
    for key in ('shared_geometries','relations'):
        assert graph[key][0]==topology[key][0]
    tampered=deepcopy(graph)
    tampered['shared_geometries'][-1]['object_ids']=['a','b']
    assert not validate_logical_object_continuity(source,target,objects,updated,topology,tampered,
        target_object_ids=['a','b'],edit_contract=contract)['verified']


@pytest.mark.parametrize('scope',['geometry','instance'])
def test_mirror_replacement_and_single_cell_array_do_not_create_phantom_objects(scope):
    for command in ({'operation':'mirror','mirror_axis':'vertical','mirror_coordinate_mm':5000,'keep_source':False},
                    {'operation':'array','array_mode':'rectangular','rows':1,'columns':1,
                     'row_spacing_mm':3000,'column_spacing_mm':4000}):
        if scope=='geometry' and command['operation']=='array':
            # The existing public contract rejects an empty geometry-array
            # addition; do not weaken it to manufacture a deliverable no-op.
            with pytest.raises(ValueError):
                fixture(scope,command)
            continue
        source,target,objects,contract=fixture(scope,command)
        assert contract['execution_identity']['members']==[]
        updated,graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
        assert len(updated)==2 and not any(o.get('derived_from_object_id') for o in updated)
        check=validate_logical_object_continuity(source,target,objects,updated,{},graph,
            target_object_ids=[o['object_id'] for o in objects],edit_contract=contract)
        assert check['verified'],check


def test_integral_legacy_offset_snapshot_replays_without_weakening_raw_binding():
    from app.cad_candidate_state import geometry_evidence_hash
    source,target,objects,contract=fixture('geometry',COMMANDS[1])
    for g in target:
        g['radius']=int(g['radius'])
    # Old snapshots may contain integer coordinates or radii. Its own submitted
    # hash must still bind exactly to the supplied snapshot, independent of replay.
    contract['execution_identity']['result_hash']=geometry_evidence_hash(target)
    updated,_=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert len(updated)==4
    target[-1]['radius']+=0.000000001
    updated,_=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert len(updated)==2
