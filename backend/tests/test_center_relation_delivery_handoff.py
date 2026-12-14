from copy import deepcopy
import math
from pathlib import Path
import json
import pytest

from app.cad_circle_group_acceptance import circle_relation_source,bind_circle_relation_plan,verify_named_circle_group
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_construction_commit import commit_construction_interpretation
from app.creative_projects import CreativeProjectStore
from app.cad_candidate_state import candidate_is_accepted
from app.cad_structure_contract import StructureContractError


def example(scale=1,unit='米',dx=0):
    source=(f'画三个独立圆。甲圆圆心({dx},0)，半径{.7*scale}{unit}；'
      f'乙圆圆心({dx+4.2*scale},0)，半径{.9*scale}{unit}；丙圆半径{.3*scale}{unit}。'
      f'丙圆圆心到甲圆圆心距离{2.6*scale}{unit}，丙圆圆心到乙圆圆心距离{3.1*scale}{unit}。'
      f'坐标单位{unit}。不要增加其他图形或标注。')
    factor={'米':1,'厘米':.01,'毫米':.001}[unit]
    payload={'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
      'confidence':.99,'evidence_text':[source],'plan':{'units':'m','constraint_backend':'builtin',
      'steps':[{'op':'add_circle','step_id':n,'output_ref':n,'center':{'x':x,'y':y},'radius':r,
      'semantic':{'object_id':n,'label':label,'assembly_id':'group','assembly_label':'圆组','role':'body'}}
      for n,label,x,y,r in [('a','甲圆',dx*factor,0,.7),('b','乙圆',(dx+4.2*scale)*factor,0,.9),('c','丙圆',8,8,.3)]]}}
    return source,payload


@pytest.fixture
def native(monkeypatch):
    python=Path(__file__).resolve().parents[1]/'.local-dev/native-solvespace/Scripts/python.exe'
    if not python.exists():pytest.skip('isolated SolveSpace is not installed')
    monkeypatch.setenv('XLINE_SOLVESPACE_PYTHON',str(python))
    monkeypatch.setenv('XLINE_CONSTRAINT_BACKEND_AUTO','solvespace')


@pytest.mark.parametrize('scale,unit,dx',[(1,'米',0),(100,'厘米',-73),(1000,'毫米',813)])
def test_model_backend_and_missing_constraints_reach_formal_source_delivery(native,tmp_path,scale,unit,dx):
    source,payload=example(scale,unit,dx);original=deepcopy(payload)
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['status']=='ready',result
    assert result['acceptance_summary']['status']=='passed',result
    assert result['acceptance_summary']['constraint_satisfaction']=='passed'
    assert payload==original
    report=result['trial_result']['constraint_solve'];assert report['backend']=='solvespace'
    assert len(report['constraints'])==2
    assert all(c['solve_mode']=='joint_center_graph' for c in report['native_result']['constraints'])
    store=CreativeProjectStore(tmp_path/'projects.json');saved=commit_construction_interpretation(source,result,store=store)
    variant=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])['variants'][0]
    assert candidate_is_accepted(variant)
    assert len(variant['requirement_ledger']['bound_requirements'])==3
    assert len(variant['requirement_ledger']['bound_relations'])==2
    assert all(b['object_ids'] for b in variant['requirement_ledger']['bound_requirements'])
    gs=variant['geometries'];point=lambda g:[g['center'][k] for k in ('x','y')]
    assert math.dist(point(gs[2]),point(gs[0]))==pytest.approx(2600,abs=.01)
    assert math.dist(point(gs[2]),point(gs[1]))==pytest.approx(3100,abs=.01)


def test_builtin_still_rejects_unsatisfied_joint_relations(monkeypatch):
    monkeypatch.setenv('XLINE_CONSTRAINT_BACKEND_AUTO','builtin')
    source,payload=example()
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['status']!='ready'


def test_unknown_prose_and_ambiguous_binding_do_not_become_full_coverage(native):
    source,payload=example()
    source+='还需要一条水平辅助线。'
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result.get('acceptance_summary',{}).get('status')!='passed'
    source,payload=example();payload['plan']['steps'][1]['radius']=.7
    bound,changes=bind_circle_relation_plan(payload,source)
    assert bound==payload and not changes


