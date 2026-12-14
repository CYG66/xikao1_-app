"""Unified semantics reuse existing edits and chain replay; no new geometry."""
import json
from copy import deepcopy
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup, creation, SOURCE
from app.cad_unified_planning import parse_unified_planning
from app.creative_projects import CreativeProjectStore


def step(op, parameters, text):
    return {'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,
        'operation':op,'target':{'scope':'selection'},'parameters':parameters,
        'evidence_text':[text],'confidence':.99}


def envelope(source, steps):
    chain=len(steps)>1
    root='edit_chain' if chain else 'edit'
    paths=[f'{root}.{i}.parameters' if chain else 'edit.parameters' for i in range(len(steps))]
    return {'schema_version':'cad.unified-planning.v1','task':'modify',
        root:steps if chain else steps[0],
        'requirements':[{'source_text':source,'contract_paths':paths}],
        'source_obligations':{'objects':[{'object_ref':'selected','source_text':source,
            'description':'当前有效选区'}], 'obligations':[
                {'requirement_id':f'op{i}','source_text':source,'kind':'operation',
                 'interpretation':s['operation'],'object_refs':['selected'],
                 'depends_on':[f'op{i-1}'] if i else [],'disposition':'represented',
                 'contract_paths':[paths[i]]} for i,s in enumerate(steps)]}}


def base(setup,center_x=0):
    service,store=setup
    source=SOURCE if center_x==0 else f'画一个圆，圆心({center_x},0)，半径1米'
    seed=creation(source);seed['construction']['plan']['steps'][0]['center']['x']=center_x
    with patch.object(service,'_structured_review_text',return_value=json.dumps(seed)):
        created=service.chat(source,[],mode='advanced')
    project=store.get(created['project_id']); parent=deepcopy(project['variants'][-1])
    route={'name':'drawing_design','operation':'modify','selected_project_id':project['id'],
        'selected_variant_id':parent['id'],'drawing_selection':{'scope':'entity',
            'project_id':project['id'],'variant_id':parent['id'],'geometry_ids':[1]}}
    return service,store,project,parent,route


@pytest.mark.parametrize('stream',[False,True])
def test_complete_model_chain_executes_last_step_and_persists_provenance(setup,monkeypatch,stream):
    service,store,project,parent,route=base(setup)
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','1')
    source='将选中圆向右移一百毫米，然后绕原点逆时针转九十度，最后以自身圆心放大到一点二倍'
    payload=envelope(source,[step('translate',{'dx_mm':100,'dy_mm':0,'coordinate_frame':'drawing'},source),
        step('rotate',{'angle_degrees':90,'pivot':'origin'},source),
        step('scale',{'factor':1.2,'pivot':'instance_center'},source)])
    # Chain forces the existing semantic reviewer even in planner-only mode.
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),
            json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]) as model:
        result=(list(service.chat_stream(source,[],mode='advanced',route=route))[-1] if stream
                else service.chat(source,[],mode='advanced',route=route))
    assert result['ok'],result
    assert model.call_count==2
    assert result['edit_chain']['step_count']==3
    assert len(result['chain_replay'])==3
    variants=CreativeProjectStore(store.path).get(project['id'])['variants']
    assert len(variants)==2,result
    assert variants[0]['geometries']==parent['geometries']
    circle=variants[-1]['geometries'][0]
    assert circle['center']['x']==pytest.approx(0,abs=1e-5)
    assert circle['center']['y']==pytest.approx(100)
    assert circle['radius']==pytest.approx(1200)
    assert variants[-1]['unified_planning']['semantic_review']['status']=='accept'
    assert len(variants[-1]['requirement_ledger']['source_interpretation']['obligations'])==3


@pytest.mark.parametrize('source,op,params,expected',[
    ('把选中的圆放大到三倍','scale',{'factor':3,'pivot':'instance_center'},3000),
    ('让选中圆的半径变为半米，圆心保持原位','resize',
     {'dimension':'radius','value_mm':500,'resize_anchor':'center'},500)])
