"""Source-to-save coverage and curve edits, including equivalent representations."""
from copy import deepcopy
import json
from pathlib import Path
import math

import pytest

from app.cad_composition_coverage import verify_composition_coverage
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_construction_commit import commit_construction_interpretation
from app.cad_candidate_state import candidate_is_accepted
from app.cad_structure_contract import StructureContractError
from app.creative_projects import CreativeProjectStore
from app.incremental_cad import parse_incremental_edit, edit_candidate_geometries
from app.cad_target_resolver import resolve_cad_target

RECORDED=json.loads((Path(__file__).parent/'fixtures/recorded_curve_compositions.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('row',RECORDED,ids=lambda r:f"{r['case']}-{r['repeat']}")
def test_recorded_geometry_gets_source_proof_and_formal_save_without_plan_changes(row,tmp_path):
    plan=deepcopy(row['plan'])
    result=interpret_construction_request(row['source'],lambda *_:{
        'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'plan':deepcopy(plan),'confidence':.99,'evidence_text':[row['source']]},force_structured_model=True)
    assert result['status']=='ready' and result['acceptance_summary']['status']=='passed',result
    assert plan==row['plan']
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(row['source'],result,store=store)
    reloaded=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])
    assert reloaded['original_prompt']==row['source']
    assert candidate_is_accepted(reloaded['variants'][0])
    assert reloaded['variants'][0]['geometries']==result['trial_result']['geometries']


@pytest.mark.parametrize('row',RECORDED,ids=lambda r:f"{r['case']}-{r['repeat']}")
@pytest.mark.parametrize('damage',['position','extra','unknown'])
def test_coordinate_composition_cannot_gain_coverage_for_wrong_or_unknown_requirements(row,damage):
    gs=deepcopy(row['geometries']);text=row['source']
    if damage=='unknown':text+='曲率必须小于0.01。'
    elif damage=='extra':gs.append({'id':991,'type':'line','start':{'x':10,'y':10},'end':{'x':30,'y':40},'role':'reference'})
    else:
        for g in gs:
            for field in ('start','end','vertices','control_points'):
                values=g.get(field)
                for p in values if isinstance(values,list) else [values] if isinstance(values,dict) else []:p['x']+=23
    try:proof=verify_composition_coverage(text,gs)
    except StructureContractError:return
    assert proof['coverage']!='complete'


@pytest.mark.parametrize('unit',['厘米','米','毫米'])
def test_coordinate_chain_uses_source_units_and_new_controls(unit):
    from app.cad_construction import execute_construction_plan
    source=f'绘制一条连续开放路径：先从(-80,10)画直线到(30,10)，再接二次贝塞尔曲线，三个控制点依次为(30,10)、(50,70)、(140,-20)。坐标单位{unit}。'
    # One native curve plus a native line, instead of a sampled composite.
    scale={'厘米':10,'米':1000,'毫米':1}[unit]
    points=[(30,10),(50,70),(140,-20)]
    plan={'units':'mm','steps':[
        {'op':'add_line','step_id':'l','output_ref':'l','start':{'x':-80*scale,'y':10*scale},'end':{'x':30*scale,'y':10*scale},'semantic':{'label':'线段'}},
        {'op':'add_bezier','step_id':'b','output_ref':'b','control_points':[{'x':x*scale,'y':y*scale} for x,y in points],'semantic':{'label':'曲线'}}]}
    gs=execute_construction_plan(plan)['geometries']
    assert verify_composition_coverage(source,gs)['coverage']=='complete'


@pytest.mark.parametrize('text',[
    '把当前整条曲线向左平移510毫米。',
    '将这条贝塞尔曲线绕原点逆时针旋转20度。',
    '将整条样条曲线向上移动440毫米。',
])
def test_singular_curve_resolves_to_one_entity_without_touching_rectangle(text):
    row=next(r for r in RECORDED if r['case']=='K6');gs=deepcopy(row['geometries'])
    parsed=parse_incremental_edit(text+'只生成预览，不执行小车。')
    assert parsed and parsed['selector']['kind']=='unique_geometry_type'
    resolution=resolve_cad_target(parsed,gs)
    curve=next(g for g in gs if g['type']=='spline')
    assert resolution['geometry_ids']==[curve['id']]
    after,error=edit_candidate_geometries(gs,parsed)
    assert after is not None,error
    assert next(g for g in after if g['type']=='polyline')==next(g for g in gs if g['type']=='polyline')


def test_multiple_curves_require_selection_and_plural_keeps_its_existing_meaning():
    curve={'id':1,'type':'spline','degree':2,'control_points':[{'x':0,'y':0},{'x':50,'y':100},{'x':100,'y':0}]}
    another={**deepcopy(curve),'id':2}
    parsed=parse_incremental_edit('把当前整条曲线向右平移20毫米。')
    assert resolve_cad_target(parsed,[curve,another])['status']=='needs_clarification'
    assert resolve_cad_target(parsed,[])['status']=='needs_clarification'
    assert resolve_cad_target(parsed,[curve,another],drawing_selection={'geometry_ids':[2]})['geometry_ids']==[2]
    assert parse_incremental_edit('将所有曲线向右移动20毫米。')['selector']['kind']=='attribute'


def test_creation_inventory_heading_does_not_assign_rectangle_size_to_the_whole_drawing():
    from app.cad_requirement_contract import requirement_contract
    row=deepcopy(next(r for r in RECORDED if r['case']=='K6'))
    source=row['source'].replace('在同一张图中画','绘制')
    facts=requirement_contract([{'source_id':'user:0','text':source}])['facts']
    for fact in facts:
        if fact['field'] in {'width','height'}:
            assert fact['subject']=='矩形' and fact['binding']=='explicit_subject'
            e=fact['evidence'];assert source[e['start']:e['end']]==e['text']
    result=interpret_construction_request(source,lambda *_:{'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,'evidence_text':[source],'plan':row['plan']},force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed',result


def test_actual_http_continuous_curve_edits_keep_project_history_and_unrelated_rectangle(monkeypatch,tmp_path):
    from app import agent_http_service as http
    from app.agent_service import RobotAgentService
    from app.schemas import AgentChatRequest
    from app.conversation_memory import ConversationMemoryStore
    from app.agent_run_store import AgentRunStore
    row=next(r for r in RECORDED if r['case']=='K6')
    interpreted=interpret_construction_request(row['source'],lambda *_:{
        'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'plan':deepcopy(row['plan']),'confidence':.99,'evidence_text':[row['source']]},force_structured_model=True)
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(row['source'],interpreted,store=store)
    project=store.get(saved['project_id']);parent=deepcopy(project['variants'][0]);original=deepcopy(parent)
    monkeypatch.setattr(http,'get_creative_project_store',lambda:store)
    monkeypatch.setattr('app.agent_service.get_creative_project_store',lambda:store)
    monkeypatch.setattr(http,'conversation_memory',ConversationMemoryStore(tmp_path/'memory.json'))
    monkeypatch.setattr(http,'agent_runs',AgentRunStore(tmp_path/'runs.json'))
    service=RobotAgentService(restore_pending_actions=False)
    monkeypatch.setattr(service,'resolve_intent',lambda *a,**k:{'name':'drawing_design','operation':'create','tool_family':'cad'})
    monkeypatch.setattr(service,'knowledge_context',lambda *a,**k:{})
    monkeypatch.setattr(http,'robot_agent',service)
    rectangle=next(g for g in parent['geometries'] if g['type']=='polyline')
    expected=deepcopy(next(g for g in parent['geometries'] if g['type']=='spline'))
    for index,text in enumerate(['把当前整条曲线向左平移510毫米。','将当前整条曲线绕原点逆时针旋转20度。']):
        request=AgentChatRequest(message=text+'只生成预览，不执行小车。',mode='advanced',
            conversation_id='curve-continuation',project_id=project['id'],variant_id=parent['id'])
        prepared=http._prepare_agent_chat_context(request)
        assert prepared['route']['operation']=='modify',prepared['route']
        result=http.agent_chat(request)
        assert result.get('ok') and result.get('variant'),result
        assert result['project_id']==project['id'] and candidate_is_accepted(result['variant'])
        child=result['variant'];assert child['parent_variant_id']==parent['id']
        assert next(g for g in child['geometries'] if g['id']==rectangle['id'])==rectangle
        for p in expected['control_points']:
            x,y=p['x'],p['y']
            if index==0:p['x']=x-510
            else:
                a=math.radians(20);p['x']=x*math.cos(a)-y*math.sin(a);p['y']=x*math.sin(a)+y*math.cos(a)
        actual=next(g for g in child['geometries'] if g['id']==expected['id'])
        assert all(math.dist((a['x'],a['y']),(b['x'],b['y']))<1e-6 for a,b in zip(actual['control_points'],expected['control_points']))
        parent=child
    loaded=CreativeProjectStore(tmp_path/'projects.json')
    assert len(loaded.list())==1
    assert next(v for v in loaded.get(project['id'])['variants'] if v['id']==original['id'])==original
