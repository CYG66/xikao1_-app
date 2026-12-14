import json
from copy import deepcopy
from pathlib import Path
import pytest
from app.cad_unified_planning import parse_unified_planning,planning_messages,review_messages

def recorded():
    return json.loads((Path(__file__).parent/'fixtures/recorded_nonliteral_source_quotes.json').read_text(encoding='utf-8'))

def referenced(payload):
    p=deepcopy(payload)
    for item in [*p['requirements'],*p['source_obligations']['objects'],*p['source_obligations']['obligations']]:
        item.pop('source_text',None);item['source_ref']='request:original'
    return p

def test_reference_resolves_exact_current_source_and_roundtrips_without_mutating_input():
    row=recorded();payload=referenced(row['payload']);before=deepcopy(payload)
    result=parse_unified_planning(payload,row['source'],require_obligations=True)
    assert all(x['source_text']==row['source'] for x in result['requirements'])
    assert payload==before
    assert parse_unified_planning(result,row['source'],require_obligations=True)==result
    context=json.loads(planning_messages(row['source'],{},[])[1]['content'])
    review=json.loads(review_messages(row['source'],{},[],result)[1]['content'])
    assert context['source_quote_catalog']==review['source_quote_catalog']=={'request:original':row['source']}

@pytest.mark.parametrize('fault',['unknown','conflicting','missing'])
def test_invalid_reference_cannot_authorize_or_overwrite_quote(fault):
    row=recorded();p=referenced(row['payload']);item=p['requirements'][0]
    if fault=='unknown':item['source_ref']='previous:original'
    elif fault=='conflicting':item['source_text']='invented quote'
    else:item.pop('source_ref')
    with pytest.raises(ValueError):parse_unified_planning(p,row['source'],require_obligations=True)

def test_old_nonliteral_quote_is_still_rejected():
    row=recorded()
    with pytest.raises(ValueError,match='source_quote_errors'):
        parse_unified_planning(row['payload'],row['source'],require_obligations=True)


def test_independent_full_source_reference_normalizes_and_rejects_conflict():
    from app.cad_independent_acceptance import parse_plan
    from tests.test_independent_acceptance_agent import data
    ledger,_,payload=data()
    for o in payload['obligations']:
        o.pop('quote');o['full_source_id']=o.pop('source_id')
    result=parse_plan(payload,ledger)
    assert all(o['quote']==ledger['sources'][0]['text'] for o in result['obligations'])
    payload['obligations'][0]['quote']='do not overwrite this'
    with pytest.raises(ValueError):parse_plan(payload,ledger)
