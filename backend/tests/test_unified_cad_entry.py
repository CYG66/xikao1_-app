"""Production entry integration with injected model text, never a live score."""
from copy import deepcopy
import json
from unittest.mock import patch
import pytest
from app.agent_service import RobotAgentService
from app.creative_projects import CreativeProjectStore
from app.cad_unified_planning import parse_unified_planning

SOURCE='画一个圆，圆心(0,0)，半径1米'


def creation(source=SOURCE):
    return {'schema_version':'cad.unified-planning.v1','task':'create',
        'requirements':[{'source_text':source,'contract_paths':['construction.plan.steps.0']}],
        'construction':{'schema_version':'cad.construction-interpretation.v1',
            'is_construction_request':True,'confidence':.99,'evidence_text':[source],
            'plan':{'units':'m','steps':[{'step_id':'circle','output_ref':'circle','op':'add_circle',
                'semantic':{'label':'圆'},'center':{'x':0,'y':0},'radius':1}]}}}


@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setenv('XLINE_CAD_SEMANTIC_ENTRY','unified')
    service=RobotAgentService(restore_pending_actions=False)
    store=CreativeProjectStore(tmp_path/'projects.json')
    with patch('app.agent_service.get_creative_project_store',return_value=store):
        yield service,store


@pytest.mark.parametrize('stream',[False,True])
def test_public_entry_creates_measures_saves_and_reloads_using_existing_pipeline(setup,stream):
    service,store=setup
    with patch.object(service,'_structured_review_text',return_value=json.dumps(creation())) as model:
        if stream:
            result=list(service.chat_stream(SOURCE,[],mode='advanced'))[-1]
        else:
            result=service.chat(SOURCE,[],mode='advanced')
    assert model.call_count==1
    assert result['ok'],result
    assert result['semantic_entry']=='unified'
    saved=CreativeProjectStore(store.path).get(result['project_id'])['variants'][-1]
    assert saved['acceptance_summary']['status']=='passed'
    assert saved['geometries'][0]['radius']==1000
    assert saved['construction_record']['unified_planning']['requirements']
    assert saved['construction_record']['source_acceptance']


@pytest.mark.parametrize('kind',['bad_json','bad_link','invented_source','clarify'])
def test_failed_or_incomplete_unified_request_never_degrades_to_partial_rules(setup,kind):
    service,store=setup;payload=creation()
    if kind=='bad_link':payload['requirements'][0]['contract_paths']=['construction.plan.missing']
    if kind=='invented_source':payload['requirements'][0]['source_text']='另外画三个圆'
    if kind=='clarify':payload={'schema_version':'cad.unified-planning.v1','task':'clarify','question':'移动与相切条件可能冲突，请确认优先级。'}
    text='{' if kind=='bad_json' else json.dumps(payload)
    with patch.object(service,'_structured_review_text',return_value=text),patch.object(
            service,'_run_advanced_cad_pipeline',side_effect=AssertionError('No rule fallback')):
        result=service.chat(SOURCE,[],mode='advanced')
    assert not result['ok'] and result['clarification_required']
    assert not store.list()


def test_default_switch_is_unchanged_and_base_and_device_paths_do_not_use_new_planner(setup,monkeypatch):
    service,_=setup
    with patch.object(service,'_structured_review_text',side_effect=AssertionError('No planning')):
        monkeypatch.delenv('XLINE_CAD_SEMANTIC_ENTRY')
        assert service._dispatch_unified_cad(SOURCE,[],{},'advanced') is None
        monkeypatch.setenv('XLINE_CAD_SEMANTIC_ENTRY','unified')
        assert service._dispatch_unified_cad(SOURCE,[],{},'base') is None
        assert service._dispatch_unified_cad('让小车前进1米',[],{},'advanced') is None
        assert service._dispatch_unified_cad('确认',[],{'decision_source':'conversation_pending_cad_edit'},'advanced') is None


def test_one_envelope_cannot_sneak_in_both_create_and_edit_contracts():
    p=creation();p['edit']={'schema_version':'cad.language-interpretation.v1',
        'is_cad_edit':False,'confidence':1,'evidence_text':[SOURCE]}
    with pytest.raises(ValueError):parse_unified_planning(p,SOURCE)


