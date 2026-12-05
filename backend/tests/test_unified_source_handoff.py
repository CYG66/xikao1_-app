"""Recorded geometry is unchanged; source evidence must prove the delivery."""
from copy import deepcopy
from pathlib import Path
import json
import pytest
from app.cad_construction import execute_construction_plan
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_structure_contract import StructureContractError

ROWS=json.loads((Path(__file__).parent/'fixtures/recorded_unified_source_handoff.json').read_text(encoding='utf8'))


@pytest.mark.parametrize('row',ROWS,ids=lambda r:r['id'])
def test_real_plan_reaches_measured_formal_delivery_without_geometry_repair(row,tmp_path):
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    original=execute_construction_plan(row['payload']['plan'])['geometries']
    result=interpret_construction_request(row['source'],lambda *_:deepcopy(row['payload']),force_structured_model=True)
    assert result.get('acceptance_summary',{}).get('status')=='passed',result
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(row['source'],result,store=store)
    variant=CreativeProjectStore(store.path).get(saved['project_id'])['variants'][-1]
    assert candidate_is_accepted(variant)
    assert variant['geometries']==original
    assert variant['preview_paths']


def test_component_dimensions_bind_to_their_creation_clause():
    from app.cad_requirement_contract import requirement_contract
    row=ROWS[0];contract=requirement_contract([{'source_id':'user:0','text':row['source']}])
    assert {(f['subject'],f['field'],f['value_mm']) for f in contract['facts']}=={
        ('矩形','width',3000),('矩形','height',1500),('圆','radius',400)}
    assert all(f['binding']=='explicit_subject' for f in contract['facts'])
    for f in contract['facts']:
        e=f['evidence'];assert row['source'][e['start']:e['end']]==e['text']


@pytest.mark.parametrize('unit,x,y,r,scale',[
    ('毫米',-370,180,93,1),('厘米',-37,18,9.3,10),('米',-.37,.18,.093,1000),('cm',-37,18,9.3,10)])
def test_inline_coordinate_unit_has_its_own_scale_and_exact_measurement(unit,x,y,r,scale):
    from app.cad_source_acceptance import verify_single_round_primitive
    source=f'画一个圆，圆心({x},{y}){unit}，半径{r}{unit}。'
    gs=[{'id':1,'type':'circle','center':{'x':x*scale,'y':y*scale},'radius':r*scale}]
    from app.cad_length_units import planning_unit_contract
    units=planning_unit_contract(source)
    assert units['points'][0]['plan_values']['mm']==[x*scale,y*scale]
    e=units['points'][0]['evidence'];assert source[e['start']:e['end']]==e['text']
    assert verify_single_round_primitive(source,gs)['coverage']=='complete'
    wrong=deepcopy(gs);wrong[0]['center']['x']+=10
    with pytest.raises(StructureContractError):verify_single_round_primitive(source,wrong)
    assert verify_single_round_primitive(source+'面积10平方米',gs)['coverage']!='complete'


@pytest.mark.parametrize('mutation',['radius','center','extra','unknown'])
def test_unnamed_concentric_list_still_rejects_wrong_or_uncovered_geometry(mutation):
    from app.cad_circle_group_acceptance import verify_circle_group_source
    row=ROWS[1];gs=execute_construction_plan(row['payload']['plan'])['geometries'];source=row['source']
    if mutation=='radius':gs[0]['radius']+=20
    if mutation=='center':gs[0]['center']['x']+=20
    if mutation=='extra':gs.append({**deepcopy(gs[0]),'id':99})
    if mutation=='unknown':source+='面积3平方米。'
    try:proof=verify_circle_group_source(source,gs)
    except StructureContractError:return
    assert proof['coverage']!='complete'


@pytest.mark.parametrize('mutation',['rectangle','circle','extra','unknown'])
def test_atomic_inventory_does_not_accept_wrong_or_uncovered_requirements(mutation):
    row=ROWS[0];payload=deepcopy(row['payload']);source=row['source']
    if mutation=='rectangle':payload['plan']['steps'][0]['width']+=.1
    if mutation=='circle':payload['plan']['steps'][1]['radius']+=.1
    if mutation=='extra':
        extra=deepcopy(payload['plan']['steps'][1]);extra.update(step_id='extra',output_ref='extra');extra['center']['x']+=5
        payload['plan']['steps'].append(extra)
    if mutation=='unknown':source+='矩形与圆相切。'
    result=interpret_construction_request(source,lambda *_:payload,force_structured_model=True)
    assert result.get('acceptance_summary',{}).get('status')!='passed'


@pytest.mark.parametrize('path',[
    '/construction/plan/steps/0/radius','$.construction.plan.steps[0].radius',
    'construction.plan.steps.0.radius','plan.steps[0].radius','/plan/steps/0/radius'])
def test_equivalent_field_addresses_reuse_the_selected_contract(path):
    from app.cad_unified_planning import parse_unified_planning
    row=ROWS[2];p={'schema_version':'cad.unified-planning.v1','task':'create',
        'construction':row['payload'],'requirements':[{'source_text':'半径0.45米','contract_paths':[path]}]}
    assert parse_unified_planning(p,row['source'])['requirements'][0]['contract_paths']==['construction.plan.steps.0.radius']


@pytest.mark.parametrize('path',['edit.parameters.dx_mm','/edit/parameters/dx_mm','plan.steps.-1.radius','plan.nonexistent'])
def test_field_address_adapter_does_not_switch_contract_or_invent_fields(path):
    from app.cad_unified_planning import parse_unified_planning
    row=ROWS[2];p={'schema_version':'cad.unified-planning.v1','task':'create',
        'construction':row['payload'],'requirements':[{'source_text':'半径0.45米','contract_paths':[path]}]}
    with pytest.raises((ValueError,KeyError,IndexError)):parse_unified_planning(p,row['source'])
