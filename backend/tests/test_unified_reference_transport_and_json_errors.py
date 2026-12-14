import json
from copy import deepcopy
from unittest.mock import patch
import pytest
from app.cad_unified_planning import (planning_messages,review_messages,source_citations_for_model,
    parse_model_json_object)
from tests.test_unified_cad_entry import setup,creation,SOURCE


def test_new_output_schemas_request_ids_and_review_does_not_reexpand_whole_quotes():
    candidate=creation();original=deepcopy(candidate)
    for messages in [planning_messages(SOURCE,{},[]),review_messages(SOURCE,{},[],candidate)]:
        context=json.loads(messages[1]['content'])
        for name in ['RequirementLink','SourceObject','SourceObligation']:
            schema=context['output_schema']['$defs'][name]
            assert schema['properties']['source_text']=={'type':'null'}
            assert 'source_ref' in schema['required']
        assert context['source_quote_catalog']['request:original']==SOURCE
    received=json.loads(review_messages(SOURCE,{},[],candidate)[1]['content'])['candidate']
    assert received['requirements'][0]['source_ref']=='request:original'
    assert 'source_text' not in received['requirements'][0]
    assert candidate==original


def test_transport_cannot_fix_wrong_quotes_or_expand_subfragments():
    p={'requirements':[{'source_text':'height is 1.3 m'},{'source_text':'height 1.3 m'}]}
    assert source_citations_for_model(p,'width 2.8 m and height 1.3 m')==p


@pytest.mark.parametrize('text,reason',[('{"a":1}}','invalid_json: Extra data'),
    ('{"a":','invalid_json:'),('null','json_object_required: received NoneType'),
    ('[]','json_object_required: received list')])
def test_invalid_json_keeps_actual_failure_instead_of_parser_none(text,reason):
    with pytest.raises(ValueError,match=reason):parse_model_json_object(text)


def test_real_service_correction_receives_decoder_location_and_keeps_review_schema(setup,monkeypatch):
    service,store=setup;monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    accept={'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(creation()),json.dumps(accept)+'}',json.dumps(accept)]) as model:
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'],result
    correction=model.call_args_list[-1].args[0][-1]['content']
    assert 'Extra data' in correction and 'line=1' in correction and 'column=' in correction
    assert '保持本阶段output_schema' in correction
    assert len(store.get(result['project_id'])['variants'])==1
    assert 'NoneType' not in result['unified_planning']['model_attempts'][1]['error']


def test_format_only_correction_cannot_change_prior_contract(setup):
    service,_=setup
    from app.cad_unified_planning import UnifiedCadModelError
    attempts=[]
    with patch.object(service,'_structured_review_text',side_effect=['{"a":1}}','{"a":2}']):
        with pytest.raises(UnifiedCadModelError):
            service._unified_cad_model_json([{'role':'user','content':'JSON'}],lambda p,t:p,
                'original','advanced','semantic_review',attempts)
    assert 'format_correction_changed_contract' in attempts[-1]['error']
