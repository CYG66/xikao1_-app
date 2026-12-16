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
    # This file also exercises the single-planner ablation. Reviewed entry
    # integration is covered explicitly below.
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','0')
    # Legacy envelope ablation. The source-obligation contract has its own
    # strict production-entry and persistence tests.
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','0')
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


@pytest.mark.parametrize('correct_order',[True,False])
def test_constraint_measurements_reach_replanning_and_review(setup,monkeypatch,correct_order):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','1')
    monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    source='Draw three circles centered at (0,0), (100,0) and (200,0) mm. The last radius is 30 mm. Match the second radius to the third and the first to the second.'
    names=list('abc')
    plan=creation(source)
    plan['construction']['plan']=dict(units='mm',constraint_backend='builtin',
        steps=[dict(op='add_circle',step_id=k,output_ref=k,semantic={'label':k},
                    center={'x':i*100,'y':0},radius=(i+1)*10) for i,k in enumerate(names)],
        constraints=[dict(kind='equal_radius',constraint_id=a+b,target_ref=a,reference_ref=b)
                     for a,b in ('ab','bc')])
    plan['source_obligations']=dict(
        objects=[dict(object_ref=k,description=k,source_text=source) for k in names],
        obligations=[dict(requirement_id='r',kind='parameter',source_text=source,
            object_refs=names,interpretation=source,disposition='represented',
            contract_paths=['construction.plan.steps.2.radius','construction.plan.constraints.0',
                            'construction.plan.constraints.1'])])
    review=dict(schema_version='cad.unified-review.v1',verdict='accept',findings=[])
    repaired=deepcopy(plan)
    repaired['construction']['plan']['constraints'].reverse()
    verifier=dict(schema_version='cad.independent-verification.v1',semantic_coverage='complete',
        unsupported_requirements=[],obligations=[dict(requirement_id=k,full_source_id='user-1',
            tool='circle',expected_mm=dict(radius=30,center_x=i*100,center_y=0))
            for i,k in enumerate(names)])
    audit=dict(verdict='complete',missing_requirements=[],unsupported_claims=[],required_relations=[])
    responses=[plan,review,repaired if correct_order else plan,review]
    if correct_order:
        responses.extend([verifier,audit])
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(x) for x in responses]) as model:
        result=service.chat(source,[],mode='advanced')
    assert model.call_count==len(responses)
    for call in model.call_args_list[2:4]:
        payload=json.loads(call.args[0][-1]['content'])
        assert payload['original_request']==source
        feedback=payload['scene']['construction_repair']['feedback']
        error,_=json.JSONDecoder().raw_decode(feedback.split('结构化验证证据：',1)[1])
        details=error['details']
        assert details['failed_constraint_ids']==['ab']
        failed,passed=details['reports']
        assert (failed['target_ref'],failed['reference_ref'],failed['unit'])==('a','b','mm')
        assert (failed['actual'],failed['expected'],failed['residual'],failed['tolerance'])==(20,30,10,.001)
        assert passed['constraint_id']=='bc' and passed['verified'] and passed['residual']==0
    project=CreativeProjectStore(store.path).get(result['project_id'])
    if not correct_order:
        assert not project['variants']
        return
    variant,=project['variants']
    assert variant['acceptance_summary']['status']=='passed'
    assert [g['radius'] for g in variant['geometries']]==[30,30,30]
    record=variant['construction_record']
    first,last=record['recovery']['attempts']
    assert first['category']=='constraint_unsatisfied'
    assert first['error']['details']==details
    assert last['status']=='ready'
    assert [c['verified'] for c in record['constraint_solve']['constraints']]==[True,True]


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
    assert not result['ok']
    # Invalid model contracts are failures, not questions for the user.
    assert result['clarification_required'] is (kind=='clarify')
    if kind == 'clarify':
        assert len(store.list()) == 1
        assert not store.list()[0]['variants']
        assert store.list()[0]['original_prompt'] == SOURCE
    else:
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


def test_literal_envelope_links_are_transported_to_constructor_without_rephrasing(setup):
    service,store=setup
    payload=creation()
    payload['construction']['evidence_text']=['创建一个中心在原点、半径1000毫米的圆']
    with patch.object(service,'_structured_review_text',return_value=json.dumps(payload)) as model:
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'],result
    assert model.call_count==1
    saved=store.get(result['project_id'])['variants'][-1]
    assert saved['geometries'][0]['radius']==1000
    assert saved['construction_record']['evidence_text']==[SOURCE]
    assert saved['acceptance_summary']['status']=='passed'


