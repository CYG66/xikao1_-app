import asyncio
from copy import deepcopy
import hashlib
import json
from unittest.mock import Mock, patch

import pytest
import app.agent_http_service as http
import app.agent_service as service_module
from app.agent_service import RobotAgentService, set_request_execution_context, reset_request_execution_context
from app.agent_run_store import AgentRunStore
from app.task_store import AgentTaskStore
from app.schemas import AgentChatRequest


def context(request='original'):
    value = {'request_id': request, 'project_id': None, 'operation': 'create', 'drawing_selection': None}
    value['sha256'] = hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return value


@pytest.mark.parametrize('streaming',[False,True])
def test_direct_chat_freezes_new_request_and_rejects_stale_prepared_context(tmp_path,streaming):
    from app.creative_projects import CreativeProjectStore
    from app.request_context import _REQUEST_EXECUTION_CONTEXT,execution_context_is_valid
    store=CreativeProjectStore(tmp_path/'projects.json')
    project=store.create('drawing','画一个矩形',{'shape':'generic_2d_cad'}, {}, [])
    route={'name':'drawing_design','tool_family':'cad','operation':'edit','selected_project_id':project['id']}
    service=RobotAgentService(restore_pending_actions=False);seen=[]
    def run(*args):
        seen.append(deepcopy(_REQUEST_EXECUTION_CONTEXT.get()))
        return {'ok':True}
    def stream(*args):
        yield {'type':'result',**run(*args)}
    def call(route):
        if streaming:return list(service.chat_stream('宽度改为6米',[],mode='advanced',route=route,user_id='owner'))[-1]
        return service.chat('宽度改为6米',[],mode='advanced',route=route)
    with patch.object(service_module,'get_creative_project_store',return_value=store), \
         patch.object(service,'_run_chat_stream_request' if streaming else '_run_chat_request',side_effect=stream if streaming else run) as execute:
        assert call(route)['ok']
        assert execution_context_is_valid(seen[0])
        assert seen[0]['project_id']==project['id']
        assert _REQUEST_EXECUTION_CONTEXT.get() is None
        store.update(project['id'],requirements={'shape':'generic_2d_cad','dimensions':{'width_m':8}})
        stale=call({**route,'execution_context':seen[0]})
        assert stale['reason']=='requirements_changed'
        assert execute.call_count==1


@pytest.mark.parametrize('close_error',[False,True])
def test_stream_context_is_frozen_per_request_and_restored_across_advances(close_error):
    from contextvars import Context
    from app.request_context import _REQUEST_EXECUTION_CONTEXT
    frozen=context();route={'execution_context':deepcopy(frozen)};observed=[]
    def upstream(*args,**kwargs):
        try:
            observed.append(deepcopy(_REQUEST_EXECUTION_CONTEXT.get()));yield {'type':'one'}
            observed.append(deepcopy(_REQUEST_EXECUTION_CONTEXT.get()));yield {'type':'two'}
        finally:
            observed.append(deepcopy(_REQUEST_EXECUTION_CONTEXT.get()))
            if close_error:raise RuntimeError('close failed')
    first=Context();second=Context()
    first.run(set_request_execution_context,{'ambient':'first'})
    second.run(set_request_execution_context,{'ambient':'second'})
    with patch.object(http.robot_agent,'chat_stream',side_effect=upstream):
        stream=http._chat_stream_with_execution_context('offline',[],mode='advanced',route=route,user_id='owner')
        assert first.run(next,stream)=={'type':'one'}
        route['execution_context']['request_id']='changed outside stream'
        assert second.run(next,stream)=={'type':'two'}
        if close_error:
            with pytest.raises(RuntimeError,match='close failed'):second.run(stream.close)
        else:second.run(stream.close)
    assert observed==[frozen,frozen,frozen]
    assert first.run(_REQUEST_EXECUTION_CONTEXT.get)=={'ambient':'first'}
    assert second.run(_REQUEST_EXECUTION_CONTEXT.get)=={'ambient':'second'}


@pytest.mark.parametrize('kind',['opaque','cycle','mixed_keys','surrogate'])
def test_malformed_context_rejected_without_serialization_exception(kind):
    from app.request_context import execution_context_is_valid
    value={'sha256':'not-a-valid-digest'}
    if kind=='opaque':value['payload']=object()
    elif kind=='cycle':value['payload']=value
    elif kind=='mixed_keys':value.update({1:'number','payload':'text'})
    else:value['payload']='\ud800'
    assert not execution_context_is_valid(value)
    assert http._execution_context_error({'name':'drawing_design','execution_context':value})['reason']=='snapshot_integrity'


def test_shared_context_check_keeps_prepared_route_stringification_policy():
    from app.request_context import execution_context_is_valid
    from datetime import date
    value={'date':date(2026,11,28)}
    value['sha256']=hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(',',':'),default=str).encode('utf-8')).hexdigest()
    assert execution_context_is_valid(value,stringify=True)
    assert not execution_context_is_valid(value)
    valid=context();before=deepcopy(valid)
    assert execution_context_is_valid(valid)
    assert execution_context_is_valid(valid,stringify=True)
    assert valid==before


