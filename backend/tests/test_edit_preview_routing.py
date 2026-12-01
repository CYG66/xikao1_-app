from copy import deepcopy
import json
from pathlib import Path
import pytest
from app.incremental_cad import parse_incremental_edit
from app.cad_edit_session import fresh_creation


@pytest.mark.parametrize('text',[
    '把圆的半径改为460毫米，其他图形保持不变。',
    '将左圆的半径改为510毫米，圆心不动，其他图形保持不变。',
    '将下矩形整体向右移动230毫米，尺寸不变，其他图形保持不变。',
])
def test_delivery_intent_does_not_turn_an_edit_into_creation_or_drive(text):
    full=text+'只生成预览，不执行小车。'
    assert parse_incremental_edit(full)==parse_incremental_edit(text)
    assert parse_incremental_edit(full) is not None
    assert not fresh_creation(full)
    assert parse_incremental_edit(full+'执行小车。') is None


@pytest.mark.parametrize('with_variant',[True,False])
@pytest.mark.parametrize('creation',[False,True])
def test_bound_context_preserves_creation_and_explicit_edits(with_variant,creation,monkeypatch,tmp_path):
    from app import agent_http_service as http
    from app.agent_service import RobotAgentService
    from app.schemas import AgentChatRequest
    from app.creative_projects import CreativeProjectStore
    from app.conversation_memory import ConversationMemoryStore
    fixture=Path(__file__).parent/'fixtures/edit_transport_parent.json'
    target=tmp_path/'projects.json';target.write_bytes(fixture.read_bytes())
    store=CreativeProjectStore(target);project=store.list()[0]
    monkeypatch.setattr(http,'get_creative_project_store',lambda:store)
    monkeypatch.setattr('app.agent_service.get_creative_project_store',lambda:store)
    monkeypatch.setattr(http,'conversation_memory',ConversationMemoryStore(tmp_path/'memory.json'))
    service=RobotAgentService(restore_pending_actions=False)
    monkeypatch.setattr(service,'resolve_intent',lambda *a,**k:{'name':'drawing_design','operation':'create','tool_family':'cad'})
    monkeypatch.setattr(service,'knowledge_context',lambda *a,**k:{})
    monkeypatch.setattr(http,'robot_agent',service)
    before=deepcopy(store.get(project['id']))
    body={'message':'将左圆的半径改为510毫米，圆心不动。只生成预览，不执行小车。',
          'mode':'advanced','conversation_id':'bound-test','project_id':project['id']}
    if with_variant:body['variant_id']=project['variants'][0]['id']
    if creation:
        body['message']='画一个圆，圆心(0,0)，半径1米，坐标单位米'
        if with_variant:
            body['drawing_selection']={'scope':'entity','geometry_ids':[1],
                'project_id':project['id'],'variant_id':body['variant_id']}
    prepared=http._prepare_agent_chat_context(AgentChatRequest(**body))
    assert prepared['route']['operation']==('modify' if with_variant and not creation else 'create')
    if with_variant and not creation:
        assert prepared['route']['decision_source']=='incremental_cad_edit'
        assert prepared['route']['resolved_edit']['value_mm']==510
    assert store.get(project['id'])==before
