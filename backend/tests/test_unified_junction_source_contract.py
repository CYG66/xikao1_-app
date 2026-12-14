import json
from copy import deepcopy
from unittest.mock import patch
import pytest
from app.cad_unified_planning import planning_messages,review_messages
from app.cad_construction_interpreter import _request_construction_schema,interpret_construction_request
from tests.test_unified_cad_entry import setup

SOURCE='用四段首尾相接的直线复合路径生成一个宽4米高2米的闭合矩形，四个连接处均为直角。'


def rectangle_payload():
    vertices=[(0,0),(4,0),(4,2),(0,2)]
    plan={'units':'m','steps':[{'op':'add_composite_path','step_id':'outline','output_ref':'outline',
        'semantic':{'label':'矩形'},'closed':True,'continuity':'C0',
        'segments':[{'kind':'line','start':{'x':x,'y':y},'end':{'x':vertices[(i+1)%4][0],'y':vertices[(i+1)%4][1]}}
                    for i,(x,y) in enumerate(vertices)],
        'junction_constraints':[{'junction_index':i,'left_segment_index':i,'right_segment_index':(i+1)%4,
            'intent':'intentional_corner','required_continuity':'C0','source_requirement_refs':['user:0']} for i in range(4)]}]}
    return {'schema_version':'cad.unified-planning.v1','task':'create',
        'construction':{'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
            'plan':plan,'evidence_text':[SOURCE],'confidence':.99},
        'requirements':[{'source_text':SOURCE,'contract_paths':['construction.plan.steps.0']}],
        'source_obligations':{'objects':[{'object_ref':'outline','source_text':SOURCE,'description':'矩形复合路径'}],
            'obligations':[{'requirement_id':'outline','source_text':SOURCE,'kind':'object','interpretation':'4米乘2米、闭合矩形、四个直角',
            'object_refs':['outline'],'depends_on':[],'disposition':'represented','contract_paths':['construction.plan.steps.0']},
            *[{'requirement_id':f'junction-{i}','source_text':SOURCE,'kind':'relation',
               'interpretation':'直角连接','object_refs':['outline'],'depends_on':[],
               'disposition':'represented','contract_paths':[f'construction.plan.steps.0.junction_constraints.{i}.intent']}
              for i in range(4)]]}}


@pytest.mark.parametrize('source',[SOURCE,'生成一个平滑闭合的轮廓，宽4米高4米','画一个圆，半径1米'])
def test_planner_and_reviewer_share_existing_junction_authority(source):
    context=json.loads(planning_messages(source,{},[])[1]['content'])
    review=json.loads(review_messages(source,{},[],{})[1]['content'])
    expected=context['output_schema']['$defs']['JunctionConstraint']
    assert context['output_schema']['$defs']['JunctionConstraint']==expected
    assert review['output_schema']['$defs']['JunctionConstraint']==expected
    assert context['construction_source_index']==review['construction_source_index']
    assert context['construction_source_index']['entries']['user:0']['original_text']==source
    assert context['junction_intent_guidance']==review['junction_intent_guidance']
    assert expected['properties']['source_requirement_refs']['items']['enum']==['user:0']
    assert context['junction_intent_guidance']['authority']=='unified_model_semantic_review'
    # The default entry still publishes the historical language permissions.
    if source.endswith('半径1米'):
        assert _request_construction_schema(source)['$defs']['JunctionConstraint']=={'not':{}}


@pytest.mark.parametrize('independent',[False,True])
def test_unified_sourced_junction_preserves_existing_delivery_gate(setup,monkeypatch,independent):
    service,store=setup
    monkeypatch.setenv('XLINE_CAD_UNIFIED_REVIEW','1')
    monkeypatch.setenv('XLINE_CAD_INDEPENDENT_ACCEPTANCE','experimental' if independent else '0')
    payload=rectangle_payload()
    responses=[json.dumps(payload),json.dumps({'schema_version':'cad.unified-review.v1','verdict':'accept','findings':[]})]
    if independent:
        responses.extend([json.dumps({'schema_version':'cad.independent-verification.v1',
            'semantic_coverage':'complete','unsupported_requirements':[],
            'obligations':[{'requirement_id':'rectangle','source_id':'user-1','quote':SOURCE,'tool':'rectangle',
                'expected_mm':{'min_x':0,'min_y':0,'width':4000,'height':2000}}]}),
            json.dumps({'verdict':'complete','missing_requirements':[],'unsupported_claims':[],'required_relations':[]})])
    with patch.object(service,'_structured_review_text',side_effect=responses):
        result=service.chat(SOURCE,[],mode='advanced')
    assert result['ok'],result
    project=store.get(result['project_id']);child=project['variants'][-1]
    assert child['acceptance_summary']['status']==('passed' if independent else 'review_required'),child['acceptance_summary']
    assert len(child['geometries'])==1
    g=child['geometries'][0]
    assert g['closed'] is True
    assert max(p['x'] for p in g['vertices'])-min(p['x'] for p in g['vertices'])==4000
    assert max(p['y'] for p in g['vertices'])-min(p['y'] for p in g['vertices'])==2000


@pytest.mark.parametrize('tamper',['unknown_ref','wrong_intent'])
def test_published_context_does_not_disable_source_validation(tamper):
    construction=deepcopy(rectangle_payload()['construction'])
    joint=construction['plan']['steps'][0]['junction_constraints'][0]
    if tamper=='unknown_ref':joint['source_requirement_refs']=['invented:1']
    else:joint['intent']='intentional_cusp'
    result=interpret_construction_request(SOURCE,lambda *_:construction,force_structured_model=True)
    assert result['status']=='invalid'
    assert result['construction_error']['code']=='invalid_junction_source_refs'
