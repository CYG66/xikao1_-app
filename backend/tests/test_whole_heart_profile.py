"""Independent whole-shape regression; no production geometry generation."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.cad_candidate_state import candidate_is_accepted,accepted_project_view,geometry_evidence_hash
from app.cad_construction import execute_construction_plan
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_semantic_acceptance import verify_default_heart_profile,verify_semantic_requirements

FIX=Path(__file__).parent/'fixtures'
BAD=json.loads((FIX/'recorded_false_heart_preview_20261201.json').read_text(encoding='utf-8'))
GOOD=json.loads((FIX/'smooth_heart_reference_profile.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('scale,offset',[(.25,(-7000,8000)),(1,(0,0)),(5,(20000,-10000))])
def test_profile_is_dimensionless_and_does_not_rewrite_geometry(scale,offset):
    for plan,expected in [(GOOD['plan'],True),(BAD['variant']['construction_record']['plan'],False)]:
        geometry=execute_construction_plan(plan)['geometries'][0]
        for p in geometry['vertices']:
            p['x']=p['x']*scale+offset[0];p['y']=p['y']*scale+offset[1]
        before=deepcopy(geometry)
        facts=verify_default_heart_profile(geometry)
        assert facts['passed'] is expected,facts
        assert geometry==before


def test_actual_false_positive_is_rejected_by_full_interpretation():
    payload={'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,'evidence_text':[BAD['source']],
        'plan':deepcopy(BAD['variant']['construction_record']['plan'])}
    result=interpret_construction_request(BAD['source'],lambda *_:payload,force_structured_model=True)
    assert result['status']=='invalid'
    details=result['construction_error']['details']
    assert details['check']=='default_heart_whole_profile'
    assert 'outward_bulging_lobes' in details['heart_profile']['failed_checks']
    assert result.get('acceptance_summary',{}).get('status')!='passed'


def test_obsolete_passed_record_cannot_authorize_selection_but_is_retained():
    old=deepcopy(BAD['variant']);before=deepcopy(old)
    assert old['acceptance_summary']['status']=='passed'  # historical fact
    assert candidate_is_accepted(old) is False
    project={'id':'old','variants':[old],'selected_variant_id':old['id']}
    view=accepted_project_view(project)
    assert not view['variants'] and view['selected_variant_id'] is None
    assert old==before and project['variants']==[before]


def test_known_normal_smooth_heart_is_accepted_and_saved(tmp_path):
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    payload={'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,'evidence_text':[GOOD['source']],'plan':GOOD['plan']}
    result=interpret_construction_request(GOOD['source'],lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed',result.get('construction_error')
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(GOOD['source'],result,store=store)
    variant=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])['variants'][-1]
    assert candidate_is_accepted(variant)
    assert geometry_evidence_hash(variant['geometries'])==geometry_evidence_hash(result['trial_result']['geometries'])


def test_classic_and_distinct_recorded_parametric_hearts_remain_supported():
    plans=[json.loads((FIX/'recorded_heart_repair_20261201.json').read_text(encoding='utf-8'))['plans'][0],
           json.loads((FIX/'recorded_semantic_dispatch.json').read_text(encoding='utf-8'))['plan']]
    for plan in plans:
        g=execute_construction_plan(plan)['geometries'][0]
        assert verify_default_heart_profile(g)['passed']
        assert verify_semantic_requirements('生成一个闭合爱心轮廓，宽4米高4米',[g])['review_required'] is False


def test_previous_smooth_fixture_is_another_false_positive_not_a_protected_success():
    plan=json.loads((FIX/'smooth_heart_repair_verified.json').read_text(encoding='utf-8'))['plan']
    facts=verify_default_heart_profile(execute_construction_plan(plan)['geometries'][0])
    assert not facts['passed'] and 'outward_bulging_lobes' in facts['failed_checks']


@pytest.mark.parametrize('reverse',[False,True])
def test_sampling_density_and_traversal_direction_do_not_change_verdict(reverse):
    from shapely.geometry import Polygon
    for plan,expected in [(GOOD['plan'],True),(BAD['variant']['construction_record']['plan'],False)]:
        g=execute_construction_plan(plan)['geometries'][0]
        coords=list(Polygon([(p['x'],p['y']) for p in g['vertices']]).segmentize(10).exterior.coords)[:-1]
        if reverse:coords.reverse()
        g['vertices']=[{'x':x,'y':y,'z':0} for x,y in coords]
        assert verify_default_heart_profile(g)['passed'] is expected


def test_composition_uses_same_profile_instead_of_old_feature_windows():
    from app.cad_structure_contract import validate_explicit_composition,StructureContractError
    contract={'kind':'named_components','names':['爱心'],'left_to_right':True,
        'dimensions':{},'gap_m':None,'gap_reference':'edge','counts':{'closed_path':1}}
    good=execute_construction_plan(GOOD['plan'])['geometries']
    assert validate_explicit_composition(contract,good)['status']=='passed'
    with pytest.raises(StructureContractError) as caught:
        validate_explicit_composition(contract,BAD['variant']['geometries'])
    assert caught.value.details['check']=='default_heart_whole_profile'
