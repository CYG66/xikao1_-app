from copy import deepcopy

import pytest

from app import cad_constraint_solver as solver
from app.cad_construction import execute_construction_plan, ConstructionPlanError


def circle_plan():
    return {'units': 'mm', 'steps': [
        {'op': 'add_circle', 'step_id': name, 'output_ref': name,
         'center': {'x': x, 'y': y}, 'radius': radius,
         'semantic': {'label': name, 'object_type': 'drawing_part'}}
        for name, x, y, radius in [('a', 0, 0, 100), ('b', 5000, 0, 200), ('c', 8000, 8000, 300)]
    ], 'constraints': [
        {'kind': 'center_distance', 'constraint_id': 'ca', 'target_ref': 'c', 'reference_ref': 'a', 'distance': 3000},
        {'kind': 'center_distance', 'constraint_id': 'cb', 'target_ref': 'c', 'reference_ref': 'b', 'distance': 4000},
    ]}


@pytest.fixture(autouse=True)
def default_routing(monkeypatch):
    monkeypatch.delenv('XLINE_CONSTRAINT_BACKEND_AUTO', raising=False)


def test_default_joint_solve_preserves_fixed_centres_and_inputs():
    if not solver.available_constraint_backends()['solvespace']['available']:
        pytest.skip('SolveSpace is not installed')
    plan = circle_plan(); before = deepcopy(plan)
    result = execute_construction_plan(plan)
    report = result['constraint_solve']
    assert plan == before
    assert report['requested_backend'] == 'auto'
    assert report['backend'] == 'solvespace' and report['verified']
    assert report['selection_reason'] == 'validated_circle_centres'
    assert all(c['solve_mode'] == 'joint_center_graph' for c in report['native_result']['constraints'])
    assert [[g['center'][axis] for axis in ('x', 'y', 'z')] for g in result['geometries'][:2]] == [[0, 0, 0], [5000, 0, 0]]


@pytest.mark.parametrize('mode', ['mixed', 'noncircle', 'empty'])
def test_unvalidated_batches_keep_existing_builtin_path(mode):
    plan = circle_plan(); plan['constraints'] = plan['constraints'][:1]
    if mode == 'mixed':
        plan['constraints'].append({'kind': 'equal_radius', 'constraint_id': 'radius', 'target_ref': 'c', 'reference_ref': 'b'})
    elif mode == 'noncircle':
        plan['steps'][2] = {'op': 'add_rectangle', 'step_id': 'c', 'output_ref': 'c',
                            'origin': {'x': 8000, 'y': 8000}, 'width': 100, 'height': 200,
                            'semantic': {'label': 'c', 'object_type': 'drawing_part'}}
    else:
        plan['constraints'] = []
    report = execute_construction_plan(plan)['constraint_solve']
    assert report['backend'] == 'builtin' and report['native_result'] is None


def test_builtin_deployment_override_is_respected(monkeypatch):
    monkeypatch.setenv('XLINE_CONSTRAINT_BACKEND_AUTO', 'builtin')
    plan = circle_plan(); plan['constraints'] = plan['constraints'][:1]
    report = execute_construction_plan(plan)['constraint_solve']
    assert report['backend'] == 'builtin' and report['selection_reason'] == 'deployment_override'


def test_missing_native_is_reported_and_explicit_request_still_rejected(monkeypatch):
    capabilities = solver.available_constraint_backends()
    capabilities['solvespace']['available'] = False
    monkeypatch.setattr(solver, 'available_constraint_backends', lambda: capabilities)
    plan = circle_plan(); plan['constraints'] = plan['constraints'][:1]
    report = execute_construction_plan(plan)['constraint_solve']
    assert report['backend'] == 'builtin' and report['selection_reason'] == 'solvespace_unavailable'
    plan['constraint_backend'] = 'solvespace'
    with pytest.raises(ConstructionPlanError) as error:
        execute_construction_plan(plan)
    assert error.value.code == 'constraint_backend_unavailable'


def test_native_failure_does_not_silently_retry_builtin(monkeypatch):
    capabilities = solver.available_constraint_backends()
    capabilities['solvespace']['available'] = True
    monkeypatch.setattr(solver, 'available_constraint_backends', lambda: capabilities)
    def fail(*args, **kwargs):
        raise solver.ConstraintSolveError('constraint_backend_failed', 'native test failure')
    monkeypatch.setattr(solver, '_run_native_solver', fail)
    with pytest.raises(ConstructionPlanError) as error:
        execute_construction_plan(circle_plan())
    assert error.value.code == 'constraint_backend_failed'