def test_equal_radii_use_fixed_centres_for_binding_without_order_or_label_guesses():
    source,payload=example()
    source=source.replace('0.9米','0.7米')
    payload['plan']['steps'][1]['radius']=.7
    payload['plan']['steps'].reverse()
    bound,changes=bind_circle_relation_plan(payload,source)
    assert changes and len(bound['plan']['constraints'])==2
    x=(2600**2-3100**2+4200**2)/8400
    gs=[dict(type='circle',id=i,center=dict(x=u,y=v),radius=r)
        for i,u,v,r in [(2,4200,0,700),(3,x,math.sqrt(2600**2-x**2),300),(1,0,0,700)]]
    result=verify_named_circle_group(source,gs)
    assert result['coverage']=='complete'
    assert {c['subject']:c['geometry_ids'] for c in result['checks']}=={'甲圆':[1],'乙圆':[2],'丙圆':[3]}
    gs[0]['center']['x']=0
    assert verify_named_circle_group(source,gs)['coverage']=='partial'


def test_fixed_centres_and_all_distances_are_independently_measured(native):
    source,payload=example()
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    gs=deepcopy(result['trial_result']['geometries']);gs[0]['center']['x']+=10
    with pytest.raises(StructureContractError):verify_named_circle_group(source,gs)
    gs=deepcopy(result['trial_result']['geometries']);gs[2]['center']['x']+=10
    with pytest.raises(StructureContractError):verify_named_circle_group(source,gs)
    gs=result['trial_result']['geometries']
    assert verify_named_circle_group(source,[*gs,deepcopy(gs[0])])['coverage']!='complete'


def test_concentric_and_distance_share_source_contract():
    source=('画三个独立圆：基准圆圆心(1.13,-0.86)，半径0.29米；套圆半径0.43米，与基准圆同心；'
            '小圆半径0.17米，小圆圆心到套圆圆心距离2.47米。坐标单位米。不要增加其他图形或标注。')
    contract=circle_relation_source(source)
    assert not contract['unconsumed_text']
    assert {r['kind'] for r in contract['relations']}=={'concentric','center_distance'}
    redundant=source.replace('坐标单位米。','套圆同心和小圆中心距离应同时满足。坐标单位米。')
    assert not circle_relation_source(redundant)['unconsumed_text']
    unknown=source.replace('坐标单位米。','基准圆中心距离和小圆同心必须同时满足。坐标单位米。')
    assert circle_relation_source(unknown)['unconsumed_text']


def test_direct_ir_explicit_backend_is_not_overridden(native):
    from app.cad_construction import execute_construction_plan
    _,payload=example();plan=payload['plan']
    assert execute_construction_plan(plan)['constraint_solve']['backend']=='builtin'


def test_scalar_ledger_uses_the_same_source_subjects_and_later_revision():
    from app.cad_requirement_contract import requirement_contract
    source,_=example()
    source=source.replace('不要增加其他图形或标注。','仅画三个圆的轮廓，不加连线或标注。')
    contract=requirement_contract([{'source_id':'u1','text':source},
                                  {'source_id':'u2','text':'丙圆半径改为0.21米。'}])
    assert contract['subjects']==['甲圆','乙圆','丙圆']
    assert not contract['unresolved_fact_ids']
    effective={f['subject']:f['value_mm'] for f in contract['facts'] if f['status']=='effective'}
    assert effective=={'甲圆':700,'乙圆':900,'丙圆':210}


def test_runtime_builtin_does_not_obey_model_native_choice(monkeypatch):
    monkeypatch.setenv('XLINE_CONSTRAINT_BACKEND_AUTO','builtin')
    source='画一个圆，圆心(0,0)，半径1米，坐标单位米。'
    _,payload=example();payload['plan']['steps']=payload['plan']['steps'][:1]
    payload['evidence_text']=[source]
    payload['plan']['steps'][0].update(center={'x':0,'y':0},radius=1)
    payload['plan']['constraint_backend']='solvespace'
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['status']=='ready',result
    assert result['trial_result']['constraint_solve']['backend']=='builtin'


