import re
import pytest
from app.cad_length_units import LENGTH_UNIT_PATTERN
from app.agent_skills import parameterize_design, _template_layout_requirements
from app.conversation_memory import ConversationMemoryStore
from app.cad_construction_interpreter import parse_rule_construction_plan
from app.cad_construction import execute_construction_plan


@pytest.mark.parametrize('unit,value', [('毫米',20),('mm',20),('MM',20),('厘米',2),('cm',2),('米',.02),('m',.02)])
def test_equivalent_units_across_memory_parameters_and_layout(unit, value):
    text = f'矩形宽度{value}{unit}，高度{value}{unit}'
    memory = ConversationMemoryStore._extract_requirements(text)
    parameters = parameterize_design(text)['dimensions']
    for result in (memory, parameters):
        assert result['width_m'] == pytest.approx(.02)
        assert result['height_m'] == pytest.approx(.02)
    layout = _template_layout_requirements(f'两个矩形，间距{value}{unit}')
    assert layout['spacing_m'] == pytest.approx(.02)


@pytest.mark.parametrize('unit,scale', [('米',1),('m',1),('厘米',100),('cm',100),('毫米',1000),('mm',1000)])
def test_explicit_coordinate_units_scale_points_once_and_not_dimensions(unit, scale):
    text = f'画一个圆，圆心({2*scale},{3*scale})，半径150厘米，坐标单位为{unit}'
    plan = parse_rule_construction_plan(text)
    assert plan is not None
    result = execute_construction_plan(plan)
    circle = result['geometries'][0]
    assert circle['center'] == {'x':2000,'y':3000,'z':0}
    assert circle['radius'] == 1500


@pytest.mark.parametrize('shape', [
    '画一条线段，从(100,200)到(300,400)',
    '画一个矩形，左下角(100,200)，宽1米高2米',
    '画一条折线，(100,200)、(300,400)、(500,200)',
])
def test_separate_coordinate_unit_clause_applies_to_each_point(shape):
    plan = parse_rule_construction_plan(shape + '。坐标单位为厘米')
    assert plan is not None
    step = plan.model_dump()['steps'][0]
    points = [step[k] for k in ('origin','start','end') if k in step]
    points.extend(step.get('vertices') or [])
    assert points and points[0] == {'x':1,'y':2}


def test_conflicting_coordinate_units_do_not_produce_guessed_rule_plan():
    assert parse_rule_construction_plan('画一个圆，圆心(1,2)，半径1米。坐标单位毫米。坐标单位米') is None


def test_length_unit_tokens_are_not_english_prefixes():
    assert re.fullmatch(LENGTH_UNIT_PATTERN, 'mm')
    assert re.match(LENGTH_UNIT_PATTERN, 'mmeter') is None
    assert re.match(LENGTH_UNIT_PATTERN, 'meter') is None


@pytest.mark.parametrize('unit,scale', [('米',1),('厘米',100),('毫米',1000)])
def test_equivalent_explicit_coordinates_pass_source_acceptance_and_store_reload(tmp_path, unit, scale):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    text = f'画一个圆，圆心({2*scale},{3*scale})，半径150厘米，坐标单位为{unit}'
    result = interpret_construction_request(text)
    assert result['status'] == 'ready', result
    assert result['acceptance_summary']['status'] == 'passed'
    path = tmp_path / 'projects.json'
    committed = commit_construction_interpretation(text, result, store=CreativeProjectStore(path))
    variant = CreativeProjectStore(path).get(committed['project_id'])['variants'][0]
    assert candidate_is_accepted(variant)
    assert variant['geometries'][0]['center'] == {'x':2000,'y':3000,'z':0}
    assert variant['geometries'][0]['radius'] == 1500


@pytest.mark.parametrize('dimension',['半径150厘米','半径1500毫米','半径1.5米'])
def test_bare_coordinate_unit_is_not_inferred_from_local_circle_dimension(tmp_path,dimension):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    text='画一个圆，圆心(2,3)，'+dimension
    result=interpret_construction_request(text)
    assert result['status']=='ready',result
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(text,result,store=store)
    circle=CreativeProjectStore(store.path).get(saved['project_id'])['variants'][-1]['geometries'][0]
    assert circle['center']=={'x':2000,'y':3000,'z':0}
    assert circle['radius']==1500


def test_coordinate_declaration_on_separate_line_applies_to_primitive_acceptance():
    from app.cad_construction_interpreter import interpret_construction_request
    result=interpret_construction_request('画一个圆，圆心(200,300)，半径150厘米\n坐标单位厘米')
    assert result['status']=='ready',result
    assert result['trial_result']['geometries'][0]['center']=={'x':2000,'y':3000,'z':0}


def test_wrong_bare_coordinate_scale_is_still_rejected():
    from app.cad_source_acceptance import verify_single_round_primitive
    from app.cad_structure_contract import StructureContractError
    with pytest.raises(StructureContractError):
        verify_single_round_primitive('画一个圆，圆心(2,3)，半径150厘米',[
            {'id':1,'type':'circle','center':{'x':20,'y':30},'radius':1500}])


def test_diameter_unit_does_not_change_coordinate_measurement():
    from app.cad_source_acceptance import verify_single_round_primitive
    result=verify_single_round_primitive('画一个圆，圆心(2,3)，直径300厘米',[
        {'id':1,'type':'circle','center':{'x':2000,'y':3000},'radius':1500}])
    assert result['status']=='passed' and result['coverage']=='complete'
