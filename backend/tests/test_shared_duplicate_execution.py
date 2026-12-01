from copy import deepcopy
import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract, cad_edit_contract_to_edit
from app.cad_edit_gate import build_cad_edit_preflight
from tests.test_mirror_offset_array_constraint import _rectangle
from tests.test_shared_offset_execution import bounds


@pytest.mark.parametrize('direction,offset',[('右',(3000,0)),('左',(-3000,0)),('上',(0,3000)),('下',(0,-3000))])
@pytest.mark.parametrize('placement',['offset','gap'])
@pytest.mark.parametrize('scope',['instance','geometry'])
def test_copy_reuses_geometry_and_preserves_identity_proof(direction,offset,placement,scope):
    source = list(reversed(_rectangle(1,0,0)))
    before = deepcopy(source)
    edit = {'operation':'duplicate','direction':direction,'distance_mm':3000,'placement':placement,
            **({'instance':1} if scope=='instance' else {'geometry_ids':[g['id'] for g in source]})}
    result,error = edit_candidate_geometries(source,edit)
    assert error is None
    assert result[:len(source)] == source == before
    created = [g for g in result if g['id'] in edit['created_geometry_ids']]
    dx,dy=offset
    if placement=='gap':
        dx += (2000 if dx>0 else -2000) if dx else 0
        dy += (1000 if dy>0 else -1000) if dy else 0
    assert bounds(created) == (dx,dy,dx+2000,dy+1000)
    assert len({g['id'] for g in result})==len(result)
    members=edit['execution_identity']['members']
    assert {m['source_geometry_id'] for m in members} == {g['id'] for g in source}
    assert {m['geometry_id'] for m in members} == set(edit['created_geometry_ids'])
    contract=build_cad_edit_contract(edit)
    assert build_cad_edit_preflight(source,result,contract)['ready']
    replay_edit=cad_edit_contract_to_edit(contract)
    replay,error=edit_candidate_geometries(source,replay_edit)
    assert replay==result and error is None
    assert replay_edit['execution_identity']==edit['execution_identity']


@pytest.mark.parametrize('distance',[0,-1,float('inf'),float('nan')])
@pytest.mark.parametrize('scope',['instance','geometry'])
def test_invalid_copy_distance_is_rejected_before_identity_allocation(distance,scope):
    source=_rectangle(1,0,0);before=deepcopy(source)
    edit={'operation':'duplicate','direction':'右','distance_mm':distance,
          **({'instance':1} if scope=='instance' else {'geometry_ids':[g['id'] for g in source]})}
    result,error=edit_candidate_geometries(source,edit)
    assert result is None and error and source==before
    assert 'created_geometry_ids' not in edit and 'new_instance' not in edit


def test_instance_overlap_rejection_is_not_imposed_on_explicit_geometry_scope():
    source=_rectangle(1,0,0)
    result,error=edit_candidate_geometries(source,{'operation':'duplicate','instance':1,
        'direction':'右','distance_mm':100})
    assert result is None and '重叠' in error
    result,error=edit_candidate_geometries(source,{'operation':'duplicate','geometry_ids':[g['id'] for g in source],
        'direction':'右','distance_mm':100})
    assert error is None and len(result)==8


@pytest.mark.parametrize('count,success',[(49,True),(50,False)])
def test_instance_limit_survives_migration(count,success):
    source=[{'id':i,'type':'circle','template_instance':i,'center':{'x':i*1000,'y':0},'radius':100}
            for i in range(1,count+1)]
    edit={'operation':'duplicate','instance':1,'direction':'右','distance_mm':1000}
    result,error=edit_candidate_geometries(source,edit)
    if success:
        assert error is None and edit['new_instance']==50
        assert len(result)==50
    else:
        assert result is None and error


def test_creation_budget_is_common_and_does_not_mutate_input():
    source=[{'id':i,'type':'line','template_instance':1,'start':{'x':0,'y':i},'end':{'x':100,'y':i}}
            for i in range(1,102)]
    before=deepcopy(source)
    result,error=edit_candidate_geometries(source,{'operation':'duplicate','instance':1,'direction':'右','distance_mm':200})
    assert result is None and '100' in error and source==before