def test_edit_reuses_binding_and_version_writer_and_preserves_parent(setup):
    service,store=setup
    with patch.object(service,'_structured_review_text',return_value=json.dumps(creation())):
        created=service.chat(SOURCE,[],mode='advanced')
    assert created['ok'],created
    project=store.get(created['project_id']);parent=project['variants'][-1]
    source='把圆向右移动100毫米，其他图形不变'
    envelope={'schema_version':'cad.unified-planning.v1','task':'modify',
        'requirements':[{'source_text':'向右移动100毫米','contract_paths':['edit.parameters.dx_mm']},
                        {'source_text':'其他图形不变','contract_paths':['edit.constraints.0']}],
        'edit':{'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,
            'operation':'translate','target':{'scope':'attribute','attribute':'geometry_type','value':'circle'},
            'parameters':{'dx_mm':100,'dy_mm':0,'coordinate_frame':'drawing'},
            'constraints':[{'kind':'preserve_non_target'}], 'evidence_text':[source],'confidence':.99}}
    route={'name':'drawing_design','operation':'modify','selected_project_id':project['id'],
        'selected_variant_id':parent['id'], 'drawing_selection':{'scope':'entity',
            'project_id':project['id'],'variant_id':parent['id'],'geometry_ids':[1]}}
    with patch.object(service,'_structured_review_text',return_value=json.dumps(envelope)) as model:
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    assert model.call_count==1
    reread=CreativeProjectStore(store.path).get(project['id'])
    assert len(reread['variants'])==2
    assert reread['variants'][0]['geometries']==parent['geometries']
    child=reread['variants'][-1]
    assert child['parent_variant_id']==parent['id']
    assert child['geometries'][0]['center']['x']==100
    assert result['cad_edit_contract']['schema']=='cad.edit.v2'
    assert child['revision_contract']['parent_variant_id']==parent['id']


def test_unrepresented_additional_relation_never_turns_into_a_partial_translation(setup):
    service,store=setup
    payload={'schema_version':'cad.unified-planning.v1','task':'modify',
        'requirements':[{'source_text':'移动','contract_paths':['edit.parameters.dx_mm']}],
        'edit':{'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,
            'operation':'translate','target':{'scope':'attribute','attribute':'geometry_type','value':'circle'},
            'parameters':{'dx_mm':100,'dy_mm':0},'constraints':[{'kind':'tangent'}],
            'evidence_text':['移动'],'confidence':.99}}
    with patch.object(service,'_cad_planning_scene',return_value={'editable_version':True}),patch.object(
            service,'_structured_review_text',return_value=json.dumps(payload)),patch.object(
            service,'_apply_cad_edit_commands',side_effect=AssertionError('No partial execution')):
        result=service._dispatch_unified_cad('将圆向右移动100毫米，保持相切',[],
            {'name':'drawing_design','operation':'modify'},'advanced')
    assert not result['ok'] and result['clarification_required']
    assert not store.list()


def test_original_user_message_is_not_replaced_by_resolved_or_assistant_text(setup):
    service,_=setup
    with patch.object(service,'_structured_review_text',return_value=json.dumps({
            'schema_version':'cad.unified-planning.v1','task':'clarify','question':'请确认目标'})) as model:
        result=service._dispatch_unified_cad('模型补全后的消息',[],{'user_message':'原始要求'},'advanced')
    prompt=json.loads(model.call_args.args[0][1]['content'])
    assert prompt['original_request']=='原始要求'
    assert result['unified_planning']['original_request']=='原始要求'


def test_explicit_device_command_is_not_cad_even_with_bound_drawing(setup):
    service,_=setup
    with patch.object(service,'_structured_review_text',side_effect=AssertionError('Device excluded')):
        assert service._dispatch_unified_cad('移动圆后让小车前进1米',[],
            {'name':'drawing_design','operation':'modify'},'advanced') is None


def test_http_chat_reaches_same_entry_after_context_preparation(setup,tmp_path):
    from app import agent_http_service as http
    from app.schemas import AgentChatRequest
    from app.conversation_memory import ConversationMemoryStore
    from app.agent_run_store import AgentRunStore
    service,store=setup
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store),patch.object(
            http,'conversation_memory',ConversationMemoryStore(tmp_path/'memory.json')),patch.object(
            http,'agent_runs',AgentRunStore(tmp_path/'runs.json')),patch.object(
            service,'_structured_review_text',return_value=json.dumps(creation())) as model:
        result=http.agent_chat(AgentChatRequest(message=SOURCE,mode='advanced',conversation_id='unified-http'))
    assert result['ok'],result
    assert result['semantic_entry']=='unified'
    assert model.call_count==1
    assert store.get(result['project_id'])['variants'][-1]['acceptance_summary']['status']=='passed'
