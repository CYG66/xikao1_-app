"""Production handoffs exposed by frozen long-edit holdout runs."""
import pytest

from app.cad_edit_interpreter import parse_structured_cad_interpretation
from app.incremental_cad import parse_incremental_edit


def model_edit(operation, parameters, source):
    return {'schema_version':'cad.language-interpretation.v1', 'is_cad_edit':True,
            'operation':operation, 'target':{'scope':'attribute','attribute':'geometry_type','value':'circle'},
            'parameters':parameters, 'evidence_text':[source], 'confidence':.99}


@pytest.mark.parametrize('parameters', [
    {'dy_mm':120}, {'dy_mm':120,'direction':'up','distance_mm':120},
    {'direction':'up','distance_mm':120}, {'dx_mm':0,'dy_mm':120}])
def test_equivalent_translation_representations_share_complete_source_vector(parameters):
    source='把圆向上平移120毫米，其他图形不变。'
    edit,intent=parse_structured_cad_interpretation(model_edit('translate',parameters,source),source)
    assert intent['confidence']>=.75 and not intent['missing_parameters']
    assert (edit['dx_mm'],edit['dy_mm'])==(0,120)


@pytest.mark.parametrize('parameters', [
    {'dy_mm':120,'direction':'down','distance_mm':120},
    {'dx_mm':5,'dy_mm':120,'direction':'up','distance_mm':120},
    {'dy_mm':12}, {'dy_mm':-120}])
def test_inconsistent_or_wrong_translation_stays_rejected(parameters):
    source='把圆向上平移120毫米。'
    parsed=parse_structured_cad_interpretation(model_edit('translate',parameters,source),source)
    assert parsed is None or parsed[1]['confidence']<.75


def test_missing_nonzero_axis_is_not_silently_completed():
    source='把圆向右平移80毫米，再向上平移120毫米。'
    _,intent=parse_structured_cad_interpretation(model_edit('translate',{'dy_mm':120},source),source)
    assert intent['confidence']<.75 or 'dx_mm' in intent['missing_parameters']


def test_axis_only_copy_and_rule_parser_agree_on_offset():
    source='复制圆，副本圆心向右偏移500毫米，原圆不变。'
    edit,intent=parse_structured_cad_interpretation(model_edit('duplicate',{'dx_mm':500},source),source)
    assert intent['confidence']>=.75 and not intent['missing_parameters']
    rule=parse_incremental_edit(source)
    assert all(edit[k]==rule[k] for k in ('direction','distance_mm','placement'))
    assert edit['placement']=='offset'


@pytest.mark.parametrize('name',['原点','坐标原点','图纸原点','图纸坐标原点'])
def test_existing_origin_rotation_is_available_to_both_contracts(name):
    source=f'把线段绕{name}逆时针旋转90度，其他图形不变。'
    assert parse_incremental_edit(source)['pivot']=='origin'
    payload=model_edit('rotate',{'angle_degrees':90,'pivot':'origin'},source)
    edit,intent=parse_structured_cad_interpretation(payload,source)
    assert edit['pivot']=='origin' and intent['confidence']>=.75


@pytest.mark.parametrize('source,pivot',[
    ('把线段绕图纸原点逆时针旋转90度。','instance_center'),
    ('把线段绕自身中心逆时针旋转90度。','origin')])
def test_origin_and_object_center_cannot_be_substituted(source,pivot):
    _,intent=parse_structured_cad_interpretation(model_edit('rotate',{'angle_degrees':90,'pivot':pivot},source),source)
    assert intent['confidence']<.75


def test_circle_center_anchor_is_shared_without_weakening_conflict_checks():
    from app.cad_edit_intent import resize_anchor_from_text
    source='把圆半径改为80毫米，圆心不动，其他图形不变。'
    edit,intent=parse_structured_cad_interpretation(model_edit('resize',{
        'dimension':'radius','value_mm':80,'resize_anchor':'center'},source),source)
    assert intent['confidence']>=.75 and edit['resize_anchor']=='center'
    assert parse_incremental_edit(source)['resize_anchor']=='center'
    assert resize_anchor_from_text(source+'，固定左下角')=='conflicting'
