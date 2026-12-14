import json
from copy import deepcopy
import pytest
from unittest.mock import patch
from tests.test_unified_cad_entry import setup
from app.cad_construction import execute_construction_plan
from app.cad_independent_acceptance import run,audit_coverage,adjudicate,parse_plan
from app.cad_requirement_ledger import project_requirement_ledger
from tests.test_unified_junction_source_contract import SOURCE,rectangle_payload
from tests.test_independent_acceptance_agent import complete_audit,ready_trial


def fixture():
    trial=execute_construction_plan(rectangle_payload()['construction']['plan'])
    ledger=project_requirement_ledger(SOURCE)
    payload={'schema_version':'cad.independent-verification.v1','semantic_coverage':'partial',
        'unsupported_requirements':['四段首尾相接的直线复合路径'],
        'obligations':[{'requirement_id':'outline','source_id':'user-1','quote':SOURCE,'tool':'rectangle',
            'expected_mm':{'width':4000,'height':2000}}],
        'constructions':[{'subject':'outline','source_id':'user-1','quote':SOURCE,
            'operation':'add_composite_path','segment_count':4,'segment_kind':'line','closed':True}]}
    return trial,ledger,payload


def test_executor_records_completed_composite_arguments_and_links_actual_geometry():
    trial,_,_=fixture();step=trial['execution_evidence']['completed_steps'][0]
    assert step['construction_facts']=={'segment_count':4,'segment_kinds':['line']*4,'closed':True,'nonzero_segments':True,'collinear_junction_count':0}
    assert step['created_geometry_ids']==[trial['geometries'][0]['id']]


def test_size_only_checks_do_not_create_position_proof_or_require_origin():
    trial,ledger,payload=fixture()
    payload['constructions']=[]
    translated=deepcopy(trial['geometries'])
    for p in translated[0]['vertices']:p['x']+=721;p['y']-=431
    seen=[]
    report=run(ledger,translated,lambda _:payload)
    result=audit_coverage(report,ledger,lambda messages:(seen.append(json.loads(messages[-1]['content'])) or complete_audit()))
    assert report['checks'][0]['status']=='passed'
    proof=next(e for e in seen[0]['compiled_evidence'] if e['tool']=='rectangle')
    assert {'width','height'}<=set(proof['verified_properties'])
    assert not {'min_x','min_y'}&set(proof['verified_properties'])
    assert result['plan']['unsupported_requirements']  # complete vote alone cannot delete unknowns


@pytest.mark.parametrize('fault',[None,'missing','stale','foreign_trial'])
def test_process_unknown_requires_snapshot_bound_executed_fact(fault):
    trial,ledger,payload=fixture();evidence=deepcopy(trial['execution_evidence'])
    if fault=='missing':evidence['completed_steps'][0].pop('construction_facts')
    elif fault=='stale':evidence['geometry_hash']='old'
    report=run(ledger,trial['geometries'],lambda _:payload,execution_evidence=evidence)
    seen=[]
    def audit(messages):
        body=json.loads(messages[-1]['content']);seen.append(body)
        facts=[e for e in body['compiled_evidence'] if e['tool']=='construction_step']
        if not facts:return {'verdict':'incomplete','missing_requirements':['缺少原始分段证明'],'unsupported_claims':[],'required_relations':[]}
        assert report['checks'][1]['measurements']['actual']['segment_count']==4
        return complete_audit(resolved_unknowns=[{'requirement':payload['unsupported_requirements'][0],
            'source_id':'user-1','quote':SOURCE,'evidence_refs':[facts[0]['evidence_id']]}])
    result=audit_coverage(report,ledger,audit,geometries=trial['geometries'])
    interpretation={'status':'ready','trial_result':trial,'acceptance_summary':{}}
    if fault=='foreign_trial':interpretation['trial_result']=deepcopy(trial);interpretation['trial_result']['execution_evidence']['completed_steps'][0]['construction_facts']['segment_count']=5
    assert adjudicate(interpretation,result) is (fault is None)


