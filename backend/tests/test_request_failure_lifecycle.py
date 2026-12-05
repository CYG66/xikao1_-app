import io
import json
import time
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from app.agent_service import RobotAgentService


def service():
    value = RobotAgentService(restore_pending_actions=False)
    value.mode = 'deepseek'
    value.api_keys = {'deepseek': 'offline-placeholder'}
    value.model = value.base_model = value.advanced_model = 'deepseek-flash'
    return value


def response(events):
    body = b''.join(('data: ' + (event if isinstance(event, str) else json.dumps(event)) + '\n').encode() for event in events)
    return SimpleNamespace(status=200, readline=io.BytesIO(body).readline, close=Mock())


@pytest.mark.parametrize('ending,success', [
    ([], False), (['[DONE]'], False),
    ([{'error': {'message': 'offline failure'}}], False),
    ([{'choices': [{'finish_reason': 'tool_calls'}]}, {'error': {'message': 'late failure'}}], False),
    ([{'choices': [{'delta': {}, 'finish_reason': 'length'}]}], False),
    ([{'choices': [{'delta': {}, 'finish_reason': 'content_filter'}]}], False),
    ([{'choices': [{'delta': {}, 'finish_reason': 'tool_calls'}]}, '[DONE]'], True),
])
def test_incomplete_tool_stream_never_reaches_dispatch_and_releases_resources(ending, success):
    value = service()
    tool = {'choices': [{'delta': {'tool_calls': [{'index': 0, 'id': 't',
        'function': {'name': 'parameterize_design', 'arguments': '{"request":"rectangle"}'}}]}}]}
    transport_response = response([tool] + ending)
    connection = SimpleNamespace(sock=None, close=Mock())
    route = {'name': 'drawing_design', 'operation': 'create', 'tool_family': 'cad'}
    lease = Mock()
    lease.__enter__ = Mock()
    lease.__exit__ = Mock()
    with ExitStack() as stack:
        stack.enter_context(patch.object(value, '_deepseek_response', return_value=(connection, transport_response)))
        stack.enter_context(patch.object(value, '_system_context', return_value='offline'))
        stack.enter_context(patch.object(value, '_stale_project_guard', return_value=None))
        stack.enter_context(patch.object(value, '_pending_design_followup', return_value=None))
        stack.enter_context(patch.object(value, '_apply_design_requirement_followup', return_value=None))
        stack.enter_context(patch.object(value, '_run_advanced_cad_pipeline', return_value=(route, None)))
        stack.enter_context(patch('app.agent_service.user_request_limiter.acquire', return_value=lease))
        dispatch = stack.enter_context(patch.object(value, '_streamed_tool_result', return_value={'ok': True}))
        if success:
            assert list(value._chat_stream_impl('offline', [], mode='advanced', route=route))[-1]['ok']
            dispatch.assert_called_once()
        else:
            with pytest.raises(RuntimeError):
                list(value._chat_stream_impl('offline', [], mode='advanced', route=route))
            dispatch.assert_not_called()
    transport_response.close.assert_called_once()
    connection.close.assert_called_once()
    lease.__exit__.assert_called_once()


@pytest.mark.parametrize('ending', [[], ['[DONE]'], [{'error': {'message': 'failed'}}]])
def test_structured_stream_shares_failure_contract(ending):
    value = service()
    stream = response([{'choices': [{'delta': {'content': '{}'}}]}] + ending)
    with patch.object(value, '_deepseek_response', return_value=(None, stream)):
        with pytest.raises(RuntimeError):
            value._deepseek_request([], tools=[], stream_structured=True)
    stream.close.assert_called_once()


def test_socket_timeout_wrapper_uses_response_socket_fallback():
    value = service()
    sock = Mock()
    stream = SimpleNamespace(fp=SimpleNamespace(raw=SimpleNamespace(_sock=sock)))
    value._set_deepseek_socket_timeout(SimpleNamespace(sock=None), time.monotonic() + 10, response=stream)
    sock.settimeout.assert_called_once()


def test_empty_response_without_project_does_not_crash_or_construct():
    value = service()
    with patch.object(value, '_formal_cad_construction') as construct:
        assert value._recover_candidate_after_empty_response({}, 'advanced') is None
    construct.assert_not_called()


def test_empty_response_reuses_formal_constructor_for_existing_complete_project():
    value = service()
    project = {'id': 'p', 'missing_parameters': [], 'requirements': {}}
    store = Mock()
    store.get.return_value = project
    with patch('app.agent_service.get_creative_project_store', return_value=store), \
         patch.object(value, '_formal_cad_construction', return_value={'ok': False, 'message': 'not accepted'}) as construct:
        result = value._recover_candidate_after_empty_response({'selected_project_id': 'p'}, 'advanced')
    assert result['ok'] is False
    assert construct.call_args.args[1]['selected_project_id'] == 'p'
    store.update.assert_not_called()
