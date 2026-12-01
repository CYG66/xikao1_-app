from copy import deepcopy
from unittest.mock import patch
import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract
from app.cad_edit_gate import build_cad_edit_preflight
from tests.test_mirror_offset_array_constraint import _rectangle


def bounds(gs):
    pts = [p for g in gs for p in ([g['start'],g['end']] if g['type']=='line' else g['vertices'])]
    return min(p['x'] for p in pts), min(p['y'] for p in pts), max(p['x'] for p in pts), max(p['y'] for p in pts)


@pytest.mark.parametrize('side,expected', [('inside',(200,200,1800,800)),('outside',(-200,-200,2200,1200))])
@pytest.mark.parametrize('representation', ['lines','polyline'])
def test_same_offset_for_instance_and_geometry_targets(side,expected,representation):
    source = _rectangle(1,0,0)
    if representation == 'polyline':
        source = [{'id':1,'type':'polyline','closed':True,'template_instance':1,
                   'vertices':[g['start'] for g in source]}]
    source += [{'id':100,'type':'circle','template_instance':2,'center':{'x':8000,'y':0},'radius':500}]
    before = deepcopy(source)
    for scope in ('instance','geometry'):
        edit = {'operation':'offset','offset_side':side,'distance_mm':200}
        edit.update({'instance':1} if scope=='instance' else {'geometry_ids':[g['id'] for g in source[:-1]]})
        result,error = edit_candidate_geometries(source,edit)
        assert error is None, error
        created = [g for g in result if g['id'] in edit['created_geometry_ids']]
        assert bounds(created) == pytest.approx(expected)
        assert result[:len(source)] == source == before
        assert len({g['id'] for g in result}) == len(result)
        assert build_cad_edit_preflight(source,result,build_cad_edit_contract(edit))['ready']


@pytest.mark.parametrize('distance', [0,-1,float('nan'),float('inf'),600])
def test_invalid_or_collapsed_offset_rejected_without_mutation(distance):
    source = _rectangle(1,0,0)
    before = deepcopy(source)
    for target in ({'instance':1},{'geometry_ids':[g['id'] for g in source]}):
        edit = {'operation':'offset','offset_side':'inside','distance_mm':distance,**target}
        result,error = edit_candidate_geometries(source,edit)
        assert result is None and error
        assert source == before
        assert 'new_instance' not in edit and 'created_geometry_ids' not in edit


def test_offset_geometry_exception_has_no_partial_result():
    from shapely.errors import GEOSException
    source = _rectangle(1,0,0)
    before = deepcopy(source)
    with patch('app.cad_selected_operations.offset_geometries', side_effect=GEOSException('injected')):
        for target in ({'instance':1},{'geometry_ids':[g['id'] for g in source]}):
            edit = {'operation':'offset','offset_side':'outside','distance_mm':200,**target}
            result,error = edit_candidate_geometries(source,edit)
            assert result is None and error
            assert source == before and 'created_geometry_ids' not in edit


def test_real_edit_service_saves_offset_and_reload(tmp_path):
    import app.agent_service as module
    from app.agent_service import RobotAgentService
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    store = CreativeProjectStore(tmp_path/'projects.json')
    text = '画一个矩形，左下角(0,0)，宽2米高1米，坐标单位米'
    initial = interpret_construction_request(text)
    assert initial['status'] == 'ready', initial
    committed = commit_construction_interpretation(text,initial,store=store)
    project,parent = committed['project'],committed['recommended_variant']
    store.begin_design_iteration(project['id'],parent['id'])
    service = RobotAgentService(restore_pending_actions=False)
    route = {'name':'drawing_design','tool_family':'cad','operation':'modify',
        'edit_domain':'candidate_variant','decision_source':'incremental_cad_edit',
        'selected_project_id':project['id'],'selected_variant_id':parent['id'],
        'resolved_edit': {'operation':'offset','geometry_ids':[g['id'] for g in parent['geometries']],
                          'offset_side':'outside','distance_mm':200}}
    with patch.object(module,'get_creative_project_store',return_value=store):
        result = service._apply_incremental_candidate_edit('将选中的图形向外偏移200毫米',route)
    assert result['ok'], result
    reloaded = CreativeProjectStore(store.path).get(project['id'])
    assert len(reloaded['variants']) == 2, {k:result.get(k) for k in ('message','pending_action','cad_preflight','clarification')}
    variant = reloaded['variants'][-1]
    assert candidate_is_accepted(variant)
    old_ids = {g['id'] for g in parent['geometries']}
    assert bounds([g for g in variant['geometries'] if g['id'] not in old_ids]) == pytest.approx((-200,-200,2200,1200))
