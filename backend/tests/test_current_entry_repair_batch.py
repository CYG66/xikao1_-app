from copy import deepcopy
import json,math
from pathlib import Path
from unittest.mock import patch
import pytest
from app.drawing_store import _sample_spline,_close_if_needed
from app.cad_edit_session import fresh_creation


def test_periodic_preview_seam_has_no_roundoff_edge_and_preserves_controls():
    g={'type':'spline','degree':4,'periodic':True,'closed':True,
       'control_points':[{'x':x,'y':y} for x,y in [(0,0),(1000,2000),(2000,-1000),(3000,2000),(4000,0)]]}
    before=deepcopy(g);ps=_sample_spline(g)
    assert g==before and ps[-1]==ps[0]
    assert math.dist(ps[-2],ps[0])>1e-6
    a=[ps[0][i]-ps[-2][i] for i in [0,1]];b=[ps[1][i]-ps[0][i] for i in [0,1]]
    angle=math.degrees(math.acos(max(-1,min(1,sum(x*y for x,y in zip(a,b))/(math.hypot(*a)*math.hypot(*b))))))
    assert angle<15
    # A real gap still needs its closing segment; open paths are untouched.
    points=[[0,0],[1,1],[0,1e-6]]
    assert len(_close_if_needed(deepcopy(points),{'closed':True}))==4
    assert _close_if_needed(deepcopy(points),{'closed':False})==points


def test_recorded_parameter_confirmation_uses_existing_addition_writer(tmp_path,monkeypatch):
    from app import agent_http_service as http
    from app.agent_service import RobotAgentService
    from app.creative_projects import CreativeProjectStore
    from app.conversation_memory import ConversationMemoryStore
    from app.agent_run_store import AgentRunStore
    from app.schemas import AgentChatRequest
    fixture=json.loads((Path(__file__).parent/'fixtures/recorded_template_addition_followup.json').read_text(encoding='utf-8'))
    path=tmp_path/'projects.json';path.write_text(json.dumps(fixture['store']),encoding='utf-8')
    store=CreativeProjectStore(path);body=fixture['request'];pid=body['project_id']
    parent=deepcopy(store.get(pid)['variants'][-1])
    assert not fresh_creation(body['message'])
    assert fresh_creation('新建图纸，画一个圆')
    service=RobotAgentService(restore_pending_actions=False)
    monkeypatch.delenv('XLINE_CAD_SEMANTIC_ENTRY',raising=False)
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch(
            'app.agent_service.get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',ConversationMemoryStore(tmp_path/'memory.json')),patch.object(
            http,'agent_runs',AgentRunStore(tmp_path/'runs.json')),patch.object(
            service,'_structured_review_text',side_effect=AssertionError('Existing contract is sufficient')):
        result=http.agent_chat(AgentChatRequest.model_validate(body))
    assert result['ok'],result
    assert result['project_id']==pid
    child=result['variant'];old={g['id']:g for g in parent['geometries']}
    assert child['parent_variant_id']==parent['id']
    assert len(child['geometries'])==len(old)+2
    assert all(g==old[g['id']] for g in child['geometries'] if g['id'] in old)
    assert CreativeProjectStore(path).get(pid)['variants'][-1]['id']==child['id']
    assert result['candidate_visibility']['status']=='visible'


def test_missing_required_model_field_gets_format_retry_not_invented_confidence(monkeypatch):
    from app.agent_service import RobotAgentService
    from app.cad_construction_interpreter import _request_construction_schema
    service=RobotAgentService(restore_pending_actions=False)
    service.mode='deepseek';service.api_keys={'deepseek':'test-only'}
    source='画一个圆，半径1米'
    complete={'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.9,'evidence_text':[source]}
    missing={k:v for k,v in complete.items() if k!='confidence'}
    callback,state=service._cad_construction_model_callback()
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(missing),json.dumps(complete)]) as model:
        result=callback(source,_request_construction_schema(source))
    assert result['confidence']==.9 and model.call_count==state['request_attempts']==2
    assert 'confidence' in str(model.call_args.args)
