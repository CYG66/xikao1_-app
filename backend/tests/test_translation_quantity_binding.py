import pytest
from app.cad_edit_interpreter import parse_structured_cad_interpretation
from app.incremental_cad import parse_incremental_edit, resolve_incremental_followup, edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract
from app.cad_edit_gate import build_cad_edit_preflight


def interpreted(text, dx, dy, frame='drawing'):
    return parse_structured_cad_interpretation({
        'schema_version': 'cad.language-interpretation.v1', 'is_cad_edit': True,
        'operation': 'translate', 'target': {'scope': 'instance', 'instance_ids': [1]},
        'parameters': {'dx_mm': dx, 'dy_mm': dy, 'coordinate_frame': frame},
        'assumptions': [], 'constraints': [], 'evidence_text': [text], 'confidence': .99,
    }, text)


@pytest.mark.parametrize('text,dx,dy,frame', [
    ('将第1个图形向右移动1米，并向上移动2米',1000,2000,'drawing'),
    ('将第1个图形向上移动200厘米，并向右移动1000毫米',1000,2000,'drawing'),
    ('将第1个图形向左移动1米，并向下移动2米',-1000,-2000,'drawing'),
    ('将第1个图形向前移动1米，并向上移动2米',1000,2000,'vehicle'),
    ('将第1个图形向右移动1米，再向右移动1米，并向上移动3米',2000,3000,'drawing'),
])
def test_direction_distance_binding_and_real_execution(text, dx, dy, frame):
    edit, intent = interpreted(text,dx,dy,frame)
    assert intent['grounding']['verified']
    source = [{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':500,'template_instance':1}]
    result, error = edit_candidate_geometries(source,edit)
    assert error is None
    assert result[0]['center']['x'] == dx
    assert result[0]['center']['y'] == dy
    contract = build_cad_edit_contract(edit)
    assert build_cad_edit_preflight(source,result,contract)['ready']


@pytest.mark.parametrize('dx,dy,frame', [(2000,1000,'drawing'),(1000,0,'drawing'),
    (0,0,'drawing'),(-1000,2000,'drawing'),(1000,2000,'vehicle')])
def test_values_in_source_cannot_authorize_wrong_axis_or_missing_action(dx,dy,frame):
    result = interpreted('将第1个图形向右移动1米，并向上移动2米', dx,dy,frame)
    assert result is not None
    assert not result[1]['grounding']['verified']
    assert result[1]['confidence'] == 0
    assert 'parameters.translation_binding' in {r['claim'] for r in result[1]['grounding']['failures']}


@pytest.mark.parametrize('text,dx,dy', [('把它向右移动1米并向上移动2米',1000,2000),
    ('把它向下移动20厘米并向左移动30厘米',-300,-200)])
def test_followup_reuses_existing_vector_serialization(text,dx,dy):
    previous = {'schema':'cad.instance_edit.v1','operation':'translate','target_instance_id':1,
                'parameters':{'dx_mm':500,'dy_mm':0}}
    rewritten = resolve_incremental_followup(text,previous,[1])
    assert rewritten
    edit = parse_incremental_edit(rewritten)
    assert edit['instance'] == 1
    assert (edit['dx_mm'],edit['dy_mm']) == (dx,dy)


@pytest.mark.parametrize('target,count', [(1,6),(2,6),(5,8),(2,12)])
def test_polar_array_count_is_independent_of_target_ordinal(target,count):
    edit = parse_incremental_edit(f'将第{target}个图形做环形阵列，共{count}份，每60度')
    assert edit['instance'] == target
    assert edit['count'] == count
    assert edit['angle_degrees'] == 60


def test_chinese_quantity_and_missing_quantity():
    assert parse_incremental_edit('将第2个图形做环形阵列，共六份，每60度')['count'] == 6
    assert 'count' not in parse_incremental_edit('将第2个图形做环形阵列，每60度')
