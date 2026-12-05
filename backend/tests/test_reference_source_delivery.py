from copy import deepcopy
import json
from pathlib import Path
import pytest
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_construction_commit import commit_construction_interpretation
from app.creative_projects import CreativeProjectStore

ROW=json.loads((Path(__file__).parent/'fixtures/recorded_reference_flag_drafts.json').read_text(encoding='utf-8'))

def interpret(plan,source=None):
    source=source or ROW['source']
    return interpret_construction_request(source,lambda *_:{'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,'evidence_text':[source],'plan':deepcopy(plan)},force_structured_model=True)

@pytest.mark.parametrize('index',[0,1])
def test_real_draft_reaches_source_coverage_formal_save_and_reload(index,tmp_path):
    from app.cad_candidate_state import candidate_is_accepted
    result=interpret(ROW['plans'][index])
    assert result['acceptance_summary']['status']=='passed',result
    proof=result['source_acceptance']['reference_source_acceptance']
    assert proof['coverage']=='complete' and proof['checks']
    assert proof['structure_validation']['component_count']==6
    store=CreativeProjectStore(tmp_path/'p.json')
    saved=commit_construction_interpretation(ROW['source'],result,store=store)
    variant=CreativeProjectStore(store.path).get(saved['project_id'])['variants'][-1]
    assert candidate_is_accepted(variant)
    assert variant['preview_paths']
    assert variant['geometries']==result['trial_result']['geometries']

@pytest.mark.parametrize('extra',['，面积10平方米','，放在(5,6)','，再加一个圆','，旗面填充红色'])
def test_unverified_additional_clause_does_not_gain_complete_reference_coverage(extra):
    r=interpret(ROW['plans'][1],ROW['source']+extra)
    assert r.get('source_acceptance',{}).get('reference_source_acceptance',{}).get('coverage')!='complete'
    assert r.get('acceptance_summary',{}).get('status')!='passed'

def test_modified_geometry_cannot_use_stored_reference_pass():
    from app.cad_structure_contract import verify_reference_source_coverage,StructureContractError
    r=interpret(ROW['plans'][1]);gs=deepcopy(r['trial_result']['geometries'])
    for p in gs[1]['vertices']:p['x']+=100
    with pytest.raises(StructureContractError):
        verify_reference_source_coverage(ROW['source'],r['structure_contract'],r['structure_validation'],gs)
