"""Source parsing, plan representation and executed evidence are distinct."""
from copy import deepcopy
import pytest
from app.cad_structure_contract import validate_plan_structure,StructureContractError
from app.cad_repetition_acceptance import validate_repetition_plan


def lines(n):
    return {'steps':[{'op':'add_line','output_ref':f'l{i}'} for i in range(n)]}


@pytest.mark.parametrize('rows,kind',[(3,'line'),(2,'line'),(4,'line'),(3,'polyline')])
def test_reviewed_line_inventory_counts_array_output(rows,kind):
    from app.cad_construction_interpreter import interpret_construction_request
    source='只画3条直线段，彼此平行'
    a,b=dict(x=0,y=0),dict(x=1000,y=0)
    shape=dict(start=a,end=b) if kind=='line' else dict(vertices=[a,b],closed=False)
    plan={'units':'mm','steps':[
        dict(op='add_'+kind,step_id='base',output_ref='base',semantic={'label':'基线'},**shape),
        dict(op='rectangular_array',step_id='copies',output_ref='copies',semantic={'label':'阵列'},
             source_ref='base',rows=rows,columns=1,row_spacing=250)]}
    payload=dict(schema_version='cad.construction-interpretation.v1',is_construction_request=True,
                 confidence=.99,evidence_text=[source],plan=plan)
    envelope={'task':'create','original_request':source,'semantic_review':{'status':'accept'},
              'source_obligations':{'obligations':[{'requirement_id':'lines'}]},'construction':payload}
    result=interpret_construction_request(source,lambda *_:payload,unified_planning=envelope)
    if rows==3 and kind=='line':
        assert result['status']=='ready',result
        assert len(result['trial_result']['geometries'])==3
    else:
        assert result['construction_error']['code']=='source_inventory_mismatch',result
        assert result['construction_error']['details']['observed_types']==[kind]*rows


def test_reviewed_inventory_defers_counts_without_claiming_measurement_pass():
    contract={'kind':'named_components','names':['outline']}
    with pytest.raises(StructureContractError):validate_plan_structure(contract,lines(4))
    report=validate_plan_structure(contract,lines(4),defer_inventory=True)
    assert report['status']=='unverified' and report['review_required']
    assert report['reason']=='inventory_deferred_to_executed_geometry'


@pytest.mark.parametrize('bad',['duplicate','unknown_relation'])
def test_deferred_inventory_keeps_reference_validity(bad):
    plan=lines(2)
    if bad=='duplicate':plan['steps'][1]['output_ref']='l0'
    else:plan['constraints']=[{'kind':'connected','refs':['l0','missing']}]
    with pytest.raises(StructureContractError):
        validate_plan_structure({'kind':'named_components','names':['a']},plan,defer_inventory=True)


def test_branch_inventory_moves_to_actual_geometry_not_step_count():
    source='生成一个图案，3条对称分支，每条分支带2个侧枝'
    with pytest.raises(StructureContractError):validate_repetition_plan(source,lines(8))
    r=validate_repetition_plan(source,lines(8),defer_inventory=True)
    assert r['status']=='unverified' and r['source_requirement']['entity_count']==9


def test_final_source_measurement_keeps_wrong_size_rejection():
    from app.cad_source_acceptance import verify_final_source_contract
    source='画一个圆，圆心(0,0)，半径2米'
    good=[{'id':1,'type':'circle','center':{'x':0,'y':0},'radius':2000}]
    proof=verify_final_source_contract(source,good)
    assert any(c['field']=='radius' and c['status']=='passed' for c in proof['checks'])
    bad=deepcopy(good);bad[0]['radius']=1000
    try:r=verify_final_source_contract(source,bad)
    except StructureContractError:return
    assert r.get('status')=='failed' or r.get('coverage')!='complete'


@pytest.mark.parametrize('case',['C23','C30'])
def test_reviewed_repetition_keeps_post_execution_acceptance(case):
    from tests.test_repetition_source_handoff import ROWS
    from app.cad_construction_interpreter import interpret_construction_request
    row=ROWS[case]
    payload={'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'confidence':.99,'evidence_text':[row['source']],'plan':deepcopy(row['plan'])}
    envelope={'task':'create','original_request':row['source'],'semantic_review':{'status':'accept'},
        'source_obligations':{'obligations':[{'requirement_id':'existing-source'}]},'construction':payload}
    result=interpret_construction_request(row['source'],lambda *_:payload,force_structured_model=True,unified_planning=envelope)
    assert result['status']=='ready',result
    assert result['acceptance_summary']['status']=='passed',result['acceptance_summary']
