from copy import deepcopy
from unittest.mock import patch

import pytest
import app.agent_http_service as http
from app.agent_run_store import AgentRunStore
from app.conversation_memory import ConversationMemoryStore
from app.creative_projects import CreativeProjectStore
from app.cad_construction_interpreter import interpret_construction_request
from app.schemas import AgentChatRequest


@pytest.fixture
def history(tmp_path):
    store = CreativeProjectStore(tmp_path / 'projects.json')
    memory = ConversationMemoryStore(tmp_path / 'memory.json')
    runs = AgentRunStore(tmp_path / 'runs.json')
    project = store.create('navigation', '画一个圆', requirements={'shape': 'circle'})
    def add(x, parent=None):
        interpreted = interpret_construction_request(f'画一个圆，圆心({x},0)，半径1米')
        assert interpreted['status'] == 'ready', interpreted
        trial = interpreted['trial_result']
        return store.add_variant(project['id'], 'circle', trial['geometries'], '',
            {'feasibility': trial['feasibility']}, [], parent_variant_id=parent,
            logical_objects=trial['logical_objects'], topology=trial['topology'],
            acceptance_summary=interpreted['acceptance_summary'])
    parent = add(0)
    child = add(2, parent['id'])
    assert child is not None
    store.begin_design_iteration(project['id'], child['id'])
    memory.remember('nav', '移动第1个图形', {'ok': True, 'project_id': project['id'],
        'variant': child, 'cad_edit_command': {'schema': 'cad.instance_edit.v1',
            'operation': 'translate', 'target_instance_id': 1,
            'parameters': {'dx_mm': 2000, 'dy_mm': 0}}})
    with patch.object(http, 'get_creative_project_store', return_value=store), \
         patch.object(http, 'conversation_memory', memory), patch.object(http, 'agent_runs', runs), \
         patch.object(http.robot_agent, 'chat', side_effect=AssertionError('Model forbidden')):
        yield store, memory, runs, project, parent, child


def test_real_agent_undo_redo_delivers_existing_verified_versions(history):
    store, memory, runs, project, parent, child = history
    for text, target in [('撤销刚才的修改', parent), ('重做', child)]:
        result = http.agent_chat(AgentChatRequest(message=text, mode='advanced', conversation_id='nav'))
        assert result['ok'], result
        assert result['variant']['id'] == target['id']
        assert result['candidate_visibility']['status'] == 'visible'
        assert result['history_binding']['verified'] is True
        assert result['rollback_verification']['verified'] is True
        reloaded = CreativeProjectStore(store.path).get(project['id'])
        assert reloaded['design_base_variant_id'] == target['id']
        assert len(reloaded['variants']) == 2
        assert next(v for v in reloaded['variants'] if v['id'] == target['id'])['geometries'] == target['geometries']
    assert all(r['state'] == 'completed' for r in runs.list())


@pytest.mark.parametrize('change', ['geometry', 'parent', 'project', 'evidence', 'duplicate'])
def test_same_id_does_not_authorize_different_snapshot(change):
    from tests.test_candidate_visibility_gate import _result
    result = _result()
    result['variant']['geometries'] = [{'id': 1, 'type': 'circle', 'center': {'x': 0, 'y': 0}, 'radius': 1000}]
    result['project']['variants'] = [deepcopy(result['variant'])]
    if change == 'geometry': result['variant']['geometries'][0]['radius'] = 2000
    elif change == 'parent': result['variant']['parent_variant_id'] = 'other'
    elif change == 'project': result['project']['id'] = 'other'
    elif change == 'evidence': result['project']['variants'][0]['acceptance_summary']['status'] = 'failed'
    else: result['project']['variants'].append(deepcopy(result['variant']))
    with patch.object(http.agent_runs, 'get', return_value={'project_id': 'project-1'}):
        output = http._bind_and_filter_candidate_visibility('r', result)
    assert output['candidate_visibility']['status'] == 'hidden'
    assert 'candidate_snapshot_mismatch' in output['candidate_visibility']['reason']


@pytest.mark.parametrize('change', ['message', 'geometry', 'source', 'target', 'revision'])
def test_history_flag_cannot_bypass_recomputed_binding(history, change):
    store, memory, runs, project, parent, child = history
    result = http._navigate_cad_candidate('撤销刚才的修改', memory.context('nav', []), 'nav')
    run = {'project_id': project['id'], 'source_variant_id': child['id'],
           'user_message': '撤销刚才的修改', 'created_at': '9999'}
    if change == 'message': run['user_message'] = '生成图形'
    elif change == 'geometry': result['variant']['geometries'][0]['radius'] += 1
    elif change == 'source': run['source_variant_id'] = 'wrong'
    elif change == 'target': result['cad_history_navigation']['to_variant_id'] = 'wrong'
    else:
        # The real store snapshot is corrupted; a response proof is insufficient.
        real_get = store.get
        def corrupt(pid):
            value = real_get(pid)
            next(v for v in value['variants'] if v['id'] == child['id'])['revision_contract']['after_snapshot']['sha256'] = 'wrong'
            return value
        with patch.object(store, 'get', side_effect=corrupt), patch.object(http.agent_runs, 'get', return_value=run):
            output = http._bind_and_filter_candidate_visibility('r', result)
        assert output['candidate_visibility']['status'] == 'hidden'
        return
    with patch.object(http.agent_runs, 'get', return_value=run):
        output = http._bind_and_filter_candidate_visibility('r', result)
    assert output['candidate_visibility']['status'] == 'hidden'


@pytest.mark.parametrize('which', ['parent', 'child'])
def test_corrupt_undo_snapshot_does_not_switch_active_version(history, which):
    store, memory, runs, project, parent, child = history
    real_get = store.get
    def corrupt(pid):
        value = real_get(pid)
        ident = parent['id'] if which == 'parent' else child['id']
        next(v for v in value['variants'] if v['id'] == ident)['geometries'][0]['radius'] += 1
        return value
    with patch.object(store, 'get', side_effect=corrupt), \
         patch.object(store, 'begin_design_iteration', wraps=store.begin_design_iteration) as switch:
        result = http._navigate_cad_candidate('撤销刚才的修改', memory.context('nav', []), 'nav')
    assert result['ok'] is False
    switch.assert_not_called()
    assert real_get(project['id'])['design_base_variant_id'] == child['id']


def test_old_candidate_without_history_proof_still_hidden(history):
    store, memory, runs, project, parent, child = history
    value = {'ok': True, 'project_id': project['id'], 'project': store.get(project['id']), 'variant': parent}
    run = {'project_id': project['id'], 'created_at': '9999', 'user_message': '生成图形'}
    with patch.object(http.agent_runs, 'get', return_value=run):
        output = http._bind_and_filter_candidate_visibility('r', value)
    assert output['candidate_visibility']['status'] == 'hidden'
