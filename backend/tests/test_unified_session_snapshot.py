from copy import deepcopy
import json
from unittest.mock import patch

import pytest

from app import agent_http_service as http
from app.agent_run_store import AgentRunStore
from app.cad_edit_session import remember_edit
from app.conversation_memory import ConversationMemoryStore
from app.request_context import build_execution_context, execution_context_stale_reason
from app.schemas import AgentChatRequest
from tests.test_unified_cad_entry import setup
from tests.test_unified_edit_authority import base


@pytest.mark.parametrize('stream',[False, True])
@pytest.mark.parametrize('message',['不确认，先看看图纸有哪些对象','暂不批准，先看看图纸有哪些对象'])
def test_inspection_preserves_pending_across_reload(setup,tmp_path,stream,message):
    service,store,project,parent,route=base(setup)
    path=tmp_path/'memory.json'
    memory=ConversationMemoryStore(path)
    memory.remember('session','旋转选区',{'message':'请补充角度'},route)
    previous=ConversationMemoryStore(path).context('session')['pending_cad_edit']
    assert previous
    request=AgentChatRequest(message=message,conversation_id='session',mode='advanced')
    replies=[dict(schema_version='cad.unified-planning.v1',task='not_cad'),
             dict(schema_version='cad.unified-review.v1',verdict='accept',findings=[])]
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',memory),patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')),patch.object(
            service,'_structured_review_text',side_effect=[json.dumps(x) for x in replies]) as llm:
        if stream:
            list(http._agent_chat_stream_events(request))
        else:
            assert http.agent_chat(request)['unified_planning']['task']=='not_cad'
        assert llm.called
    assert ConversationMemoryStore(path).context('session')['pending_cad_edit']==previous
    assert len(store.get(project['id'])['variants'])==1


def test_confirmation_still_requires_original_selection(setup,tmp_path):
    service,store,project,parent,route=base(setup)
    path=tmp_path/'memory.json'
    memory=ConversationMemoryStore(path)
    memory.remember('session','旋转选区',{'message':'请确认'},route)
    request=AgentChatRequest(message='确认',conversation_id='session',mode='advanced')
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',memory):
        result=http._prepare_agent_chat_context(request)
    assert result['route']['decision_source']=='cad_context_binding_guard'
    assert not ConversationMemoryStore(path).context('session').get('pending_cad_edit')


@pytest.mark.parametrize('has_contract',[True,False])
def test_reviewed_replacement_never_revives_old_rotation(tmp_path,has_contract):
    path=tmp_path/'memory.json'
    memory=ConversationMemoryStore(path)
    route=dict(operation='modify',resolved_edit={'operation':'rotate'},
               drawing_selection=dict(project_id='p',variant_id='v',geometry_ids=[1],scope='entity'))
    memory.remember('session','旋转',{},route)
    result=dict(ok=False,semantic_entry='unified',unified_planning=dict(task='modify',pending_resolution='replace'))
    if has_contract:
        result['cad_edit_contract']={'operation':'translate'}
    memory.remember('session','改为向右移动',result,route)
    saved=ConversationMemoryStore(path).context('session')['pending_cad_edit']
    assert saved['source_turns']==['改为向右移动']
    assert (saved['command'] or {}).get('operation')==('translate' if has_contract else None)


def test_implicit_version_drift_and_explicit_history():
    project=dict(id='p',selected_variant_id='a',requirements={},variants=[
        dict(id=k,geometries=[dict(id=1,radius=10)],logical_objects=[]) for k in 'ab'])
    route=dict(operation='modify')
    freeze=lambda:build_execution_context('edit',route,'p',project)
    stale=lambda:execution_context_stale_reason(snapshot,route,'p',project)
    snapshot=freeze()
    assert snapshot['source_variant_id']=='a'
    project['selected_variant_id']='b'
    assert stale()=='source_variant_changed'
    route['selected_variant_id']='a'
    snapshot=freeze()
    assert not stale()
    route['selected_variant_id']='b'
    assert stale()=='route_binding_changed'
    route['selected_variant_id']='a'
    project['variants'][0]['logical_objects']=[dict(object_id='part',geometry_refs=[1])]
    assert stale()=='source_geometry_or_graph_changed'
    snapshot=freeze()
    project['variants'][0]['geometries'][0]['radius']=20
    assert stale()=='source_geometry_or_graph_changed'


def test_named_group_cannot_widen_to_unrelated_geometry(setup):
    service,_=setup
    parent=dict(geometries=[dict(id=i) for i in (1,2)],
                logical_objects=[dict(object_id=k,geometry_refs=[i]) for i,k in enumerate('ab',1)])
    selection=dict(scope='group',object_id='b',geometry_ids=[1,2])
    edit=dict(operation='translate',dx_mm=10)
    original=deepcopy(edit)
    bind=lambda:service._bind_incremental_selection(edit,dict(drawing_selection=selection),parent)
    assert bind() and edit==original
    selection['geometry_ids']=[2]
    assert not bind() and edit['logical_object_id']=='b'
    selection.pop('object_id')
    selection['geometry_ids']=[1,2]
    assert not bind() and edit['geometry_ids']==[1,2]
