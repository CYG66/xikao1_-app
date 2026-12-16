"""Recorded handoff regressions; never a source of production geometry."""
import json
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup
from app.cad_edit_intent import resize_anchor_from_text
from app.cad_candidate_state import candidate_is_accepted

ROWS=json.loads((Path(__file__).parent/'fixtures/recorded_unified_context_resize_breaks.json').read_text(encoding='utf8'))


@pytest.mark.parametrize('stream',[False,True])
def test_return_to_prior_dimension_reaches_planning_audit_and_saved_candidate(setup,monkeypatch,stream):
    from tests.test_unified_source_obligations import interpreted
    from app.creative_projects import CreativeProjectStore
    from app.cad_requirement_ledger import project_requirement_ledger
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','1')
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    original='画一个圆，圆心(0,0)，坐标单位米'
    first,second='半径1米','半径2米'
    turns=[original,first,second,first]
    full='\n'.join(turns)
    plan=interpreted()
    plan['requirements'][0]['source_text']=full
    plan['construction']['evidence_text']=[full]
    plan['source_obligations']['obligations'][0]['source_text']=full
    review={'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]}
    project=store.create('圆',original,requirements={'shape':'circle','dimensions':{'radius_m':2},
        'source_followups':[first,second],'requirement_ledger':project_requirement_ledger(original,[first,second])},
        missing_parameters=[])
    route={'name':'drawing_design','operation':'create','selected_project_id':project['id'],'user_message':first}
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete','unsupported_requirements':[],
        'obligations':[{'requirement_id':'circle','source_refs':[{'source_id':'user-1','quote':original},
            {'source_id':'user-4','quote':first}],'tool':'circle','expected_mm':{'center_x':0,'center_y':0,'radius':1000}}]}
    audit={'verdict':'complete','missing_requirements':[],'unsupported_claims':[],'required_relations':[]}
    seen=[]
    def model(messages,**kwargs):
        seen.append(json.loads(messages[-1]['content']))
        return json.dumps([plan,review,payload,audit][len(seen)-1])
    with patch.object(service,'_structured_review_text',side_effect=model), patch.object(
            service,'_persist_clarification_requirements',wraps=service._persist_clarification_requirements) as persist:
        result=(list(service.chat_stream(first,[],mode='advanced',route=route))[-1] if stream
                else service.chat(first,[],mode='advanced',route=route))
    persist.assert_not_called()
    assert seen[0]['original_request']=='\n'.join(turns)
    assert result['ok'] and result['project_id']==project['id'],result
    assert len(seen)==4 and seen[1]['original_request']==full
    for request in seen[2:]:assert [s['text'] for s in request['sources']]==turns
    saved=CreativeProjectStore(store.path).get(project['id'])
    assert saved['requirements']['source_followups']==turns[1:]
    assert saved['requirements']['shape']=='circle'
    assert saved['requirements']['dimensions']['radius_m']==1
    v=saved['variants'][-1];ledger=v['requirement_ledger']
    assert candidate_is_accepted(v) and v['geometries'][0]['radius']==1000
    assert [s['text'] for s in ledger['sources']]==turns
    assert ledger['source_interpretation']['source_text']==full
    assert 'source_checklist' not in seen[2]
    assert seen[3]['source_checklist']==[{'kind':'operation','quote':full}]
    assert ledger['independent_verification']['source_checklist']==seen[3]['source_checklist']
    assert ledger['independent_verification']['source_revision']==saved['requirements']['requirement_ledger']['revision_sha256']
    assert [(f['source_id'],f['value_mm']) for f in ledger['requirement_contract']['facts']
            if f['status']=='effective' and f['field']=='radius']==[('user-4',1000)]

def creation(source,plan):
    return {'schema_version':'cad.unified-planning.v1','task':'create',
        'requirements':[{'source_text':source,'contract_paths':['construction.plan']}],
        'construction':{'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
            'confidence':.99,'evidence_text':[source],'plan':deepcopy(plan)}}

