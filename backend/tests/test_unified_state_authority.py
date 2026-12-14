import json
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup
from tests.test_unified_edit_authority import base,envelope,step
from app import agent_http_service as http
from app.conversation_memory import ConversationMemoryStore
from app.agent_run_store import AgentRunStore
from app.schemas import AgentChatRequest


def test_reviewed_history_navigation_and_negation_use_existing_version_edges(setup,tmp_path):
    service,store,project,parent,route=base(setup)
    memory=ConversationMemoryStore(tmp_path/'memory.json')
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',memory),patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')):
        req=lambda text,vid: AgentChatRequest(message=text,mode='advanced',conversation_id='state-test',
            project_id=project['id'],variant_id=vid,drawing_selection={'scope':'entity',
                'project_id':project['id'],'variant_id':vid,'geometry_ids':[1]})
        source='把选中的圆向右移动100毫米'
        with patch.object(service,'_structured_review_text',return_value=json.dumps(envelope(source,[
                step('translate',{'dx_mm':100,'dy_mm':0},source)]))):
            edited=http.agent_chat(req(source,parent['id']))
        assert edited['ok'],edited
        child=store.get(project['id'])['variants'][-1]
        assert child['id']!=parent['id']
        store.begin_design_iteration(project['id'],child['id'])
        for text,action,target in [('不要撤销上一步',None,child),
                ('请退回这次改动之前的版本','undo',parent),('先别重做',None,parent),
                ('请重新应用刚刚退回的改动','redo',child)]:
            payload={'schema_version':'cad.unified-planning.v1','task':'state_action' if action else 'not_cad'}
            if action:payload['state_action']=action
            replies=[json.dumps(payload)]
            if action:replies.append(json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]}))
            active=store.get(project['id'])['design_base_variant_id']
            with patch.object(service,'_structured_review_text',side_effect=replies) as model:
                result=http.agent_chat(req(text,active))
            assert result['ok'],result
            assert model.call_count==(2 if action else 1)
            assert store.get(project['id'])['design_base_variant_id']==target['id']
            assert len(store.get(project['id'])['variants'])==2
            if action:
                assert result['history_binding']['verified']
                assert result['candidate_visibility']['status']=='visible'


def test_cancel_clarification_does_not_execute_or_cancel_tokens(setup,tmp_path):
    service,store,project,parent,route=base(setup)
    memory=ConversationMemoryStore(tmp_path/'memory.json')
    memory.remember('cancel-test','旋转90度',{'clarification_required':True},
        {'operation':'modify','drawing_selection':route['drawing_selection']})
    assert memory.context('cancel-test')['pending_cad_edit']
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',memory),patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')),patch.object(
            service,'_structured_review_text',side_effect=[json.dumps({'schema_version':'cad.unified-planning.v1',
                'task':'state_action','state_action':'cancel_clarification'}),json.dumps({
                'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=http.agent_chat(AgentChatRequest(message='这次修改先不做了',mode='advanced',conversation_id='cancel-test',
            project_id=project['id'],variant_id=parent['id'],drawing_selection=route['drawing_selection']))
    assert result['ok'],result
    assert not memory.context('cancel-test')['pending_cad_edit']
    assert len(store.get(project['id'])['variants'])==1


def test_task_replacement_does_not_execute_or_retain_old_rotation(setup,tmp_path):
    service,store,project,parent,route=base(setup,center_x=2)
    memory=ConversationMemoryStore(tmp_path/'memory.json')
    old='把选中的圆绕原点旋转90度'
    memory.remember('switch-test',old,{'clarification_required':True},
        {'operation':'modify','drawing_selection':route['drawing_selection']})
    latest='不转了，改成把选中的圆向右平移100毫米'
    planned=envelope(latest,[step('translate',{'dx_mm':100,'dy_mm':0},latest)])
    planned['pending_resolution']='replace'
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',memory),patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')),patch.object(
            service,'_structured_review_text',side_effect=[json.dumps(planned),json.dumps({
                'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=http.agent_chat(AgentChatRequest(message=latest,mode='advanced',conversation_id='switch-test',
            project_id=project['id'],variant_id=parent['id'],drawing_selection=route['drawing_selection']))
    assert result['ok'],result
    child=store.get(project['id'])['variants'][-1]
    assert child['geometries'][0]['center']['x']==2100
    assert child['geometries'][0]['center']['y']==0
    assert result['unified_planning']['original_request']==latest
    assert result['cad_edit_contract']['source_text']==latest
    assert result['cad_edit_contract']['intent_grounding'].get('source_turns') is None
    assert not memory.context('switch-test')['pending_cad_edit']
