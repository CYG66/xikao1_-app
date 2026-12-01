from copy import deepcopy
import pytest
from app.cad_creation_intent import local_creation_objects,historical_reference_text
from app.cad_rectangle_acceptance import verify_single_rectangle
from app.cad_relation_acceptance import verify_named_relations
from app.cad_structure_contract import StructureContractError
from app.cad_counterfactual_guard import validate_counterfactual_followup


@pytest.mark.parametrize('x,y,w,h',[(-1.37,.83,2.63,1.47),(.71,-.43,1.91,.87)])
def test_postposed_creation_binds_local_noun_and_measures_all_requirements(x,y,w,h):
    source=f'矩形左下角放在({x},{y})，水平宽{w}米，竖直高{h}米。请画出这个矩形，边平行于坐标轴，不增加其他图形。坐标单位米。'
    gs=[{'id':1,'type':'polyline','closed':True,'vertices':[{'x':a*1000,'y':b*1000} for a,b in [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]]}]
    assert local_creation_objects(source)==['矩形']
    assert '这个矩形' not in historical_reference_text(source)
    assert verify_single_rectangle(source,gs)['coverage']=='complete'
    assert verify_single_rectangle(source+'再画一个圆。',gs)['coverage']=='partial'
    gs[0]['vertices'][0]['x']+=10
    with pytest.raises(StructureContractError):verify_single_rectangle(source,gs)


@pytest.mark.parametrize('prefix',['已有','之前的','原有'])
def test_historical_antecedent_is_not_promoted_to_new_creation(prefix):
    source=prefix+'矩形左下角在(0,0)。请画出这个矩形。'
    assert not local_creation_objects(source)
    assert historical_reference_text(source)==source


@pytest.mark.parametrize('endpoint,passed',[((1000,800),True),((1000,400),False),((1003,800),False)])
def test_rectangle_line_endpoint_uses_actual_corners_not_arbitrary_boundary(endpoint,passed):
    gs=[{'id':1,'type':'polyline','closed':True,'vertices':[{'x':x,'y':y} for x,y in [(0,0),(1000,0),(1000,800),(0,800)]]},
        {'id':2,'type':'line','start':dict(zip(('x','y'),endpoint)),'end':{'x':1800,'y':900}}]
    bindings=[{'subject':'矩形','geometry_ids':[1]},{'subject':'线段','geometry_ids':[2]}]
    if passed:assert verify_named_relations('矩形与线段端点相接',gs,bindings)['checks'][0]['status']=='passed'
    else:
        with pytest.raises(StructureContractError):verify_named_relations('矩形与线段端点相接',gs,bindings)


@pytest.mark.parametrize('mutation',[None,'missing_text','negative_label','wrong_ids','ambiguous','different_project'])
def test_explicit_resolved_label_authorizes_target_switch_only_for_current_binding(mutation):
    previous={'schema':'cad.edit.v2','operation':'translate','project_id':'p','target':{'scope':'logical_object','object_ids':['rect'],'geometry_ids':[2]},'parameters':{'dx_mm':-410,'dy_mm':0}}
    current={'schema':'cad.edit.v2','operation':'resize','project_id':'p','target':{'scope':'logical_object','object_ids':['circle'],'geometry_ids':[1]},'parameters':{'dimension':'半径','value_mm':580}}
    resolution={'status':'resolved','label':'左圆','object_ids':['circle'],'geometry_ids':[1]}
    source='将左圆的半径改为580毫米，圆心不动，其他图形保持不变。'
    if mutation=='missing_text':source='将它的半径改为580毫米。'
    elif mutation=='negative_label':source='不是左圆，将它的半径改为580毫米。'
    elif mutation=='wrong_ids':resolution['geometry_ids']=[2]
    elif mutation=='ambiguous':resolution['status']='needs_clarification'
    elif mutation=='different_project':current['project_id']='other'
    before=deepcopy(current)
    result=validate_counterfactual_followup(previous,current,source,target_resolution=resolution)
    assert result['verified']==(mutation is None)
    assert current==before


