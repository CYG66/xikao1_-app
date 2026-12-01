"""Regression for the seven reproduced audit observations, not a new corpus."""
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess
import sys

import ezdxf
import pytest

from app.cad_import import parse_dxf, export_dxf
from app.drawing_store import preview_paths
from app.drawing_versions import DrawingVersionStore
from app.cad_construction_evaluation import run_construction_benchmark
from evaluations.business_oracles_v2 import retained_circle_rotation, retained_circle_rotation_v2
from evaluations.replay_recorded_hearts_v4 import collect
from tests.manual.run_user_cad_corpus import edit_checks


@pytest.mark.parametrize('damage',['radius','extra','missing','empty_selection','unknown_target','type','metadata'])
def test_translation_oracle_rejects_nontranslation_changes(damage):
    a={'id':1,'type':'circle','center':{'x':0,'y':0},'radius':100}
    before={'id':'old','geometries':[a]}
    after={'id':'new','geometries':[{**deepcopy(a),'center':{'x':6000,'y':0}}]};ids=[1]
    if damage=='radius':after['geometries'][0]['radius']=999
    elif damage=='extra':after['geometries'].append({**deepcopy(a),'id':2})
    elif damage=='missing':after['geometries']=[]
    elif damage=='empty_selection':ids=[]
    elif damage=='unknown_target':ids=[2]
    elif damage=='type':after['geometries'][0]['type']='arc'
    else:after['geometries'][0]['role']='reference'
    assert not all(c['passed'] for c in edit_checks('B2',before,after,ids))


@pytest.mark.parametrize('trial',[None,{},'malformed'])
def test_benchmark_missing_trial_is_failure_and_next_case_runs(trial):
    corpus={'version':'audit','cases':[{'id':n,'command':n,'expected':{'status':'ready'}} for n in ['bad','good']]}
    def runner(_,command):
        if command=='bad':return {'status':'ready','plan':{},'trial_result':trial}
        return {'status':'ready','plan':{},'trial_result':{'feasibility':{'ok':True},'geometries':[],'logical_objects':[]}}
    report=run_construction_benchmark(['test'],runner,corpus)
    assert [r['passed'] for r in report['results']]==[False,True]


def test_retired_scaffold_never_invents_historical_passes(tmp_path):
    script=Path(__file__).parent/'manual/report_cad_corpus_status.py'
    corpus=tmp_path/'corpus.md';corpus.write_text('\n'.join('| '+n+' | example |' for n in ['C16','C10','B4','D1','D3']),encoding='utf-8')
    output=tmp_path/'status.json'
    subprocess.run([sys.executable,str(script),'--corpus',str(corpus),'--output',str(output)],cwd=tmp_path,check=True,capture_output=True)
    report=json.loads(output.read_text(encoding='utf-8'))
    rows=[r for group in report['groups'].values() for r in group]
    assert len(rows)==5 and all(r['status']=='not_run' and r['evidence'] is None for r in rows)
    assert 'Deprecated' in report['scope']


def noop():
    before={'id':'p','variants':[{'id':'v','acceptance_summary':{'status':'passed'},'geometries':[
        {'id':1,'type':'circle','radius':100,'center':{'x':0,'y':0}}]}]}
    response={'ok':True,'cad_edit_outcome':'already_satisfied','variant_saved':False,'project_id':'p','source_variant_id':'v',
              'candidate_visibility':{'status':'retained_source'},'cad_edit_contract':{'operation':'rotate','parameters':{'angle_degrees':90,'pivot':'instance_center'}}}
    return before,deepcopy(before),response


@pytest.mark.parametrize('damage',['nested_failure','review_required','infinite_radius'])
def test_current_noop_rule_rejects_original_false_passes_and_preserves_v2(damage):
    before,after,response=noop();source=before['variants'][0]
    if damage=='nested_failure':source['construction_record']={'acceptance_summary':{'status':'failed'}}
    elif damage=='review_required':source['acceptance_summary']['review_required']=True
    else:source['geometries'][0]['radius']=float('inf')
    after=deepcopy(before)
    assert retained_circle_rotation_v2(before,after,response)['passed']
    proof=retained_circle_rotation(before,after,response)
    assert proof['version']=='cad.business-oracles.v2.1' and not proof['passed']