@pytest.mark.parametrize('review_enabled',[False,True])
def test_edit_reuses_binding_and_version_writer_and_preserves_parent(setup,monkeypatch,review_enabled):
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
    if review_enabled:
        monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    wrong=deepcopy(envelope);wrong['edit']['parameters']['dx_mm']=50
    replies=([json.dumps(wrong),json.dumps({'schema_version':'cad.unified-review.v1',
        'verdict':'revise','findings':['位移遗漏了一半，原文为100毫米'], 'revised_plan':envelope})]
        if review_enabled else [json.dumps(envelope)])
    with patch.object(service,'_structured_review_text',side_effect=replies) as model:
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    assert model.call_count==(2 if review_enabled else 1)
    reread=CreativeProjectStore(store.path).get(project['id'])
    assert len(reread['variants'])==2
    assert reread['variants'][0]['geometries']==parent['geometries']
    child=reread['variants'][-1]
    assert child['parent_variant_id']==parent['id']
    assert child['geometries'][0]['center']['x']==100
    assert result['cad_edit_contract']['schema']=='cad.edit.v2'
    assert child['revision_contract']['parent_variant_id']==parent['id']
    assert child['unified_planning']['semantic_review']['status']==('revise' if review_enabled else 'disabled')
    assert child['unified_planning']['scene_binding']['variant_id']==parent['id']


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
    assert not result['ok'] and not result['clarification_required']
    assert result['unified_failure']['kind']=='invalid_contract'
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


@pytest.mark.parametrize('stream',[False,True])
def test_review_corrects_semantic_value_and_persists_measured_candidate(setup,monkeypatch,stream):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    wrong=creation();wrong['construction']['plan']['steps'][0]['radius']=.5
    reviewed={'schema_version':'cad.unified-review.v1','verdict':'revise',
        'findings':['原文半径1米，候选错误地填写0.5米'], 'revised_plan':creation()}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(wrong),json.dumps(reviewed)]) as model:
        result=(list(service.chat_stream(SOURCE,[],mode='advanced'))[-1] if stream
                else service.chat(SOURCE,[],mode='advanced'))
    assert result['ok'],result
    assert model.call_count==2
    review_input=json.loads(model.call_args_list[1].args[0][1]['content'])
    assert review_input['original_request']==SOURCE
    assert review_input['candidate']['construction']['plan']['steps'][0]['radius']==.5
    saved=CreativeProjectStore(store.path).get(result['project_id'])['variants'][-1]
    assert saved['geometries'][0]['radius']==1000
    assert saved['acceptance_summary']['authority']!='model_semantic_review'
    trace=saved['construction_record']['unified_planning']
    assert trace['semantic_review']['status']=='revise'
    assert len(trace['model_attempts'])==2
    assert result['preview_paths']


def test_reviewer_recovers_unnecessary_clarification(setup,monkeypatch):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    initial={'schema_version':'cad.unified-planning.v1','task':'clarify','question':'请提供圆的控制点'}
    review={'schema_version':'cad.unified-review.v1','verdict':'revise',
        'findings':['已给圆心和半径，不需要控制点'],'revised_plan':creation()}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(initial),json.dumps(review)]):
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'],result
    assert result['unified_planning']['semantic_review']['initial_task']=='clarify'
    assert len(store.list())==1


@pytest.mark.parametrize('stage',['planning','semantic_review'])
def test_invalid_model_output_gets_one_contract_correction_before_execution(setup,monkeypatch,stage):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    accept={'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]}
    replies=(['{',json.dumps(creation()),json.dumps(accept)] if stage=='planning' else
             [json.dumps(creation()),'{',json.dumps(accept)])
    with patch.object(service,'_structured_review_text',side_effect=replies) as model:
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'],result
    attempts=result['unified_planning']['model_attempts']
    assert len(attempts)==model.call_count==3
    assert [a['stage'] for a in attempts if a['status']=='invalid_contract']==[stage]
    assert len(store.get(result['project_id'])['variants'])==1


def test_unusable_review_cannot_execute_or_save_unreviewed_plan(setup,monkeypatch):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(creation()),'{','{']),patch.object(
            service,'_formal_cad_construction',side_effect=AssertionError('Review failed')):
        result=service.chat(SOURCE,[],mode='advanced')
    assert not result['ok']
    assert result['error_code']=='unified_cad_planning_failed'
    assert len(result['unified_model_attempts'])==3
    assert not store.list()


def test_review_cannot_introduce_an_invented_source_requirement():
    from app.cad_unified_planning import parse_unified_review
    revised=creation();revised['requirements'][0]['source_text']='用户没有要求的三个圆'
    with pytest.raises(ValueError,match='original request'):
        parse_unified_review({'schema_version':'cad.unified-review.v1','verdict':'revise',
            'findings':['补充部件'],'revised_plan':revised},SOURCE)


