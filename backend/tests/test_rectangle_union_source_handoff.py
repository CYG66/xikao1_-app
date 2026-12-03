from copy import deepcopy
import json
from pathlib import Path
import pytest
from shapely.geometry import box
from app.cad_primitive_layout_acceptance import verify_primitive_layout
from app.cad_geometry_measurements import orthogonal_rectangle_union_frames
from app.cad_structure_contract import StructureContractError

ROW=json.loads((Path(__file__).parent/'fixtures/recorded_cross_union_delivery.json').read_text(encoding='utf-8'))


def test_recorded_union_gets_full_evidence_and_survives_formal_save(tmp_path):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    before=deepcopy(ROW)
    result=interpret_construction_request(ROW['source'],lambda *_:{
        'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'confidence':.99,'evidence_text':[ROW['source']],'plan':deepcopy(ROW['plan'])},force_structured_model=True)
    assert result['status']=='ready',result.get('construction_error')
    assert result['acceptance_summary']['status']=='passed'
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(ROW['source'],result,store=store)
    variant=store.get(saved['project_id'])['variants'][-1]
    assert variant['acceptance_summary']['status']=='passed'
    assert variant['geometries']==ROW['geometries']
    proof=variant['construction_record']['source_acceptance']['primitive_layout_acceptance']
    assert proof['coverage']=='complete'
    assert proof['measurements']['representation']=='measured_rectangle_union_boundary'
    assert ROW==before


@pytest.mark.parametrize('width,height,arm,cx,cy',[(4000,4000,1000,0,0),(7200,3500,600,1300,-2700),(1200,2500,200,-500,700)])
def test_separate_rectangles_and_union_have_same_source_verdict(width,height,arm,cx,cy):
    horizontal=box(cx-width/2,cy-arm/2,cx+width/2,cy+arm/2)
    vertical=box(cx-arm/2,cy-height/2,cx+arm/2,cy+height/2)
    def geometry(poly,index):
        return {'id':index,'type':'polyline','closed':True,
                'vertices':[{'x':x,'y':y} for x,y in poly.exterior.coords]}
    separate=[geometry(horizontal,1),geometry(vertical,2)]
    merged=[geometry(horizontal.union(vertical),1)]
    source=f'画一个十字形，由两条等宽矩形垂直交叉组成，总宽{width}毫米总高{height}毫米，臂宽{arm}毫米，中心({cx},{cy})，坐标单位毫米。'
    assert verify_primitive_layout(source,separate)['coverage']=='complete'
    assert verify_primitive_layout(source,merged)['coverage']=='complete'
    assert sorted(orthogonal_rectangle_union_frames(merged[0]))==sorted([
        (cx-width/2,cy-arm/2,width,arm),(cx-arm/2,cy-height/2,arm,height)])


@pytest.mark.parametrize('mutation',['extra_vertex','curved_edge','open','wrong_arm','extra_object'])
def test_unproved_boundaries_or_dimensions_cannot_gain_complete_coverage(mutation):
    gs=deepcopy(ROW['geometries'])
    if mutation=='extra_vertex':
        point=deepcopy(gs[0]['vertices'][1]);point['x']+=100;point['y']+=100
        gs[0]['vertices'].insert(1,point)
    elif mutation=='curved_edge':gs[0]['vertices'][0]['bulge']=.2
    elif mutation=='open':gs[0]['closed']=False
    elif mutation=='wrong_arm':
        for p in gs[0]['vertices']:
            if abs(p['x'])==500:p['x']*=1.2
    else:gs.append({**deepcopy(gs[0]),'id':99})
    try:proof=verify_primitive_layout(ROW['source'],gs)
    except StructureContractError:return
    assert proof['coverage']!='complete'


def test_unknown_extra_requirement_stays_uncovered():
    assert verify_primitive_layout(ROW['source']+'，面积20平方米',ROW['geometries'])['coverage']!='complete'
