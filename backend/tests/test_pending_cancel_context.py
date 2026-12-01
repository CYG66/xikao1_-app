from unittest.mock import patch
import pytest
import app.agent_service as module
from app.agent_service import RobotAgentService
from app.task_store import AgentTaskStore


@pytest.mark.parametrize('stage',['preflight','execution','verification'])
def test_confirmation_exception_becomes_terminal_and_cannot_execute_again(tmp_path,stage):
    from tests.test_frozen_context_handoff import context
    tasks=AgentTaskStore(tmp_path/'tasks.json');service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'agent_tasks',tasks):
        pending=service._register_pending('drive_robot',{'linear':.1,'angular':0,'duration_seconds':1},execution_context=context())
        with patch.object(module,'build_action_preflight',side_effect=RuntimeError('preflight failed') if stage=='preflight' else None,
                          return_value={'ready':True,'checks':[]}), \
             patch.object(service,'_execute_confirmed',side_effect=RuntimeError('execution failed') if stage=='execution' else None,
                          return_value={'ok':True}) as execute, \
             patch.object(service,'_validate_tool_result',side_effect=RuntimeError('verification failed')):
            result=service._confirm_impl(pending['id'],True)
            assert not result['ok'] and result['failure_stage']==stage
            assert tasks.get(pending['id'])['state']=='failed'
            assert service._confirm_impl(pending['id'],True)['idempotent_replay']
            assert execute.call_count==(0 if stage=='preflight' else 1)
        assert AgentTaskStore(tmp_path/'tasks.json').get(pending['id'])['state']=='failed'


def test_failed_pending_registration_leaves_no_memory_or_durable_task(tmp_path):
    tasks=AgentTaskStore(tmp_path/'tasks.json');service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'agent_tasks',tasks),patch.object(tasks,'_save',side_effect=OSError('disk failure')):
        with pytest.raises(OSError):
            service._register_pending('drive_robot',{'linear':.1,'angular':0,'duration_seconds':1})
    assert service.pending=={}
    assert tasks.list()==[]
    assert AgentTaskStore(tmp_path/'tasks.json').list()==[]


def test_failed_execution_claim_can_retry_without_executing(tmp_path):
    from tests.test_frozen_context_handoff import context
    tasks=AgentTaskStore(tmp_path/'tasks.json');service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'agent_tasks',tasks),patch.object(service,'_execute_confirmed') as execute:
        pending=service._register_pending('drive_robot',{'linear':.1,'angular':0,'duration_seconds':1},execution_context=context())
        before=tasks.get(pending['id'])
        with patch.object(tasks,'_save',side_effect=OSError('disk failure')):
            with pytest.raises(OSError):service._confirm_impl(pending['id'],True)
        execute.assert_not_called()
        assert tasks.get(pending['id'])==before
        assert AgentTaskStore(tmp_path/'tasks.json').get(pending['id'])==before
        assert service._confirm_impl(pending['id'],False)['ok']


