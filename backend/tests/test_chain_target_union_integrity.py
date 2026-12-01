from copy import deepcopy
import pytest
from app.cad_edit_contract import build_cad_edit_chain_contract, CadEditCommand
from app.cad_edit_chain import replay_cad_edit_chain


def contract(scope):
    target=({'instance':1} if scope=='instance' else {'geometry_ids':[1]})
    if scope=='logical_object':target['logical_object_id']='a'
    return build_cad_edit_chain_contract([
        {'operation':'translate','dx_mm':100,'dy_mm':0,**target},
        {'operation':'translate','dx_mm':0,'dy_mm':200,**target}],source_text='move right then up')


@pytest.mark.parametrize('scope',['instance','geometry','logical_object'])
def test_unused_geometry_or_instance_cannot_expand_chain_authority(scope):
    value=contract(scope)
    key='instance_ids' if scope=='instance' else 'geometry_ids'
    value['target'][key].append(2)
    source=[{'id':i,'type':'circle','template_instance':i,'center':{'x':i*1000,'y':0},'radius':100} for i in (1,2)]
    before=deepcopy(source)
    result,error,evidence=replay_cad_edit_chain(source,value)
    assert result is None and 'target union' in error and evidence==[]
    assert source==before


def test_unused_logical_object_cannot_expand_chain_authority():
    value=contract('logical_object')
    value['target']['object_ids'].append('other')
    with pytest.raises(ValueError,match='logical target union'):
        CadEditCommand.model_validate(value)


@pytest.mark.parametrize('scope',['instance','geometry','logical_object'])
def test_exact_union_keeps_legal_chain_and_protected_geometry(scope):
    value=contract(scope)
    source=[{'id':i,'type':'circle','template_instance':i,'center':{'x':i*1000,'y':0},'radius':100} for i in (1,2)]
    before=deepcopy(source)
    result,error,evidence=replay_cad_edit_chain(source,value)
    assert error is None and len(evidence)==2
    assert result[0]['center']=={'x':1100,'y':200}
    assert result[1]==source[1] and source==before
    assert evidence[0]['output_fingerprint']==evidence[1]['input_fingerprint']
