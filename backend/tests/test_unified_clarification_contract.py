"""Clarification is non-executable; model faults are not user ambiguity."""
from pathlib import Path
import json
from unittest.mock import patch
import pytest
from app.cad_unified_planning import parse_unified_planning, UnifiedCadPlanning, UnifiedCadReview
from tests.test_unified_cad_entry import setup, creation, SOURCE


def test_public_and_nested_schema_advertise_the_actual_task_boundary():
    for schema in (UnifiedCadPlanning.model_json_schema(),
                   UnifiedCadReview.model_json_schema()['$defs']['UnifiedCadPlanning']):
        cases={c['properties']['task']['const']:c for c in schema['oneOf']}
        assert set(cases)=={'create','modify','clarify','not_cad','state_action'}
        clarify=cases['clarify']
        assert clarify['properties']['edit']=={'type':'null'}
        assert clarify['properties']['construction']=={'type':'null'}
        assert clarify['properties']['requirements']=={'maxItems':0}
        assert 'question' in clarify['required']
        assert 'requirements' in cases['modify']['required']


@pytest.mark.parametrize('change',['edit','construction','links','empty_question','unknown_field'])
def test_clarification_cannot_smuggle_an_executable_or_unrepresented_link(change):
    payload={'schema_version':'cad.unified-planning.v1','task':'clarify','question':'你指圆心距离还是边缘净间距？'}
    if change=='edit':payload['edit']={'schema_version':'cad.language-interpretation.v1','is_cad_edit':False,'evidence_text':[SOURCE],'confidence':.9}
    if change=='construction':payload['construction']=creation()['construction']
    if change=='links':payload['requirements']=[{'source_text':SOURCE,'contract_paths':['edit.operation']}]
    if change=='empty_question':payload['question']='  '
    if change=='unknown_field':payload['assumptions']=[]
    with pytest.raises(ValueError):parse_unified_planning(payload,SOURCE)


def test_replay_real_invalid_clarification_preserves_diagnostics_without_executing(setup):
    service,store=setup
    row=json.loads((Path(__file__).parent/'fixtures/recorded_clarification_contract.json').read_text(encoding='utf-8'))
    assert len(row['outputs'])==2
    with patch.object(service,'_structured_review_text',side_effect=row['outputs']) as model, \
         patch.object(service,'_apply_cad_edit_commands',side_effect=AssertionError('No execution')), \
         patch.object(service,'_formal_cad_construction',side_effect=AssertionError('No creation')):
        result=service.chat(row['source'],[],mode='advanced')
    assert model.call_count==2
    assert result['ok'] is False and result['clarification_required'] is False
    assert result['unified_failure']['stage']=='planning'
    assert result['unified_failure']['kind']=='invalid_contract'
    assert len(result['unified_model_attempts'])==2
    assert all(a['error'] for a in result['unified_model_attempts'])
    assert not any(s in result['message'] for s in ['schema','validation error','input_value','pydantic','contract_paths'])
    assert not store.list()


@pytest.mark.parametrize('question',[
    '请填写 width_m=3 和 height_m=2。',
    '请修正 schema_version 或 contract_paths。',
    '出现 validation error，详情 input_value。'])
def test_model_question_cannot_show_internal_fields_or_validation_details(setup,question):
    service,store=setup
    payload={'schema_version':'cad.unified-planning.v1','task':'clarify','question':question}
    with patch.object(service,'_structured_review_text',return_value=json.dumps(payload)) as model:
        result=service.chat(SOURCE,[],mode='advanced')
    assert model.call_count==2 and not result['clarification_required']
    assert question not in result['message'] and not store.list()


def test_valid_question_remains_a_question_and_never_generates_a_candidate(setup):
    service,store=setup
    question='你指两个圆的圆心距离，还是边缘净间距？'
    with patch.object(service,'_structured_review_text',return_value=json.dumps({
        'schema_version':'cad.unified-planning.v1','task':'clarify','requirements':[],'question':question})) as model:
        result=service.chat(SOURCE,[],mode='advanced')
    assert model.call_count==1
    assert result['ok'] is False and result['clarification_required'] is True
    assert not result.get('error_code') and result['message']==question
    assert result['project_id'] == store.list()[0]['id']
    assert store.list()[0]['original_prompt'] == SOURCE
    assert not store.list()[0]['variants']


@pytest.mark.parametrize('stage',['planning','semantic_review'])
def test_provider_failure_does_not_request_user_parameters_or_add_retries(setup,monkeypatch,stage):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    outputs=([RuntimeError('provider internal_trace')] if stage=='planning' else
             [json.dumps(creation()),RuntimeError('provider internal_trace')])
    with patch.object(service,'_structured_review_text',side_effect=outputs) as model:
        result=service.chat(SOURCE,[],mode='advanced')
    assert model.call_count==len(outputs)
    assert not result['clarification_required'] and result['unified_failure']['stage']==stage
    assert result['unified_failure']['kind']=='provider_error'
    assert result['unified_model_attempts'][-1]['error']=='provider internal_trace'
    assert 'internal_trace' not in result['message'] and not store.list()


def test_unexpected_execution_error_uses_plain_message_and_keeps_internal_detail(setup):
    service,store=setup
    with patch.object(service,'_structured_review_text',return_value=json.dumps(creation())), \
         patch.object(service,'_formal_cad_construction',side_effect=KeyError('internal_geometry_field')):
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['unified_failure']['stage']=='execution'
    assert 'internal_geometry_field' in result['unified_failure']['detail']
    assert 'internal_geometry_field' not in result['message']
    assert not result['clarification_required'] and not store.list()
