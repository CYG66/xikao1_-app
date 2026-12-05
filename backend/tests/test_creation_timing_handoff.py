import json
from pathlib import Path
from copy import deepcopy
import pytest
from app.cad_creation_intent import partition_creation_timing, primitive_creation_clauses


@pytest.mark.parametrize('prefix',['现在','接下来'])
def test_recorded_plan_formally_saves_without_rebuilding_geometry(prefix,tmp_path):
    from app.cad_construction import execute_construction_plan
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    row=json.loads((Path(__file__).parent/'fixtures/recorded_creation_timing.json').read_text(encoding='utf-8'))
    source=row['source'].replace('现在',prefix)
    expected=execute_construction_plan(row['payload']['plan'])['geometries']
    result=interpret_construction_request(source,lambda *_:deepcopy(row['payload']),force_structured_model=True)
    assert result['status']=='ready',result.get('source_acceptance')
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(source,result,store=store)
    variant=CreativeProjectStore(store.path).get(saved['project_id'])['variants'][-1]
    assert candidate_is_accepted(variant) and variant['geometries']==expected
    report=result['source_acceptance']['rectangle_acceptance']
    assert report['coverage']=='complete'
    assert any(i['kind']=='creation_timing' and i['text']==prefix for i in report['intent_evidence'])


@pytest.mark.parametrize('source',[
    '不要现在画矩形，宽240毫米、高120毫米。',
    '如果条件允许，现在画矩形。',
    '现在位置画矩形。',
    '只有现在画矩形才继续。'])
def test_negative_conditional_and_position_language_is_not_discarded(source):
    text,evidence=partition_creation_timing(source)
    assert text==source and not evidence


def test_original_spans_and_unknown_geometric_restrictions_are_retained():
    source='现在画矩形，宽240毫米、高120毫米，必须有两个孔。'
    text,evidence=partition_creation_timing(source)
    assert len(text)==len(source) and '必须有两个孔' in text
    assert source[evidence[0]['start']:evidence[0]['end']]=='现在'
    assert primitive_creation_clauses(source)[0]['evidence'].startswith('现在画矩形')
    from app.cad_rectangle_acceptance import verify_single_rectangle
    report=verify_single_rectangle(source,[{'id':1,'type':'polyline','closed':True,'vertices':[
        {'x':0,'y':0},{'x':240,'y':0},{'x':240,'y':120},{'x':0,'y':120}]}])
    assert report['coverage']=='partial' and '两个孔' in report['unconsumed_text']


def test_circle_reuses_the_same_interaction_partition():
    from app.cad_source_acceptance import verify_single_round_primitive
    report=verify_single_round_primitive('接下来画一个圆，坐标单位为毫米，圆心(100,50)，半径40毫米。',
        [{'id':1,'type':'circle','center':{'x':100,'y':50},'radius':40}])
    assert report['coverage']=='complete'
