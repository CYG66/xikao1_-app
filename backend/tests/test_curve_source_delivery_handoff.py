from copy import deepcopy
import pytest

from app.cad_construction import execute_construction_plan
from app.cad_coordinate_requirements import verify_control_point_curve
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_construction_commit import commit_construction_interpretation
from app.cad_candidate_state import candidate_is_accepted
from app.creative_projects import CreativeProjectStore
from app.cad_creation_intent import local_creation_objects


def case(prefix='我想画',connector='依次为',separator='、'):
    points=[(-650,230),(180,2170),(1920,-830),(3140,610)]
    source=prefix+'一条三次贝塞尔曲线，控制点'+connector+separator.join(f'({x},{y})' for x,y in points)+'，坐标单位毫米。只生成预览，不执行小车。'
    plan={'units':'mm','steps':[{'op':'add_bezier','step_id':'curve','output_ref':'curve',
          'control_points':[{'x':x,'y':y} for x,y in points],
          'semantic':{'label':'曲线','object_type':'drawing_part'}}]}
    return source,plan


@pytest.mark.parametrize('prefix',['我想画','我希望绘制','请创建'])
@pytest.mark.parametrize('connector,separator',[('依次为','、'),('按顺序是','，'),('：',' '),('','')])
def test_source_curve_reuses_creation_and_preview_intents_without_geometry_changes(prefix,connector,separator):
    source,plan=case(prefix,connector,separator);gs=execute_construction_plan(plan)['geometries'];before=deepcopy(gs)
    proof=verify_control_point_curve(source,gs)
    assert proof['coverage']=='complete' and proof['delivery_intents'][0]['kind']=='preview_only'
    assert gs==before


@pytest.mark.parametrize('extra',['再画一个圆。','曲率不超过2。','整条曲线向右移动1米。'])
def test_source_preview_partition_does_not_consume_unverified_geometry_suffix(extra):
    source,plan=case();gs=execute_construction_plan(plan)['geometries']
    assert verify_control_point_curve(source+extra,gs)['coverage']=='partial'


def test_actual_source_commit_remains_exact_and_reloads_as_formal_candidate(tmp_path):
    source,plan=case();before=deepcopy(plan)
    result=interpret_construction_request(source,lambda *_:{'schema_version':'cad.construction-interpretation.v1',
      'is_construction_request':True,'confidence':.99,'evidence_text':[source],'plan':deepcopy(plan)},force_structured_model=True)
    assert result['status']=='ready',result
    store=CreativeProjectStore(tmp_path/'projects.json');saved=commit_construction_interpretation(source,result,store=store)
    project=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id']);variant=project['variants'][0]
    assert candidate_is_accepted(variant) and plan==before
    assert len(variant['geometries'])==1 and variant['geometries'][0]['degree']==3
    assert project['original_prompt']==source


@pytest.mark.parametrize('text',['我想把刚才的圆向右移动1米','我希望删除那个矩形'])
def test_creation_prefix_does_not_turn_historical_edits_into_new_drawings(text):
    assert not local_creation_objects(text)
