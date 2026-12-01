from copy import deepcopy
from unittest.mock import Mock, patch
import pytest
import app.agent_service as module
from app.agent_service import RobotAgentService


def parent():
    return {'id':'v','geometries':[
        {'id':i,'type':'circle','layer_id':1,'template_instance':i,
         'center':{'x':x,'y':0},'radius':500} for i,x in ((1,0),(2,6000))],
        'logical_objects':[{'object_id':f'c{i}','label':f'圆{i}','object_type':'circle',
            'geometry_refs':[i],'confirmed':True,
            'bounds':{'min_x':x-500,'max_x':x+500,'min_y':-500,'max_y':500}}
            for i,x in ((1,0),(2,6000))], 'topology':{}}


@pytest.mark.parametrize('scope',['entity','logical_object','group'])
def test_selection_binding_removes_all_weaker_target_fields(scope):
    source = parent()
    source['logical_objects'][0].update(assembly_id='one',assembly_label='one')
    selection = {'scope':scope,'geometry_ids':[1],'project_id':'p','variant_id':'v'}
    if scope=='logical_object': selection['object_id']='c1'
    edit = {'operation':'translate','dx_mm':0,'dy_mm':1000,'instance':2,'position':'right',
            'logical_object_id':'c2','logical_object_selector':{'object_type':'circle','position':'right'}}
    assert RobotAgentService._bind_incremental_selection(edit,{'drawing_selection':selection},source) is None
    assert edit['geometry_ids']==[1]
    assert edit.get('logical_object_id') in (None,'c1')
    assert 'logical_object_selector' not in edit and 'position' not in edit
    assert edit['target_resolution']['reason']=='canvas_selection'
    assert edit['target_resolution']['superseded_text_target']['logical_object_id']=='c2'


def test_invalid_selection_leaves_command_untouched():
    edit = {'operation':'translate','dx_mm':0,'dy_mm':1000,
            'logical_object_selector':{'object_type':'circle','position':'right'}}
    before = deepcopy(edit)
    error = RobotAgentService._bind_incremental_selection(edit,
        {'drawing_selection':{'scope':'entity','geometry_ids':[999]}},parent())
    assert error and edit==before


@pytest.mark.parametrize('field,value',[('variant_id','other'),('project_id','other')])
def test_selection_context_mismatch_is_atomic(field,value):
    edit={'operation':'translate','instance':2,'dx_mm':0,'dy_mm':1000}
    before=deepcopy(edit)
    selection={'scope':'entity','geometry_ids':[1],'project_id':'p','variant_id':'v',field:value}
    error=RobotAgentService._bind_incremental_selection(edit,
        {'selected_project_id':'p','drawing_selection':selection},parent())
    assert error and edit==before


def test_real_store_canvas_target_remains_authoritative_after_save_reload(tmp_path):
    from app.creative_projects import CreativeProjectStore
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    store=CreativeProjectStore(tmp_path/'projects.json')
    text='画一个圆，圆心(0,0)，半径1米，坐标单位米'
    initial=interpret_construction_request(text)
    committed=commit_construction_interpretation(text,initial,store=store)
    project,base=committed['project'],committed['recommended_variant']
    store.begin_design_iteration(project['id'],base['id'])
    service=RobotAgentService(restore_pending_actions=False)
    route={'name':'drawing_design','operation':'modify','tool_family':'cad',
        'decision_source':'incremental_cad_edit','edit_domain':'candidate_variant',
        'selected_project_id':project['id'],'selected_variant_id':base['id'],
        'resolved_edit':{'operation':'duplicate','geometry_ids':[base['geometries'][0]['id']],
                         'direction':'右','distance_mm':3000,'placement':'offset'}}
    with patch.object(module,'get_creative_project_store',return_value=store):
        copied=service._apply_incremental_candidate_edit('将选中的圆向右复制3米',route)
        assert copied['ok'],copied
        project=store.get(project['id']);base=project['variants'][-1]
        left_id=min(base['geometries'],key=lambda g:g['center']['x'])['id']
        route.pop('resolved_edit')
        route['selected_variant_id']=base['id']
        route['drawing_selection']={'scope':'entity','geometry_ids':[left_id],
            'project_id':project['id'],'variant_id':base['id']}
        moved=service._apply_incremental_candidate_edit('把右侧圆向上移动1米',route)
        assert moved['ok'],moved
    reloaded=CreativeProjectStore(store.path).get(project['id'])
    assert len(reloaded['variants'])==3
    gs=reloaded['variants'][-1]['geometries']
    assert next(g for g in gs if g['id']==left_id)['center']['y']==1000
    assert next(g for g in gs if g['id']!=left_id)['center']['y']==0


@pytest.mark.parametrize('selected,expected', [(1,1),(2,2),(None,2)])
def test_service_text_selector_cannot_rebind_valid_canvas_before_save(selected,expected):
    service = RobotAgentService(restore_pending_actions=False)
    source = parent()
    project = {'id':'p','status':'designing','variants':[source],'design_base_variant_id':'v'}
    route = {'name':'drawing_design','operation':'modify','tool_family':'cad',
        'decision_source':'incremental_cad_edit','edit_domain':'candidate_variant',
        'selected_project_id':'p','selected_variant_id':'v'}
    if selected:
        route['drawing_selection']={'scope':'entity','geometry_ids':[selected],'project_id':'p','variant_id':'v'}
    store = Mock()
    store.get.return_value = project
    with patch.object(module,'get_creative_project_store',return_value=store), \
         patch.object(service,'_activate_preview_variant_for_edit',return_value=(project,source,None)), \
         patch.object(service,'_remember_active_cad_target'), \
         patch.object(service,'_persist_candidate_edit',return_value={'ok':False,'message':'stopped before save'}) as save:
        service._apply_incremental_candidate_edit('把右侧圆向上移动1米',route)
    save.assert_called_once()
    changed = save.call_args.args[2]
    assert changed[expected-1]['center']['y']==1000
    assert changed[2-expected]['center']['y']==0
    assert save.call_args.kwargs['cad_edit_contract']['target']['geometry_ids']==[expected]


def test_canvas_logical_target_still_requires_shared_boundary_permission():
    service = RobotAgentService(restore_pending_actions=False)
    source = parent()
    # Another object shares the selected geometry; canvas authority must not
    # remove the existing logical topology authorization gate.
    source['logical_objects'][1]['geometry_refs']=[1,2]
    source['topology']={'shared_geometries':[{'geometry_id':1,'object_ids':['c1','c2']}],'relations':[]}
    project={'id':'p','status':'designing','variants':[source],'design_base_variant_id':'v'}
    route={'name':'drawing_design','operation':'modify','tool_family':'cad',
        'decision_source':'incremental_cad_edit','edit_domain':'candidate_variant','selected_project_id':'p',
        'selected_variant_id':'v','drawing_selection':{'scope':'logical_object','object_id':'c1',
            'geometry_ids':[1],'project_id':'p','variant_id':'v'}}
    store=Mock();store.get.return_value=project
    with patch.object(module,'get_creative_project_store',return_value=store), \
         patch.object(service,'_activate_preview_variant_for_edit',return_value=(project,source,None)), \
         patch.object(service,'_remember_active_cad_target'), \
         patch.object(service,'_persist_candidate_edit') as save:
        result=service._apply_incremental_candidate_edit('把右侧圆向上移动1米',route)
    assert result['clarification_required'] is True
    save.assert_not_called()