@pytest.mark.parametrize('offset',[0,217])
def test_connected_inventory_reaches_interpreter_commit_and_reload(tmp_path,offset):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    from app.cad_source_acceptance import verify_scoped_primitives
    source=f'在同一张图中画两个独立图形。矩形：矩形，左下角({offset},0)，宽1400毫米，高900毫米，坐标单位毫米；线段：线段，起点({offset+1400},900)，终点({offset+2300},900)，坐标单位毫米。矩形与线段端点相接。不要增加其他图形或标注。'
    plan={'units':'mm','steps':[
        {'op':'add_rectangle','step_id':'r','output_ref':'r','origin':{'x':offset,'y':0},'width':1400,'height':900,'semantic':{'label':'矩形'}},
        {'op':'add_line','step_id':'l','output_ref':'l','start':{'x':offset+1400,'y':900},'end':{'x':offset+2300,'y':900},'semantic':{'label':'线段'}}]}
    for step in plan['steps']:
        step['semantic'].update(assembly_id='joined',assembly_label='组合',
            object_id=step['output_ref'],object_type='drawing_part',role='body')
    result=interpret_construction_request(source,lambda *_:{
        'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'confidence':.99,'evidence_text':[source],'plan':plan},force_structured_model=True)
    assert result['status']=='ready',result
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(source,result,store=store)
    variant=store.get(saved['project_id'])['variants'][0]
    assert candidate_is_accepted(variant)
    gs=variant['geometries']
    assert verify_scoped_primitives(source,gs)['coverage']=='complete'
    assert verify_scoped_primitives(source+'线宽0.1米。',gs)['coverage']=='explicit_scoped_primitives_only'
    extra=deepcopy(gs);extra.append({'id':99,'type':'circle','center':{'x':3000,'y':0},'radius':100})
    with pytest.raises(StructureContractError):verify_scoped_primitives(source,extra)
    broken=deepcopy(gs);broken[1]['start']['y']-=3
    with pytest.raises(StructureContractError):verify_scoped_primitives(source,broken)


def test_named_switch_keeps_source_binding_through_geometry_execution(tmp_path,monkeypatch):
    from pathlib import Path
    from app.creative_projects import CreativeProjectStore
    from app.agent_service import RobotAgentService
    from app.incremental_cad import parse_incremental_edit
    from app.cad_candidate_state import candidate_is_accepted
    fixture=Path(__file__).parent/'fixtures/edit_transport_parent.json'
    target=tmp_path/'projects.json';target.write_bytes(fixture.read_bytes())
    store=CreativeProjectStore(target);p=store.list()[0];parent=p['variants'][0]
    original=deepcopy(parent)
    monkeypatch.setattr('app.agent_service.get_creative_project_store',lambda:store)
    service=RobotAgentService(restore_pending_actions=False)
    previous=None
    for source in ['将下矩形整体向左移动410毫米，尺寸不变，其他图形保持不变。',
                   '将左圆的半径改为580毫米，圆心不动，其他图形保持不变。']:
        result=service._apply_incremental_candidate_edit(source,{
            'name':'drawing_design','operation':'modify','decision_source':'incremental_cad_edit',
            'user_message':source,'selected_project_id':p['id'],'selected_variant_id':parent['id'],
            'resolved_edit':parse_incremental_edit(source),
            'object_memory':{'last_cad_edit':previous} if previous else {}})
        assert result.get('variant'),result
        assert candidate_is_accepted(result['variant'])
        previous=result['cad_edit_contract'];parent=result['variant']
    assert previous['intent_grounding']['counterfactual_guard']['verified']
    assert next(g for g in parent['geometries'] if g['type']=='circle' and g['center']['x']<0)['radius']==580
    assert store.get(p['id'])['variants'][0]==original