def test_jsonpath_and_dotted_requirement_links_resolve_the_same_existing_field():
    payload=creation()
    payload['requirements'][0]['contract_paths']=['construction.plan.steps[0].radius']
    parsed=parse_unified_planning(payload,SOURCE)
    assert parsed['requirements'][0]['contract_paths']==['construction.plan.steps.0.radius']
    payload['requirements'][0]['contract_paths']=['construction.plan.steps[2].radius']
    with pytest.raises(IndexError):parse_unified_planning(payload,SOURCE)


@pytest.mark.parametrize('target',[
    {'scope':'selection'}, {'scope':'logical_object','position':'middle','count':1},
    {'scope':'instance','instance_ids':[99]},
])
def test_real_canvas_target_supersedes_model_target_without_changing_other_geometry(setup,target):
    from pathlib import Path
    service,store=setup
    row=json.loads((Path(__file__).parent/'fixtures/recorded_unified_source_handoff.json').read_text(encoding='utf8'))[0]
    initial={'schema_version':'cad.unified-planning.v1','task':'create','construction':row['payload'],
        'requirements':[{'source_text':row['source'],'contract_paths':['construction.plan']}]}
    with patch.object(service,'_structured_review_text',return_value=json.dumps(initial)):
        created=service.chat(row['source'],[],mode='advanced')
    assert created['ok'],created
    project=store.get(created['project_id']);parent=deepcopy(project['variants'][-1])
    circle=next(g for g in parent['geometries'] if g['type']=='circle')
    source='把这个圆向左平移25厘米，半径保持不变。'
    envelope={'schema_version':'cad.unified-planning.v1','task':'modify',
        'requirements':[{'source_text':'向左平移25厘米','contract_paths':['edit.parameters.distance_mm']},
                        {'source_text':'半径保持不变','contract_paths':['edit.operation']}],
        'edit':{'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'translate',
            'target':target,'parameters':{'direction':'left','distance_mm':250,'coordinate_frame':'drawing'},
            'constraints':[{'type':'preserve_non_target'}],
            'evidence_text':[source],'confidence':.99}}
    route={'name':'drawing_design','operation':'modify','selected_project_id':project['id'],
        'selected_variant_id':parent['id'],'drawing_selection':{'scope':'entity',
            'project_id':project['id'],'variant_id':parent['id'],'geometry_ids':[circle['id']]}}
    with patch.object(service,'_structured_review_text',return_value=json.dumps(envelope)):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    saved=CreativeProjectStore(store.path).get(project['id'])
    assert saved['variants'][0]['geometries']==parent['geometries']
    child=saved['variants'][-1];assert child['parent_variant_id']==parent['id']
    for old,new in zip(parent['geometries'],child['geometries']):
        if old['id']==circle['id']:
            assert new['center']=={**old['center'],'x':old['center']['x']-250}
            assert new['radius']==old['radius']
        else:assert new==old
    assert any(c['claim']=='target.canvas_selection' for c in result['edit_intent']['grounding']['checks'])
    assert result['cad_edit_contract']['parameters']['dx_mm']==-250
    assert result['unified_planning']['edit']['constraints']==[{'kind':'preserve_non_target'}]


def test_unbound_selection_and_wrong_parameters_never_gain_grounding():
    from app.cad_edit_interpreter import parse_structured_cad_interpretation
    source='把这个圆向左平移25厘米'
    payload={'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'translate',
        'target':{'scope':'selection'},'parameters':{'dx_mm':-250,'dy_mm':0},'evidence_text':[source],'confidence':.99}
    _,intent=parse_structured_cad_interpretation(payload,source)
    assert intent['confidence']==0
    payload['parameters']['dx_mm']=250
    bound={'operation':'translate','geometry_ids':[1], 'target_resolution':{
        'status':'resolved','reason':'canvas_selection','geometry_ids':[1]}}
    _,intent=parse_structured_cad_interpretation(payload,source,canvas_target=bound)
    assert intent['confidence']==0
    assert any(c['claim'].startswith('parameters.') for c in intent['grounding']['failures'])


@pytest.mark.parametrize('direction,distance',[('right',250),('left',25)])
def test_directional_translation_representation_still_rejects_wrong_model_values(direction,distance):
    from app.cad_edit_interpreter import parse_structured_cad_interpretation
    source='把圆向左平移25厘米'
    payload={'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'translate',
        'target':{'scope':'attribute','attribute':'geometry_type','value':'circle'},
        'parameters':{'direction':direction,'distance_mm':distance},'evidence_text':[source],'confidence':.99}
    _,intent=parse_structured_cad_interpretation(payload,source)
    assert intent['confidence']==0