@pytest.mark.parametrize('text',[
    '将半径改为480毫米，圆心保持不变。','修改宽度，保持左下角不变。',
    '修改高度，中心不变。','修改宽度，保持右上角位置不变。'])
def test_fixed_anchor_equivalent_word_orders(text):
    expected='lower_left' if '左下角' in text else 'upper_right' if '右上角' in text else 'center'
    assert resize_anchor_from_text(text)==expected

@pytest.mark.parametrize('text,expected',[
    ('将圆心移到(1,2)，半径不变。',None),
    ('其他圆的圆心保持不变。',None),
    ('中心保持不变，左下角不变。','conflicting')])
def test_unrelated_or_conflicting_anchor_is_not_invented(text,expected):
    assert resize_anchor_from_text(text)==expected


@pytest.mark.parametrize('text,expected',[
    ('圆心及右圆保持不变。','center'),('右圆与圆心均保持不变。','center'),
    ('保持右圆和左下角不变。','lower_left'),('左下角以及右上角都不动。','conflicting'),
    ('右圆的圆心及半径保持不变。',None),('不要保持左下角及圆心不变。',None),
    ('如果圆心和右圆保持不变。',None)])
def test_conjoined_preservation_keeps_target_anchor_scope(text,expected):
    assert resize_anchor_from_text(text)==expected


@pytest.mark.parametrize('source,expected',[
    ('只要三个完整圆。它们半径不同。',True),
    ('我需要两条独立线段。它们长度不同。',True),
    ('创建三个闭合矩形。它们尺寸相同。',True),
    ('只要三个圆保持不变，就移动它们旁边的线段。',False),
    ('只要三个完整圆。它们与之前的圆同心。',False)])
def test_quantified_local_plural_is_distinct_from_history(source,expected):
    from app.cad_creation_intent import has_local_plural_reference
    assert has_local_plural_reference(source)==expected


@pytest.mark.parametrize('field,value',[('resize_anchor','lower_left'),('value_mm',580),('value_mm',.48)])
def test_wrong_anchor_or_radius_still_fails_source_grounding(field,value):
    from app.cad_edit_interpreter import parse_structured_cad_interpretation
    row=ROWS['resize'];payload=deepcopy(row['envelope']['edit']);payload['parameters'][field]=value
    result=parse_structured_cad_interpretation(payload,row['source'],canvas_target={
        'geometry_ids':[1],'target_resolution':{'status':'resolved','reason':'canvas_selection','geometry_ids':[1]}})
    assert result is None or result[1]['confidence']<.75

@pytest.mark.parametrize('stream',[False,True])
def test_recorded_projection_question_continues_from_persisted_source(setup,stream):
    service,store=setup;row=ROWS['projection'];seen=[]
    question={'schema_version':'cad.unified-planning.v1','task':'clarify','question':row['question']}
    def model(messages,**kw):
        user=json.loads(messages[-1]['content']);seen.append(user)
        if len(seen)==1:return json.dumps(question)
        full=row['source']+'\n'+row['supplement']
        assert user['original_request']==full
        return json.dumps(creation(full,row['plan']))
    invoke=lambda text,route: (list(service.chat_stream(text,[],mode='advanced',route=route))[-1]
        if stream else service.chat(text,[],mode='advanced',route=route))
    with patch.object(service,'_structured_review_text',side_effect=model):
        first=invoke(row['source'],{'name':'drawing_design','operation':'create','user_message':row['source']})
        assert first['clarification_required'] and first['project_id']
        assert not store.get(first['project_id'])['variants']
        # Model/client histories intentionally empty. The project is canonical.
        result=invoke(row['supplement'],{'name':'drawing_design','operation':'create',
            'selected_project_id':first['project_id'],'user_message':row['supplement']})
    assert result['ok'],result
    assert result['project_id']==first['project_id']
    project=store.get(first['project_id']);assert project['original_prompt']==row['source']
    assert project['requirements']['source_followups']==[row['supplement']]
    assert candidate_is_accepted(project['variants'][-1])


