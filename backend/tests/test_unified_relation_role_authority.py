"""Reviewed relation roles bind real objects, not fixed language patterns."""
from copy import deepcopy
from unittest.mock import patch
import json
import pytest
from app.cad_edit_interpreter import parse_structured_cad_interpretation
from app.cad_edit_intent import apply_intent_metadata
from app.cad_target_resolver import bind_resolved_target
from app.cad_object_constraints import compile_object_constraint
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract
from app.cad_edit_gate import build_cad_edit_preflight
from tests.test_unified_edit_authority import step,envelope
from tests.test_unified_cad_entry import setup


def scene():
    gs=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':100},
        {'id':2,'type':'circle','center':{'x':3000,'y':500},'radius':150},
        {'id':3,'type':'line','start':{'x':8000,'y':0},'end':{'x':8000,'y':1000}}]
    objects=[{'object_id':f'o{i}','object_type':'room','confirmed':True,'label':f'Object {i}',
        'geometry_refs':[i],'bounds':{'min_x':g['center']['x']-g['radius'],'max_x':g['center']['x']+g['radius'],
        'min_y':g['center']['y']-g['radius'],'max_y':g['center']['y']+g['radius']}}
        for i,g in enumerate(gs[:2],1)]
    return gs,objects


def interpretation(kind,fixed):
    source='Make the two specified objects satisfy the requested relation, keeping the reference untouched.'
    params=({'alignment':'horizontal_center'} if kind=='align' else
            {'constraint_type':kind,**({'dimension':'radius'} if kind=='equal' else {})})
    p=step('align' if kind=='align' else 'constraint',params,source)
    p['target']={'scope':'logical_object','position':'middle','count':2}
    p['reference_target']={'scope':'logical_object','position':fixed,'count':1}
    return source,p


@pytest.mark.parametrize('kind',['concentric','equal','align'])
@pytest.mark.parametrize('fixed',['left','right'])
def test_roles_compile_without_reparsing_source_and_keep_reference(kind,fixed):
    gs,objects=scene();source,p=interpretation(kind,fixed)
    edit,intent=parse_structured_cad_interpretation(p,source,semantic_reviewed=True,target_geometries=gs,logical_objects=objects)
    bind_resolved_target(edit,intent['grounding']['checks'][0]['observed'])
    edit=apply_intent_metadata(edit,intent)
    with patch('app.cad_object_constraints.re.search',side_effect=AssertionError('legacy role lexer')):
        compiled,error=compile_object_constraint(edit,objects,gs,source)
    assert error is None,error
    result,error=edit_candidate_geometries(gs,compiled)
    assert error is None,error
    fixed_index=0 if fixed=='left' else 1
    assert result[fixed_index]==gs[fixed_index]
    assert result[2]==gs[2]
    contract=build_cad_edit_contract(compiled,source_text=source)
    check=build_cad_edit_preflight(gs,result,contract)
    assert check['ready'],check
    moving=1-fixed_index
    if kind=='concentric':assert result[moving]['center']==gs[fixed_index]['center']
    elif kind=='equal':assert result[moving]['radius']==gs[fixed_index]['radius']
    else:assert result[moving]['center']['y']==gs[fixed_index]['center']['y']


def test_chain_cannot_compile_unresolved_reference_or_rewrite_an_earlier_step():
    from app.cad_edit_chain import compile_chain_references
    gs,objects=scene()
    edits=[dict(operation='translate',logical_object_id='o2',geometry_ids=[2],dx_mm=100,dy_mm=0),
           dict(operation='constraint',constraint_type='concentric',logical_object_ids=['o1','o2'],
                geometry_ids=[1,2],reference_logical_object_id='missing',
                intent_grounding=dict(authority='unified_model_semantic_review',verified=True))]
    original=deepcopy((gs,edits))
    with pytest.raises(ValueError):
        compile_chain_references(edits,gs,objects,'Keep the first circle fixed.')
    assert original==(gs,edits)


