import json
from pathlib import Path
import pytest
from evaluations.heart_acceptance_candidate_v3 import compare
from evaluations.stress_heart_candidate_v1 import scenarios

ROWS={r['response_index']:r for r in json.loads((Path(__file__).parent/'fixtures/recorded_shallow_notch_audit.json').read_text(encoding='utf-8'))}


def test_historical_parametric_source_is_rejected_by_inherited_whole_profile():
    row=ROWS[3];result=compare(row['source'],row['payload'])
    assert not result['v2_result']['candidate_passed']
    assert result['decision']=='rejected' and not result['candidate_passed']
    assert result['reason']=='inherited_checks_not_passed'
    assert not result['formal_candidate_accepted']


def test_supported_bezier_with_agreeing_evidence_can_pass_offline():
    row=json.loads((Path(__file__).parent/'fixtures/smooth_heart_reference_profile.json').read_text(encoding='utf-8'))
    payload={'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
             'confidence':.99,'evidence_text':[row['source']],'plan':row['plan']}
    result=compare(row['source'],payload)
    assert result['decision']=='passed'
    assert result['geometry_unchanged']
    assert result['source_minimum']['minimum_kind']=='isolated_point'
    assert result['legacy_passed'] and not result['formal_candidate_accepted']
    unresolved=compare(row['source'],payload,_minimum_measure=lambda _: {'status':'unverified'})
    assert unresolved['decision']=='undetermined' and not unresolved['candidate_passed']


def test_historical_bezier_is_not_promoted_by_an_isolated_minimum():
    row=ROWS[5];result=compare(row['source'],row['payload'])
    assert result['decision']=='rejected' and not result['candidate_passed']


@pytest.mark.parametrize('name',['rounded_u_160','rounded_u_400'])
def test_literal_flat_boundary_remains_rejected(name):
    row=ROWS[3];result=compare(row['source'],dict(scenarios(row))[name])
    assert result['decision']=='rejected'


def test_central_peak_is_not_promoted_by_a_bottom_point():
    row=ROWS[7];result=compare(row['source'],row['payload'])
    assert result['decision']=='rejected'


def test_unsupported_explicit_requirement_is_not_a_pass():
    row=ROWS[5];result=compare(row['source']+'，凹口深度10厘米',row['payload'])
    assert result['decision']=='undetermined'
    assert not result['candidate_passed']
