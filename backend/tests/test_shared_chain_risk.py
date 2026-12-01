import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract,build_cad_edit_chain_contract
from app.cad_edit_chain import replay_cad_edit_chain
from app.cad_edit_gate import build_cad_edit_preflight


@pytest.mark.parametrize('params,high',[
    ({'operation':'rotate','angle_degrees':180,'pivot':'group_center'},False),
    ({'operation':'rotate','angle_degrees':180.01,'pivot':'group_center'},True),
    ({'operation':'rotate','angle_degrees':-270,'pivot':'group_center'},True),
    ({'operation':'rotate','angle_degrees':90,'pivot':'group_center'},False),
    ({'operation':'translate','dx_mm':10000,'dy_mm':0},False),
    ({'operation':'translate','dx_mm':10001,'dy_mm':0},True),
    ({'operation':'translate','dx_mm':6000,'dy_mm':0},False),
    ({'operation':'scale','factor':0.5,'pivot':'group_center'},False),
    ({'operation':'scale','factor':2,'pivot':'group_center'},False),
    ({'operation':'scale','factor':0.49,'pivot':'group_center'},True),
    ({'operation':'scale','factor':2.01,'pivot':'group_center'},True),
])
@pytest.mark.parametrize('position',[0,1])
def test_chain_and_single_transform_use_identical_confirmation_threshold(params,high,position):
    source=[{'id':1,'type':'line','start':{'x':0,'y':0},'end':{'x':1000,'y':500},'template_instance':1}]
    edit={**params,'geometry_ids':[1]}
    single,error=edit_candidate_geometries(source,dict(edit))
    assert error is None
    single_check=build_cad_edit_preflight(source,single,build_cad_edit_contract(edit))
    steps=[edit,{'operation':'translate','geometry_ids':[1],'dx_mm':100,'dy_mm':0}]
    if position:steps.reverse()
    contract=build_cad_edit_chain_contract(steps,source_text='ordered transforms')
    target,error,_=replay_cad_edit_chain(source,contract)
    assert error is None
    check=build_cad_edit_preflight(source,target,contract)
    assert check['ready'] and single_check['ready']
    assert check['requires_confirmation']==single_check['requires_confirmation']==high
    if high:assert any(f'{position+1}' in reason for reason in check['risk_reasons'])
