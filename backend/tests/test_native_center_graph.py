from copy import deepcopy
import math
import pytest
from app.cad_constraint_solver import available_constraint_backends
from app.cad_construction import execute_construction_plan,ConstructionPlanError


def plan_for_graph(unit='m',scale=1,dy=0,reverse=False):
    steps=[{'op':'add_circle','step_id':n,'output_ref':n,'center':{'x':x*scale,'y':(y+dy)*scale},'radius':r*scale,
            'semantic':{'assembly_id':n,'assembly_label':n,'object_id':n,'object_type':'drawing_part','label':n,'role':'body'}}
           for n,x,y,r in [('A',0,0,1),('B',5,0,2),('T',8,8,.5)]]
    constraints=[{'kind':'center_distance','constraint_id':n,'target_ref':'T','reference_ref':ref,'distance':d*scale}
                 for n,ref,d in [('dA','A',3),('dB','B',4)]]
    if reverse:constraints.reverse()
    return {'units':unit,'constraint_backend':'solvespace','steps':steps,'constraints':constraints}


@pytest.mark.parametrize('unit,scale,dy,reverse',[('m',1,0,False),('m',1,-7.3,True),('mm',1000,2.1,False),('mm',1000,-3,True)])
def test_real_native_shared_graph_satisfies_both_distances_without_moving_references(unit,scale,dy,reverse):
    if not available_constraint_backends()['solvespace']['available']:pytest.skip('SolveSpace is not configured')
    plan=plan_for_graph(unit,scale,dy,reverse);original=deepcopy(plan)
    result=execute_construction_plan(plan);gs=result['geometries']
    point=lambda g:[g['center'][k] for k in ('x','y')]
    assert math.dist(point(gs[2]),point(gs[0]))==pytest.approx(3000,abs=.01)
    assert math.dist(point(gs[2]),point(gs[1]))==pytest.approx(4000,abs=.01)
    assert point(gs[0])==pytest.approx([0,dy*1000])
    assert point(gs[1])==pytest.approx([5000,dy*1000])
    assert [g['radius'] for g in gs]==[1000,2000,500]
    assert [g['id'] for g in gs]==[1,2,3] and plan==original
    assert all(c['solve_mode']=='joint_center_graph' for c in result['constraint_solve']['native_result']['constraints'])


def test_native_joint_graph_rejects_conflicting_distances():
    if not available_constraint_backends()['solvespace']['available']:pytest.skip('SolveSpace is not configured')
    plan=plan_for_graph();plan['constraints'][1].update(reference_ref='A',distance=4)
    with pytest.raises(ConstructionPlanError):execute_construction_plan(plan)


@pytest.mark.parametrize('coincident',[False,True])
def test_shared_reference_that_is_also_a_target_is_not_accidentally_fixed(coincident):
    if not available_constraint_backends()['solvespace']['available']:pytest.skip('SolveSpace is not configured')
    plan=plan_for_graph()
    plan['constraints']=[{'kind':'center_distance','constraint_id':'AB','target_ref':'B','reference_ref':'A','distance':3},
                         {'kind':'center_distance','constraint_id':'BT','target_ref':'T','reference_ref':'B','distance':4},
                         {'kind':'center_distance','constraint_id':'AT','target_ref':'T','reference_ref':'A','distance':5}]
    if coincident:
        plan['constraints']=[{'kind':'concentric','constraint_id':'AB','target_ref':'B','reference_ref':'A'},plan['constraints'][1]]
    gs=execute_construction_plan(plan)['geometries']
    point=lambda i:[gs[i]['center'][k] for k in ('x','y')]
    assert point(0)==[0,0]
    assert math.dist(point(0),point(1))==pytest.approx(0 if coincident else 3000,abs=.01)
    assert math.dist(point(1),point(2))==pytest.approx(4000,abs=.01)
    if not coincident:assert math.dist(point(0),point(2))==pytest.approx(5000,abs=.01)


def test_joint_result_reaches_formal_source_delivery_and_reload(tmp_path,monkeypatch):
    monkeypatch.setenv('XLINE_CONSTRAINT_BACKEND_AUTO','solvespace')
    if not available_constraint_backends()['solvespace']['available']:pytest.skip('SolveSpace is not configured')
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    source='画三个独立图形。甲：圆，圆心(0,0)，半径1米，坐标单位米；乙：圆，圆心(5,0)，半径2米，坐标单位米；丙：圆，圆心(1.8,2.4)，半径0.5米，坐标单位米。不要增加其他图形或标注。'
    plan=plan_for_graph()
    for s,label in zip(plan['steps'],['甲','乙','丙']):s['semantic']['label']=label
    result=interpret_construction_request(source,lambda *_:{'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,'evidence_text':[source],'plan':deepcopy(plan)},force_structured_model=True)
    assert result['status']=='ready' and result['acceptance_summary']['status']=='passed',result
    store=CreativeProjectStore(tmp_path/'projects.json');saved=commit_construction_interpretation(source,result,store=store)
    v=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])['variants'][0]
    assert candidate_is_accepted(v) and len(v['geometries'])==3
    assert {o['object_id'] for o in v['logical_objects']}=={'A','B','T'}
