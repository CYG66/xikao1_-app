import json
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup
from tests.test_unified_cad_entry import creation, SOURCE
from tests.test_unified_edit_authority import base,envelope,step
from app import agent_http_service as http
from app.schemas import AgentChatRequest
from app.conversation_memory import ConversationMemoryStore
from app.agent_run_store import AgentRunStore
from app.cad_edit_session import continuation, remember_edit


def test_raw_continuation_preserves_negation_without_legacy_parser():
    selection={'project_id':'p','variant_id':'v','scope':'entity','geometry_ids':[1]}
    pending=remember_edit(None,'绕原点旋转90度',{}, {'operation':'modify','drawing_selection':selection})
    project={'id':'p','variants':[{'id':'v'}],'design_base_variant_id':'v'}
    answer='不要逆时针，要顺时针'
    with patch('app.incremental_cad.parse_incremental_edit',side_effect=AssertionError('no lexical merge')):
        result=continuation(answer,{'pending_cad_edit':pending},'p',selection,lambda _:project,source_only=True)
    assert result['source_turns']==['绕原点旋转90度',answer]
    assert result['message']=='绕原点旋转90度\n'+answer
    assert continuation(answer,{'pending_cad_edit':pending},'p',{**selection,'variant_id':'stale'},lambda _:project,source_only=True) is None


@pytest.mark.parametrize('stream',[False,True])
def test_negative_generation_reaches_unified_model_and_cannot_fall_back(setup,tmp_path,stream):
    service,store,project,parent,route=base(setup)
    source='不要确认生成候选方案'
    request=AgentChatRequest(message=source,mode='advanced',conversation_id='negative-generation',project_id=project['id'])
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',ConversationMemoryStore(tmp_path/'memory.json')),patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')),patch.object(
            service,'_structured_review_text',return_value=json.dumps({'schema_version':'cad.unified-planning.v1','task':'not_cad'})) as model:
        if stream:
            events=list(http._agent_chat_stream_events(request))
            # The common context and streaming service share the semantic gate.
            assert model.called
        else:
            result=http.agent_chat(request)
            assert result['semantic_entry']=='unified'
            assert result['unified_planning']['task']=='not_cad'
    assert len(store.get(project['id'])['variants'])==1


def test_two_turn_direction_answer_uses_raw_sources_and_preserves_pivot(setup,tmp_path,monkeypatch):
    service,store,project,parent,route=base(setup,center_x=2)
    memory=ConversationMemoryStore(tmp_path/'memory.json')
    source='把选中的图形绕原点旋转90度'
    answer='不要逆时针，顺时针，以原点为基点'
    full=source+'\n'+answer
    request=lambda text: AgentChatRequest(message=text,mode='advanced',conversation_id='pending-direction',
        project_id=project['id'],variant_id=parent['id'],drawing_selection=route['drawing_selection'])
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',memory),patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')):
        with patch.object(service,'_structured_review_text',return_value=json.dumps({
                'schema_version':'cad.unified-planning.v1','task':'clarify','question':'请明确旋转方向。'})):
            first=http.agent_chat(request(source))
        assert first['clarification_required'],first
        assert memory.context('pending-direction')['pending_cad_edit']
        monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
        planned=envelope(full,[step('rotate',{'angle_degrees':-90,'pivot':'origin'},full)])
        planned['pending_resolution']='continue'
        with patch.object(service,'_structured_review_text',side_effect=[json.dumps(planned),json.dumps({
                'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]) as model:
            result=http.agent_chat(request(answer))
        assert result['ok'],result
        assert result['unified_planning']['original_request']==full
        assert model.call_count==2
    child=store.get(project['id'])['variants'][-1]
    assert child['id']!=parent['id']
    assert child['geometries'][0]['center']['y']==pytest.approx(-2000)
    assert result['cad_edit_contract']['intent_grounding']['source_turns']==[source,answer]


def test_positive_generation_still_uses_existing_project_after_unified_understanding(setup,tmp_path):
    service,store=setup
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',ConversationMemoryStore(tmp_path/'memory.json')),patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')):
        with patch.object(service,'_structured_review_text',return_value=json.dumps({
                'schema_version':'cad.unified-planning.v1','task':'clarify','question':'请确认是否生成。'})):
            first=http.agent_chat(AgentChatRequest(message=SOURCE,mode='advanced',conversation_id='positive-generation'))
        assert first['clarification_required']
        pid=first['project_id']
        with patch.object(service,'_structured_review_text',return_value=json.dumps(creation())) as model:
            result=http.agent_chat(AgentChatRequest(message='确认生成候选方案',mode='advanced',
                conversation_id='positive-generation',project_id=pid))
        assert result['ok'],result
        assert result['semantic_entry']=='unified' and model.called
        assert result['project_id']==pid
        assert len(store.list())==1 and len(store.get(pid)['variants'])==1
