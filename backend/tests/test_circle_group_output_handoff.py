"""Shared output proof and role binding, including recorded real model plans."""
from copy import deepcopy
import json
from pathlib import Path
import pytest

from app.cad_circle_group_acceptance import verify_circle_group_source
from app.cad_structure_contract import StructureContractError

RECORDS=json.loads((Path(__file__).parent/'fixtures/recorded_circle_group_c.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('record',RECORDS)
def test_recorded_plans_reach_formal_persistence_without_geometry_repair(record,tmp_path):
    from app.cad_construction import execute_construction_plan
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.cad_candidate_state import candidate_is_accepted
    from app.creative_projects import CreativeProjectStore
    row=deepcopy(record)
    original=execute_construction_plan(row['payload']['plan'])['geometries']
    result=interpret_construction_request(row['source'],lambda *_:deepcopy(row['payload']),force_structured_model=True)
    assert result.get('acceptance_summary',{}).get('status')=='passed',result
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(row['source'],result,store=store)
    variant=store.get(saved['project_id'])['variants'][0]
    assert candidate_is_accepted(variant)
    assert variant['geometries']==original
    assert row==record


@pytest.mark.parametrize('alias,unit,scale,x,y,outer,inner',[
    ('共同','毫米',1,-573,182,723,184),
    ('共用','厘米',10,43.8,-28.1,127,51),
    ('共享','米',1000,-1.62,.93,.74,.29),
])
def test_pair_roles_and_output_scope_share_measured_evidence(alias,unit,scale,x,y,outer,inner):
    text=f'画两个同心圆，{alias}圆心({x},{y})，外圆半径{outer}{unit}，内圆半径{inner}{unit}。仅保留两个圆的轮廓，不加任何标注。坐标单位{unit}。只生成预览，不执行小车。'
    gs=[{'id':i+1,'type':'circle','center':{'x':x*scale,'y':y*scale},'radius':r*scale} for i,r in enumerate((inner,outer))]
    # Reverse radius ordering: role binding must depend on measured containment.
    proof=verify_circle_group_source(text,gs)
    assert proof['coverage']=='complete'
    assert any(c.get('field')=='no_visible_annotations' for c in proof['checks'])
    assert len(proof['output_intent_evidence'])==2
    for intent in proof['output_intent_evidence']:
        assert text[intent['start']:intent['end']]==intent['text']
        assert intent['source_text']==text
    assert all(c['status']=='passed' for c in proof['checks'])


def pair():
    return [{'id':i+1,'type':'circle','center':{'x':740,'y':-1260},'radius':r} for i,r in enumerate((860,320))]


def source(): return RECORDS[0]['source']


@pytest.mark.parametrize('declaration,radius,distance',[
    ('画两个相交圆',1,1.5),('绘制两个圆',.73,.92),('画两个圆，相交',123.4,180),
])
def test_explicit_pair_inventory_reaches_formal_delivery(declaration,radius,distance,tmp_path):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.cad_candidate_state import candidate_is_accepted
    from app.creative_projects import CreativeProjectStore
    text=declaration+f'，两圆半径均为{radius}米，圆心距离{distance}米，坐标单位米'
    gs=[{'id':i+1,'type':'circle','center':{'x':distance*1000*i,'y':0},'radius':radius*1000} for i in range(2)]
    proof=verify_circle_group_source(text,gs)
    assert proof['coverage']=='complete',proof
    payload={'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':1,'evidence_text':[text],
        'plan':{'units':'m','steps':[{'op':'add_circle','step_id':f'c{i}','output_ref':f'c{i}',
            'semantic':{'label':f'圆{i+1}'},
            'center':{'x':distance*i,'y':0},'radius':radius} for i in range(2)]}}
    interpreted=interpret_construction_request(text,lambda *_:payload,force_structured_model=True)
    assert interpreted['acceptance_summary']['status']=='passed',interpreted
    path=tmp_path/'projects.json';store=CreativeProjectStore(path)
    committed=commit_construction_interpretation(text,interpreted,store=store)
    saved=CreativeProjectStore(path).get(committed['project_id'])['variants'][0]
    assert candidate_is_accepted(saved)
    assert len(saved['geometries'])==2


@pytest.mark.parametrize('extra',['再画一个圆','两圆半径改为2米','圆心距离改为3米','添加一条镜架横梁'])
def test_pair_inventory_does_not_consume_unproved_requirements(extra):
    gs=[{'id':i+1,'type':'circle','center':{'x':1500*i,'y':0},'radius':1000} for i in range(2)]
    text='画两个相交圆，两圆半径均为1米，圆心距离1.5米，'+extra
    try:proof=verify_circle_group_source(text,gs)
    except StructureContractError:return
    assert proof['coverage']!='complete'


@pytest.mark.parametrize('change',['both_centers','inner_center','outer_radius','inner_radius','equal_radii','third_circle','annotation'])
def test_wrong_pair_or_extra_output_cannot_get_full_proof(change):
    gs=pair()
    if change=='both_centers':
        for g in gs:g['center']['x']+=13
    elif change=='inner_center':gs[1]['center']['y']+=12
    elif change=='outer_radius':gs[0]['radius']+=14
    elif change=='inner_radius':gs[1]['radius']+=17
    elif change=='equal_radii':gs[1]['radius']=gs[0]['radius']
    elif change=='third_circle':gs.append({'id':3,'type':'circle','center':{'x':5000,'y':1000},'radius':20})
    else:gs.append({'id':3,'type':'text','role':'annotation'})
    try: proof=verify_circle_group_source(source(),gs)
    except StructureContractError:return
    assert proof['coverage']!='complete'


@pytest.mark.parametrize('extra',[
    '面积3平方米。','执行小车。','另画一条连接线。',
    '内圆圆心(0,0)。','只保留两个矩形的轮廓。',
])
def test_unknown_or_conflicting_source_is_not_erased(extra):
    assert verify_circle_group_source(source()+extra,pair())['coverage']=='partial'


@pytest.mark.parametrize('extra',['两圆不相交','不允许相交','圆与矩形相交','不要自相交'])
def test_unscoped_intersection_is_not_a_positive_pair_constraint(extra):
    from app.cad_structure_contract import explicit_composition,validate_explicit_composition
    source='画两个圆，两圆半径均为1米，圆心距离3米，'+extra
    gs=[dict(type='circle',id=i,center=dict(x=i*3000,y=0),radius=1000) for i in (1,2)]
    contract=explicit_composition(source)
    if contract:
        assert not contract['intersecting']
        validate_explicit_composition(contract,gs)
    assert verify_circle_group_source(source,gs)['coverage']=='partial'


def test_conflicting_duplicate_radius_is_rejected():
    with pytest.raises(StructureContractError):
        verify_circle_group_source(source()+'内圆半径0.45米。',pair())


def test_shared_center_is_not_inferred_when_source_omits_it():
    text=source().replace('共用圆心(0.74,-1.26)，','')
    assert verify_circle_group_source(text,pair())['coverage']=='partial'
