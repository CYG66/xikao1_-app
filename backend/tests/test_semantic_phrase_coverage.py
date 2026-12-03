"""Source wording requires actual geometry proof; historical false positives stay rejected."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.cad_candidate_state import candidate_is_accepted, geometry_evidence_hash
from app.cad_construction import execute_construction_plan
from app.cad_construction_commit import commit_construction_interpretation
from app.cad_construction_interpreter import interpret_construction_request
from app.cad_semantic_acceptance import verify_semantic_requirements
from app.cad_semantic_source_coverage import verify_measured_semantic_coverage
from app.creative_projects import CreativeProjectStore

ROW=json.loads((Path(__file__).parent/'fixtures/recorded_heart_source_coverage_20261201.json').read_text(encoding='utf-8'))
GOOD=json.loads((Path(__file__).parent/'fixtures/smooth_heart_reference_profile.json').read_text(encoding='utf-8'))


def interpret(source,plan=None):
    return interpret_construction_request(source,lambda *_:{
        'schema_version':'cad.construction-interpretation.v1',
        'is_construction_request':True,'confidence':.99,'evidence_text':[source],
        'plan':deepcopy(GOOD['plan'] if plan is None else plan)},force_structured_model=True)


def test_historical_horn_draft_is_not_promoted_by_phrase_coverage():
    assert geometry_evidence_hash(execute_construction_plan(ROW['plan'])['geometries'])==ROW['geometry_evidence_sha256']
    result=interpret(ROW['source'],ROW['plan'])
    assert result['status']=='invalid'
    assert result['construction_error']['details']['check']=='default_heart_whole_profile'


def test_valid_profile_gains_source_proof_without_save_rewriting_geometry(tmp_path):
    result=interpret(ROW['source'])
    assert result['status']=='ready',result.get('construction_error')
    assert result['acceptance_summary']['status']=='passed'
    measured_hash=geometry_evidence_hash(result['trial_result']['geometries'])
    proof=result['source_acceptance']['semantic_source_acceptance']
    assert proof['coverage']=='complete'
    links={x['source_text']:x for x in proof['semantic_evidence']}
    assert links['整体平滑']['measured_check']=='heart.sampled_sharp_turn_screen'
    assert links['整体平滑']['proves_analytic_c1'] is False
    assert links['闭合外轮廓']['measured_check']=='heart.simple_closed_outline'
    store=CreativeProjectStore(tmp_path/'projects.json')
    saved=commit_construction_interpretation(ROW['source'],result,store=store)
    variant=CreativeProjectStore(tmp_path/'projects.json').get(saved['project_id'])['variants'][-1]
    assert candidate_is_accepted(variant)
    assert geometry_evidence_hash(variant['geometries'])==measured_hash


@pytest.mark.parametrize('phrase',['整体平滑','整体光滑','平滑','smooth'])
@pytest.mark.parametrize('boundary',['闭合外轮廓','闭合轮廓','外轮廓'])
def test_complete_phrases_use_existing_measurements(phrase,boundary):
    source=ROW['source'].replace('整体平滑',phrase).replace('闭合外轮廓',boundary)
    result=interpret(source)
    assert result['acceptance_summary']['status']=='passed',result.get('source_acceptance')


@pytest.mark.parametrize('extra',[
    '，整体向右平移1米','，外轮廓向外偏置10毫米','，再画一个圆',
    '，旋转30度','，添加尺寸标注','，面积等于5平方米',
])
def test_outer_and_whole_words_do_not_hide_additional_requirements(extra):
    result=interpret(ROW['source']+extra)
    assert result.get('acceptance_summary',{}).get('status')!='passed'


@pytest.mark.parametrize('field,value',[
    ('maximum_sample_turn_degrees',None),('maximum_sample_turn_degrees',100),
    ('left_right_symmetry_error_mm',None),('left_right_symmetry_error_mm',10),
])
def test_source_phrase_cannot_be_consumed_without_its_passing_measurement(field,value):
    geometries=interpret(ROW['source'])['trial_result']['geometries']
    measured=verify_semantic_requirements(ROW['source'],geometries)
    assert verify_measured_semantic_coverage(ROW['source'],measured,geometries)['coverage']=='complete'
    measured['checks'][0]['measurements'][field]=value
    report=verify_measured_semantic_coverage(ROW['source'],measured,geometries)
    assert report.get('coverage')!='complete'
