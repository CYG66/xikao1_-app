"""Resolve model-only representation claims through complete source evidence."""
from copy import deepcopy


def reconcile_model_endpoint_constraints(payload, source):
    """Replace unsupported closed-object endpoints only with full source proof."""
    from .cad_construction_interpreter import _trial_plan_without_assertions
    from .cad_source_acceptance import verify_scoped_primitives
    from .cad_structure_contract import StructureContractError
    plan=payload.get('plan') or {}
    candidates=[c for c in plan.get('constraints',[]) if c.get('kind')=='endpoint_coincident']
    if not candidates:return payload,[]
    probe=deepcopy(plan)
    probe['constraints']=[c for c in plan.get('constraints',[]) if c not in candidates]
    trial=_trial_plan_without_assertions(probe)
    if not trial:return payload,[]
    try:proof=verify_scoped_primitives(source,trial['geometries'],trial.get('logical_objects'))
    except StructureContractError:return payload,[]
    if proof.get('coverage')!='complete':return payload,[]
    refs=trial.get('reference_table',trial['symbol_table'])
    byid={g['id']:g for g in trial['geometries']}
    removed=[];repairs=[]
    for constraint in candidates:
        groups=[refs.get(constraint.get(k),[]) for k in ('target_ref','reference_ref')]
        if any(len(g)!=1 for g in groups):continue
        ids=[g[0] for g in groups]
        if not any(byid[i].get('type')=='polyline' and byid[i].get('closed') for i in ids):continue
        matched=[c for c in proof['relation_acceptance']['checks'] if c['kind']=='endpoint_connected'
                 and c['status']=='passed' and set(c['geometry_ids'])==set(ids)]
        if not matched:continue
        removed.append(constraint)
        repairs.append({'kind':'measured_source_relation_replaces_inapplicable_endpoint_constraint',
            'constraint':deepcopy(constraint),'source_proof':proof,'geometry_unchanged':True})
    if not removed:return payload,[]
    result=deepcopy(payload)
    result['plan']['constraints']=[c for c in plan['constraints'] if c not in removed]
    return result,repairs


def reconcile_model_bounds(payload, source, *, eligible_ids=None):
    """Compatibility API: preserve its bounds-only reconciliation contract."""
    return reconcile_model_assertions(payload, source, eligible_ids=eligible_ids,
                                     kinds=('bounds_size',))


def reconcile_model_assertions(payload, source, *, eligible_ids=None,
                               kinds=('bounds_size','entity_count','area','center_distance')):
    from .cad_construction import (BoundsSizeAssertion, EntityCountAssertion, AreaAssertion,
                                   CenterDistanceAssertion, construction_geometry_bounds, construction_geometry_area)
    from .cad_construction_interpreter import _trial_plan_without_assertions
    from .cad_source_acceptance import verify_final_source_contract
    from .cad_structure_contract import StructureContractError
    raw=payload.get('plan')
    if not isinstance(raw,dict):return payload,[]
    assertions=raw.get('assertions',[])
    eligible=[a for a in assertions if a.get('kind') in kinds
              and (eligible_ids is None or a.get('assertion_id') in eligible_ids)]
    if not eligible:return payload,[]
    trial=_trial_plan_without_assertions(raw)
    if not trial:return payload,[]
    try:proof=verify_final_source_contract(source,trial['geometries'],trial.get('logical_objects'))
    except StructureContractError:return payload,[]
    if proof.get('status')!='passed' or proof.get('coverage')!='complete':return payload,[]
    ids={g['id'] for g in trial['geometries']}
    if not ids:return payload,[]
    refs=trial.get('reference_table',trial['symbol_table'])
    bounds=construction_geometry_bounds(trial['geometries'])
    actual=[bounds['max_x']-bounds['min_x'],bounds['max_y']-bounds['min_y']]
    scale=1000 if raw.get('units','m')=='m' else 1
    removed=[];changes=[]
    for assertion in eligible:
        count=assertion.get('kind')=='entity_count'
        area=assertion.get('kind')=='area'
        distance=assertion.get('kind')=='center_distance'
        a=({'bounds_size':BoundsSizeAssertion,'entity_count':EntityCountAssertion,
            'area':AreaAssertion,'center_distance':CenterDistanceAssertion}[assertion['kind']]).model_validate(assertion)
        selected=ids if a.target_ref is None else set(refs.get(a.target_ref,[]))
        reference=set(refs.get(a.reference_ref,[])) if distance else set()
        if (selected|reference)!=ids or not selected or distance and not reference:continue
        expected=a.equals if count else a.area if area else a.distance if distance else [a.width*scale,a.height*scale]
        if distance:
            centers=[]
            for group in (selected,reference):
                box=construction_geometry_bounds([g for g in trial['geometries'] if g['id'] in group])
                centers.append([(box['min_'+axis]+box['max_'+axis])/(2*scale) for axis in ('x','y')])
            import math
            actual_distance=math.dist(*centers)
            if abs(actual_distance-expected)<=a.tolerance:continue
        elif count:
            if len(selected)==expected:continue
        elif area:
            actual_area=construction_geometry_area(trial['geometries'])/(scale*scale)
            if abs(actual_area-expected)<=a.tolerance:continue
        elif max(abs(x-y) for x,y in zip(actual,expected))<=a.tolerance*scale:continue
        removed.append(assertion)
        changes.append({'kind':'complete_source_proof_replaces_model_center_distance' if distance else 'complete_source_proof_replaces_model_entity_count' if count else
                        'complete_source_proof_replaces_model_area' if area else 'complete_source_proof_replaces_model_bounds',
            'assertion':deepcopy(assertion),'source_proof':proof,
            **({'actual_center_distance':actual_distance,'model_center_distance':expected} if distance else
               {'actual_entity_count':len(selected),'model_entity_count':expected} if count else
               {'actual_area':actual_area,'model_area':expected,'area_units':str(raw.get('units','m'))+'^2'} if area else
               {'actual_bounds_mm':actual,'model_bounds_mm':expected}),
            'geometry_ids':sorted(ids),'geometry_unchanged':True,
            'authority':'complete_user_source_measurement'})
    if not removed:return payload,[]
    result=deepcopy(payload)
    result['plan']['assertions']=[a for a in assertions if a not in removed]
    return result,changes