def test_reviewed_semantics_do_not_require_legacy_number_spelling(setup,monkeypatch,source,op,params,expected):
    service,store,project,parent,route=base(setup)
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','1')
    payload=envelope(source,[step(op,params,source)])
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),
            json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    # Larger changes may require the existing confirmation, not be misreported
    # as a lexical interpretation failure.
    assert result.get('unified_failure') is None
    contract=result['cad_edit_contract']
    assert contract['intent_grounding']['authority']=='unified_model_semantic_review'
    if result.get('pending_action'):
        assert len(store.get(project['id'])['variants'])==1
    else:
        child=store.get(project['id'])['variants'][-1]
        assert child['geometries'][0]['radius']==expected


def test_reviewer_corrects_wrong_signed_rotation_before_execution(setup,monkeypatch):
    service,store,project,parent,route=base(setup,center_x=2)
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    source='把选中的圆绕原点逆时针转九十度'
    correct=envelope(source,[step('rotate',{'angle_degrees':90,'pivot':'origin'},source)])
    wrong=deepcopy(correct);wrong['edit']['parameters']['angle_degrees']=-90
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(wrong),json.dumps({
            'schema_version':'cad.unified-review.v1','verdict':'revise','findings':['逆时针应为正90度'],
            'revised_plan':correct})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    assert result['cad_edit_contract']['parameters']['angle_degrees']==90
    assert result['unified_planning']['semantic_review']['status']=='revise'
    circle=store.get(project['id'])['variants'][-1]['geometries'][0]
    assert circle['center']['x']==pytest.approx(0,abs=1e-6)
    assert circle['center']['y']==pytest.approx(2000)


def test_chain_cannot_mix_unsupported_actions_or_omit_step_sources():
    source='选中的圆向右移动100毫米，再旋转90度'
    p=envelope(source,[step('translate',{'dx_mm':100,'dy_mm':0},source),
                       step('rotate',{'angle_degrees':90,'pivot':'origin'},source)])
    p['requirements'][0]['contract_paths']=['edit_chain.0']
    p['source_obligations']['obligations']=p['source_obligations']['obligations'][:1]
    with pytest.raises(ValueError,match='each edit chain step'):
        parse_unified_planning(p,source)
    p=envelope(source,[step('translate',{'dx_mm':100,'dy_mm':0},source),
                       step('duplicate',{'direction':'right','distance_mm':100},source)])
    with pytest.raises(ValueError,match='safe operations'):
        parse_unified_planning(p,source)


@pytest.mark.parametrize('invalid',['missing_parameter','stale_selection','late_failure'])
def test_semantic_authority_retains_parameter_binding_and_atomic_execution_checks(setup,monkeypatch,invalid):
    service,store,project,parent,route=base(setup)
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    source='选中的圆先向右移动100毫米，再调整尺寸'
    steps=[step('translate',{'dx_mm':100,'dy_mm':0},source)]
    if invalid=='missing_parameter': steps[0]['parameters'].pop('dy_mm')
    if invalid=='stale_selection': route['drawing_selection']['variant_id']='stale-variant'
    if invalid=='late_failure': steps.append(step('resize',{'dimension':'width','value_mm':400},source))
    payload=envelope(source,steps)
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),
            json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    if invalid=='missing_parameter':
        assert result.get('clarification_required'),result
    else:
        assert not result['ok'],result
    reread=CreativeProjectStore(store.path).get(project['id'])
    assert len(reread['variants'])==1
    assert reread['variants'][0]['geometries']==parent['geometries']


def test_existing_confirmation_replays_reviewed_contract_and_retains_source_ledger(setup,monkeypatch):
    service,store,project,parent,route=base(setup)
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    source='把选中圆以自身圆心放大到十倍'
    payload=envelope(source,[step('scale',{'factor':10,'pivot':'instance_center'},source)])
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),
            json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    assert len(store.get(project['id'])['variants'])==1
    assert service.pending
    action_id=next(iter(service.pending))
    with patch.object(service,'_structured_review_text',side_effect=AssertionError('confirmation must not reinterpret')):
        confirmed=service.confirm(action_id,True)
    assert confirmed['ok'],confirmed
    child=CreativeProjectStore(store.path).get(project['id'])['variants'][-1]
    assert child['geometries'][0]['radius']==10000
    assert child['unified_planning']['original_request']==source
    assert child['requirement_ledger']['source_interpretation']['source_text']==source