def test_new_report_does_not_overwrite_old_business_scores(tmp_path):
    from evaluations.report_business_acceptance_v2 import report
    for name,value in [('summary.json',{'reports':[]}),('manifest.json',{}),('completed.json',{})]:
        (tmp_path/name).write_text(json.dumps(value),encoding='utf-8')
    old=tmp_path/'business-results-v2.json';old.write_text('historical evidence',encoding='utf-8')
    result=report(tmp_path)
    assert result['schema']=='cad.business-oracles.v2.1'
    assert old.read_text(encoding='utf-8')=='historical evidence'
    assert (tmp_path/'business-results-v2.1.json').is_file()


def test_replay_collector_skips_broken_records_and_keeps_later_valid_source(tmp_path):
    valid=json.dumps({'step':3,'response':json.dumps({'plan':{'steps':[]}})})
    (tmp_path/'request-3.json').write_text(json.dumps({'message':'actual user source'}),encoding='utf-8')
    (tmp_path/'model-responses.jsonl').write_text('{bad json}\n'+json.dumps({'step':2})+'\n'+valid,encoding='utf-8')
    records,skipped=collect(tmp_path)
    assert len(records)==1 and records[0]['source']=='actual user source'
    assert [r['response_index'] for r in skipped]==[1,2]
    assert [r['error_type'] for r in skipped]==['JSONDecodeError','FileNotFoundError']


@pytest.mark.parametrize('alias,canonical',[('printing','DRAW'),('ignored','SKIP'),('reference','AUXILIARY'),('annotation','AUXILIARY')])
def test_actual_dxf_layer_aliases_match_existing_semantic_mapping(tmp_path,alias,canonical):
    doc=ezdxf.new();doc.layers.add('PRINT_MAIN');doc.layers.add('PRINT_KEEP')
    doc.modelspace().add_line((0,0),(1000,0),dxfattribs={'layer':'PRINT_MAIN'})
    doc.modelspace().add_line((0,1000),(1000,1000),dxfattribs={'layer':'PRINT_KEEP'})
    path=tmp_path/'input.dxf';doc.saveas(path)
    a,_=parse_dxf(path,layer_roles={'PRINT_MAIN':alias})
    b,_=parse_dxf(path,layer_roles={'PRINT_MAIN':canonical})
    assert a==b
    if alias=='ignored':assert len(a['lines'])==len(preview_paths(a))==1


@pytest.mark.parametrize('bulge',[.5,-.5,1,-1])
@pytest.mark.parametrize('unit',['mm','cm'])
def test_hatch_arc_is_preserved_through_save_export_and_reload(tmp_path,bulge,unit):
    doc=ezdxf.new();doc.layers.add('PRINT_MAIN')
    hatch=doc.modelspace().add_hatch(dxfattribs={'layer':'PRINT_MAIN'})
    hatch.paths.add_polyline_path([(0,0,bulge),(2000,0,0),(0,2000,0)],is_closed=True)
    path=tmp_path/'hatch.dxf';doc.saveas(path)
    reference,_=parse_dxf(path,unit)
    assert not preview_paths(reference) and all(g['role']=='reference' for g in reference['lines'])
    payload,_=parse_dxf(path,unit,layer_roles={'PRINT_MAIN':'DRAW'})
    assert sorted(g['type'] for g in payload['lines'])==['arc','line','line']
    arc=next(g for g in payload['lines'] if g['type']=='arc');scale=10 if unit=='cm' else 1
    assert arc['radius']==pytest.approx(2000*scale*(1+bulge**2)/(4*abs(bulge)),abs=.001)
    sweep=(arc['end_angle']-arc['start_angle'])%360
    angle=math.radians(arc['start_angle']+sweep/2)
    midpoint=[arc['center']['x']+arc['radius']*math.cos(angle),arc['center']['y']+arc['radius']*math.sin(angle)]
    assert midpoint==pytest.approx([1000*scale,-1000*bulge*scale],abs=.002)
    store=DrawingVersionStore(tmp_path/'versions.json')
    saved=store.save(tmp_path/'drawings','hatch.json',payload,'cad_import')
    reloaded=json.loads((tmp_path/'drawings'/saved['file_name']).read_text(encoding='utf-8'))
    assert reloaded['lines']==payload['lines']
    data,warnings=export_dxf(reloaded);assert not warnings
    exported=tmp_path/'roundtrip.dxf';exported.write_bytes(data)
    roundtrip,_=parse_dxf(exported)
    result=next(g for g in roundtrip['lines'] if g['type']=='arc')
    assert result['radius']==pytest.approx(arc['radius'],abs=.001)
    assert result['center']==pytest.approx(arc['center'],abs=.001)