@pytest.mark.parametrize('resolution', ['continue', 'replace'])
@pytest.mark.parametrize('stream', [False, True])
def test_reviewed_pending_creation_owns_the_source_across_delivery(setup, monkeypatch, resolution, stream):
    from tests.test_unified_source_obligations import interpreted
    from app.creative_projects import CreativeProjectStore
    service, store = setup
    for key in ('XLINE_CAD_SOURCE_OBLIGATIONS', 'XLINE_CAD_UNIFIED_REVIEW'):
        monkeypatch.setenv(key, '1')
    monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE', 'experimental')
    first = '画一个圆，圆心在(0,0)，坐标单位米' if resolution == 'continue' else '画一个矩形，宽5米'
    latest = '那就画一个半径1米的圆' if resolution == 'continue' else '改成圆，圆心(0,0)，半径1米'
    project = store.create('pending', first, requirements={'shape':'circle' if resolution=='continue' else 'rectangle'},
                           missing_parameters=['dimensions'])
    route = dict(name='drawing_design', operation='create', selected_project_id=project['id'], user_message=latest)
    turns = [first, latest] if resolution == 'continue' else [latest]
    full = '\n'.join(turns)
    plan = interpreted()
    plan['pending_resolution'] = resolution
    plan['requirements'][0]['source_text'] = full
    plan['construction']['evidence_text'] = [full]
    plan['source_obligations']['obligations'][0]['source_text'] = full
    plan['source_obligations']['obligations'][0]['interpretation'] = 'private-planner-reasoning'
    verification = dict(schema_version='cad.independent-verification.v1', semantic_coverage='complete',
        unsupported_requirements=[], obligations=[dict(requirement_id='ring',tool='circle',
            source_refs=[dict(source_id=f'user-{i}',quote=t) for i,t in enumerate(turns,1)],
            expected_mm=dict(center_x=0,center_y=0,radius=1000))])
    replies = iter([plan,dict(schema_version='cad.unified-review.v1',verdict='accept',findings=[]),
                    verification,dict(verdict='complete',missing_requirements=[],unsupported_claims=[],required_relations=[])])
    seen = []
    def model(messages, **kwargs):
        seen.append(json.loads(messages[-1]['content']))
        return json.dumps(next(replies))
    with patch.object(service,'_structured_review_text',side_effect=model):
        result = (list(service.chat_stream(latest,[],mode='advanced',route=route))[-1] if stream
                  else service.chat(latest,[],mode='advanced',route=route))
    assert seen[0]['scene']['pending_creation']['source_turns'] == [first, latest]
    assert result['ok'], result
    assert len(seen)==4
    assert 'private-planner-reasoning' not in json.dumps(seen[2:])
    for request in seen[2:]:
        assert [s['text'] for s in request['sources']] == turns
    saved = CreativeProjectStore(store.path).get(result['project_id'])
    assert (saved['id']==project['id']) == (resolution=='continue')
    if resolution=='replace':
        assert store.get(project['id'])==project
    variant = saved['variants'][-1]
    assert candidate_is_accepted(variant)
    assert variant['construction_record']['independent_verification']['formal_delivery_authorized']
    assert [s['text'] for s in variant['requirement_ledger']['sources']]==turns

