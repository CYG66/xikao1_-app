from copy import deepcopy
import pytest
from app.agent_response_builder import normalize_acceptance_response


def test_legacy_record_is_adapted_without_mutating_storage():
    value={'variant':{'construction_record':{'source_acceptance':{'status':'partial','review_required':False}}}}
    original=deepcopy(value)
    result=normalize_acceptance_response(value)
    assert result['acceptance_summary']['review_required'] is True
    assert value==original


def test_tool_and_envelope_share_public_summary():
    summary={'status':'review_required','review_required':True}
    result=normalize_acceptance_response({'tool_results':[{'variant':{'construction_record':{'acceptance_summary':summary}}}]})
    assert result['acceptance_summary']==result['tool_results'][0]['acceptance_summary']==summary


def test_explicit_complete_acceptance_and_non_cad_response():
    summary={'status':'passed','review_required':False}
    assert normalize_acceptance_response({'acceptance_summary':summary})['acceptance_summary']==summary
    assert normalize_acceptance_response({'ok':True})=={'ok':True}


def test_partial_evidence_overrides_optimistic_summary():
    result=normalize_acceptance_response({'acceptance_summary':{'status':'passed','review_required':False},
        'source_acceptance':{'status':'partial'}})
    assert result['acceptance_summary']['status']=='review_required'


def test_current_persisted_variant_summary_is_not_overwritten_by_one_partial_subreport():
    summary={'status':'passed','review_required':False,'verified_checks':1}
    variant={
        'id':'variant-current',
        'acceptance_summary':summary,
        'construction_record':{
            'acceptance_summary':summary,
            'source_acceptance':{'status':'not_checked','coverage':'partial','checks':[]},
        },
    }
    result=normalize_acceptance_response({
        'variants':[variant],
        'tool_results':[{'kind':'candidate_commit','variant_id':'variant-current'}],
        'acceptance_summary':{'status':'review_required','review_required':True},
    })
    assert result['variant']['id']=='variant-current'
    assert result['acceptance_summary']['status']=='passed'
    assert result['acceptance_summary']['verified_checks']==1


def test_local_repair_is_exposed_as_public_repair_changes_contract():
    result=normalize_acceptance_response({
        'acceptance_summary':{'status':'passed','review_required':False},
        'local_repair_validation':{
            'verified':True,
            'changed_step_refs':['outer'],
            'changed_fields_by_ref':{'outer':{'vertices':{'before':[], 'after':[1]}}},
        },
    })
    assert result['acceptance_summary']['repair_changes']['changed_step_refs']==['outer']
    assert result['acceptance_summary']['repair_changes']['changed_fields_by_ref']['outer']['vertices']['after']==[1]


def test_persisted_repair_changes_are_restored_for_legacy_history():
    result=normalize_acceptance_response({
        'variant':{'construction_record':{
            'acceptance_summary':{'status':'passed','review_required':False},
            'repair_changes':{'changed_step_refs':['inner']},
        }},
    })
    assert result['acceptance_summary']['repair_changes']['changed_step_refs']==['inner']


def test_repair_only_history_is_marked_for_review():
    result=normalize_acceptance_response({'variant':{'construction_record':{
        'repair_changes':{'changed_step_refs':['outer']},
    }}})
    assert result['acceptance_summary']['status']=='review_required'


@pytest.mark.parametrize('variant', [
    {'acceptance_summary': {'status': 'passed'},
     'construction_record': {'acceptance_summary': {'status': 'failed'}}},
    {'acceptance_summary': {'status': 'passed'},
     'construction_record': {'acceptance_summary': {'status': 'passed', 'review_required': True}}},
    {'construction_record': {'acceptance_summary': {'status': 'passed'}}},
    {'id': 'missing-evidence'},
])
def test_candidate_summary_cannot_promote_ineligible_evidence(variant):
    from app.cad_candidate_state import candidate_is_accepted
    value = {'variant': variant, 'acceptance_summary': {'status': 'passed'}}
    before = deepcopy(value)
    assert not candidate_is_accepted(variant)
    result = normalize_acceptance_response(value)
    assert result['acceptance_summary']['status'] == 'review_required'
    assert result['acceptance_summary']['review_required'] is True
    assert value == before
    assert normalize_acceptance_response(result) == result


def test_failed_source_without_candidate_cannot_keep_optimistic_pass():
    result = normalize_acceptance_response({
        'acceptance_summary': {'status': 'passed', 'review_required': False},
        'source_acceptance': {'status': 'failed'},
    })
    assert result['acceptance_summary']['status'] == 'review_required'


def test_nested_tool_candidate_conflict_is_not_repromoted_by_envelope():
    result = normalize_acceptance_response({'tool_results': [{'variant': {
        'acceptance_summary': {'status': 'passed'},
        'construction_record': {'acceptance_summary': {'status': 'failed'}},
    }}]})
    assert result['acceptance_summary']['status'] == 'review_required'
    assert result['tool_results'][0]['acceptance_summary']['status'] == 'review_required'


def test_real_committed_candidate_remains_accepted_after_store_reload(tmp_path):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted

    text = '画一个圆，圆心(0,0)，半径1米，只画这一个圆，坐标单位米。只生成预览，不执行小车。'
    interpretation = interpret_construction_request(text, lambda *_: {
        'schema_version': 'cad.construction-interpretation.v1',
        'is_construction_request': True, 'confidence': .99,
        'evidence_text': [text], 'assumptions': [],
        'plan': {'units': 'm', 'steps': [{'op': 'add_circle', 'step_id': 'c',
            'output_ref': 'c', 'semantic': {'label': '圆'},
            'center': {'x': 0, 'y': 0}, 'radius': 1}]},
    }, force_structured_model=True)
    assert interpretation['status'] == 'ready', interpretation
    path = tmp_path / 'projects.json'
    committed = commit_construction_interpretation(text, interpretation, store=CreativeProjectStore(path))
    reloaded = CreativeProjectStore(path).get(committed['project_id'])
    variant = reloaded['variants'][0]
    assert candidate_is_accepted(variant)
    result = normalize_acceptance_response({'variant': variant})
    assert result['acceptance_summary'] == variant['acceptance_summary']
    assert result['variant']['geometries'] == committed['recommended_variant']['geometries']
