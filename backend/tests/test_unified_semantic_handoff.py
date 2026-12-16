from unittest.mock import patch
import json
import pytest

from app import agent_http_service as http
from app.agent_service import RobotAgentService
from app.agent_run_store import AgentRunStore
from app.cad_project_candidates import normalize_design_requirements
from app.cad_source_intent import partition_preview_intent
from app.conversation_memory import ConversationMemoryStore
from app.schemas import AgentChatRequest
from tests.test_unified_cad_entry import SOURCE, creation, setup


@pytest.mark.parametrize('fault',[None,'absent','stale','foreign_trial'])
def test_delivery_scope_uses_current_executor_snapshot_only(fault):
    from app import cad_independent_acceptance as ia
    from app.cad_requirement_ledger import project_requirement_ledger
    from app.cad_construction import execute_construction_plan
    intent='仅生成预览，不执行小车。'
    ledger=project_requirement_ledger(SOURCE+'。'+intent)
    trial=execute_construction_plan(creation()['construction']['plan'])
    gs=trial['geometries']
    execution=dict(trial['execution_evidence'])
    if fault=='absent':execution=None
    if fault=='stale':execution['geometry_hash']='wrong'
    plan=dict(schema_version='cad.independent-verification.v1',semantic_coverage='partial',
              obligations=[dict(tool='circle',full_source_id='user-1',requirement_id='circle',
                                expected_mm=dict(center_x=0,center_y=0,radius=1000))],
              unsupported_requirements=[intent])
    report=ia.run(ledger,gs,lambda _:plan,execution_evidence=execution)
    response=dict(verdict='complete',missing_requirements=[],unsupported_claims=[],
                  required_relations=[],resolved_unknowns=[dict(requirement=intent,
                  full_source_id='user-1',evidence_refs=['candidate_scope'])])
    result=ia.audit_coverage(report,ledger,lambda _:response,geometries=gs)
    if fault=='foreign_trial':trial['execution_evidence']={}
    assert ia.adjudicate(dict(status='ready',trial_result=trial),result)==(fault is None)
    assert any(e['evidence_id']=='candidate_scope' for e in result['coverage_evidence'])==(fault not in ('absent','stale'))


@pytest.mark.parametrize('before,after,stage', [
    ('create','modify','editing'), ('modify','create','requirements'),
    ('create','inspect','inspection'), ('modify','inspect','inspection')])
def test_reviewed_operation_replaces_stale_action_but_preserves_context(before,after,stage):
    route=dict(name='drawing_design',operation=before,selected_project_id='p',
               selected_variant_id='v',drawing_selection={'geometry_ids':[1]},resolved_edit={'op':'move'})
    review=dict(primary_intent='drawing_design',cad_operation=after,confidence=.96)
    merged=RobotAgentService._merge_route_review(route,review)
    assert (merged['operation'],merged['stage'])==(after,stage)
    assert 'resolved_edit' not in merged
    for key in ('selected_project_id','selected_variant_id','drawing_selection'):
        assert merged[key]==route[key]
    for risk in (dict(confidence=.4),dict(secondary_intents=['motion_control']),dict(requires_clarification=True)):
        assert RobotAgentService._merge_route_review(route,{**review,**risk})['clarification_required']


@pytest.mark.parametrize('shape',['rectangle','ellipse','arc'])
@pytest.mark.parametrize('extra',[{'total_height_m':3},{'dimensions':{'total_height_m':3}},
                                  {'total_height_m':None},{'arc_radius_m':2,'leg_height_m':1}])
def test_dimension_alias_never_changes_explicit_shape(shape,extra):
    req,_=normalize_design_requirements(dict(shape=shape,width_m=4,**extra))
    assert req['shape']==shape
    if extra.get('total_height_m') or extra.get('dimensions'):
        assert req['dimensions']['height_m']==3


def test_arch_compatibility():
    for req in [dict(shape='closed_semicircular_arch',total_height_m=4),
                dict(leg_height_m=1,arc_radius_m=3)]:
        assert normalize_design_requirements(req)[0]['shape']=='closed_semicircular_arch'


