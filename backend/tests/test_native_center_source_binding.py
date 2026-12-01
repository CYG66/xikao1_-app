from copy import deepcopy
import pytest
from app.cad_construction_interpreter import bind_explicit_outline_center,interpret_construction_request


@pytest.mark.parametrize('op',['add_circle','add_arc'])
@pytest.mark.parametrize('unit,scale',[('厘米',10),('毫米',1)])
def test_existing_center_binding_uses_complete_measurements_without_changing_other_fields(op,unit,scale):
    noun='圆' if op=='add_circle' else '圆弧'
    source=f'请画一个{noun}，圆心取(-37,84)，半径30{unit}，坐标单位{unit}。'
    step={'op':op,'step_id':'s','output_ref':'r','center':{'x':-37,'y':84},'radius':30*scale/1000,'semantic':{'label':noun}}
    if op=='add_arc':
        step.update(start_angle=20,end_angle=150);source+='起始角20度，终止角150度。'
    payload={'plan':{'units':'m','steps':[step]}}
    before=deepcopy(payload);result,repairs=bind_explicit_outline_center(payload,source)
    assert payload==before
    assert result['plan']['steps'][0]['center']=={'x':-37*scale/1000,'y':84*scale/1000}
    assert repairs and repairs[0]['authority']=='complete_single_primitive_source_measurement'
    wanted=deepcopy(before);wanted['plan']['steps'][0]['center']=result['plan']['steps'][0]['center']
    assert result==wanted
    wrong=deepcopy(payload);wrong['plan']['steps'][0]['radius']*=2
    assert bind_explicit_outline_center(wrong,source)==(wrong,[])
    assert bind_explicit_outline_center(payload,source+'再画一个矩形。')==(payload,[])


def test_original_wrong_centimetre_plan_reaches_formal_save_without_unit_switch(tmp_path):
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    source='圆心取(-37,84)，直径为60厘米。请绘制一个圆，图中只有这个圆，不标尺寸。坐标单位厘米。'
    payload={'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'confidence':.99,'evidence_text':[source],'plan':{'units':'m','steps':[
        {'op':'add_circle','step_id':'s','output_ref':'r','center':{'x':-37,'y':84},'radius':.3,'semantic':{'label':'圆'}}]}}
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['status']=='ready',result
    assert result['acceptance_summary']['status']=='passed'
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(source,result,store=store)
    variant=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])['variants'][0]
    assert candidate_is_accepted(variant)
    assert {k:variant['geometries'][0]['center'][k] for k in ('x','y')}=={'x':-370,'y':840}
    assert variant['geometries'][0]['radius']==300
