from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

import app.cad_construction_interpreter as interpreter
from app.cad_validation_evidence import construction_evidence_scope,current_construction_evidence


def plan():
    return {'units':'m','steps':[{'op':'add_line','step_id':'line','output_ref':'line',
        'semantic':{'label':'line'},'start':{'x':0,'y':0},'end':{'x':1,'y':0}}]}


def test_trial_reuses_full_input_without_mutating_source_or_leaking_results():
    source=plan();before=deepcopy(source)
    @construction_evidence_scope
    def run():
        first=interpreter._trial_plan_without_assertions(source)
        first['geometries'][0]['id']=-1
        second=interpreter._trial_plan_without_assertions(source)
        assert second['geometries'][0]['id']!=-1
        changed=deepcopy(source);changed['steps'][0]['end']['x']=2
        third=interpreter._trial_plan_without_assertions(changed)
        assert third['geometries'][0]['end']['x']==2000
    with patch.object(interpreter,'_execute_diagnostic_trial',wraps=interpreter._execute_diagnostic_trial) as execute:
        run();assert execute.call_count==2
        run();assert execute.call_count==4  # No cross-request reuse.
    assert source==before
    assert current_construction_evidence() is None


def test_failed_diagnostic_trials_are_not_cached():
    @construction_evidence_scope
    def run():
        assert interpreter._trial_plan_without_assertions(plan()) is None
        assert interpreter._trial_plan_without_assertions(plan()) is None
    with patch.object(interpreter,'_execute_diagnostic_trial',side_effect=ValueError('failed')) as execute:
        run();assert execute.call_count==2
    assert current_construction_evidence() is None


def test_arch_interpretation_reuses_diagnostics_but_still_executes_final_plan():
    rows=json.loads((Path(__file__).parent/'fixtures/recorded_outline_delivery.json').read_text(encoding='utf-8'))
    row=next(row for row in rows if row['case']=='C3')
    payload={'schema_version':'cad.construction-interpretation.v1','is_construction_request':True,
        'confidence':.99,'evidence_text':[row['original']],'plan':deepcopy(row['plan'])}
    before=deepcopy(payload)
    with patch.object(interpreter,'_execute_diagnostic_trial',wraps=interpreter._execute_diagnostic_trial) as diagnostic, \
         patch.object(interpreter,'execute_construction_plan',wraps=interpreter.execute_construction_plan) as execute:
        result=interpreter.interpret_construction_request(row['source'],lambda *_:deepcopy(payload),force_structured_model=True)
    assert result['acceptance_summary']['status']=='passed'
    assert diagnostic.call_count==1
    assert execute.call_count>diagnostic.call_count
    assert payload==before
    assert current_construction_evidence() is None
