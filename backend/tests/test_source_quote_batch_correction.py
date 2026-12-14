import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock
import pytest
from app.cad_unified_planning import parse_unified_planning
from app.cad_requirement_ledger import bind_source_fragments,SourceEvidenceError
from app.cad_independent_acceptance import run
from tests.test_independent_acceptance_agent import data


def test_recorded_real_planner_error_reports_every_nonliteral_field():
    row=json.loads((Path(__file__).parent/'fixtures/recorded_nonliteral_source_quotes.json').read_text(encoding='utf-8'))
    with pytest.raises(ValueError) as caught:parse_unified_planning(row['payload'],row['source'],require_obligations=True)
    errors=json.loads(str(caught.value).split('source_quote_errors=',1)[1])
    assert len(errors)>1
    assert any(e['path'].startswith('requirements.') for e in errors)
    assert any(e['path'].startswith('source_obligations.') for e in errors)
    assert all(e['quote'] not in row['source'] for e in errors)
    assert len({e['path'] for e in errors})==len(errors)


def test_source_binder_keeps_literal_boundary_and_collects_all_failures():
    ledger={'sources':[{'source_id':'user-1','text':'width 2.8 m and height 1.3 m'}]}
    refs=[{'source_id':'user-1','quote':'width is 2.8 m'}, {'source_id':'user-1','quote':'height is 1.3 m'}]
    with pytest.raises(SourceEvidenceError) as caught:bind_source_fragments(ledger,refs)
    assert [e['fragment_index'] for e in caught.value.diagnostic['invalid_fragments']]==[0,1]
    assert refs[0]['quote']=='width is 2.8 m'  # no programmatic quote repair


@pytest.mark.parametrize('fault',[None,'change_value','drop_object','still_nonliteral'])
def test_verifier_one_correction_changes_sources_only(fault):
    ledger,geometries,valid=data();bad=deepcopy(valid)
    for item in bad['obligations'][:2]:item['quote']+=' not in the request'
    repaired=deepcopy(valid)
    if fault=='change_value':repaired['obligations'][0]['expected_mm']['width']+=1
    elif fault=='drop_object':repaired['obligations'].pop()
    elif fault=='still_nonliteral':repaired=bad
    model=Mock(side_effect=[bad,repaired]);report=run(ledger,geometries,model)
    assert model.call_count==2
    feedback=json.loads(model.call_args_list[1].args[0][-1]['content'])
    assert len(feedback['source_diagnostic']['invalid_sources'])==2
    assert report['status']==('compiled_checks_satisfied' if fault is None else 'unavailable')
    assert report['source_correction']['status']==('references_validated' if fault is None else 'failed')
