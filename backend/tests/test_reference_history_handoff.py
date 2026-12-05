from copy import deepcopy
import pytest
import app.agent_http_service as http
from app.schemas import AgentChatRequest
from app.cad_edit_interpreter import parse_structured_cad_interpretation
from tests.test_candidate_identity_navigation import history


def test_undo_uses_verified_displayed_child_without_requiring_project_base_switch(history):
    store,memory,_,project,parent,child=history
    store.begin_design_iteration(project['id'],parent['id'])
    result=http.agent_chat(AgentChatRequest(message='撤销刚才的修改',mode='advanced',conversation_id='nav',
                                           project_id=project['id'],variant_id=child['id']))
    assert result['ok'] and result['variant']['id']==parent['id']
    assert result['history_binding']['verified']
    assert len(store.get(project['id'])['variants'])==2
    redo=http.agent_chat(AgentChatRequest(message='重做',mode='advanced',conversation_id='nav',
                                         project_id=project['id'],variant_id=parent['id']))
    assert redo['ok'] and redo['variant']['id']==child['id']


@pytest.mark.parametrize('wrong',['project','variant'])
def test_navigation_does_not_accept_unrelated_request_identity(history,wrong):
    store,memory,_,project,parent,child=history
    before=deepcopy(store.get(project['id']))
    result=http._navigate_cad_candidate('撤销刚才的修改',memory.context('nav',[]),'nav',
        request_project_id='unrelated' if wrong=='project' else project['id'],
        request_variant_id='unrelated' if wrong=='variant' else child['id'])
    assert result['ok'] is False
    assert store.get(project['id'])==before


@pytest.mark.parametrize('selected,retained',[([1],True),([999],False)])
def test_navigation_retains_only_targets_present_in_verified_snapshot(history,selected,retained):
    store,memory,_,project,parent,child=history
    memory.remember('nav','移动图元',{'ok':True,'project_id':project['id'],'variant':child,
        'cad_edit_contract':{'schema':'cad.edit.v2','operation':'translate',
            'target':{'scope':'geometry','geometry_ids':selected},'parameters':{'dx_mm':2000,'dy_mm':0}}})
    result=http._navigate_cad_candidate('撤销刚才的修改',memory.context('nav',[]),'nav')
    assert result['ok']
    updated=memory.remember('nav','撤销刚才的修改',result)['active_cad_context']
    assert updated['variant_id']==parent['id']
    assert updated['selected_geometry_ids']==([1] if retained else [])


@pytest.mark.parametrize('reference,source,ok',[
    ('recent_copy','把刚才复制的那个圆半径改为80毫米，圆心不动。',True),
    ('recent_copy','把圆半径改为80毫米，圆心不动。',False),
    ('active','把它向上移动120毫米，其他图形不变。',True),
    ('active','把刚才移动的圆向上移动120毫米，其他图形不变。',True),
    ('active','把刚才移动的线段向上移动120毫米，其他图形不变。',True),
    ('active','把圆向上移动120毫米。',False)])
def test_reference_contract_exposes_existing_binders_without_inventing_target_ids(reference,source,ok):
    resize=reference=='recent_copy'
    payload={'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,
        'operation':'resize' if resize else 'translate','target':{'scope':'reference','reference':reference},
        'parameters':{'dimension':'radius','value_mm':80,'resize_anchor':'center'} if resize else {'dy_mm':120},
        'evidence_text':[source],'confidence':.99}
    edit,intent=parse_structured_cad_interpretation(payload,source)
    assert (intent['confidence']>=.75)==ok
    if resize and ok:assert edit['recent_creation']['type']=='circle'


def test_real_edit_after_undo_binds_remembered_geometry_in_returned_snapshot(history):
    from unittest.mock import patch
    from app.agent_service import RobotAgentService
    import app.agent_service as module
    store,memory,_,project,parent,child=history
    memory.remember('nav','移动圆',{'ok':True,'project_id':project['id'],'variant':child,
        'cad_edit_contract':{'schema':'cad.edit.v2','operation':'translate',
            'target':{'scope':'geometry','geometry_ids':[1]},'parameters':{'dx_mm':2000,'dy_mm':0}}})
    undone=http._navigate_cad_candidate('撤销刚才的修改',memory.context('nav',[]),'nav')
    assert undone['ok']
    context=memory.remember('nav','撤销刚才的修改',undone)
    service=RobotAgentService(restore_pending_actions=False)
    source='把刚才移动的圆半径改为900毫米，圆心不动。'
    route={'decision_source':'incremental_cad_edit','selected_project_id':project['id'],
           'selected_variant_id':parent['id'],'object_memory':context}
    with patch.object(module,'get_creative_project_store',return_value=store):
        result=service._apply_incremental_candidate_edit(source,route)
    assert result['ok'],result
    assert result['variant']['parent_variant_id']==parent['id']
    assert result['variant']['geometries'][0]['radius']==900
    assert result['variant']['geometries'][0]['center']['x']==0
    assert next(v for v in store.get(project['id'])['variants'] if v['id']==child['id'])['geometries']==child['geometries']
