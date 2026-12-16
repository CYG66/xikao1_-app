"""Bounded CAD recovery evidence; no implicit background jobs."""
from copy import deepcopy
import hashlib
import json


def measured_repair_checks(result):
    """Read verifier observations, never model confidence or plan assertions.

    Check IDs belong to the source requirement, not sampled vertices or a
    particular curve representation. Absence is unverified, never a pass.
    """
    error=result.get('construction_error') or result.get('error') or {}
    containers=[error.get('details') or {}]
    semantic=(result.get('source_acceptance') or {}).get('semantic_acceptance') or {}
    containers.extend(semantic.get('checks') or [])
    checks={}
    for container in containers:
        for check in container.get('requirement_checks') or []:
            if (isinstance(check,dict) and check.get('authority')=='backend_measured_geometry'
                    and isinstance(check.get('check_id'),str)
                    and check.get('status') in {'passed','failed'}):
                checks[check['check_id']]=check['status']
    return checks


def repair_preservation_state(attempts):
    """Track measured requirements across this bounded request only.

    This adds no new geometric acceptance rule and locks no old coordinates.
    Every proposed plan still goes through the existing full source verifier.
    """
    previously_passed=set()
    previously_measured=set()
    for attempt in attempts[:-1]:
        observations=measured_repair_checks(attempt)
        previously_measured.update(observations)
        previously_passed.update(k for k,v in observations.items() if v=='passed')
    current=measured_repair_checks(attempts[-1]) if attempts else {}
    passed={k for k,v in current.items() if v=='passed'}
    failed={k for k,v in current.items() if v=='failed'}
    return {'schema':'cad.repair-preservation.v1',
        'measured_current':current,
        'preserve_requirements':sorted(previously_passed|passed),
        'regressed_requirements':sorted(previously_passed&failed),
        'unverified_requirements':sorted(previously_measured-set(current)),
        'newly_satisfied_requirements':sorted(passed-previously_passed),
        'failed_requirements':sorted(failed),
        'geometry_coordinates_locked':False,
        'full_source_reverification_required':True}


def finalize_recovery(source,attempts,result,max_repairs=2):
    """Compare the actual selected result against all measured source checks."""
    record=recovery_record(source,attempts,max_repairs=max_repairs)
    result['recovery']=record
    if result.get('status')!='ready':return
    # Alternative trials are not counted as additional repair requests.
    history=attempts if result.get('alternative_selection') else attempts[:-1]
    if not history:return
    final=repair_preservation_state([*history,result])
    if not (final['measured_current'] or final['unverified_requirements']):return
    record['final_reverification']=final
    unresolved=final['failed_requirements']+final['unverified_requirements']
    if not unresolved:return
    summary=result.setdefault('acceptance_summary',{})
    summary.update(status='review_required',review_required=True,requirement_coverage='unknown',
                   unresolved_repair_checks=unresolved)


def recovery_category(result):
    details=(result.get('construction_error') or {}).get('details') or {}
    if details.get('reason')=='unverified_geometry' and details.get('inventory_scope')=='partial':
        return 'requirements_unverified'
    code=str((result.get('construction_error') or {}).get('code') or (result.get('error') or {}).get('code') or '')
    if result.get('clarification') or result.get('status')=='clarification_required':return 'requirements_missing'
    if any(t in code for t in ('budget','too_dense','sampling')):return 'sampling_budget'
    if code=='constraint_residual_exceeded':return 'constraint_unsatisfied'
    if any(t in code for t in ('constraint','continuity','intersect')):return 'constraint_conflict'
    if any(t in code for t in ('timeout','network','transport','provider','connection')):return 'network_failure'
    if code=='persistence_failed':return 'persistence_failure'
    return 'model_plan_invalid'


def should_repair(result):
    return (result.get('status')=='invalid' and bool(result.get('provider_attempted'))
            and recovery_category(result) in {'model_plan_invalid','constraint_conflict','constraint_unsatisfied','sampling_budget'})


