from copy import deepcopy
import pytest

from app.cad_creation_intent import local_creation_objects,historical_reference_text
from app.cad_source_acceptance import verify_scoped_primitives,verify_single_round_primitive
from app.cad_source_intent import partition_outline_scope,verify_output_restrictions
from app.cad_structure_contract import StructureContractError


@pytest.mark.parametrize('x,y,diameter',[(-37,84,60),(51,-29,94)])
def test_parameter_first_circle_has_local_reference_and_complete_measured_source(x,y,diameter):
    source=f'圆心取({x},{y})，直径为{diameter}厘米。请绘制一个圆，图中只有这个圆，不标尺寸。坐标单位厘米。'
    assert local_creation_objects(source)==['圆']
    assert '这个圆' not in historical_reference_text(source)
    gs=[{'id':1,'type':'circle','center':{'x':x*10,'y':y*10},'radius':diameter*5}]
    assert verify_single_round_primitive(source,gs)['coverage']=='complete'
    assert verify_single_round_primitive(source+'面积为3平方米。',gs)['coverage']=='partial'
    wrong=deepcopy(gs);wrong[0]['radius']+=3
    with pytest.raises(StructureContractError):verify_single_round_primitive(source,wrong)


@pytest.mark.parametrize('prefix',['之前的圆心取(0,0)。','圆心取(0,0)，修改这个圆。',
    '圆心取(0,0)，保留原有圆。','圆心取(0,0)。请画一个矩形。'])
def test_mixed_historical_or_multiple_creation_scope_is_not_masked(prefix):
    source=prefix+'请绘制一个圆，图中只有这个圆。'
    assert historical_reference_text(source)==source


@pytest.mark.parametrize('prefix',['请在同一张图中生成','在同一张图中请生成','生成'])
def test_named_inventory_prefix_order_reuses_the_same_measurements(prefix):
    source=prefix+'两个独立图形。甲：圆，圆心(0,0)，半径20厘米，坐标单位厘米；乙：线段，起点(50,0)，终点(80,0)，坐标单位厘米。不要增加其他图形或标注。'
    gs=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':200},
        {'id':2,'type':'line','start':{'x':500,'y':0},'end':{'x':800,'y':0}}]
    assert verify_scoped_primitives(source,gs)['coverage']=='complete'
    assert verify_scoped_primitives(source+'圆必须在直线上方。',gs)['coverage']!='complete'
    with pytest.raises(StructureContractError):verify_scoped_primitives(source,gs+[dict(gs[1],id=3)])
    wrong=deepcopy(gs);wrong[0]['radius']+=5
    with pytest.raises(StructureContractError):verify_scoped_primitives(source,wrong)


@pytest.mark.parametrize('restriction',['不添加其他图形或标注','不要增加其他图形或标注','不增加其他图形或标注'])
@pytest.mark.parametrize('scale',[1,10])
def test_ordinary_single_line_reuses_scoped_endpoints_and_complete_inventory(restriction,scale):
    unit='毫米' if scale==1 else '厘米'
    source=f'画一条线段从(-735.5,240.5)到(1264.5,-359.5)，坐标单位{unit}。{restriction}。'
    gs=[{'id':1,'type':'line','start':{'x':-735.5*scale,'y':240.5*scale},'end':{'x':1264.5*scale,'y':-359.5*scale}}]
    report=verify_scoped_primitives(source,gs)
    assert report['coverage']=='complete' and report['inventory_check']['expected']==1
    assert report['checks'][0]['source_requirement']['kind']=='线段'
    assert verify_scoped_primitives(source+'线宽5毫米。',gs)['coverage']!='complete'
    for mutation in ['endpoint','extra','annotation']:
        wrong=deepcopy(gs)
        if mutation=='endpoint':wrong[0]['end']['x']+=3
        elif mutation=='extra':wrong.append(dict(gs[0],id=2))
        else:wrong.append({'id':2,'type':'line','role':'annotation','start':{'x':0,'y':0},'end':{'x':10,'y':0}})
        with pytest.raises(StructureContractError):verify_scoped_primitives(source,wrong)
    assert verify_scoped_primitives(source+'坐标单位米。',gs)['coverage']!='complete'


def test_output_restrictions_keep_original_spans_and_do_not_consume_geometric_suffix():
    source='不添加其他图形或标注，但线段必须水平。'
    rest,intents=partition_outline_scope(source,['线段'])
    assert '必须水平' in rest
    assert all(source[i['start']:i['end']]==i['text'] for i in intents)
    assert intents[0]['kind']=='no_extra_geometry'
    with pytest.raises(StructureContractError):verify_output_restrictions([{'id':9,'type':'text','role':'annotation'}],intents)


