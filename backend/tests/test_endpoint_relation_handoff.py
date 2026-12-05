from copy import deepcopy
import math
import pytest

from app.cad_path_relation_acceptance import verify_line_arc_source
from app.cad_structure_contract import StructureContractError
import json
from pathlib import Path

RECORDED=json.loads((Path(__file__).parent/'fixtures/recorded_native_arc_storage.json').read_text(encoding='utf-8'))


def test_open_assertion_alias_uses_shared_identity_without_expanding_whole_scope():
    from app.cad_construction_interpreter import _target_is_provably_open
    steps=[{'op':'add_line','output_ref':'a','semantic':{'object_id':'part','assembly_id':'whole'}},
           {'op':'add_line','output_ref':'b','semantic':{'object_id':'other','assembly_id':'whole'}}]
    assert _target_is_provably_open('object:part',steps)
    assert _target_is_provably_open('a',steps)
    assert not _target_is_provably_open('assembly:whole',steps)
    assert not _target_is_provably_open('object:missing',steps)
    steps[1]['semantic']['object_id']='part'
    assert not _target_is_provably_open('object:part',steps)


@pytest.mark.parametrize('row',RECORDED,ids=lambda row:row['case'])
def test_recorded_clockwise_plan_binds_existing_arc_and_delivers(row,tmp_path):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    payload=deepcopy(row['payload']);original=deepcopy(payload)
    result=interpret_construction_request(row['source'],lambda *_:payload,force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed',result
    assert any(r['kind'] in {'bind_native_arc_storage_from_source','solve_native_arc_angles_from_source'} for r in result['deterministic_repairs'])
    assert payload==original
    store=CreativeProjectStore(tmp_path/'projects.json');saved=commit_construction_interpretation(row['source'],result,store=store)
    assert candidate_is_accepted(store.get(saved['project_id'])['variants'][0])


@pytest.mark.parametrize('mutation',['center','radius','unknown_source','extra_geometry','already_correct'])
def test_storage_binding_cannot_repair_unproven_geometry_or_unknown_requirements(mutation):
    from app.cad_connection_direction import bind_native_arc_storage
    row=RECORDED[0];payload=deepcopy(row['payload']);source=row['source']
    arc=next(s for s in payload['plan']['steps'] if s['op']=='add_arc')
    if mutation=='center':arc['center']={'x':0,'y':0}
    elif mutation=='radius':arc['radius']*=2
    elif mutation=='unknown_source':source+='面积3平方米。'
    elif mutation=='extra_geometry':payload['plan']['steps'].append({'op':'add_circle','step_id':'extra','output_ref':'extra','semantic':{'label':'extra'},'center':{'x':0,'y':0},'radius':1})
    else:arc['start_angle'],arc['end_angle']=arc['end_angle'],arc['start_angle']
    original=deepcopy(payload);result,changes=bind_native_arc_storage(payload,source)
    assert result==original and not changes


def fixture(unit='厘米',x=29,y=-47,length=213,radius=71,angle=-37,sweep=113,direction='左'):
    scale={'米':1000,'厘米':10,'毫米':1}[unit]
    start={'x':x*scale,'y':y*scale}
    end={'x':start['x']+length*scale*math.cos(math.radians(angle)),
         'y':start['y']+length*scale*math.sin(math.radians(angle))}
    dx,dy={'左':(-1,0),'右':(1,0),'上':(0,1),'下':(0,-1)}[direction]
    center={'x':end['x']+dx*radius*scale,'y':end['y']+dy*radius*scale}
    a=math.degrees(math.atan2(-dy,-dx));b=a+sweep
    gs=[{'id':1,'type':'line','start':start,'end':end},
        {'id':2,'type':'arc','center':center,'radius':radius*scale,
         'start_angle':a if sweep>0 else b,'end_angle':b if sweep>0 else a}]
    source=(f'坐标单位为{unit}。从({x},{y})画长度{length}{unit}的直线，与x轴正向夹角{angle}度。'
            f'以直线末点为圆弧起点，圆心在该点正{direction}方{radius}{unit}，半径{radius}{unit}，'
            f'从起点'+('逆时针' if sweep>0 else '顺时针')+f'扫过{abs(sweep)}度。'
            '只画相接的这条直线与圆弧，保持开放，不增加其他图形。只生成预览，不执行小车。')
    return source,gs


@pytest.mark.parametrize('direction',['左','右','上','下'])
@pytest.mark.parametrize('sweep',[113,-97])
def test_endpoint_circle_center_and_sweep_use_explicit_source_frame(direction,sweep):
    source,gs=fixture(direction=direction,sweep=sweep)
    original=deepcopy(gs)
    assert verify_line_arc_source(source,gs)['coverage']=='complete'
    gs.reverse();gs[1]['start'],gs[1]['end']=gs[1]['end'],gs[1]['start']
    assert verify_line_arc_source(source,gs)['coverage']=='complete'
    assert sorted(gs,key=lambda g:g['id'])[1]==original[1]


@pytest.mark.parametrize('mutation',['start','length','angle','radius','center','sweep','extra','gap','closed'])
def test_geometry_errors_remain_rejected(mutation):
    source,gs=fixture()
    if mutation=='start':gs[0]['start']['x']+=10
    elif mutation=='length':gs[0]['start']['y']+=20
    elif mutation=='angle':gs[0]['start']['y']+=100
    elif mutation=='radius':gs[1]['radius']+=10
    elif mutation=='center':gs[1]['center']['x']+=10
    elif mutation=='sweep':gs[1]['end_angle']+=5
    elif mutation=='extra':gs.append({'id':3,'type':'circle','center':{'x':0,'y':0},'radius':10})
    elif mutation=='gap':gs[1]['center']['y']+=10
    else:gs[0]['closed']=True
    with pytest.raises(StructureContractError):verify_line_arc_source(source,gs)


@pytest.mark.parametrize('extra',['，再画一个圆','，标注尺寸','，面积3平方米','。执行小车。','，圆心在该点正右方71厘米'])
def test_unconsumed_or_conflicting_source_never_receives_complete_proof(extra):
    source,gs=fixture()
    assert verify_line_arc_source(source+extra,gs)['coverage']=='partial'


@pytest.mark.parametrize('unit,x,y,length,radius,angle,representation',[
    ('厘米',29,-47,213,71,-37,'native'),
    *[(unit,x,y,length,radius,angle,style) for unit,x,y,length,radius,angle in [
        ('米',-.81,.43,2.71,.93,23),('毫米',451,-617,1831,641,29)] for style in ('native','polyline')]])
def test_representation_reaches_formal_save_and_reload(unit,x,y,length,radius,angle,representation,tmp_path):
    from app.cad_construction import execute_construction_plan
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    source,gs=fixture(unit,x,y,length,radius,angle)
    if representation=='native':
        steps=[{'op':'add_'+g['type'],'step_id':str(i),'output_ref':str(i),'semantic':{'label':'part'},
                **{k:v for k,v in g.items() if k not in {'id','type'}}} for i,g in enumerate(gs)]
    else:
        steps=[{'op':'add_composite_path','step_id':'path','output_ref':'path','semantic':{'label':'path'},
                'segments':[{'kind':g['type'],**{k:v for k,v in g.items() if k not in {'id','type'}}} for g in gs]}]
    plan={'units':'mm','steps':steps}
    measured=execute_construction_plan(plan)['geometries']
    assert verify_line_arc_source(source,measured)['coverage']=='complete'
    result=interpret_construction_request(source,lambda *_:{'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,'evidence_text':[source],'assumptions':[],'plan':deepcopy(plan)},force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed',result
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(source,result,store=store)
    assert candidate_is_accepted(store.get(saved['project_id'])['variants'][0])


def test_wrong_model_center_distance_uses_existing_complete_source_authority():
    from app.cad_assertion_authority import reconcile_model_assertions
    source,gs=fixture()
    steps=[{'op':'add_'+g['type'],'step_id':str(i),'output_ref':str(i),'semantic':{'label':'part'},
            **{k:v for k,v in g.items() if k not in {'id','type'}}} for i,g in enumerate(gs)]
    payload={'plan':{'units':'mm','steps':steps,'assertions':[{'kind':'center_distance','assertion_id':'wrong',
        'target_ref':'0','reference_ref':'1','distance':710}]}}
    result,changes=reconcile_model_assertions(payload,source)
    assert changes[0]['kind']=='complete_source_proof_replaces_model_center_distance'
    assert result['plan']['steps']==payload['plan']['steps'] and not result['plan']['assertions']
    unchanged,changes=reconcile_model_assertions(payload,source+'圆与直线中心距710毫米。')
    assert unchanged==payload and not changes


@pytest.mark.parametrize('prefix',['','在同一张图中','在一张图纸上'])
def test_preview_delivery_phrase_does_not_authorize_device_execution(prefix):
    from app.agent_service import RobotAgentService
    source=prefix+'画两个独立的圆，半径分别1米和2米，坐标单位米。只生成预览，不执行小车。'
    route=RobotAgentService.route_intent(source,'advanced')
    assert route['name']=='drawing_design' and route['operation']=='create' and not route['safety_confirmation_required']
    assert not RobotAgentService._physical_action_signals(source)
    assert RobotAgentService.route_intent(source+'执行任务。','advanced')['name']=='mission_control'
    assert RobotAgentService._physical_action_signals(source+'让小车前进1米。')=={'motion_control'}


def test_source_relations_are_shared_with_model_planning_without_generated_endpoints():
    from app.cad_construction_interpreter import interpret_construction_request
    source,_=fixture();seen=[]
    def callback(text,schema):
        seen.append(text)
        return {'schema_version':'cad.construction-interpretation.v1','is_construction_request':False,'confidence':1}
    interpret_construction_request(source,callback,force_structured_model=True)
    assert '原文线弧端点关系' in seen[0]
    assert '"center_offset_mm": [-710.0, 0]' in seen[0]
    assert '不是图元包围框中心距' in seen[0]


def test_native_arc_schema_explains_storage_and_traversal_separately():
    from app.cad_construction import AddArcStep
    fields=AddArcStep.model_json_schema()['properties']
    assert 'counterclockwise' in fields['start_angle']['description']
    assert 'NOT a clockwise sweep' in fields['end_angle']['description']


def test_clockwise_native_locus_passes_but_negative_difference_complement_fails():
    source,gs=fixture(sweep=-87,angle=-19)
    assert verify_line_arc_source(source,gs)['coverage']=='complete'
    arc=gs[1]
    arc['start_angle'],arc['end_angle']=arc['end_angle'],arc['start_angle']
    with pytest.raises(StructureContractError):verify_line_arc_source(source,gs)
