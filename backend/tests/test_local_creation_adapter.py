from unittest.mock import patch
import pytest
import app.agent_service as module
from app.agent_service import RobotAgentService
from app.creative_projects import CreativeProjectStore
from app.cad_candidate_state import candidate_is_accepted


@pytest.mark.parametrize('text',[
    '画一个圆，圆心(0,0)，半径1米，坐标单位米',
    '画一个矩形，左下角(0,0)，宽5米高3米，坐标单位米',
])
def test_local_creation_uses_formal_acceptance_and_real_store(tmp_path,text):
    store=CreativeProjectStore(tmp_path/'projects.json')
    service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'get_creative_project_store',return_value=store):
        result=service._local_intent(text,allow_design=True,mode='advanced')
    assert result['ok'],result
    projects=CreativeProjectStore(store.path).list()
    assert len(projects)==1 and len(projects[0]['variants'])==1
    candidate=projects[0]['variants'][0]
    assert candidate_is_accepted(candidate)
    assert candidate['construction_record']


@pytest.mark.parametrize('text',['规划一个 5×3 米矩形','设计一个半径200米的圆形划线图纸'])
def test_local_creation_never_claims_saved_candidate_when_formal_entry_clarifies(tmp_path,text):
    store=CreativeProjectStore(tmp_path/'projects.json')
    service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'get_creative_project_store',return_value=store):
        result=service._local_intent(text,allow_design=True,mode='advanced')
    assert not result['ok']
    assert result.get('clarification')
    assert not any(p['variants'] for p in store.list())
    assert '已生成完整候选' not in result['message']


def test_legacy_entry_propagates_formal_failure_without_second_writer():
    service=RobotAgentService(restore_pending_actions=False)
    failure={'ok':False,'message':'rejected by acceptance'}
    with patch.object(service,'_formal_cad_construction',return_value=failure) as formal, \
         patch.object(module,'persist_candidate_variant',side_effect=AssertionError('Second writer forbidden')):
        assert service._local_intent('设计一个半径200米的圆形划线图纸',allow_design=True,mode='advanced') is failure
    formal.assert_called_once()


def test_large_circle_uses_native_geometry_and_formal_store(tmp_path):
    store=CreativeProjectStore(tmp_path/'projects.json')
    service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'get_creative_project_store',return_value=store):
        result=service._local_intent('画一个圆，圆心(0,0)，半径200米，坐标单位米',
                                    allow_design=True,mode='advanced')
    assert result['ok'],result
    restored=CreativeProjectStore(store.path).list()
    assert len(restored)==1 and len(restored[0]['variants'])==1
    candidate=restored[0]['variants'][0]
    assert candidate_is_accepted(candidate)
    assert len(candidate['geometries'])==1
    assert candidate['geometries'][0]['type']=='circle'
    assert candidate['geometries'][0]['radius']==200000


@pytest.mark.parametrize('prefix',['新建 CAD 图纸，','创建一张CAD图纸：',''])
def test_creation_scope_prefix_retains_same_circle_delivery(tmp_path,prefix):
    store=CreativeProjectStore(tmp_path/'projects.json')
    service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'get_creative_project_store',return_value=store):
        result=service._local_intent(prefix+'画一个圆，圆心(0,0)，半径1米，坐标单位米',
                                    allow_design=True,mode='advanced')
    assert result['ok'],result
    fresh=CreativeProjectStore(store.path).list()[0]['variants'][-1]
    assert candidate_is_accepted(fresh)
    assert fresh['geometries'][0]['radius']==1000


def test_creation_prefix_does_not_consume_extra_unmeasured_requirements():
    from app.cad_source_acceptance import verify_single_round_primitive
    geometry=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':1000}]
    source='新建 CAD 图纸，画一个圆，圆心(0,0)，半径1米，坐标单位米，再画一个圆'
    result=verify_single_round_primitive(source,geometry)
    assert result.get('coverage')!='complete'


def test_layout_reference_never_enters_creation_requirement_merger(tmp_path):
    store=CreativeProjectStore(tmp_path/'projects.json')
    project=store.create('courts','规划两个标准篮球场',
                         {'shape':'basketball','quantity':2}, {}, [])
    before=store.get(project['id'])
    service=RobotAgentService(restore_pending_actions=False)
    route={'mode':'advanced','decision_source':'drawing_layout_followup',
           'selected_project_id':project['id']}
    with patch.object(module,'get_creative_project_store',return_value=store):
        assert service._apply_design_requirement_followup('长边并排，间距预留一个停车位大小',route) is None
    assert store.get(project['id'])==before