@pytest.mark.parametrize('stream',[False,True])
def test_recorded_radius_edit_reaches_existing_executor_and_retains_center(setup,stream):
    service,store=setup;row=ROWS['resize']
    with patch.object(service,'_structured_review_text',return_value=json.dumps(creation(row['base_source'],row['base_plan']))):
        initial=service.chat(row['base_source'],[],mode='advanced')
    p=store.get(initial['project_id']);v=p['variants'][-1];before=deepcopy(v['geometries'])
    payload=deepcopy(row['envelope']);payload={k:payload[k] for k in ['schema_version','task','requirements','edit']}
    route={'name':'drawing_design','operation':'modify','user_message':row['source'],
        'selected_project_id':p['id'],'selected_variant_id':v['id'],
        'drawing_selection':{'scope':'entity','project_id':p['id'],'variant_id':v['id'],
            'geometry_ids':[g['id'] for g in before]}}
    with patch.object(service,'_structured_review_text',return_value=json.dumps(payload)):
        result=(list(service.chat_stream(row['source'],[],mode='advanced',route=route))[-1] if stream
                else service.chat(row['source'],[],mode='advanced',route=route))
    assert result['ok'],result
    saved=store.get(p['id']);new=saved['variants'][-1]
    assert new['parent_variant_id']==v['id'] and candidate_is_accepted(new)
    assert saved['variants'][0]['geometries']==before
    assert new['geometries'][0]['center']==before[0]['center']
    assert new['geometries'][0]['radius']==480


def test_http_projection_answer_uses_durable_project_without_client_history_or_project_id(setup,tmp_path):
    from app import agent_http_service as http
    from app import agent_service as service_module
    from app.schemas import AgentChatRequest
    from app.conversation_memory import ConversationMemoryStore
    from app.agent_run_store import AgentRunStore
    service,store=setup;row=ROWS['projection'];seen=[]
    memory=ConversationMemoryStore(tmp_path/'memory.json')
    def model(messages,**kw):
        source=json.loads(messages[-1]['content'])['original_request'];seen.append(source)
        if len(seen)==1:return json.dumps({'schema_version':'cad.unified-planning.v1','task':'clarify','question':row['question']})
        assert source==row['source']+'\n'+row['supplement']
        return json.dumps(creation(source,row['plan']))
    with patch.object(http,'robot_agent',service),patch.object(http,'get_creative_project_store',return_value=store), \
         patch.object(http,'conversation_memory',memory),patch.object(service_module,'conversation_memory',memory), \
         patch.object(http,'agent_runs',AgentRunStore(tmp_path/'runs.json')), \
         patch.object(service,'_structured_review_text',side_effect=model):
        first=http.agent_chat(AgentChatRequest(message=row['source'],mode='advanced',conversation_id='projection-http'))
        result=http.agent_chat(AgentChatRequest(message=row['supplement'],mode='advanced',conversation_id='projection-http'))
    assert result['ok'],result
    assert result['project_id']==first['project_id']
    assert len(store.list())==1 and candidate_is_accepted(store.get(first['project_id'])['variants'][-1])


def test_new_creation_does_not_inherit_old_clarification_or_mutate_it(setup):
    service,store=setup;row=ROWS['projection'];question={'schema_version':'cad.unified-planning.v1','task':'clarify','question':row['question']}
    with patch.object(service,'_structured_review_text',return_value=json.dumps(question)):
        first=service.chat(row['source'],[],mode='advanced')
    before=deepcopy(store.get(first['project_id']));source=ROWS['resize']['base_source']
    with patch.object(service,'_structured_review_text',return_value=json.dumps(question)) as model:
        second=service.chat(source,[],mode='advanced',route={'selected_project_id':first['project_id'],'user_message':source})
    assert json.loads(model.call_args.args[0][-1]['content'])['original_request']==source
    assert second['project_id']!=first['project_id'] and store.get(first['project_id'])==before


def test_edit_clarification_does_not_rewrite_accepted_project_requirements(setup):
    service,store=setup;row=ROWS['resize']
    with patch.object(service,'_structured_review_text',return_value=json.dumps(creation(row['base_source'],row['base_plan']))):
        first=service.chat(row['base_source'],[],mode='advanced')
    before=deepcopy(store.get(first['project_id']));v=before['variants'][-1]
    with patch.object(service,'_structured_review_text',return_value=json.dumps({
        'schema_version':'cad.unified-planning.v1','task':'clarify','question':'请明确修改后的半径。'})):
        result=service.chat('调整选中的圆',[],mode='advanced',route={'selected_project_id':before['id'],'selected_variant_id':v['id']})
    assert result['clarification_required']
    assert store.get(before['id'])==before and len(store.list())==1
