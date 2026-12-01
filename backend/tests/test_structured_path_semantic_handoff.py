from copy import deepcopy
import pytest
from app.cad_edit_interpreter import parse_structured_cad_interpretation
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract,cad_edit_contract_to_edit
from app.cad_edit_gate import build_cad_edit_preflight


def payload(value,source):
    return {'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'translate',
            'target':{'scope':'attribute','attribute':'path_semantic','value':value},
            'parameters':{'dx_mm':1000,'dy_mm':0,'coordinate_frame':'drawing'},
            'assumptions':[],'constraints':[],'evidence_text':[source],'confidence':.99}


@pytest.mark.parametrize('value,label',[('DRAW','打印路径'),('TRAVEL','行走路径'),('SKIP','忽略的路径'),('AUXILIARY','辅助线')])
def test_structured_exact_path_semantics_resolve_and_survive_contract_replay(value,label):
    text='将'+label+'向右移动1米'
    edit,intent=parse_structured_cad_interpretation(payload(value,text),text)
    assert intent['grounding']['verified'],intent
    assert edit['selector']['attribute']=='path_semantic'
    source=[{'id':i,'type':'circle','template_instance':i,'center':{'x':i*1000,'y':0},'radius':100,
             'role':'reference' if tag in ('TRAVEL','AUXILIARY') else 'printing','path_semantic':tag}
            for i,tag in enumerate(('DRAW','TRAVEL','SKIP','AUXILIARY'),1)]
    before=deepcopy(source)
    result,error=edit_candidate_geometries(source,edit)
    assert error is None,error
    assert [g['id'] for g,old in zip(result,source) if g!=old]==[['DRAW','TRAVEL','SKIP','AUXILIARY'].index(value)+1]
    contract=build_cad_edit_contract(edit)
    assert build_cad_edit_preflight(source,result,contract)['ready']
    replay,error=edit_candidate_geometries(source,cad_edit_contract_to_edit(contract))
    assert error is None and replay==result and source==before


def test_model_cannot_change_printing_target_into_reference_target():
    text='将打印路径向右移动1米'
    _,intent=parse_structured_cad_interpretation(payload('TRAVEL',text),text)
    assert not intent['grounding']['verified'] and intent['confidence']==0


def test_invalid_path_selector_rejects_without_modification():
    source=[{'id':1,'type':'circle','template_instance':1,'center':{'x':0,'y':0},'radius':100,'path_semantic':'DRAW'}]
    before=deepcopy(source)
    result,error=edit_candidate_geometries(source,{'operation':'translate','dx_mm':1000,'dy_mm':0,
         'selector':{'kind':'attribute','attribute':'path_semantic','value':'future'}})
    assert result is None and error and source==before


@pytest.mark.parametrize('value,label,ids',[('DRAW','打印路径',[1,2]),('AUXILIARY','辅助线',[3,4]),('SKIP','忽略的路径',[5])])
def test_path_semantic_respects_existing_role_defaults_when_tag_is_absent(value,label,ids):
    source=[{'id':i,'type':'circle','template_instance':i,'center':{'x':i*1000,'y':0},'radius':100,**tag}
            for i,tag in enumerate(({}, {'role':'printing'}, {'role':'reference'}, {'role':'annotation'}, {'role':'ignored'}),1)]
    text='将'+label+'向右移动1米'
    edit,intent=parse_structured_cad_interpretation(payload(value,text),text)
    assert intent['grounding']['verified']
    result,error=edit_candidate_geometries(source,edit)
    assert error is None,error
    assert [g['id'] for g,old in zip(result,source) if g!=old]==ids
