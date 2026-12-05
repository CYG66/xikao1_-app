from copy import deepcopy
from unittest.mock import patch
import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract
from app.cad_edit_gate import build_cad_edit_preflight
from tests.test_mirror_offset_array_constraint import _rectangle, _asymmetric_rect
from tests.test_shared_offset_execution import bounds


@pytest.mark.parametrize('scope', ['instance','geometry'])
@pytest.mark.parametrize('keep', [True,False])
def test_explicit_axis_preserves_full_reflection_and_identity(scope,keep):
    source = _rectangle(1,0,0) + [{'id':99,'type':'circle','template_instance':2,
                                 'center':{'x':9000,'y':0},'radius':100}]
    before = deepcopy(source)
    target = {'instance':1} if scope=='instance' else {'geometry_ids':[g['id'] for g in source[:-1]]}
    edit = {'operation':'mirror','mirror_axis':'vertical','mirror_coordinate_mm':3000,
            'keep_source':keep,**target}
    result,error = edit_candidate_geometries(source,edit)
    assert error is None
    assert source == before
    old_ids = {g['id'] for g in source}
    mirrored = [g for g in result if g['id'] not in old_ids] if keep else result[:-1]
    assert bounds(mirrored) == (4000,0,6000,1000)
    assert len(mirrored) == 4 and len({g['id'] for g in result}) == len(result)
    if keep:
        assert result[:len(source)] == source
    else:
        assert {g['id'] for g in result} == old_ids
    assert result[-1] == source[-1] if not keep else result[len(source)-1] == source[-1]
    assert build_cad_edit_preflight(source,result,build_cad_edit_contract(edit))['ready']


@pytest.mark.parametrize('scope', ['instance','geometry'])
@pytest.mark.parametrize('coordinate', [None,1000])
def test_symmetric_copy_does_not_invent_translation(scope,coordinate):
    source = _rectangle(1,0,0)
    before = deepcopy(source)
    edit = {'operation':'mirror','mirror_axis':'vertical','keep_source':True,
            'mirror_coordinate_mm':coordinate}
    edit.update({'instance':1} if scope=='instance' else {'geometry_ids':[g['id'] for g in source]})
    result,error = edit_candidate_geometries(source,edit)
    assert result is None and '重合' in error
    assert source == before and 'created_geometry_ids' not in edit and 'new_instance' not in edit


def test_partial_overlap_keeps_complete_new_instance():
    from shapely.geometry import LineString
    from shapely.ops import polygonize
    source = _asymmetric_rect(1,0,0)
    edit = {'operation':'mirror','instance':1,'mirror_axis':'vertical','keep_source':True}
    result,error = edit_candidate_geometries(source,edit)
    assert error is None
    created = [g for g in result if g['template_instance'] == 2]
    polygons = list(polygonize([LineString([(g['start']['x'],g['start']['y']),
                                         (g['end']['x'],g['end']['y'])]) for g in created]))
    assert len(created) == 6 and len(polygons) == 1
    assert polygons[0].area == 3_000_000


@pytest.mark.parametrize('coordinate', [float('nan'),float('inf'),'wrong'])
def test_invalid_axis_coordinate_rejected(coordinate):
    source = _rectangle(1,0,0)
    result,error = edit_candidate_geometries(source,{'operation':'mirror','instance':1,
        'mirror_axis':'vertical','mirror_coordinate_mm':coordinate,'keep_source':True})
    assert result is None and error


@pytest.mark.parametrize('keep', [True,False])
def test_service_mirror_persists_and_reload_preserves_parent(tmp_path,keep):
    import app.agent_service as module
    from app.agent_service import RobotAgentService
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    store = CreativeProjectStore(tmp_path/'projects.json')
    text = '画一个矩形，左下角(0,0)，宽2米高1米，坐标单位米'
    initial = interpret_construction_request(text)
    committed = commit_construction_interpretation(text,initial,store=store)
    project,parent = committed['project'],committed['recommended_variant']
    store.begin_design_iteration(project['id'],parent['id'])
    service = RobotAgentService(restore_pending_actions=False)
    route = {'name':'drawing_design','tool_family':'cad','operation':'modify',
        'edit_domain':'candidate_variant','decision_source':'incremental_cad_edit',
        'selected_project_id':project['id'],'selected_variant_id':parent['id'],
        'resolved_edit':{'operation':'mirror','geometry_ids':[g['id'] for g in parent['geometries']],
                         'mirror_axis':'vertical','mirror_coordinate_mm':3000,'keep_source':keep}}
    with patch.object(module,'get_creative_project_store',return_value=store):
        result = service._apply_incremental_candidate_edit('将选中图形关于x=3米镜像',route)
    assert result['ok'], result
    variants = CreativeProjectStore(store.path).get(project['id'])['variants']
    assert len(variants) == 2 and variants[0]['geometries'] == parent['geometries']
    assert candidate_is_accepted(variants[-1])
    gs = variants[-1]['geometries']
    assert len(gs) == (2 if keep else 1)
    assert bounds(gs[-1:]) == (4000,0,6000,1000)
