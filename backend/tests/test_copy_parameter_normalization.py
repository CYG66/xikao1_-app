"""Equivalent copy inputs must execute alike, contradictory claims must not."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from app.cad_edit_interpreter import parse_structured_cad_interpretation


def adapt(source, parameters):
    return parse_structured_cad_interpretation({
        'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'duplicate',
        'target':{'scope':'attribute','attribute':'geometry_type','value':'circle'},
        'parameters':parameters,'evidence_text':[source],'confidence':.99},source)


@pytest.mark.parametrize('direction,word,dx,dy',[
    ('right','右',200,0),('left','左',-200,0),('up','上',0,200),('down','下',0,-200)])
@pytest.mark.parametrize('representation',['scalar','complete_vector','single_axis','redundant'])
def test_equivalent_copy_parameters_share_one_existing_offset_contract(direction,word,dx,dy,representation):
    source=f'复制圆，副本圆心向{word}偏移0.2米，原圆不变。'
    scalar={'direction':direction,'distance_mm':200}
    vector={'dx_mm':dx,'dy_mm':dy}
    parameters={'scalar':scalar,'complete_vector':vector,
        'single_axis':{'dx_mm':dx} if dx else {'dy_mm':dy},'redundant':{**scalar,**vector}}[representation]
    before=deepcopy(parameters)
    edit,intent=adapt(source,parameters)
    assert intent['confidence']>=.75 and not intent['missing_parameters']
    assert (edit['direction'],edit['distance_mm'],edit['placement'])==(word,200,'offset')
    assert edit.get('dx_mm') is None and edit.get('dy_mm') is None
    assert parameters==before
    assert all(c['verified'] for c in intent['grounding']['checks'])


def test_recorded_flash_missing_placement_uses_source_evidence_not_a_default():
    row=json.loads((Path(__file__).parent/'fixtures/recorded_copy_placement_handoff.json').read_text(encoding='utf-8'))
    before=deepcopy(row['payload'])
    edit,intent=parse_structured_cad_interpretation(row['payload'],row['source'])
    assert intent['confidence']>=.75 and 'placement' not in intent['missing_parameters']
    assert edit['placement']=='offset' and edit['distance_mm']==300
    assert intent['copy_normalization']['inferred_placement'] is True
    assert row['payload']==before


@pytest.mark.parametrize('parameters',[
    {'direction':'left','distance_mm':300,'placement':'offset'},
    {'direction':'right','distance_mm':300,'placement':'gap'},
    {'direction':'right','distance_mm':30,'placement':'offset'},
    {'direction':'right','distance_mm':300,'placement':'offset','dx_mm':-300,'dy_mm':0},
    {'direction':'right','distance_mm':300,'placement':'offset','dx_mm':300,'dy_mm':20},
    {'dx_mm':300,'dy_mm':0,'placement':'gap'},
])
def test_contradictory_scalar_vector_and_source_claims_are_not_ignored(parameters):
    parsed=adapt('将圆向右复制300毫米，原圆不变。',parameters)
    assert parsed is None or parsed[1]['confidence']<.75


@pytest.mark.parametrize('mode,source,expected_x',[
    ('offset','将圆向左复制150毫米，原圆不变。',-50),
    ('gap','复制圆到左侧，间距150毫米，原圆不变。',-130)])
def test_offset_and_gap_keep_distinct_measured_copy_results(mode,source,expected_x):
    from app.incremental_cad import edit_candidate_geometries
    edit,intent=adapt(source,{'direction':'left','distance_mm':150})
    assert intent['confidence']>=.75 and edit['placement']==mode
    source_geometry=[{'id':1,'type':'circle','layer_id':1,'center':{'x':100,'y':10},'radius':40}]
    original=deepcopy(source_geometry)
    edit['geometry_ids']=[1]
    result,error=edit_candidate_geometries(source_geometry,edit)
    assert error is None,error
    assert result[0]==original[0] and source_geometry==original
    assert result[1]['center']=={'x':expected_x,'y':10}


def test_ambiguous_source_does_not_get_an_invented_placement():
    edit,intent=adapt('复制圆，距离150毫米，原圆不变。',{'direction':'right','distance_mm':150})
    assert 'placement' in intent['missing_parameters'] and edit.get('placement') is None


def test_gap_source_cannot_be_reinterpreted_as_a_center_vector():
    parsed=adapt('复制圆到左侧，间距150毫米，原圆不变。',{'dx_mm':-150,'dy_mm':0})
    assert parsed is None or parsed[1]['confidence']<.75
