from copy import deepcopy
from itertools import permutations
import json
from unittest.mock import patch

import pytest

from app import cad_independent_acceptance as ia
from app.cad_candidate_state import candidate_is_accepted
from app.cad_construction import execute_construction_plan
from app.cad_requirement_ledger import project_requirement_ledger
from app.creative_projects import CreativeProjectStore
from tests.test_independent_acceptance_agent import complete_audit, ready_trial
from tests.test_unified_cad_entry import creation, setup


def pair_plan():
    source='画四个半径10毫米的圆，分成两对，每对外切。'
    ledger=project_requirement_ledger(source)
    gs=[dict(id=i,type='circle',center=dict(x=x,y=0),radius=10)
        for i,x in enumerate([0,100,20,120],1)]
    plan=dict(schema_version='cad.independent-verification.v1',semantic_coverage='complete',
              unsupported_requirements=[],
              obligations=[dict(tool='circle',requirement_id=k,expected_mm=dict(radius=10),
                                full_source_id='user-1') for k in 'abcd'],
              relations=[dict(kind='externally_tangent',subjects=list(pair),full_source_id='user-1')
                         for pair in ('ab','cd')])
    return ledger,gs,plan


def test_all_permutations_of_geometry_and_obligations_keep_real_tangent_pairs():
    ledger,gs,plan=pair_plan()
    for order in permutations(gs):
        for obligations in permutations(plan['obligations']):
            payload=dict(plan,obligations=list(obligations))
            report=ia.measure(ia.parse_plan(payload,ledger),list(order),ledger)
            assert report['status']=='compiled_checks_satisfied'
            assert report['joint_binding']['nodes']>1
            pairs=report['checks'][-2:]
            assert {frozenset(p['geometry_ids']) for p in pairs}=={frozenset((1,3)),frozenset((2,4))}
            assert all(p['measurements']['residual_mm']==0 for p in pairs)


def test_cross_primitive_assignment_respects_fixed_roles_and_inventory():
    ledger,gs,plan=pair_plan()
    ledger=project_requirement_ledger('两个半径10毫米的圆，各在一个40毫米正方形内。')
    for i,x in enumerate([100,0],2):
        gs[i]=dict(id=i+1,type='polyline',closed=True,vertices=[
            dict(x=x+dx,y=dy) for dx,dy in [(-20,-20),(20,-20),(20,20),(-20,20)]])
        plan['obligations'][i].update(tool='rectangle',expected_mm=dict(width=40,height=40))
    for rel,pair in zip(plan['relations'],('ac','bd')):
        rel.update(kind='inside',subjects=list(pair))
    for order in permutations(gs):
        r=ia.run(ledger,list(order),lambda _:plan)
        assert r['status']=='compiled_checks_satisfied'
        assert {tuple(c['geometry_ids']) for c in r['checks'][-2:]}=={(1,4),(2,3)}
    plan['obligations'][0]['expected_mm']['center_x']=0
    plan['obligations'][2]['expected_mm']['min_x']=80
    assert ia.run(ledger,gs,lambda _:plan)['status']=='not_satisfied_or_incomplete'


@pytest.mark.parametrize('fault',['budget','duplicate','impossible'])
def test_no_false_delivery_or_replan_from_unproven_pairings(fault,monkeypatch):
    ledger,gs,plan=pair_plan()
    if fault=='budget':monkeypatch.setattr(ia,'MAX_BINDING_NODES',0)
    if fault=='duplicate':gs[-1]['id']=gs[0]['id']
    if fault=='impossible':
        # Every requested pair has support, but a cannot touch both b and c.
        plan['relations'].append(dict(kind='externally_tangent',subjects=['a','c'],full_source_id='user-1'))
    report=ia.run(ledger,gs,lambda _:plan)
    trial=ready_trial(gs)
    trial['unified_planning']=dict(task='create',source_obligations={'objects':['a']},
        semantic_review={'status':'accept'},original_request=ledger['sources'][0]['text'])
    trial['acceptance_summary']=dict(status='passed',requirement_coverage='complete')
    if fault=='impossible':
        assert report['joint_binding']['status']=='no_verified_assignment'
    else:
        assert report['error']['stage']=='measurement'
        assert report['error']['message']==('joint_binding_budget_exhausted' if fault=='budget' else 'duplicate_geometry_identity')
    assert ia.measured_repair_feedback(trial,report,ledger) is None
    assert not ia.adjudicate(trial,report)
    assert trial['acceptance_summary']['review_required']


def test_order_binding_uses_trace_after_coverage_supplement_and_reload(setup,monkeypatch):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    source='先绘制半径10毫米的圆A，再绘制同半径的圆B。'
    envelope=creation(source)
    envelope['construction']['plan']=dict(units='mm',steps=[
        dict(op='add_circle',step_id=k,output_ref=k,semantic={'label':k},
             center=dict(x=x,y=0),radius=10) for k,x in [('first',0),('second',100)]])
    _,_,plan=pair_plan()
    plan['obligations']=plan['obligations'][1::-1]
    plan['relations']=[]
    rel=dict(kind='creation_before',subjects=['a','b'],full_source_id='user-1')
    replies=[envelope,plan,complete_audit([rel])]
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(x) for x in replies]):
        result=service.chat(source,[],mode='advanced')
    saved=CreativeProjectStore(store.path).get(result['project_id'])['variants'][-1]
    assert candidate_is_accepted(saved)
    report=saved['construction_record']['independent_verification']
    assert report['joint_binding']['status']=='matched'
    assert report['checks'][-1]['measurements']['creation_ordinals']==[0,1]
    trial=execute_construction_plan(envelope['construction']['plan'])
    plan['relations']=[rel]
    for fault in ('missing','stale','same_step','fixed_reverse'):
        trace=deepcopy(trial['execution_evidence'])
        if fault=='missing':trace=None
        if fault=='stale':trace['geometry_hash']='stale'
        if fault=='same_step':trace['completed_steps'][1]['ordinal']=0
        if fault=='fixed_reverse':plan['obligations'][0]['expected_mm']['center_x']=0
        r=ia.run(project_requirement_ledger(source),trial['geometries'],lambda _:plan,execution_evidence=trace)
        assert r['checks'][-1]['status']==('failed' if fault=='fixed_reverse' else 'unverified')
