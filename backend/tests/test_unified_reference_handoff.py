import json
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup,creation
from app.schemas import AgentChatRequest
from app.conversation_memory import ConversationMemoryStore


@pytest.mark.parametrize('stream',[False,True])
def test_http_ambiguous_local_reference_reaches_unified_model_and_saves(setup,tmp_path,monkeypatch,stream):
    from app import agent_http_service as http
    from app.cad_candidate_state import candidate_is_accepted
    service,store=setup;monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    source='请给我一个圆。这个圆圆心(0,0)，半径1米。'
    verifier={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':'circle','source_id':'user-1','quote':source,'tool':'circle',
            'expected_mm':{'center_x':0,'center_y':0,'radius':1000}}]}
    audit={'verdict':'complete','missing_requirements':[],'unsupported_claims':[],'required_relations':[]}
    seen=[];replies=iter([creation(source),verifier,audit])
    def model(messages,**kwargs):seen.append(messages);return json.dumps(next(replies))
    memory=ConversationMemoryStore(tmp_path/'memory.json')
    command=AgentChatRequest(message=source,mode='advanced',conversation_id='local-new')
    with patch.object(http,'robot_agent',service),patch.object(http,'conversation_memory',memory),\
         patch.object(http,'get_creative_project_store',return_value=store),\
         patch.object(service,'knowledge_context',return_value={}),patch.object(service,'_stale_project_guard',return_value=None),\
         patch.object(service,'_structured_review_text',side_effect=model):
        if stream:
            events=[json.loads(line) for line in http._agent_chat_stream_events(command)]
            result=next(e for e in reversed(events) if e['type']=='result')
        else:result=http._agent_chat(command)
    assert len(seen)==3
    assert json.loads(seen[0][-1]['content'])['scene']['unresolved_reference']
    assert result['ok'],result
    assert candidate_is_accepted(store.get(result['project_id'])['variants'][-1])


@pytest.mark.parametrize('task',['modify','not_cad','clarify'])
@pytest.mark.parametrize('default_scene',[False,True])
def test_unresolved_history_cannot_be_converted_into_bound_edit(setup,task,default_scene):
    service,store=setup;source='把之前的圆半径改为150毫米'
    envelope={'schema_version':'cad.unified-planning.v1','task':task,'requirements':[]}
    if task=='modify':
        envelope.update(requirements=[{'source_text':'半径改为150毫米','contract_paths':['edit.parameters.value_mm']}],
            edit={'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'resize',
                'target':{'scope':'unresolved'},'parameters':{'dimension':'radius','value_mm':150},
                'evidence_text':[source],'confidence':1})
    if task=='clarify':envelope['question']='请先选择需要修改的圆。'
    route={'name':'drawing_design','user_message':source,'_deferred_object_memory_clarification':
        {'question':'请明确你指的是哪个对象。','candidates':[]}}
    with patch.object(service,'_structured_review_text',return_value=json.dumps(envelope)),\
         patch.object(service,'_cad_planning_scene',return_value={'editable_version':default_scene}),\
         patch.object(service,'_apply_cad_edit_commands',side_effect=AssertionError('Must not execute unresolved edit')):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['clarification_required']
    assert not any(p.get('variants') for p in store.list())


@pytest.mark.parametrize('entry,mode,message,decision,deferred',[
    ('current','advanced','请给我两个圆。它们相切。','',False),
    ('unified','base','请给我两个圆。它们相切。','',False),
    ('unified','advanced','让小车移动一米','',False),
    ('unified','advanced','回到上一版','cad_history_navigation',False),
    ('unified','advanced','请给我两个圆。它们相切。','',True)])
def test_only_eligible_semantic_ambiguity_is_deferred(setup,monkeypatch,entry,mode,message,decision,deferred):
    from app import agent_http_service as http
    service,_=setup;monkeypatch.setenv('XLINE_CAD_SEMANTIC_ENTRY',entry)
    command=AgentChatRequest(message=message,mode=mode)
    route={'name':'drawing_design','decision_source':decision}
    with patch.object(http,'robot_agent',service):
        http._apply_object_memory_clarification(command,route,{'ambiguous':True,'question':'请选对象。','candidates':[]})
    assert bool(route.get('_deferred_object_memory_clarification'))==deferred
    assert route['clarification_required'] is not deferred