@pytest.mark.parametrize('second_service',[False,True])
@pytest.mark.parametrize('second_approval',[False,True])
def test_competing_confirmation_executes_and_writes_once(tmp_path,second_service,second_approval):
    from contextlib import nullcontext
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from copy import deepcopy
    from app.drawing_versions import DrawingVersionStore
    from tests.test_frozen_context_handoff import context
    tasks=AgentTaskStore(tmp_path/'tasks.json');versions=DrawingVersionStore(tmp_path/'versions.json')
    first=RobotAgentService(restore_pending_actions=False)
    second=RobotAgentService(restore_pending_actions=False) if second_service else first
    entered=Event();release=Event();armed=Event();preflights=[]
    def preflight(*args):
        if not armed.is_set():return {'ready':True,'checks':[]}
        preflights.append(True)
        if len(preflights)==1:
            entered.set()
            assert release.wait(5)
        return {'ready':True,'checks':[]}
    def execute(*args,**kwargs):
        saved=versions.save(tmp_path/'cad','confirmed',{'unit':'mm','lines':[
            {'id':1,'type':'line','start':{'x':0,'y':0},'end':{'x':1000,'y':0}}]},'confirmation-test')
        return {'ok':True,'message':'saved','file_name':saved['file_name']}
    with patch.object(module,'agent_tasks',tasks),patch.object(module,'build_action_preflight',side_effect=preflight), \
         patch.object(first,'_execute_confirmed',side_effect=execute) as executed, \
         patch.object(first,'_validate_tool_result',return_value={'status':'success'}):
        pending=first._register_pending('drive_robot',{'linear':.1,'angular':0,'duration_seconds':1},execution_context=context())
        armed.set()
        if second_service:
            # A stale local cache must not override the store's in-flight state.
            second.pending[pending['id']]=deepcopy(first.pending[pending['id']])
        with patch.object(second,'_execute_confirmed',side_effect=execute) if second_service else nullcontext():
            with ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(first._confirm_impl,pending['id'],True)
                assert entered.wait(5)
                try:
                    duplicate=second._confirm_impl(pending['id'],second_approval)
                    assert duplicate.get('in_progress')
                finally:release.set()
                assert future.result(timeout=5)['ok']
        assert executed.call_count==1
        assert len(preflights)==1
        assert first._confirm_impl(pending['id'],True)['idempotent_replay']
    assert len(DrawingVersionStore(tmp_path/'versions.json').list())==1
    assert AgentTaskStore(tmp_path/'tasks.json').get(pending['id'])['state']=='completed'


@pytest.mark.parametrize('approved',[False,True])
@pytest.mark.parametrize('kind',['opaque','cycle'])
def test_malformed_in_memory_context_can_cancel_but_never_execute(tmp_path,approved,kind):
    from tests.test_frozen_context_handoff import context
    tasks=AgentTaskStore(tmp_path/'tasks.json')
    service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'agent_tasks',tasks),patch.object(service,'_execute_confirmed') as execute:
        pending=service._register_pending('drive_robot',{'linear':.1,'angular':0,'duration_seconds':1},
                                          execution_context=context())
        malformed={'sha256':'bad'}
        malformed['payload']=object() if kind=='opaque' else malformed
        service.pending[pending['id']].execution_context=malformed
        # Exercise the supported legacy in-memory adapter branch. Persisted
        # snapshots are already covered by the ownership/restart tests below.
        with patch.object(tasks,'get',return_value=None):
            result=service._confirm_impl(pending['id'],approved)
        assert result['ok'] is (not approved)
        assert tasks.get(pending['id'])['state']==('failed' if approved else 'cancelled')
        execute.assert_not_called()


@pytest.mark.parametrize('snapshot',[None, {'request_id':'changed','sha256':'wrong'}])
@pytest.mark.parametrize('restore',[False,True])
@pytest.mark.parametrize('approved',[False,True])
def test_cancel_does_not_need_executable_context_but_approval_does(tmp_path,snapshot,restore,approved):
    tasks=AgentTaskStore(tmp_path/'tasks.json')
    service=RobotAgentService(restore_pending_actions=False)
    with patch.object(module,'agent_tasks',tasks),patch.object(module,'current_agent_user_id',return_value='owner'), \
         patch.object(service,'_execute_confirmed',side_effect=AssertionError('Execution forbidden')) as execute:
        pending=service._register_pending('drive_robot',{'linear':.1,'angular':0,'duration_seconds':1},
                                          execution_context=snapshot)
        if restore:
            service.pending.clear()
        denied=service._confirm_impl(pending['id'],False,client_id='other')
        assert not denied['ok']
        assert tasks.get(pending['id'])['state']=='pending_confirmation'
        result=service._confirm_impl(pending['id'],approved,client_id='owner')
        assert result['ok'] is (not approved)
        if not approved:
            assert tasks.get(pending['id'])['state']=='cancelled'
            replay=service._confirm_impl(pending['id'],True,client_id='owner')
            assert replay['idempotent_replay']
            denied_replay=service._confirm_impl(pending['id'],True,client_id='other')
            assert not denied_replay['ok']
            assert 'idempotent_replay' not in denied_replay
        execute.assert_not_called()
