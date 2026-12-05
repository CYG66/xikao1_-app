from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import pytest

from app.creative_projects import CreativeProjectStore
from app.cad_candidate_orchestrator import persist_candidate_variant


def setup_store(tmp_path):
    store=CreativeProjectStore(tmp_path/'projects.json')
    project=store.create('图形','生成图形',requirements={'shape':'rectangle'},missing_parameters=[])
    return store,project['id']


def write(store,pid,**metadata):
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import _construction_record
    interpreted=interpret_construction_request('画一条线段从(0,0)到(1,0)，坐标单位米')
    metadata.setdefault('construction_record',_construction_record(interpreted,{},interpreted['trial_result']))
    return persist_candidate_variant(project_id=pid,name='候选',
        geometries=[{'id':1,'type':'line','start':{'x':0,'y':0},'end':{'x':1000,'y':0}}],
        rationale='',assessment={},add_variant=store.add_variant,get_project=store.get,**metadata)


def test_write_receipt_does_not_depend_on_subsequent_project_read(tmp_path,monkeypatch):
    store,pid=setup_store(tmp_path)
    monkeypatch.setattr(store,'get',lambda _:None)
    result=write(store,pid)
    assert result['ok'] and result['persisted'] and not result['refresh_required']
    assert result['project']['status']=='designing'
    assert result['project']['variants'][0]['id']==result['variant']['id']


def test_concurrent_retries_and_restart_return_same_durable_variant(tmp_path):
    store,pid=setup_store(tmp_path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:write(store,pid),range(8)))
    assert all(r['ok'] for r in results)
    ids={r['variant']['id'] for r in results}
    assert len(ids)==1
    restored=CreativeProjectStore(tmp_path/'projects.json')
    assert write(restored,pid)['variant']['id'] in ids
    assert len(restored.get(pid)['variants'])==1


def test_parent_without_edit_contract_is_not_a_new_edit(tmp_path):
    store,pid=setup_store(tmp_path)
    first=write(store,pid)
    second=write(store,pid,parent_variant_id=first['variant']['id'])
    assert not second['ok']
    assert len(store.get(pid)['variants'])==1


def test_verified_edit_is_a_distinct_durable_version(tmp_path):
    from unittest.mock import patch
    from app.agent_service import RobotAgentService
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import commit_construction_interpretation
    store=CreativeProjectStore(tmp_path/'projects.json')
    text='画一个圆，圆心(0,0)，半径1米，坐标单位米'
    first=commit_construction_interpretation(text,interpret_construction_request(text),store=store)
    pid=first['project']['id']
    parent=first['recommended_variant']
    store.begin_design_iteration(pid,parent['id'])
    service=RobotAgentService(restore_pending_actions=False)
    route={'name':'drawing_design','tool_family':'cad','operation':'modify',
           'edit_domain':'candidate_variant','selected_project_id':pid,
           'selected_variant_id':parent['id'],
           'decision_source':'incremental_cad_edit',
           'resolved_edit':{'operation':'translate','geometry_ids':[parent['geometries'][0]['id']],
                               'dx_mm':1000,'dy_mm':0}}
    with patch('app.agent_service.get_creative_project_store',return_value=store):
        second=service._apply_incremental_candidate_edit('将选中的圆向右移动1米',route)
    assert second['ok'],second
    saved=CreativeProjectStore(store.path).get(pid)
    assert len(saved['variants'])==2
    child=saved['variants'][-1]
    assert child['id']!=parent['id']
    assert child['parent_variant_id']==parent['id']
    assert child['geometries'][0]['center']['x']==1000
    assert child['revision_contract']['status']=='verified'


def test_failed_save_does_not_leave_an_in_memory_candidate(tmp_path,monkeypatch):
    store,pid=setup_store(tmp_path)
    before=deepcopy(store.get(pid))
    def fail():raise OSError('disk unavailable')
    with monkeypatch.context() as m:
        m.setattr(store,'_save',fail)
        result=write(store,pid)
        assert not result['ok'] and result['error_code']=='candidate_persistence_failed'
    assert store.get(pid)==before
    assert write(store,pid)['ok']


def test_external_writer_read_failure_is_reported_as_committed():
    from app.cad_construction_interpreter import interpret_construction_request
    from app.cad_construction_commit import _construction_record
    source=interpret_construction_request('画一条线段从(0,0)到(1,0)，坐标单位米')
    result=persist_candidate_variant(project_id='p',name='n',geometries=[
        {'id':1,'type':'line','start':{'x':0,'y':0},'end':{'x':1000,'y':0}}],rationale='',assessment={},
        add_variant=lambda *a,**kw:{'id':'v'},get_project=lambda _:None,
        construction_record=_construction_record(source,{},source['trial_result']))
    assert result['ok'] and result['persisted'] and result['refresh_required']
    assert result['variant']['id']=='v'
