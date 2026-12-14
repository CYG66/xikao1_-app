"""Internal millimetre precision budget shared by construction and measurement."""
ACCEPTANCE_MM = 0.5
ARC_ANGLE_TOLERANCE_DEG = 0.001
SAMPLING_MM = 0.2  # leaves room for two independently sampled representations
# Existing sampled-boundary sharp-turn screen; not an analytic C1 tolerance.
SAMPLED_SHARP_TURN_LIMIT_DEG = 60
# Internal execution ceiling, below the existing 4096-vertex polyline schema.
# More points never substitute for sampling accuracy or source acceptance.
COMPOSITE_POINT_BUDGET = 1000
# Native curves retain their exact representation; preview has at most 4096
# intervals plus a terminal point, rather than changing the composite budget.
PREVIEW_POINT_BUDGET = 4097


def bounded_sampling(plan):
    from copy import deepcopy
    if not isinstance(plan, dict):return plan
    result=deepcopy(plan)
    limit=SAMPLING_MM/(1000 if result.get('units','m')=='m' else 1)
    for step in result.get('steps',[]):
        if not isinstance(step,dict) or step.get('op') not in {'add_composite_path','add_rotational_path','add_parametric_curve'}:continue
        raw=step.get('max_sampling_error')
        if raw is None:step['max_sampling_error']=limit
        elif isinstance(raw,(int,float)) and not isinstance(raw,bool) and raw>limit:step['max_sampling_error']=limit
    return result
