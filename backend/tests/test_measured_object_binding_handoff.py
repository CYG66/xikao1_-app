"""Reuse measured source/object bindings across final scalar acceptance."""
from copy import deepcopy
from pathlib import Path
import json
from unittest.mock import patch
import pytest

ROWS=json.loads((Path(__file__).parent/'fixtures/recorded_composition_edit_handoff.json').read_text(encoding='utf8'))


@pytest.mark.parametrize('row',ROWS[:2],ids=lambda r:r['id'])
def test_real_repeated_primitive_plans_formally_deliver_unchanged_geometry(row,tmp_path):
    from app.cad_construction import execute_construction_plan
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    expected=execute_construction_plan(row['payload']['plan'])['geometries']
    result=interpret_construction_request(row['source'],lambda *_:deepcopy(row['payload']),force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed',result
    final=result['source_acceptance']['final_source_acceptance']
    assert not final['unknown_requirements'] and not final['review_required']
    assert all(c['status']=='passed' and len(c['geometry_ids'])==1 for c in final['checks'])
    store=CreativeProjectStore(tmp_path/'p.json')
    saved=commit_construction_interpretation(row['source'],result,store=store)
    variant=CreativeProjectStore(store.path).get(saved['project_id'])['variants'][-1]
    assert candidate_is_accepted(variant) and variant['preview_paths']
    assert variant['geometries']==expected


def test_measured_binding_is_label_independent_and_invalidates_when_geometry_changes():
    from app.cad_construction import execute_construction_plan
    from app import cad_source_acceptance as source
    from app.cad_validation_evidence import ConstructionEvidence
    from app.cad_structure_contract import StructureContractError
    row=ROWS[0];trial=execute_construction_plan(row['payload']['plan']);ctx=ConstructionEvidence()
    for obj in trial['logical_objects']:obj['label']='model supplied ambiguous label'
    args=(row['source'],trial['geometries'],trial['logical_objects'])
    with patch.object(source,'verify_scoped_primitives',wraps=source.verify_scoped_primitives) as measure:
        initial=ctx.measure(measure,*args,evidence_context=ctx)
        final=source.verify_final_source_contract(*args,evidence_context=ctx)
        assert not final['unknown_requirements'] and not final['review_required']
        assert measure.call_count==1
        facts=source.source_requirement_contract(row['source'])['facts']
        bindings={c['subject']:c['geometry_ids'] for c in initial['checks']}
        assert all(c['geometry_ids']==bindings[f['subject']] for f,c in zip(facts,final['checks']))
        trial['geometries'][0]['radius']+=20
        try:changed=source.verify_final_source_contract(*args,evidence_context=ctx)
        except StructureContractError:pass
        else:assert changed['review_required']
        assert measure.call_count==2


@pytest.mark.parametrize('mutation',['dimension','extra','unknown'])
@pytest.mark.parametrize('row',ROWS[:2],ids=lambda r:r['id'])
def test_source_binding_does_not_approve_incorrect_or_uncovered_results(row,mutation):
    from app.cad_construction_interpreter import interpret_construction_request
    payload=deepcopy(row['payload']);source=row['source']
    if mutation=='dimension':
        field='radius' if row['id']=='two-circles' else 'width'
        payload['plan']['steps'][0][field]*=1.2
    if mutation=='extra':
        extra=deepcopy(payload['plan']['steps'][0]);extra.update(step_id='extra',output_ref='extra')
        point=extra.get('center') or extra['origin'];point['x']+=10
        payload['plan']['steps'].append(extra)
    if mutation=='unknown':source+='整体面积为2平方米。'
    result=interpret_construction_request(source,lambda *_:payload,force_structured_model=True)
    assert result.get('acceptance_summary',{}).get('status')!='passed'


@pytest.mark.parametrize('reviewed',[False,True])
def test_recorded_copy_vector_uses_existing_whole_selection_and_persistence(tmp_path,monkeypatch,reviewed):
    from app.agent_service import RobotAgentService
    from app.creative_projects import CreativeProjectStore
    monkeypatch.setenv('XLINE_CAD_SEMANTIC_ENTRY','unified')
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW',str(int(reviewed)))
    monkeypatch.setenv('XLINE_CAD_SOURCE_OBLIGATIONS',str(int(reviewed)))
    def replies(record):
        envelope=deepcopy(record['envelope'])
        if not reviewed:return [json.dumps(envelope)]
        # The historical recording predates the obligation schema. Keep its
        # original executable fields and explicit source paths in both arms.
        envelope['source_obligations']={'objects':[],'obligations':[
            dict(link,requirement_id=f'req{i}',kind='operation' if envelope['task']=='modify' else 'parameter',
                 interpretation=link['source_text'],disposition='represented')
            for i,link in enumerate(envelope['requirements'])]}
        return [json.dumps(envelope),json.dumps(dict(schema_version='cad.unified-review.v1',verdict='accept',findings=[]))]
    service=RobotAgentService(restore_pending_actions=False);store=CreativeProjectStore(tmp_path/'p.json')
    before,edit=ROWS[2]['steps']
    with patch('app.agent_service.get_creative_project_store',return_value=store):
        with patch.object(service,'_structured_review_text',side_effect=replies(before)):
            created=service.chat(before['source'],[],mode='advanced')
        assert created['ok'],created
        project=store.get(created['project_id']);parent=deepcopy(project['variants'][-1])
        route={'name':'drawing_design','operation':'modify','selected_project_id':project['id'],
            'selected_variant_id':parent['id'],'drawing_selection':{'scope':'group','project_id':project['id'],
                'variant_id':parent['id'],'geometry_ids':[g['id'] for g in parent['geometries']]}}
        with patch.object(service,'_structured_review_text',side_effect=replies(edit)):
            result=service.chat(edit['source'],[],mode='advanced',route=route)
    assert result['ok'],result
    reloaded=CreativeProjectStore(store.path).get(project['id'])
    assert reloaded['variants'][0]['geometries']==parent['geometries']
    child=reloaded['variants'][-1];assert child['parent_variant_id']==parent['id']
    gs=child['geometries'];assert len(gs)==2
    assert sorted(g['center']['x'] for g in gs)==[100,300]
    assert all(g['center']['y']==-50 and g['radius']==60 for g in gs)


@pytest.mark.parametrize('source,dx,dy',[
    ('复制圆，副本圆心向左偏移200毫米',200,0),
    ('复制圆，副本圆心向右偏移200毫米',20,0),
    ('向右复制圆，间距200毫米',200,0),
    ('复制圆，副本圆心向右偏移200毫米',200,100),
])
def test_copy_vector_cannot_change_direction_units_gap_semantics_or_supported_dimensions(source,dx,dy):
    from app.cad_edit_interpreter import parse_structured_cad_interpretation
    payload={'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'duplicate',
        'target':{'scope':'attribute','attribute':'geometry_type','value':'circle'},
        'parameters':{'dx_mm':dx,'dy_mm':dy},'evidence_text':[source],'confidence':.99}
    _,intent=parse_structured_cad_interpretation(payload,source)
    assert intent['confidence']<.75


@pytest.mark.parametrize('placement,verified',[('offset',True),('gap',False)])
def test_canonical_copy_keeps_explicit_center_displacement_distinct_from_edge_gap(placement,verified):
    from app.cad_edit_interpreter import parse_structured_cad_interpretation
    source='复制圆，副本圆心向右偏移200毫米'
    payload={'schema_version':'cad.language-interpretation.v1','is_cad_edit':True,'operation':'duplicate',
        'target':{'scope':'attribute','attribute':'geometry_type','value':'circle'},
        'parameters':{'direction':'right','distance_mm':200,'placement':placement},'evidence_text':[source],'confidence':.99}
    _,intent=parse_structured_cad_interpretation(payload,source)
    assert (intent['confidence']>=.75)==verified