def test_parameter_first_circle_reaches_creation_route_without_rewriting_original(tmp_path):
    from app.conversation_memory import ConversationMemoryStore
    from app.agent_service import RobotAgentService
    source='圆心取(-37,84)，直径为60厘米。请绘制一个圆，图中只有这个圆，不标尺寸。坐标单位厘米。'
    resolved=ConversationMemoryStore(tmp_path/'memory.json').resolve('new-circle',source)
    assert not resolved['required'] and resolved['message']==source
    route=RobotAgentService(restore_pending_actions=False).resolve_intent(source,mode='advanced')
    assert route['operation']=='create',route


@pytest.mark.parametrize('kind',['circle','line','triple'])
def test_original_sources_reach_formal_commit_with_existing_construction_tools(kind,tmp_path):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    if kind=='circle':
        source='圆心取(-37,84)，直径为60厘米。请绘制一个圆，图中只有这个圆，不标尺寸。坐标单位厘米。'
        steps=[{'op':'add_circle','center':{'x':-370,'y':840},'radius':300,'semantic':{'label':'圆'}}]
    elif kind=='line':
        source='画一条线段从(-735.5,240.5)到(1264.5,-359.5)，坐标单位毫米。不添加其他图形或标注。'
        steps=[{'op':'add_line','start':{'x':-735.5,'y':240.5},'end':{'x':1264.5,'y':-359.5},'semantic':{'label':'线段'}}]
    else:
        source='请在同一张图中生成三个独立图形。左圆：圆，圆心(-245,117)，半径36厘米，坐标单位厘米；右圆：圆，圆心(184,117)，半径27厘米，坐标单位厘米；下矩形：矩形，左下角(-61,-148)，宽123厘米，高81厘米，坐标单位厘米。不要增加其他图形或标注。'
        steps=[{'op':'add_circle','center':{'x':-2450,'y':1170},'radius':360,'semantic':{'label':'左圆'}},
               {'op':'add_circle','center':{'x':1840,'y':1170},'radius':270,'semantic':{'label':'右圆'}},
               {'op':'add_rectangle','origin':{'x':-610,'y':-1480},'width':1230,'height':810,'semantic':{'label':'下矩形'}}]
    for i,step in enumerate(steps):
        step.update(step_id=f's{i}',output_ref=f'r{i}')
        step['semantic'].update(object_id=f'o{i}',object_type='drawing_part',assembly_id=f'a{i}',assembly_label=step['semantic']['label'],role='body')
    result=interpret_construction_request(source,lambda *_:{'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,'evidence_text':[source],'plan':{'units':'mm','steps':steps}},force_structured_model=True)
    assert result['status']=='ready',result
    assert result['acceptance_summary']['status']=='passed'
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(source,result,store=store)
    project=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])
    assert candidate_is_accepted(project['variants'][0])
    assert project['original_prompt']==source


@pytest.mark.parametrize('anchor,name', [('lower_left','左下角'),('lower_right','右下角'),
    ('upper_left','左上角'),('upper_right','右上角'),('center','中心')])
@pytest.mark.parametrize('dimension,axis,target',[('宽度','x',1570),('高度','y',1170)])
def test_resize_preserves_explicit_anchor_contract_and_non_target(anchor,name,dimension,axis,target):
    from app.incremental_cad import parse_incremental_edit,edit_candidate_geometries
    from app.cad_edit_contract import build_cad_edit_contract,cad_edit_contract_to_edit
    from app.cad_edit_gate import validate_declared_edit_effect
    source=f'将第1个图形的{dimension}改为{target}毫米，{name}不动。'
    original=[{'id':1,'type':'polyline','closed':True,'template_instance':1,
               'vertices':[{'x':x,'y':y} for x,y in [(-610,-1480),(620,-1480),(620,-670),(-610,-670)]]},
              {'id':2,'type':'circle','center':{'x':2100,'y':1300},'radius':310,'template_instance':2}]
    edit=parse_incremental_edit(source)
    assert edit['resize_anchor']==anchor
    after,error=edit_candidate_geometries(original,edit)
    assert not error and after[1]==original[1]
    before_axis=[p[axis] for p in original[0]['vertices']]
    after_axis=[p[axis] for p in after[0]['vertices']]
    assert max(after_axis)-min(after_axis)==pytest.approx(target)
    if anchor=='center':assert min(after_axis)+max(after_axis)==pytest.approx(min(before_axis)+max(before_axis))
    elif ('left' in anchor if axis=='x' else 'lower' in anchor):assert min(after_axis)==min(before_axis)
    else:assert max(after_axis)==max(before_axis)
    other='y' if axis=='x' else 'x'
    assert [p[other] for p in after[0]['vertices']]==[p[other] for p in original[0]['vertices']]
    contract=build_cad_edit_contract(edit,source_text=source)
    assert cad_edit_contract_to_edit(contract)['resize_anchor']==anchor
    assert validate_declared_edit_effect(original,after,contract)['verified']
    dropped=deepcopy(contract);dropped['parameters'].pop('resize_anchor')
    assert validate_declared_edit_effect(original,after,dropped)['reason']=='source_resize_anchor_mismatch'
    wrong=deepcopy(after);wrong[0]['vertices'][0][axis]+=7
    assert not validate_declared_edit_effect(original,wrong,contract)['verified']


