from copy import deepcopy
import math
from unittest.mock import patch
import pytest
from app.incremental_cad import edit_candidate_geometries
from app.cad_edit_contract import build_cad_edit_contract, cad_edit_contract_to_edit
from app.cad_edit_gate import build_cad_edit_preflight
from tests.test_mirror_offset_array_constraint import _rectangle
from tests.test_shared_offset_execution import bounds


def command(mode):
    return ({'operation':'array','array_mode':'rectangular','rows':2,'columns':3,
             'row_spacing_mm':2000,'column_spacing_mm':3000} if mode=='rectangular' else
            {'operation':'array','array_mode':'polar','count':4,'angle_degrees':-90})


@pytest.mark.parametrize('mode',['rectangular','polar'])
@pytest.mark.parametrize('scope',['instance','geometry'])
def test_array_geometry_identity_protected_source_and_contract_replay(mode,scope):
    source=list(reversed(_rectangle(1,0,0)))
    source += [{'id':100,'type':'circle','template_instance':8,'center':{'x':9000,'y':0},'radius':50}]
    before=deepcopy(source)
    edit={**command(mode),**({'instance':1} if scope=='instance' else {'geometry_ids':[g['id'] for g in source[:4]]})}
    result,error=edit_candidate_geometries(source,edit)
    assert error is None, error
    assert result[:len(source)]==source==before
    created=[g for g in result if g['id'] in edit['created_geometry_ids']]
    assert len(created)==(20 if mode=='rectangular' else 12)
    assert len({g['id'] for g in result})==len(result)
    for index in range(len(created)//4):
        batch=created[index*4:index*4+4]
        if scope=='instance':
            assert {g['template_instance'] for g in batch}=={9+index}
        if mode=='rectangular':
            row,col=divmod(index+1,3)
            assert bounds(batch)==(col*3000,row*2000,col*3000+2000,row*2000+1000)
        else:
            theta=math.radians(-90*(index+1))
            for original,copied in zip(sorted(source[:4],key=lambda g:g['id']),batch):
                for key in ('start','end'):
                    x,y=original[key]['x']-1000,original[key]['y']-500
                    assert copied[key]['x']==pytest.approx(1000+x*math.cos(theta)-y*math.sin(theta))
                    assert copied[key]['y']==pytest.approx(500+x*math.sin(theta)+y*math.cos(theta))
    contract=build_cad_edit_contract(edit)
    assert build_cad_edit_preflight(source,result,contract)['ready']
    replay,error=edit_candidate_geometries(source,cad_edit_contract_to_edit(contract))
    assert replay==result and error is None


@pytest.mark.parametrize('bad',[
    {'array_mode':'unknown'}, {'row_spacing_mm':float('inf')}, {'column_spacing_mm':float('nan')},
    {'rows':True}, {'columns':0}, {'rows':8,'columns':8},
    {'array_mode':'polar','count':4,'angle_degrees':float('nan')},
    {'array_mode':'polar','count':4,'angle_degrees':float('inf')},
    {'array_mode':'polar','count':4,'angle_degrees':0},
    {'array_mode':'polar','count':True,'angle_degrees':90}])
@pytest.mark.parametrize('scope',['instance','geometry'])
def test_invalid_array_is_atomic(bad,scope):
    source=_rectangle(1,0,0); before=deepcopy(source)
    edit={**command('rectangular'),**bad,**({'instance':1} if scope=='instance' else {'geometry_ids':[g['id'] for g in source]})}
    result,error=edit_candidate_geometries(source,edit)
    assert result is None and error and source==before
    assert 'created_geometry_ids' not in edit and 'new_instance' not in edit


@pytest.mark.parametrize('mode',['rectangular','polar'])
def test_instance_total_budget_includes_existing_groups(mode):
    source=[{'id':i,'type':'circle','template_instance':i,'center':{'x':i*1000,'y':0},'radius':50} for i in range(1,50)]
    edit={**command(mode),'instance':1}
    result,error=edit_candidate_geometries(source,edit)
    assert result is None and '50' in error


@pytest.mark.parametrize('scope',['instance','geometry'])
def test_array_entity_budget(scope):
    source=_rectangle(1,0,0)
    edit={**command('rectangular'),'rows':5,'columns':6,
          **({'instance':1} if scope=='instance' else {'geometry_ids':[g['id'] for g in source]})}
    result,error=edit_candidate_geometries(source,edit)
    assert result is None and '100' in error


def test_polar_geometry_default_is_retained_but_instance_requires_explicit_angle():
    source=_rectangle(1,0,0)
    result,error=edit_candidate_geometries(source,{'operation':'array','array_mode':'polar','count':4,'instance':1})
    assert result is None and error
    edit={'operation':'array','array_mode':'polar','count':4,'geometry_ids':[g['id'] for g in source]}
    result,error=edit_candidate_geometries(source,edit)
    assert error is None and edit['angle_degrees']==90 and len(result)==16


@pytest.mark.parametrize('mode',['rectangular','polar','polar_coincident'])
def test_real_service_array_confirmation_save_and_reload(tmp_path,mode):
    import hashlib,json
    import app.agent_service as module
    from app.agent_service import RobotAgentService, set_request_execution_context, reset_request_execution_context
    from app.task_store import AgentTaskStore
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    from app.creative_projects import CreativeProjectStore
    from app.cad_candidate_state import candidate_is_accepted
    store=CreativeProjectStore(tmp_path/'projects.json')
    text='画一个矩形，左下角(0,0)，宽2米高1米，坐标单位米'
    initial=interpret_construction_request(text)
    assert initial['status']=='ready',initial
    committed=commit_construction_interpretation(text,initial,store=store)
    project,parent=committed['project'],committed['recommended_variant']
    store.begin_design_iteration(project['id'],parent['id'])
    service=RobotAgentService(restore_pending_actions=False)
    tasks=AgentTaskStore(tmp_path/'tasks.json')
    edit={**command('rectangular' if mode=='rectangular' else 'polar'),'geometry_ids':[g['id'] for g in parent['geometries']]}
    if mode=='polar':
        edit['count']=2
    message=('将选中的矩形阵列为2行3列，行间距2000毫米，列间距3000毫米' if mode=='rectangular'
             else '将选中的矩形环形阵列为4份，每份顺时针90度')
    if mode=='polar':
        message=message.replace('4', '2')
    route={'name':'drawing_design','tool_family':'cad','operation':'modify',
           'edit_domain':'candidate_variant','decision_source':'incremental_cad_edit',
           'selected_project_id':project['id'],'selected_variant_id':parent['id'],'resolved_edit':edit}
    frozen={'request_id':'array-test','project_id':project['id'],'operation':'modify','drawing_selection':None}
    frozen['sha256']=hashlib.sha256(json.dumps(frozen,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    with patch.object(module,'get_creative_project_store',return_value=store),patch.object(module,'agent_tasks',tasks):
        token=set_request_execution_context(frozen)
        try:
            preview=service._apply_incremental_candidate_edit(message,route)
        finally:
            reset_request_execution_context(token)
        assert preview['ok'],preview
        assert len(CreativeProjectStore(store.path).get(project['id'])['variants'])==1
        pending=preview['pending_action']['id']
        result=service._confirm_impl(pending,True)
        if mode=='polar_coincident':
            # 180-degree copy of a centered rectangle duplicates the source.
            assert not result['ok'] and result['cad_edit_result']['persisted'] is False
            assert len(CreativeProjectStore(store.path).get(project['id'])['variants'])==1
            return
        assert result['ok'],json.dumps(result,ensure_ascii=True,default=str)
        replay=service._confirm_impl(pending,True)
        assert replay.get('idempotent_replay') is True,replay
    reloaded=CreativeProjectStore(store.path).get(project['id'])
    assert len(reloaded['variants'])==2
    variant=reloaded['variants'][-1]
    assert candidate_is_accepted(variant)
    assert len(variant['logical_objects'])==(6 if mode=='rectangular' else 2)*len(parent['logical_objects'])
    assert all(o.get('derived_from_object_id') for o in variant['logical_objects'][len(parent['logical_objects']):])
    expected,error=edit_candidate_geometries(parent['geometries'],deepcopy(edit))
    assert error is None and variant['geometries']==expected

