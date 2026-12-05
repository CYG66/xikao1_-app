from copy import deepcopy
import json
import pytest
from pydantic import ValidationError
from app.cad_construction import execute_construction_plan
from app.tooling import CadPoint,CadCircle,CadGeometryPatch,CadPolyline
from app.schemas import DrawingSegment


@pytest.mark.parametrize('unit',['m','mm'])
@pytest.mark.parametrize('kind',['circle','arc','ellipse','rectangle','spline'])
def test_large_geometry_has_equivalent_units_without_world_size_caps(unit,kind):
    k=1000 if unit=='mm' else 1
    point=lambda x,y:{'x':x*k,'y':y*k}
    step={'step_id':'shape','output_ref':'shape','semantic':{'label':'shape'}}
    if kind in {'circle','arc'}:
        step.update(op='add_'+kind,center=point(1200,-500),radius=200*k)
        if kind=='arc':step.update(start_angle=0,end_angle=180)
    elif kind=='ellipse':step.update(op='add_ellipse',center=point(1200,-500),major_radius=200*k,minor_radius=100*k)
    elif kind=='rectangle':step.update(op='add_rectangle',origin=point(1200,-500),width=400*k,height=300*k)
    else:step.update(op='add_spline',control_points=[point(1200,-500),point(1400,0),point(1600,-300)],degree=2)
    source={'units':unit,'steps':[step]};before=deepcopy(source)
    result=execute_construction_plan(source)
    assert source==before
    if kind in {'circle','arc'}:assert result['geometries'][0]['radius']==200000
    assert result['geometries']


@pytest.mark.parametrize('unit',['m','mm'])
def test_large_circle_formal_commit_preview_edit_and_reload(tmp_path,unit):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    from app.incremental_cad import edit_candidate_geometries
    source='新建CAD图纸，画一个圆，圆心(1200,-500)，半径200米，坐标单位米'
    k=1000 if unit=='mm' else 1
    payload={'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'confidence':.99,'evidence_text':[source],'plan':{'units':unit,'steps':[{
        'op':'add_circle','step_id':'circle','output_ref':'circle','semantic':{'label':'圆'},
        'center':{'x':1200*k,'y':-500*k},'radius':200*k}]}}
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed',result
    store=CreativeProjectStore(tmp_path/'projects.json')
    committed=commit_construction_interpretation(source,result,store=store)
    restored=CreativeProjectStore(store.path).get(committed['project_id'])['variants'][0]
    assert candidate_is_accepted(restored) and restored['preview_paths']
    geometry=restored['geometries'][0]
    assert geometry['radius']==200000 and geometry['center']['x']==1200000
    assert CadGeometryPatch(radius=400000).radius==400000
    assert DrawingSegment(start_x=1200,start_y=-500,end_x=1600,end_y=-500).end_x==1600
    geometry=deepcopy(geometry);geometry['template_instance']=1
    edited,error=edit_candidate_geometries([geometry],{'operation':'scale','target_instance_ids':[1],
        'factor':2,'pivot':'group_center'})
    assert error is None,error
    assert edited[0]['radius']==400000


@pytest.mark.parametrize('value',[float('nan'),float('inf'),-float('inf')])
def test_nonfinite_values_still_rejected(value):
    for factory in [lambda:CadPoint(x=value,y=0),lambda:CadCircle(id=1,type='circle',center={'x':0,'y':0},radius=value),
                    lambda:CadGeometryPatch(radius=value),lambda:DrawingSegment(start_x=value,start_y=0,end_x=1,end_y=0)]:
        with pytest.raises(ValidationError):factory()


@pytest.mark.parametrize('radius',[0,-1])
def test_nonpositive_radius_still_rejected(radius):
    with pytest.raises(ValidationError):CadCircle(id=1,type='circle',center={'x':0,'y':0},radius=radius)


def test_vertex_budget_is_not_relaxed():
    with pytest.raises(ValidationError):CadPolyline(id=1,type='polyline',vertices=[{'x':0,'y':0}]*4097)


def test_edit_and_constraint_distances_are_not_limited_by_drawing_extent():
    from app.cad_edit_interpreter import StructuredCadParameters
    from app.cad_constraint_solver import CenterDistanceConstraint
    assert StructuredCadParameters(dx_mm=2000000,dy_mm=-3000000,value_mm=4000000).dx_mm==2000000
    assert CenterDistanceConstraint(kind='center_distance',constraint_id='distance',
        target_ref='a',reference_ref='b',distance=2000000).distance==2000000


def test_finite_input_that_overflows_unit_conversion_cannot_produce_geometry():
    from app.cad_construction import ConstructionPlanError
    source={'units':'m','steps':[{'op':'add_circle','step_id':'c','output_ref':'c',
        'semantic':{'label':'circle'},'center':{'x':0,'y':0},'radius':1e308}]}
    before=deepcopy(source)
    with pytest.raises(ConstructionPlanError) as error:execute_construction_plan(source)
    assert error.value.code=='invalid_geometry_result'
    assert source==before