TRANSFER=json.loads((Path(__file__).parent/'fixtures/center_relation_transfer_sources.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('case',TRANSFER,ids=lambda c:c['id'])
def test_elided_and_enumerated_sources_reach_joint_solve_and_formal_reload(case,native,tmp_path):
    source=case['text'];contract=circle_relation_source(source)
    assert contract['inventory_complete'] and not contract['unconsumed_text'],contract
    assert len(contract['relations'])==len(case['relations'])
    steps=[]
    for i,(obj,spec) in enumerate(zip(case['objects'],contract['specs'])):
        center=obj.get('center',[8100+i*200,7300-i*300])
        steps.append({'op':'add_circle','step_id':f's{i}','output_ref':f'r{i}',
          'center':dict(zip(('x','y'),[v/1000 for v in center])),'radius':obj['radius']/1000,
          'semantic':{'label':spec['subject'],'object_id':f'o{i}','assembly_id':'group','assembly_label':'圆组','role':'body'}})
    payload={'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
             'confidence':.99,'evidence_text':[source],'plan':{'units':'m','steps':steps,'constraint_backend':'builtin'}}
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['status']=='ready',result
    assert result['acceptance_summary']['status']=='passed',result['acceptance_summary']
    store=CreativeProjectStore(tmp_path/'project.json');receipt=commit_construction_interpretation(source,result,store=store)
    variant=CreativeProjectStore(store.path).get(receipt['project_id'])['variants'][0]
    assert candidate_is_accepted(variant)
    gs=variant['geometries'];point=lambda g:[g['center'][k] for k in ('x','y')]
    for a,b,d in case['relations']:
        assert math.dist(point(gs[ord(a)-65]),point(gs[ord(b)-65]))==pytest.approx(d,abs=.01)
    for g,obj in zip(gs,case['objects']):
        assert g['radius']==obj['radius']
        if 'center' in obj:assert point(g)==pytest.approx(obj['center'],abs=.01)
    assert len(variant['requirement_ledger']['bound_relations'])==len(case['relations'])


def test_enumerated_scalars_keep_original_spans_and_followup_ownership():
    from app.cad_requirement_contract import requirement_contract
    source=next(c['text'] for c in TRANSFER if c['id']=='L4')
    contract=requirement_contract([{'source_id':'u1','text':source},{'source_id':'u2','text':'乙圆半径改为270毫米。'}])
    effective={f['subject']:f for f in contract['facts'] if f['status']=='effective'}
    assert {s:f['value_mm'] for s,f in effective.items()}=={'甲圆':190,'乙圆':270,'丙圆':310}
    for f in contract['facts']:
        s=source if f['source_id']=='u1' else '乙圆半径改为270毫米。'
        e=f['evidence'];assert s[e['start']:e['end']]==e['text']


def test_elided_subject_cannot_cross_sentence_or_erase_new_restrictions():
    source=next(c['text'] for c in TRANSFER if c['id']=='L1')
    broken=source.replace('2.6米，到乙圆','2.6米。到乙圆')
    contract=circle_relation_source(broken)
    assert contract['unconsumed_text']
    assert len(contract['relations'])==1
    for extra in ['丙圆必须位于上方。','乙圆半径至少300毫米。','再加一条水平线。']:
        assert circle_relation_source(source+extra)['unconsumed_text']


@pytest.mark.parametrize('prefix',['需要','想要','我需要','请需要'])
def test_quantified_drawing_request_reaches_existing_creation_route(prefix,tmp_path):
    from app.cad_creation_intent import local_creation_objects,has_compound_primitives
    from app.agent_service import RobotAgentService
    source=next(c['text'] for c in TRANSFER if c['id']=='L2').replace('需要',prefix,1)
    assert local_creation_objects(source)
    assert has_compound_primitives(source)
    route=RobotAgentService(restore_pending_actions=False).resolve_intent(source,mode='advanced')
    assert route['name']=='drawing_design' and route['operation']=='create',route
    assert RobotAgentService._is_generic_cad_construction_request(source,route)
    assert not RobotAgentService._is_design_generation_confirmation(source)
    from app.conversation_memory import ConversationMemoryStore
    memory=ConversationMemoryStore(tmp_path/'memory.json')
    resolved=memory.resolve('fresh',source)
    assert not resolved['required'] and resolved['message']==source
    mixed=memory.resolve('mixed',source+'再修改之前的圆。')
    assert mixed['required']


@pytest.mark.parametrize('source',['需要把原来的圆改大。','我需要确认当前方案。','想要移动这个圆。'])
def test_need_verb_does_not_turn_edit_or_confirmation_into_new_creation(source):
    from app.cad_creation_intent import local_creation_objects
    assert not local_creation_objects(source)


def test_complete_source_pins_fixed_tool_parameters_and_replaces_model_direction():
    case=next(c for c in TRANSFER if c['id']=='L4');source=case['text']
    plan={'units':'mm','steps':[{'op':'add_circle','step_id':f's{i}','output_ref':f'r{i}',
           'center':{'x':i*2000,'y':0},'radius':o['radius']} for i,o in enumerate(case['objects'])],
          'constraints':[{'kind':'center_distance','constraint_id':'model','target_ref':'r0','reference_ref':'r1','distance':999}]}
    before=deepcopy(plan);payload={'plan':plan}
    result,changes=bind_circle_relation_plan(payload,source)
    assert plan==before
    assert result['plan']['steps'][0]['center']=={'x':-630,'y':970}
    assert len(result['plan']['constraints'])==3
    assert all(c['target_ref']!='r0' for c in result['plan']['constraints'])
    assert any(c['kind']=='source_center_scope_replaces_model_constraints' for c in changes)
    assert bind_circle_relation_plan(result,source)==(result,[])


@pytest.mark.parametrize('angle',[0,37])
def test_existing_joint_solver_restarts_degenerate_collinear_seed_once(native,angle):
    from app.cad_construction import execute_construction_plan
    a=math.radians(angle)
    plan={'units':'m','constraint_backend':'solvespace','steps':[
      {'op':'add_circle','step_id':n,'output_ref':n,'center':{'x':-1.3+d*math.cos(a),'y':.7+d*math.sin(a)},'radius':r,
       'semantic':{'label':n,'object_id':n,'assembly_id':'group','assembly_label':'圆组'}}
      for n,d,r in [('a',0,.19),('b',2.4,.23),('c',4,.31)]],
      'constraints':[{'kind':'center_distance','constraint_id':n,'target_ref':t,'reference_ref':r,'distance':d}
       for n,t,r,d in [('ab','b','a',2.4),('bc','c','b',3.2),('ac','c','a',4)]]}
    result=execute_construction_plan(plan);gs=result['geometries'];p=lambda i:[gs[i]['center'][k] for k in ('x','y')]
    assert p(0)==pytest.approx([-1300,700])
    for i,j,d in [(0,1,2400),(1,2,3200),(0,2,4000)]:assert math.dist(p(i),p(j))==pytest.approx(d,abs=.01)
    attempts=result['constraint_solve']['native_result']['constraints'][0]['initialization_attempts']
    assert len(attempts)==2 and attempts[1]['initialization']=='noncollinear_free_centres'


def test_planner_receives_source_relations_and_reasking_does_not_create_missing_dimensions():
    source=next(c['text'] for c in TRANSFER if c['id']=='L1');inputs=[]
    def model(text,schema):
        inputs.append(text)
        return {'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,'confidence':.55,'evidence_text':[source],
                'clarification':{'question_key':'size','question':'请确认选择上方还是下方交点？'}}
    result=interpret_construction_request(source,model,force_structured_model=True)
    assert result['status']=='invalid' and result['requirements_complete'] and result['model_required']
    assert result['error']['code']=='confirmed_circle_relations_reasked'
    assert '圆工具来源契约' in inputs[0] and '"center": null' in inputs[0]
    assert '"distance_mm": 3100.0' in inputs[0]
    incomplete=source+'再画一条长度未定的线段。'
    def missing(text,schema):
        return {'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,'confidence':.8,'evidence_text':[incomplete],
                'clarification':{'question_key':'size','question':'请提供线段长度。'}}
    assert interpret_construction_request(incomplete,missing,force_structured_model=True)['status']=='clarification_required'


@pytest.mark.parametrize('a,b',[('甲圆','乙圆'),('标定圆','参照圆'),('定位圆','基准圆')])
@pytest.mark.parametrize('join',['、','和','与'])
def test_fixed_scope_is_invariant_to_coordinated_or_unary_representation(a,b,join):
    source=f'画三个独立圆。{a}圆心(0,0)，半径1米；{b}圆心(5,0)，半径2米；活动圆半径0.3米。活动圆圆心到{a}圆心距离3米，到{b}圆心距离4米。'
    suffix='坐标单位米。不要增加其他图形或标注。'
    forms=[f'{a}中心固定。{b}中心固定。',f'{a}{join}{b}中心固定。',f'{b}{join}{a}中心固定。']
    contracts=[circle_relation_source(source+fixed+suffix) for fixed in forms]
    assert all(not c['unconsumed_text'] for c in contracts)
    assert all(c['specs']==contracts[0]['specs'] and c['relations']==contracts[0]['relations'] for c in contracts)


@pytest.mark.parametrize('prefix',['我想要','我需要','请帮我画','给我绘制','麻烦生成'])
def test_creation_prefix_has_one_meaning_in_routing_and_source_coverage(prefix):
    from app.cad_creation_intent import local_creation_objects
    source,_=example();source=source.replace('画三个',prefix+'三个',1)
    assert local_creation_objects(source)
    assert not circle_relation_source(source)['unconsumed_text']


@pytest.mark.parametrize('label',['护圆','定位圆','A'])
def test_named_radius_edit_reuses_registered_label_resolver(label):
    from app.incremental_cad import parse_incremental_edit
    from app.cad_target_resolver import resolve_logical_object_target
    edit=parse_incremental_edit(f'将{label}的半径改为412毫米，圆心不动，其他图形保持不变。')
    assert edit['logical_object_selector']=={'label':label}
    obj={'label':label,'object_id':'body','geometry_refs':[17],'confirmed':True}
    resolution=resolve_logical_object_target(edit['logical_object_selector'],[obj])
    assert resolution['status']=='resolved' and resolution['geometry_ids']==[17]
    assert resolve_logical_object_target({'label':'不存在的圆'},[obj])['status']=='needs_clarification'
    assert resolve_logical_object_target({'label':label},[obj,dict(obj,object_id='other')])['status']=='needs_clarification'


def test_named_circle_radius_edit_reaches_existing_commit_path(monkeypatch,tmp_path):
    from app.agent_service import RobotAgentService
    from app.incremental_cad import parse_incremental_edit
    source='画两个独立图形。护圆：圆，圆心(0,0)，半径0.29米，坐标单位米；接圆：圆，圆心(2,0)，半径0.41米，坐标单位米。不要增加其他图形或标注。'
    _,payload=example();payload['evidence_text']=[source];payload['plan']['steps']=payload['plan']['steps'][:2]
    for step,label,x,r in zip(payload['plan']['steps'],['护圆','接圆'],[0,2],[.29,.41]):
        step.update(center={'x':x,'y':0},radius=r);step['semantic']['label']=label
    result=interpret_construction_request(source,lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed',result
    store=CreativeProjectStore(tmp_path/'projects.json');receipt=commit_construction_interpretation(source,result,store=store)
    project=store.get(receipt['project_id']);parent=deepcopy(project['variants'][0])
    monkeypatch.setattr('app.agent_service.get_creative_project_store',lambda:store)
    text='将护圆的半径改为450毫米，圆心不动，其他图形保持不变。'
    response=RobotAgentService(restore_pending_actions=False)._apply_incremental_candidate_edit(text,{
        'name':'drawing_design','operation':'modify','decision_source':'incremental_cad_edit',
        'selected_project_id':project['id'],'selected_variant_id':parent['id'],'resolved_edit':parse_incremental_edit(text)})
    assert response.get('variant') and candidate_is_accepted(response['variant']),response
    after=response['variant']['geometries']
    assert after[0]['radius']==450 and after[0]['center']==parent['geometries'][0]['center']
    assert after[1]==parent['geometries'][1]
    assert store.get(project['id'])['variants'][0]==parent