def test_stream_checkpoint_survives_interruption_and_resumes_without_execution(tmp_path):
    frozen = context()
    prepared = {'history': [], 'memory_before': {}, 'navigation_result': None,
        'resolution': {}, 'model_message': 'offline', 'knowledge': {}, 'stale_guide': None,
        'route': {'name': 'drawing_design', 'tool_family': 'cad', 'operation': 'create',
                  'drawing_selection': None, 'execution_context': frozen}}
    upstream = Mock(configured=False, mode='local')
    upstream._project_id_from_route.return_value = None
    upstream.knowledge_context.return_value = {}
    upstream.runtime_context.return_value = {}
    upstream.enrich_result.side_effect = lambda result, *a: result
    upstream.chat_stream.side_effect = lambda *a, **k: iter([{'type': 'result', 'ok': True, 'message': 'offline'}])
    memory = Mock()
    memory.context.return_value = {}
    memory.remember.return_value = {}
    runs = AgentRunStore(tmp_path / 'runs.json')
    command = AgentChatRequest(message='offline', mode='advanced', client_id='owner')
    with patch.object(http, 'robot_agent', upstream), patch.object(http, 'conversation_memory', memory), \
         patch.object(http, 'agent_runs', runs), \
         patch.object(http, '_prepare_agent_chat_context', side_effect=lambda c: deepcopy(prepared)):
        event = list(http._agent_chat_stream_events(command, prepared=deepcopy(prepared)))[-1]
        assert json.loads(event)['execution_context'] == frozen
        with patch.object(http, '_finalize_run_result', side_effect=RuntimeError('interrupted')):
            response = http.agent_chat_stream(command)
            async def consume():
                async for _ in response.body_iterator:
                    pass
            # A background worker records failure rather than throwing through
            # the disconnected HTTP listener. The resumable checkpoint remains.
            asyncio.run(consume())
        run = runs.list()[0]
        assert run['checkpoint']['step_id'] == 'result_generated'
        assert run['checkpoint']['execution_context'] == frozen
        assert run['checkpoint']['prepared_context']['route']['execution_context'] == frozen
        # Reload the real checkpoint rather than depending on process memory.
        runs = AgentRunStore(runs.path)
        with runs._lock:
            runs._runs[run['id']]['state'] = 'paused'
            runs._save()
        with patch.object(http, 'agent_runs', runs), \
             patch.object(http, '_prepare_agent_chat_context', side_effect=AssertionError('Must not rebuild')), \
             patch.object(http, '_agent_chat', side_effect=AssertionError('Must not execute again')):
            resumed = http.resume_agent_run(run['id'], client_id='owner')
        assert resumed['ok'], resumed
        assert resumed['result']['resumed_step'] == 'finalize'
        assert resumed['result']['execution_context'] == frozen


@pytest.mark.parametrize('bad', ['missing', 'tampered'])
def test_resume_does_not_invent_missing_or_corrupt_context(tmp_path, bad):
    runs = AgentRunStore(tmp_path / 'runs.json')
    run = runs.create('offline', user_id='owner')
    frozen = context()
    frozen['request_id'] = 'changed'
    runs.set_checkpoint(run['id'], {'step_id': 'result_generated', 'result': {'ok': True},
        'execution_context': None if bad == 'missing' else frozen})
    with runs._lock:
        runs._runs[run['id']]['state'] = 'paused'
        runs._save()
    with patch.object(http, 'agent_runs', runs), patch.object(http, '_agent_chat') as execute:
        assert http.resume_agent_run(run['id'], client_id='owner')['ok'] is False
        execute.assert_not_called()


def test_confirmation_retry_preserves_original_context_over_current_request(tmp_path):
    service = RobotAgentService(restore_pending_actions=False)
    tasks = AgentTaskStore(tmp_path / 'tasks.json')
    blocked = {'ready': False, 'checks': [{'code': 'control_owner', 'ok': False, 'detail': 'offline'}]}
    frozen = context()
    with patch.object(service_module, 'agent_tasks', tasks), \
         patch.object(service_module, 'build_action_preflight', return_value=blocked), \
         patch.object(service, '_execute_confirmed', side_effect=AssertionError('Device forbidden')) as execute:
        token = set_request_execution_context(frozen)
        try:
            original = service._register_pending('drive_robot', {'linear': .1, 'angular': 0, 'duration_seconds': 1})
        finally:
            reset_request_execution_context(token)
        token = set_request_execution_context(context('unrelated'))
        try:
            first = service._confirm_impl(original['id'], True)
        finally:
            reset_request_execution_context(token)
        retry = first['pending_action']
        assert tasks.get(retry['id'])['execution_context'] == frozen
        assert retry['execution_context'] == frozen
        second = service._confirm_impl(retry['id'], True)
        assert second['retryable'] is True
        assert tasks.get(second['pending_action']['id'])['execution_context'] == frozen
        execute.assert_not_called()