def test_structured_edit_uses_same_source_anchor_and_rejects_model_contradiction():
    from app.cad_edit_interpreter import parse_structured_cad_interpretation
    source='将第1个图形的宽度改为1570毫米，左下角不动。'
    payload={'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'resize',
             'target':{'scope':'instance','instance_ids':[1]},'parameters':{'dimension':'width','value_mm':1570},
             'confidence':.99,'evidence_text':[source]}
    edit,intent=parse_structured_cad_interpretation(payload,source)
    assert edit['resize_anchor']==intent['parameters']['resize_anchor']=='lower_left'
    assert intent['grounding']['verified']
    payload['parameters']['resize_anchor']='upper_right'
    assert parse_structured_cad_interpretation(payload,source) is None


def test_named_anchor_resize_reaches_formal_save_reload_and_keeps_original(tmp_path,monkeypatch):
    from pathlib import Path
    from app.creative_projects import CreativeProjectStore
    from app.agent_service import RobotAgentService
    from app.incremental_cad import parse_incremental_edit
    from app.cad_candidate_state import candidate_is_accepted
    target=tmp_path/'projects.json';target.write_bytes((Path(__file__).parent/'fixtures/edit_transport_parent.json').read_bytes())
    store=CreativeProjectStore(target);project=store.list()[0];parent=deepcopy(project['variants'][0])
    monkeypatch.setattr('app.agent_service.get_creative_project_store',lambda:store)
    service=RobotAgentService(restore_pending_actions=False)
    source='将下矩形的宽度改为1350毫米，左下角不动，高度和其他图形保持不变。'
    result=service._apply_incremental_candidate_edit(source,{'name':'drawing_design','operation':'modify',
        'decision_source':'incremental_cad_edit','user_message':source,'resolved_edit':parse_incremental_edit(source),
        'selected_project_id':project['id'],'selected_variant_id':parent['id']})
    assert result.get('variant'),result
    assert candidate_is_accepted(result['variant'])
    saved=CreativeProjectStore(target).get(project['id'])
    assert saved['variants'][0]==parent
    after=result['variant']['geometries']
    for old,new in zip(parent['geometries'],after):
        if old['type']=='polyline':
            assert min(p['x'] for p in old['vertices'])==min(p['x'] for p in new['vertices'])
            assert max(p['x'] for p in new['vertices'])-min(p['x'] for p in new['vertices'])==1350
            assert [p['y'] for p in new['vertices']]==[p['y'] for p in old['vertices']]
        else:assert old==new


@pytest.mark.parametrize('message,expected_anchor',[
    ('重复刚才的操作','lower_left'),('说错了，改成1740毫米','lower_left'),
    ('说错了，改成1740毫米，右上角不动','upper_right')])
def test_short_followup_preserves_or_explicitly_corrects_resize_anchor(message,expected_anchor):
    from app.incremental_cad import resolve_incremental_followup,resolve_incremental_correction,parse_incremental_edit
    previous={'operation':'resize','target_instance_id':1,'parameters':{
        'dimension':'宽度','value_mm':1570,'resize_anchor':'lower_left'}}
    fn=resolve_incremental_followup if message.startswith('重复') else resolve_incremental_correction
    expanded=fn(message,previous)
    assert parse_incremental_edit(expanded)['resize_anchor']==expected_anchor
