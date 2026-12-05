from copy import deepcopy
import math
import pytest
from shapely.geometry import LineString,Point
from app.cad_construction import execute_construction_plan,ConstructionPlanError
from app.cad_precision import SAMPLING_MM, COMPOSITE_POINT_BUDGET
from evaluations.execution_layout_trace_v1 import trace_layout
from tests.test_bezier_layout_minimum_v1 import plan


@pytest.mark.parametrize('unit',['m','mm'])
@pytest.mark.parametrize('width',[4,8])
def test_layout_refines_same_curve_within_shared_accuracy_and_existing_budget(unit,width):
    source=plan(unit=unit)
    source['free_outline_layout'][0]['width']=width*(1 if unit=='m' else 1000)
    before=deepcopy(source)
    result=execute_construction_plan(source)
    assert source==before

    quality=result['curve_quality'][0]
    limit=SAMPLING_MM/(1000 if unit=='m' else 1)
    assert quality['max_sampling_error']==pytest.approx(limit)
    assert quality['pre_layout_sampling_tolerance']<limit
    assert quality['post_layout_sampling_error_bound']<=limit
    vertices=result['geometries'][0]['vertices']
    assert len(vertices)<=COMPOSITE_POINT_BUDGET
    trace=trace_layout(source)
    assert trace['status']=='verified_affine_mapping'
    mapping=trace['layout_map_mm'];factor=1000 if unit=='m' else 1
    coords=[(p['x'],p['y']) for p in vertices]
    boundary=LineString(coords+[coords[0]])
    # Independent Bernstein evaluation probes the actual final boundary.
    # It does not reuse the producer's sampling-error estimator.
    maximum=0
    for segment in source['steps'][0]['segments']:
        controls=segment['control_points'];degree=len(controls)-1
        for i in range(501):
            t=i/500
            x=sum(math.comb(degree,j)*(1-t)**(degree-j)*t**j*p['x'] for j,p in enumerate(controls))
            y=sum(math.comb(degree,j)*(1-t)**(degree-j)*t**j*p['y'] for j,p in enumerate(controls))
            p=Point(mapping['sx']*factor*x+mapping['tx'],mapping['sy']*factor*y+mapping['ty'])
            maximum=max(maximum,boundary.distance(p))
    assert maximum<=SAMPLING_MM+1e-6


@pytest.mark.parametrize('unit',['m','mm'])
def test_existing_sampling_budget_failure_remains_rejected_with_diagnostics(unit):
    source=plan(unit=unit);source['free_outline_layout'][0]['width']=40*(1 if unit=='m' else 1000)
    source['steps'][0]['max_sampling_error']=SAMPLING_MM/10/(1000 if unit=='m' else 1)
    before=deepcopy(source)
    with pytest.raises(ConstructionPlanError) as error:
        execute_construction_plan(source)
    assert error.value.code=='sampling_error_exceeded'
    assert error.value.details['maximum_sampling_error']>error.value.details['max_sampling_error']
    assert error.value.details['max_point_budget']==COMPOSITE_POINT_BUDGET
    assert error.value.details['sampling_error_mm']>error.value.details['sampling_limit_mm']
    assert error.value.details['sampling_limit_mm']==pytest.approx(SAMPLING_MM/10)
    assert source==before


@pytest.mark.parametrize('count',[5,7])
@pytest.mark.parametrize('extra',['','，颜色蓝色'])
@pytest.mark.parametrize('unit',['m','mm'])
def test_larger_budget_preserves_source_qualification_after_real_commit(tmp_path,count,extra,unit):
    from unittest.mock import patch
    from tests import test_cad_construction as cases
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted

    captured=[]
    def capture(plan):
        captured.append(deepcopy(plan))
        raise RuntimeError('captured plan')
    with patch.object(cases,'execute_construction_plan',side_effect=capture):
        with pytest.raises(RuntimeError,match='captured plan'):
            cases.test_rotational_path_reuses_one_sector_and_validates_completed_boundary(count,False)
    source=f'绘制一个{count}个凸瓣的闭合轮廓，整体宽5米高5米'+extra
    if unit=='mm':
        from app.cad_construction import CadConstructionPlan
        source=source.replace('5米','5000毫米')
        plan=captured[0];validated=CadConstructionPlan.model_validate(plan)
        plan['units']='mm';step=plan['steps'][0]
        step['fit_width']*=1000;step['fit_height']*=1000
        step['connection_tolerance']=validated.steps[0].connection_tolerance*1000
        for segment in step['segments']:
            for point in segment['control_points']:
                point['x']*=1000;point['y']*=1000
        for assertion,original in zip(plan['assertions'],validated.assertions):
            for field in ('width','height'):
                if field in assertion:assertion[field]*=1000
            if hasattr(original,'tolerance'):assertion['tolerance']=original.tolerance*1000
    payload={'schema_version':'cad.construction-interpretation.v1',
             'is_construction_request':True,'confidence':.95,
             'evidence_text':[source],'assumptions':[],'plan':captured[0]}
    before=deepcopy(payload)
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['status']=='ready'
    assert result['trial_result']['assertions']['ok']
    assert 500<len(result['trial_result']['geometries'][0]['vertices'])<=COMPOSITE_POINT_BUDGET
    assert result['acceptance_summary']['review_required']==bool(extra)
    store=CreativeProjectStore(tmp_path/'projects.json')
    committed=commit_construction_interpretation(source,result,store=store)
    restored=CreativeProjectStore(tmp_path/'projects.json').get(committed['project_id'])
    variant=restored['variants'][0]
    assert candidate_is_accepted(variant)==(not extra)
    assert variant['construction_record']['acceptance_summary']['review_required']==bool(extra)
    assert variant['geometries']==result['trial_result']['geometries']
    assert payload==before