def bounded_repair_available(attempts, max_repairs=2):
    """Permit a second repair only when the first repair made real progress.

    A compound plan can expose failures sequentially: repairing component A may
    allow independent acceptance to reach component B.  Repeating the same
    failure or returning the same plan is model oscillation, not progress.
    """
    repairs=max(0,len(attempts)-1)
    if repairs>=max_repairs:
        return False
    if len(attempts)<2:
        return True
    previous,current=attempts[-2],attempts[-1]
    current_error=current.get('construction_error') or current.get('error') or {}
    # A repaired plan that still misses the confidence gate has supplied no
    # new geometric failure to act on.  Retrying it would only ask the model
    # to inflate a score, which is explicitly forbidden.
    if str(current_error.get('code') or '') in {'low_confidence','confidence_only_repair'}:
        return False
    def signature(result):
        error=result.get('construction_error') or result.get('error') or {}
        return (recovery_category(result),str(error.get('code') or ''),
                str(error.get('message') or ''),
                json.dumps(error.get('details'),sort_keys=True,ensure_ascii=False,default=str))
    before=previous.get('plan') or previous.get('rejected_plan')
    after=current.get('plan') or current.get('rejected_plan')
    # When comparable independent measurements exist, a different first error
    # alone is not progress. A mixed repair may fix one requirement and lose
    # another; permit the remaining bounded attempt with both in its feedback.
    old_checks=measured_repair_checks(previous)
    new_checks=measured_repair_checks(current)
    if old_checks and new_checks and set(old_checks)==set(new_checks):
        improved=any(old_checks[k]=='failed' and new_checks[k]=='passed' for k in old_checks)
        return before!=after and improved
    return signature(previous)!=signature(current) and before!=after


def confidence_only_repair(before,after):
    """A confidence number alone is not a plan correction or new user evidence."""
    return (before.get('diagnostic_trial_passed') is True
            and (before.get('error') or {}).get('code')=='low_confidence'
            and after.get('status')=='ready'
            and bool(before.get('rejected_plan'))
            and before['rejected_plan']==after.get('plan'))


def recovery_record(source,attempts,max_repairs=1):
    records=[]
    for index,result in enumerate(attempts):
        plan=deepcopy(result.get('plan') or result.get('rejected_plan'))
        records.append({'attempt':index+1,'status':result.get('status'),
            'confidence':result.get('confidence'),
            'category':None if result.get('status')=='ready' else recovery_category(result),
            'error':deepcopy(result.get('construction_error') or result.get('error')),
            'plan':plan,'plan_sha256':hashlib.sha256(json.dumps(plan,sort_keys=True,ensure_ascii=False).encode()).hexdigest()})
        preservation=repair_preservation_state(attempts[:index+1])
        if preservation['measured_current'] or preservation['preserve_requirements']:
            records[-1]['requirement_preservation']=preservation
        if result.get('local_repair_validation'):
            records[-1]['local_repair_validation']=deepcopy(result['local_repair_validation'])
        if result.get('coordinate_patch'):
            records[-1]['coordinate_patch']=deepcopy(result['coordinate_patch'])
        if index:
            before=records[index-1]['plan'] or {}
            after=plan or {}
            records[-1]['changed_plan_fields']=sorted(k for k in set(before)|set(after) if before.get(k)!=after.get(k)) if isinstance(before,dict) and isinstance(after,dict) else ['plan']
            if isinstance(before,dict) and isinstance(after,dict):
                def steps_by_ref(plan):
                    return {str(s.get('output_ref') or s.get('step_id') or i):s
                            for i,s in enumerate(plan.get('steps') or []) if isinstance(s,dict)}
                old,new=steps_by_ref(before),steps_by_ref(after)
                records[-1]['step_diff']={
                    'added_refs':sorted(set(new)-set(old)),
                    'removed_refs':sorted(set(old)-set(new)),
                    'modified_refs':sorted(k for k in set(old)&set(new) if old[k]!=new[k]),
                    'unchanged_refs':sorted(k for k in set(old)&set(new) if old[k]==new[k]),
                    'comparison':'exact_plan_steps_not_geometric_equivalence'}
    return {'schema':'cad.generation-recovery.v1','source_sha256':hashlib.sha256(source.encode('utf-8')).hexdigest(),
            'max_repairs':max_repairs,'repair_count':max(0,len(records)-1),'attempts':records,
            'background_job':None,'source_preserved':True}