@pytest.mark.parametrize('suffix',['。只生成预览，不执行小车。','。仅生成预览，不执行小车。',
                                   '，只生成预览，不执行小车。','。不要启动小车。','。仅生成预览、不要启动小车。'])
def test_preview_does_not_mask_geometry_or_another_action(setup,suffix):
    service,_=setup
    source='规划一张CAD图纸'+suffix+'圆心(1,2)，半径3米。'
    text,items=partition_preview_intent(source)
    assert '圆心(1,2)，半径3米' in text
    assert len(items)==1 and items[0]['text']==source[items[0]['start']:items[0]['end']]
    assert not service._unified_cad_device_request(source,{})
    assert service._unified_cad_device_request(source+'然后启动任务。',{})


@pytest.mark.parametrize('message,excluded',[
    ('移动图纸里的矩形10毫米',False),('移动小车10毫米',True),
    ('移动图纸里的矩形10毫米，然后前进一米',True),('移动10毫米',True)])
def test_preparation_and_dispatch_agree(setup,message,excluded):
    service,_=setup
    for route in ({},service.route_intent(message,'advanced')):
        assert service._unified_cad_device_request(message,route)==excluded


def test_http_selection_reaches_planner_without_legacy_edit_or_memory_write(setup,tmp_path):
    service,store=setup
    with patch.object(service,'_structured_review_text',return_value=json.dumps(creation())):
        created=service.chat(SOURCE,[],mode='advanced')
    project=store.get(created['project_id'])
    parent=project['variants'][-1]
    def request(gid,variant=None):
        return AgentChatRequest(message='把圆向右移动100毫米',mode='advanced',conversation_id='selection-review',
            project_id=project['id'],variant_id=variant or parent['id'],drawing_selection=dict(
                scope='entity',geometry_ids=[gid],project_id=project['id'],variant_id=parent['id']))
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store), \
         patch.object(http,'conversation_memory',ConversationMemoryStore(tmp_path/'memory.json')), \
         patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')), \
         patch.object(http,'_resolve_cad_followup',side_effect=AssertionError('legacy rewrite')), \
         patch.object(http,'parse_incremental_edit',side_effect=AssertionError('legacy edit')), \
         patch.object(service,'_structured_review_text',return_value=json.dumps({
             'schema_version':'cad.unified-planning.v1','task':'clarify','question':'请确认基准。',
             'requirements':[]})) as model:
        prepared=http._prepare_agent_chat_context(request(1))
        route=prepared['route']
        assert route['selected_variant_id']==parent['id']
        assert route['drawing_selection']['geometry_ids']==[1]
        assert 'resolved_edit' not in route and 'edit_chain' not in route
        assert http._prepare_agent_chat_context(request(999))['route']['binding_error']
        assert http._prepare_agent_chat_context(request(1,'stale'))['route']['binding_error']
        model.assert_not_called()
        result=http.agent_chat(request(1))
        assert result['message']=='请确认基准。'
        assert model.call_count==1
        assert len(store.get(project['id'])['variants'])==1
        model.return_value=json.dumps({
            'schema_version':'cad.unified-planning.v1','task':'modify',
            'requirements':[{'source_text':'向右移动100毫米','contract_paths':['edit.parameters.dx_mm']}],
            'edit':{'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,
                    'operation':'translate','target':{'scope':'attribute','attribute':'geometry_type','value':'circle'},
                    'parameters':{'dx_mm':100,'dy_mm':0,'coordinate_frame':'drawing'},
                    'constraints':[], 'evidence_text':[request(1).message],'confidence':.99}})
        result=http.agent_chat(request(1))
        assert result['ok'],result['message']
        original,edited=store.get(project['id'])['variants']
        assert edited['parent_variant_id']==original['id']==parent['id']
        assert original['geometries']==parent['geometries']
        assert edited['geometries'][0]['center']['x']==100
        assert edited['unified_planning']['scene_binding']['variant_id']==parent['id']
