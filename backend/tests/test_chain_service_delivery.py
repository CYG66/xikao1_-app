from copy import deepcopy
import hashlib,json
from unittest.mock import patch
import pytest
import app.agent_service as module
from app.agent_service import RobotAgentService,set_request_execution_context,reset_request_execution_context
from app.task_store import AgentTaskStore
from app.creative_projects import CreativeProjectStore
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_construction_commit import commit_construction_interpretation
from app.cad_edit_chain import replay_cad_edit_chain
from app.cad_candidate_state import candidate_is_accepted
from app.logical_topology import evolve_logical_graph_for_edit


@pytest.mark.parametrize('scenario',['save','cancel','preview_tamper','forged_graph','storage_error','low_risk'])
def test_chain_real_preview_confirmation_and_store_delivery(tmp_path,scenario):
    store=CreativeProjectStore(tmp_path/'projects.json')
    text='画一个矩形，左下角(0,0)，宽2米高1米，坐标单位米'
    interpreted=interpret_construction_request(text)
    assert interpreted['status']=='ready'
    committed=commit_construction_interpretation(text,interpreted,store=store)
    project,parent=committed['project'],committed['recommended_variant']
    store.begin_design_iteration(project['id'],parent['id'])
    before=store.get(project['id'])
    tasks=AgentTaskStore(tmp_path/'tasks.json')
    service=RobotAgentService(restore_pending_actions=False)
    ids=[g['id'] for g in parent['geometries']]
    edits=[{'operation':'rotate','geometry_ids':ids,'angle_degrees':270,'pivot':'group_center'},
           {'operation':'translate','geometry_ids':ids,'dx_mm':3000,'dy_mm':0}]
    route={'name':'drawing_design','tool_family':'cad','operation':'modify','edit_domain':'candidate_variant',
           'decision_source':'incremental_cad_edit_chain','selected_project_id':project['id'],
           'selected_variant_id':parent['id'],'edit_chain':edits}
    message='将选中的矩形先逆时针旋转270度，再向右移动3米'
    if scenario=='low_risk':
        edits[0]['angle_degrees']=90
        message=message.replace('270','90')
    frozen={'request_id':'chain-service','project_id':project['id'],'operation':'modify','drawing_selection':None}
    frozen['sha256']=hashlib.sha256(json.dumps(frozen,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    with patch.object(module,'get_creative_project_store',return_value=store),patch.object(module,'agent_tasks',tasks):
        token=set_request_execution_context(frozen)
        try:preview=service._apply_incremental_candidate_chain(message,route)
        finally:reset_request_execution_context(token)
        assert preview['ok'],preview
        if scenario=='low_risk':
            assert not preview.get('pending_action')
            after=CreativeProjectStore(store.path).get(project['id'])
            assert len(after['variants'])==2
            assert candidate_is_accepted(after['variants'][-1])
            return
        assert preview.get('pending_action'),json.dumps(preview,ensure_ascii=True,default=str)
        assert any('270' in reason for reason in preview['cad_preflight']['risk_reasons'])
        pending=preview['pending_action']['id']
        assert CreativeProjectStore(store.path).get(project['id'])==before
        assert len(preview['chain_replay'])==2
        contract=preview['cad_edit_contract']
        expected,error,_=replay_cad_edit_chain(parent['geometries'],contract)
        assert error is None
        if scenario=='preview_tamper':
            # Tamper persisted task, which is authoritative over process memory.
            with tasks._lock:
                tasks._tasks[pending]['arguments']['edit_preview']['preview_sha256']='tampered'
                tasks._save()
        def forged(*args,**kwargs):
            objects,graph=evolve_logical_graph_for_edit(*args,**kwargs)
            objects[0]['label']='uncommanded label'
            return objects,graph
        with patch.object(module,'evolve_logical_graph_for_edit',side_effect=forged) if scenario=='forged_graph' else patch.object(module,'evolve_logical_graph_for_edit',wraps=evolve_logical_graph_for_edit):
            with patch.object(store,'add_variant',side_effect=OSError('injected')) if scenario=='storage_error' else patch.object(store,'add_variant',wraps=store.add_variant):
                result=service._confirm_impl(pending,scenario!='cancel')
        after=CreativeProjectStore(store.path).get(project['id'])
        if scenario!='save':
            assert after==before
            if scenario!='cancel':assert not result['ok'],result
        else:
            assert result['ok'],json.dumps(result,ensure_ascii=True,default=str)
            assert len(after['variants'])==2
            child=after['variants'][-1]
            assert child['geometries']==expected
            assert candidate_is_accepted(child)
            assert child['revision_contract']['status']=='verified'
            assert child['revision_contract']['edit_contract']['operation']=='chain'
        # Success, cancellation and failures must not re-execute on repeated confirmation.
        replay=service._confirm_impl(pending,True)
        assert replay.get('idempotent_replay'),replay
        assert CreativeProjectStore(store.path).get(project['id'])==after
