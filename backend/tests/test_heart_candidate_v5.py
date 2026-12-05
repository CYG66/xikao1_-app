from copy import deepcopy
import json
from pathlib import Path
import pytest
from evaluations.heart_acceptance_candidate_v5 import compare,compatibility_decision
ROWS=json.loads((Path(__file__).parent/'fixtures/recorded_legacy_heart_regressions.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('row',ROWS)
def test_old_shadow_compatibility_cannot_override_new_whole_shape_failure(row):
    result=compare(row['source'],row['payload'])
    # The old report remains historical; compare() uses the CURRENT verifier.
    assert not result['legacy_passed']
    assert result['decision']=='rejected'
    assert result['reason']=='inherited_checks_not_passed'
    assert not result['formal_candidate_accepted']


def test_unsupported_analysis_alone_still_does_not_invalidate_verified_geometry():
    result=compatibility_decision({'legacy_passed':True,'decision':'undetermined',
        'reason':'source_extremum_not_resolved','candidate_passed':False})
    assert result['decision']=='passed'
    assert result['decision_origin']=='legacy_acceptance_retained'


def test_real_new_rejection_is_not_hidden_by_legacy_compatibility():
    previous={'legacy_passed':True,'decision':'rejected','candidate_passed':False,'reason':'source_has_lowest_flat_interval'}
    before=deepcopy(previous);result=compatibility_decision(previous)
    assert previous==before
    assert result['decision']=='undetermined' and not result['candidate_passed']
    assert result['decision_origin']=='legacy_new_rule_conflict'


def test_legacy_failure_does_not_gain_a_pass_from_missing_evidence():
    result=compatibility_decision({'legacy_passed':False,'decision':'undetermined','candidate_passed':False,'reason':'source_extremum_not_resolved'})
    assert result['decision']=='undetermined' and not result['candidate_passed']
