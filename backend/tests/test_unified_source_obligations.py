"""Source interpretation is preserved, not promoted to measured acceptance."""
from copy import deepcopy
import json
from unittest.mock import patch
import pytest
from tests.test_unified_cad_entry import setup, creation, SOURCE
from app.cad_unified_planning import parse_unified_planning, parse_unified_review
from app.creative_projects import CreativeProjectStore


def interpreted():
    p = creation()
    p['source_obligations'] = {
        'objects':[{'object_ref':'circle','source_text':'圆','description':'本次新建圆'}],
        'obligations':[{'requirement_id':'create','source_text':SOURCE,'kind':'operation',
            'interpretation':'圆心为原点，半径1000毫米', 'object_refs':['circle'],
            'disposition':'represented','contract_paths':['construction.plan.steps[0]']}]}
    return p


def unresolved():
    source = '复制这个圆，再把副本旋转90度，其他图形不变'
    obligations = []
    for key, quote, kind, refs, deps in [
            ('copy','复制这个圆','operation',['original','copy'],[]),
            ('rotate','再把副本旋转90度','operation',['copy'],['copy']),
            ('protect','其他图形不变','preservation',[],[])]:
        obligations.append({'requirement_id':key,'source_text':quote,'kind':kind,
            'interpretation':quote,'object_refs':refs,'depends_on':deps,
            'disposition':'unsupported','reason':'本轮单操作接口无法完整执行该组合'})
    return source, {'schema_version':'cad.unified-planning.v1','task':'clarify',
        'question':'当前组合尚不能一次完成，请确认是否分步执行。',
        'source_obligations':{'objects':[
            {'object_ref':'original','source_text':'这个圆','description':'待绑定的原圆'},
            {'object_ref':'copy','source_text':'副本','description':'复制产生的新对象'}],
            'obligations':obligations}}


@pytest.mark.parametrize('change',['duplicate','object','dependency','cycle','quote','path','unresolved'])
def test_invalid_source_contract_is_rejected_without_semantic_alias_guessing(change):
    p = interpreted(); item = p['source_obligations']['obligations'][0]
    if change == 'duplicate': p['source_obligations']['obligations'].append(deepcopy(item))
    if change == 'object': item['object_refs'] = ['invented']
    if change == 'dependency': item['depends_on'] = ['invented']
    if change == 'cycle': item['depends_on'] = ['create']
    if change == 'quote': item['source_text'] = '半径两米'
    if change == 'path': item['contract_paths'] = ['construction.plan.missing']
    if change == 'unresolved': item.update(disposition='unsupported',reason='未接通',contract_paths=[])
    with pytest.raises((ValueError,KeyError)):
        parse_unified_planning(p,SOURCE,require_obligations=True)


def test_compound_order_and_protection_survive_clarification():
    source, p = unresolved()
    result = parse_unified_planning(p,source,require_obligations=True)
    assert result['source_obligations']['obligations'][1]['depends_on'] == ['copy']
    assert len(result['source_obligations']['obligations']) == 3
    assert not result.get('edit') and not result.get('construction')
    revision = {'schema_version':'cad.unified-review.v1','verdict':'revise',
        'findings':['组合未接通'], 'revised_plan':p}
    assert parse_unified_review(revision,source,require_obligations=True)['revised_plan'] == result


@pytest.mark.parametrize('stream',[False,True])
def test_strict_entry_preserves_source_claims_in_saved_ledger(setup,monkeypatch,stream):
    service,store = setup
    monkeypatch.delenv('XLINE_CAD_SOURCE_OBLIGATIONS')  # strict is the unified default
    with patch.object(service,'_structured_review_text',return_value=json.dumps(interpreted())):
        result = (list(service.chat_stream(SOURCE,[],mode='advanced'))[-1] if stream
                  else service.chat(SOURCE,[],mode='advanced'))
    assert result['ok'],result
    child = CreativeProjectStore(store.path).get(result['project_id'])['variants'][-1]
    claims = child['requirement_ledger']['source_interpretation']
    assert claims['authority'] == 'model_interpretation_only'
    assert claims['verification_status'] == 'not_checked'
    assert claims['obligations'][0]['source_evidence']['text'] == SOURCE
    assert child['geometries'][0]['radius'] == 1000
    assert claims['obligations'][0]['contract_paths'] == ['construction.plan.steps.0']


def test_strict_entry_corrects_missing_obligations_with_existing_retry(setup,monkeypatch):
    service,store = setup
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(creation()),json.dumps(interpreted())]) as model:
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'] and model.call_count == 2
    assert result['unified_planning']['model_attempts'][0]['status'] == 'invalid_contract'


def test_clarification_persists_unresolved_obligations_and_no_geometry(setup,monkeypatch):
    service,store=setup; source,p=unresolved()
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','1')
    with patch.object(service,'_structured_review_text',return_value=json.dumps(p)):
        result=service.chat(source,[],mode='advanced')
    assert result['clarification_required'] and not result['ok']
    project=CreativeProjectStore(store.path).get(result['project_id'])
    assert not project['variants']
    assert len(project['requirements']['requirement_ledger']['source_interpretation']['obligations']) == 3


def test_edit_ledger_replaces_parent_claims_and_preserves_source_and_parent(setup,monkeypatch):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS','1')
    with patch.object(service,'_structured_review_text',return_value=json.dumps(interpreted())):
        created=service.chat(SOURCE,[],mode='advanced')
    project=store.get(created['project_id']); parent=deepcopy(project['variants'][-1])
    source='把圆向右移动100毫米，其他图形不变'
    payload={'schema_version':'cad.unified-planning.v1','task':'modify',
        'requirements':[{'source_text':source,'contract_paths':['edit.parameters.dx_mm']}],
        'edit':{'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,
            'operation':'translate','target':{'scope':'selection'},
            'parameters':{'dx_mm':100,'dy_mm':0,'coordinate_frame':'drawing'},
            'constraints':[{'kind':'preserve_non_target'}],'evidence_text':[source],'confidence':.99},
        'source_obligations':{'objects':[{'object_ref':'selected','source_text':'圆','description':'画布选中的圆'}],
            'obligations':[
                {'requirement_id':'move','kind':'operation','source_text':'向右移动100毫米',
                 'interpretation':'绘图坐标X增加100毫米','object_refs':['selected'],
                 'disposition':'represented','contract_paths':['edit.parameters.dx_mm']},
                {'requirement_id':'protect','kind':'preservation','source_text':'其他图形不变',
                 'interpretation':'非目标图形保持不变','disposition':'represented',
                 'contract_paths':['edit.constraints.0']}]}}
    route={'name':'drawing_design','operation':'modify','selected_project_id':project['id'],
        'selected_variant_id':parent['id'],'drawing_selection':{'scope':'entity',
            'project_id':project['id'],'variant_id':parent['id'],'geometry_ids':[1]}}
    with patch.object(service,'_structured_review_text',return_value=json.dumps(payload)):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'],result
    variants=CreativeProjectStore(store.path).get(project['id'])['variants']
    assert variants[0]['geometries']==parent['geometries']
    assert variants[-1]['geometries'][0]['center']['x']==100
    claims=variants[-1]['requirement_ledger']['source_interpretation']
    assert claims['source_text']==source
    assert {o['requirement_id'] for o in claims['obligations']}=={'move','protect'}