@pytest.mark.parametrize('fields',[{'width':4000},{'width':4000,'height':2000,'made_up':1},{}])
def test_optional_position_does_not_relax_dimensions_or_schema(fields):
    _,ledger,payload=fixture();payload['obligations'][0]['expected_mm']=fields
    with pytest.raises(ValueError):parse_plan(payload,ledger)


def test_process_proof_is_still_required_after_candidate_save_and_reload(setup,monkeypatch):
    from app.cad_candidate_state import candidate_is_accepted
    from app.creative_projects import CreativeProjectStore
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    _,_,verification=fixture()
    audit=complete_audit(resolved_unknowns=[{'requirement':verification['unsupported_requirements'][0],
        'source_id':'user-1','quote':SOURCE,'evidence_refs':['check:1']}])
    responses=[rectangle_payload(),{'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]},verification,audit]
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(r) for r in responses]):
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'],result
    variant=CreativeProjectStore(store.path).get(result['project_id'])['variants'][-1]
    assert candidate_is_accepted(variant)
    altered=deepcopy(variant)
    altered['construction_record']['execution_evidence']['completed_steps'][0]['construction_facts']['segment_count']=5
    assert not candidate_is_accepted(altered)


def test_five_segments_with_identical_rectangle_cannot_be_approved_by_model_vote():
    _,ledger,payload=fixture()
    plan=rectangle_payload()['construction']['plan'];step=plan['steps'][0]
    step['segments'][0:1]=[{'kind':'line','start':{'x':0,'y':0},'end':{'x':2,'y':0}},
                          {'kind':'line','start':{'x':2,'y':0},'end':{'x':4,'y':0}}]
    step['junction_constraints']=[]
    trial=execute_construction_plan(plan)
    report=run(ledger,trial['geometries'],lambda _:payload,execution_evidence=trial['execution_evidence'])
    assert report['checks'][0]['status']=='passed'
    assert report['checks'][1]['status']=='failed'
    result=audit_coverage(report,ledger,lambda _:complete_audit(),geometries=trial['geometries'])
    assert not adjudicate({'status':'ready','trial_result':trial,'acceptance_summary':{}},result)


def test_raw_execution_reference_cannot_resolve_process_requirement():
    trial,ledger,payload=fixture();payload['constructions']=[]
    report=run(ledger,trial['geometries'],lambda _:payload,execution_evidence=trial['execution_evidence'])
    result=audit_coverage(report,ledger,lambda _:complete_audit(resolved_unknowns=[{
        'requirement':payload['unsupported_requirements'][0],'source_id':'user-1','quote':SOURCE,
        'evidence_refs':['execution:0']}]),geometries=trial['geometries'])
    assert not adjudicate({'status':'ready','trial_result':trial,'acceptance_summary':{}},result)


@pytest.mark.parametrize('missing',[False,True])
def test_nonzero_line_requirement_needs_actual_execution_fact(missing):
    trial,ledger,payload=fixture();payload['constructions'][0]['nonzero_segments']=True
    if missing:trial['execution_evidence']['completed_steps'][0]['construction_facts'].pop('nonzero_segments')
    report=run(ledger,trial['geometries'],lambda _:payload,execution_evidence=trial['execution_evidence'])
    assert report['checks'][1]['status']==('unverified' if missing else 'passed')


@pytest.mark.parametrize('expected,status',[(2,'passed'),(3,'failed')])
def test_original_collinear_junction_count_is_compared(expected,status):
    _,ledger,payload=fixture();plan=rectangle_payload()['construction']['plan'];step=plan['steps'][0]
    step['segments'][0:1]=[{'kind':'line','start':{'x':i,'y':0},'end':{'x':j,'y':0}} for i,j in [(0,1),(1,2),(2,4)]]
    step['junction_constraints']=[]
    trial=execute_construction_plan(plan)
    payload['constructions'][0].update(segment_count=6,collinear_junction_count=expected)
    report=run(ledger,trial['geometries'],lambda _:payload,execution_evidence=trial['execution_evidence'])
    assert report['checks'][1]['status']==status
    assert report['checks'][1]['measurements']['actual']['collinear_junction_count']==2
