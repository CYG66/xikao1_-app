import io
import json
from types import SimpleNamespace
from unittest.mock import patch,PropertyMock
from app.agent_service import RobotAgentService
from app.request_context import agent_user_scope
from app.schemas import AgentConfigCommand


def test_flash_is_default_for_all_modes_and_request_payload():
    env={'XLINE_AGENT_PROVIDER':'deepseek','DEEPSEEK_MODEL':'','DEEPSEEK_BASE_MODEL':'',
         'DEEPSEEK_ADVANCED_MODEL':'','DEEPSEEK_CAD_PLANNING_MODEL':''}
    with patch.dict('os.environ',env),patch.object(RobotAgentService,'_load_config'),agent_user_scope(None):
        service=RobotAgentService(restore_pending_actions=False)
        assert service.model==service.base_model==service.advanced_model==service.cad_planning_model=='deepseek-flash'
        seen=[]
        def transport(payload):
            seen.append(payload)
            response={'choices':[{'message':{'content':'{}'},'finish_reason':'stop'}]}
            return None,SimpleNamespace(status=200,read=io.BytesIO(json.dumps(response).encode()).read,close=lambda:None)
        with patch.object(service,'_deepseek_response',side_effect=transport):
            service._deepseek_request([],tools=[],mode='base')
            service._deepseek_request([],tools=[],mode='advanced')
        assert all(p['model']=='deepseek-flash' and p['thinking']=={'type':'disabled'} for p in seen)
        assert AgentConfigCommand(mode='deepseek',model='deepseek-flash',cad_planning_model='deepseek-flash').cad_planning_model=='deepseek-flash'


def test_explicit_model_override_is_preserved():
    with patch.dict('os.environ',{'XLINE_AGENT_PROVIDER':'deepseek','DEEPSEEK_MODEL':'deepseek-chat',
        'DEEPSEEK_BASE_MODEL':'deepseek-chat','DEEPSEEK_ADVANCED_MODEL':'deepseek-reasoner',
        'DEEPSEEK_CAD_PLANNING_MODEL':'deepseek-reasoner'}),patch.object(RobotAgentService,'_load_config'),agent_user_scope(None):
        service=RobotAgentService(restore_pending_actions=False)
        assert service.base_model=='deepseek-chat'
        assert service.advanced_model==service.cad_planning_model=='deepseek-reasoner'


def test_reasoning_truncation_retries_and_remembers_flash_within_request():
    from app.structured_usage import structured_usage_scope
    service=RobotAgentService(restore_pending_actions=False)
    service.mode='deepseek'
    truncated={'choices':[{'finish_reason':'length','message':{'content':''}}]}
    completed={'choices':[{'finish_reason':'stop','message':{'content':'{}'}}]}
    with agent_user_scope(None),structured_usage_scope(), \
         patch.object(RobotAgentService,'configured',new_callable=PropertyMock,return_value=True), \
         patch.object(service,'_deepseek_request',side_effect=[truncated,completed,completed]) as request:
        assert service._structured_review_text([],mode='advanced',model_override='deepseek-reasoner')=='{}'
        assert service._structured_review_text([],mode='advanced',model_override='deepseek-reasoner')=='{}'
        assert [c.kwargs['model_override'] for c in request.call_args_list]==[
            'deepseek-reasoner','deepseek-flash','deepseek-flash']


def test_flash_override_disables_thinking_without_changing_default():
    service=RobotAgentService(restore_pending_actions=False)
    original=service.model
    seen=[]
    def transport(payload):
        seen.append(payload)
        response={'model':'deepseek-flash','choices':[{'message':{'content':'{}'},'finish_reason':'stop'}]}
        return None,SimpleNamespace(status=200,read=io.BytesIO(json.dumps(response).encode()).read,close=lambda:None)
    with patch.object(service,'_deepseek_response',side_effect=transport):
        result=service._deepseek_request([],tools=[],model_override='deepseek-flash',max_tokens_override=128)
    assert result['model']=='deepseek-flash'
    assert seen[0]['thinking']=={'type':'disabled'}
    assert service.model==original