@pytest.mark.parametrize('bad',['missing_object','nonunique','outside_pair','wrong_operation'])
def test_reference_role_cannot_invent_or_expand_target(bad):
    gs,objects=scene();source,p=interpretation('concentric','left')
    if bad=='missing_object':objects=[]
    elif bad=='nonunique':p['reference_target']['count']=2
    elif bad=='outside_pair':
        p['target']['count']=1;p['reference_target']['position']='right'
    else:p['operation']='delete'
    assert parse_structured_cad_interpretation(p,source,semantic_reviewed=True,
        target_geometries=gs,logical_objects=objects) is None


def test_reviewed_missing_role_does_not_fall_back_to_old_chinese_rule():
    gs,objects=scene();source,p=interpretation('concentric','left');p.pop('reference_target')
    edit,intent=parse_structured_cad_interpretation(p,source,semantic_reviewed=True,target_geometries=gs,logical_objects=objects)
    bind_resolved_target(edit,intent['grounding']['checks'][0]['observed'])
    edit=apply_intent_metadata(edit,intent)
    compiled,error=compile_object_constraint(edit,objects,gs,'以Object 1为固定基准，两个圆同心')
    assert compiled is None and error


@pytest.mark.parametrize('kind',['concentric','equal','align'])
@pytest.mark.parametrize('chained',[False,True])
def test_reviewed_relation_roles_reach_production_writer_and_readback(setup,monkeypatch,kind,chained):
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    service,store=setup
    initial='生成两个圆：圆A圆心(0,0)米，半径1米；圆B圆心(5,1)米，半径2米。'
    seed={'schema_version':'cad.unified-planning.v1','task':'create',
        'requirements':[{'source_text':initial,'contract_paths':['construction.plan']}],
        'construction':{'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'confidence':.99,'evidence_text':[initial],'plan':{'units':'m','steps':[
            {'op':'add_circle','step_id':name,'output_ref':name,'semantic':{'label':label},
             'center':{'x':x,'y':y},'radius':r}
             for name,label,x,y,r in [('a','圆A',0,0,1),('b','圆B',5,1,2)]]}}}
    monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental')
    verification={'schema_version':'cad.independent-verification.v1','semantic_coverage':'complete',
        'unsupported_requirements':[],'obligations':[
            {'requirement_id':name,'source_id':'user-1','quote':initial,'tool':'circle',
             'expected_mm':{'center_x':x,'center_y':y,'radius':r}}
            for name,x,y,r in [('a',0,0,1000),('b',5000,1000,2000)]]}
    audit={'verdict':'complete','missing_requirements':[],'unsupported_claims':[],'required_relations':[]}
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(p) for p in [seed,verification,audit]]):
        created=service.chat(initial,[],mode='advanced')
    assert created['ok'],created
    project=store.get(created['project_id']);parent=deepcopy(project['variants'][-1])
    assert candidate_is_accepted(parent)
    monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','0')
    route={'name':'drawing_design','operation':'modify','selected_project_id':project['id'],
           'selected_variant_id':parent['id']}
    source,p=interpretation(kind,'left')
    if chained:
        source='Move the right object 300 mm up, then '+source
        move=step('translate',dict(dx_mm=0,dy_mm=300,coordinate_frame='drawing'),source)
        move['target']=dict(scope='logical_object',position='right',count=1)
        payload=envelope(source,[move,p])
    else:payload=envelope(source,[p])
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    with patch.object(service,'_structured_review_text',side_effect=[json.dumps(payload),json.dumps({
        'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]):
        result=service.chat(source,[],mode='advanced',route=route)
    assert result['ok'] and not result.get('clarification_required'),result
    if result.get('pending_action'):result=service.confirm(next(iter(service.pending)),True)
    assert result['ok'],result
    variants=CreativeProjectStore(store.path).get(project['id'])['variants']
    assert len(variants)==2,result
    assert variants[0]['geometries']==parent['geometries']
    child=variants[-1];assert candidate_is_accepted(child)
    before={g['id']:g for g in parent['geometries']};after={g['id']:g for g in child['geometries']}
    assert after[1]==before[1]
    if chained and kind=='equal':assert after[2]['center']['y']==1300
    if kind=='concentric':assert after[2]['center']==before[1]['center']
    elif kind=='equal':assert after[2]['radius']==before[1]['radius']
    else:assert after[2]['center']['y']==before[1]['center']['y']
