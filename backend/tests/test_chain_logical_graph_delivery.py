from copy import deepcopy
import pytest
from app.cad_edit_contract import build_cad_edit_chain_contract
from app.cad_edit_chain import replay_cad_edit_chain
from app.logical_topology import evolve_logical_graph_for_edit, validate_logical_object_continuity
from app.cad_revision import build_cad_revision_contract


def case():
    source=[{'id':i,'type':'circle','template_instance':i,'center':{'x':i*1000,'y':0},'radius':100} for i in (1,2)]
    objects=[{'object_id':str(i),'identity_key':str(i),'label':'circle','geometry_refs':[i],
              'bounds':{'min_x':i*1000-100,'max_x':i*1000+100,'min_y':-100,'max_y':100}} for i in (1,2)]
    contract=build_cad_edit_chain_contract([
        {'operation':'translate','instance':1,'dx_mm':100,'dy_mm':0},
        {'operation':'translate','instance':1,'dx_mm':0,'dy_mm':200}],source_text='move')
    return source,objects,contract


def test_chain_final_graph_is_derived_without_changing_source():
    source,objects,contract=case();before=deepcopy((source,objects,contract))
    target,error,evidence=replay_cad_edit_chain(source,contract)
    assert error is None
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    assert updated[0]['bounds']=={'min_x':1000,'max_x':1200,'min_y':100,'max_y':300}
    assert updated[1]==objects[1]
    revision=build_cad_revision_contract(source,target,parent_variant_id='p',variant_id='v',edit_contract=contract,
        source_logical_objects=objects,target_logical_objects=updated,source_topology={},target_topology=graph)
    assert revision['status']=='verified',revision
    assert (source,objects,contract)==before


@pytest.mark.parametrize('tamper',['label','refs','bounds','relation','geometry'])
def test_chain_rejects_forged_final_graph_even_for_authorized_target(tamper):
    source,objects,contract=case()
    target,_,_=replay_cad_edit_chain(source,contract)
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,{},contract)
    if tamper=='label':updated[0]['label']='changed without command'
    elif tamper=='refs':updated[0]['geometry_refs']=[1,2]
    elif tamper=='bounds':updated[0]['bounds']['max_x']+=1
    elif tamper=='relation':graph['relations'].append({'source_object_id':'1','target_object_id':'2','relation':'left_of'})
    else:target[0]['center']['x']+=1
    check=validate_logical_object_continuity(source,target,objects,updated,{},graph,
        target_object_ids=['1'],edit_contract=contract)
    assert not check['verified']
    assert 'chain_logical_graph_mismatch' in {e['code'] for e in check['errors']}


def test_failed_step_returns_no_partial_graph_or_geometry():
    source,objects,contract=case();before=deepcopy((source,objects))
    contract['chain_steps'][1]['target']['instance_ids']=[99]
    contract['target']['instance_ids']=[1,99]
    target,error,evidence=replay_cad_edit_chain(source,contract)
    assert target is None and error
    # Even an externally supplied partial first-step result cannot be accepted.
    partial=deepcopy(source);partial[0]['center']['x']+=100
    updated,graph=evolve_logical_graph_for_edit(source,partial,objects,{},contract)
    assert updated==objects
    check=validate_logical_object_continuity(source,partial,objects,updated,{},graph,
        target_object_ids=['1'],edit_contract=contract)
    assert not check['verified']
    assert (source,objects)==before


def test_temporary_relation_break_does_not_reject_valid_final_layout():
    source,objects,_=case()
    for g in source:g['radius']=500
    for i,obj in enumerate(objects,1):
        obj['bounds']={'min_x':i*1000-500,'max_x':i*1000+500,'min_y':-500,'max_y':500}
    topology={'relations':[{'source_object_id':'1','target_object_id':'2','relation':'adjacent'}]}
    contract=build_cad_edit_chain_contract([
        {'operation':'translate','instance':1,'dx_mm':100,'dy_mm':0},
        {'operation':'translate','instance':2,'dx_mm':100,'dy_mm':0}],source_text='move both')
    target,error,_=replay_cad_edit_chain(source,contract)
    assert error is None
    updated,graph=evolve_logical_graph_for_edit(source,target,objects,topology,contract)
    check=validate_logical_object_continuity(source,target,objects,updated,topology,graph,
        target_object_ids=['1','2'],edit_contract=contract)
    assert check['verified'],check
