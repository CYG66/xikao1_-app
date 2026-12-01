from copy import deepcopy
import pytest
from app.cad_constraint_solver import available_constraint_backends


@pytest.mark.parametrize('backend',['builtin','solvespace','auto'])
def test_backend_reaches_source_proof_formal_commit_and_reload(backend,tmp_path,monkeypatch):
    if backend == 'auto':
        monkeypatch.delenv('XLINE_CONSTRAINT_BACKEND_AUTO',raising=False)
        monkeypatch.delenv('XLINE_SOLVESPACE_PYTHON',raising=False)
    else:
        monkeypatch.setenv('XLINE_CONSTRAINT_BACKEND_AUTO',backend)
    expected = 'solvespace' if backend == 'auto' else backend
    if not available_constraint_backends()[expected]['available']:
        pytest.skip('Run scripts/setup_native_solver.ps1 and set XLINE_SOLVESPACE_PYTHON')
    import app.cad_construction as construction
    calls=[]
    original_solve=construction.solve_geometric_constraints
    def observed_solve(*args, **kwargs):
        calls.append(kwargs.get('backend'))
        return original_solve(*args, **kwargs)
    monkeypatch.setattr(construction,'solve_geometric_constraints',observed_solve)
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    source='画两个独立图形。参考圆：圆，圆心(4,6)，半径2米，坐标单位米；目标圆：圆，圆心(4,6)，半径1米，坐标单位米。不要增加其他图形或标注。'
    plan={'units':'m','constraint_backend':'builtin' if backend=='auto' else backend,'steps':[
        {'op':'add_circle','step_id':n,'output_ref':n,'center':{'x':x,'y':y},'radius':r,
         'semantic':{'assembly_id':n,'assembly_label':label,'object_id':n+'_body','object_type':'drawing_part','label':label,'role':'body'}}
        for n,label,x,y,r in [('ref','参考圆',4,6,2),('target','目标圆',9,10,1)]],
        'constraints':[{'kind':'concentric','constraint_id':'same_center','target_ref':'target','reference_ref':'ref'}]}
    original=deepcopy(plan)
    result=interpret_construction_request(source,lambda *_:{'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'plan':deepcopy(plan),'evidence_text':[source],'confidence':.99},force_structured_model=True)
    assert result['status']=='ready',result
    assert calls and all(value=='auto' for value in calls)
    assert result['acceptance_summary']['status']=='passed'
    assert plan==original
    report=result['trial_result']['constraint_solve']
    assert report['backend']==expected and report['verified']
    if backend == 'auto':
        assert report['requested_backend']=='auto'
        assert report['selection_reason']=='validated_circle_centres'
    if expected=='solvespace':
        assert report['native_result'] and not report['builtin_fallback_constraint_ids']
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(source,result,store=store)
    project=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])
    variant=project['variants'][0]
    assert candidate_is_accepted(variant)
    assert [g['id'] for g in variant['geometries']]==[1,2]
    assert [g['radius'] for g in variant['geometries']]==[2000,1000]
    assert all(g['center']['x']==pytest.approx(4000) and g['center']['y']==pytest.approx(6000) for g in variant['geometries'])
    assert {o['object_id'] for o in variant['logical_objects']}=={'ref_body','target_body'}
    assert project['original_prompt']==source
