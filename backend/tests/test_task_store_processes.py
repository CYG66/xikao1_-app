"""Local processes use the production JSON store; no model/device calls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime,timedelta,timezone

from app.task_store import AgentTaskStore


WORKER = r'''
import sys,time,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from app.task_store import AgentTaskStore
from app.drawing_versions import DrawingVersionStore
from app.agent_service import RobotAgentService
import app.agent_service as module
root=Path(sys.argv[1]);name=sys.argv[2];mode=sys.argv[3]
store=AgentTaskStore(root/'tasks.json');service=RobotAgentService(restore_pending_actions=False)
def wait(path):
    deadline=time.monotonic()+20
    while not path.exists():
        if time.monotonic()>deadline:raise RuntimeError('worker gate timeout')
        time.sleep(.01)
(root/(name+'.ready')).write_text('ready')
wait(root/'go')
if mode=='create':
    result=store.create_pending(name,'drive_robot',{},datetime.now(timezone.utc)+timedelta(minutes=2))
else:
    def execute(*args,**kwargs):
        (root/(name+'.executing')).write_text('executing')
        wait(root/'finish')
        saved=DrawingVersionStore(root/'versions.json').save(root/'cad','confirmed',
            {'unit':'mm','lines':[{'id':1,'type':'line','start':{'x':0,'y':0},'end':{'x':1000,'y':0}}]},'process-test')
        return {'ok':True,'message':'saved','file_name':saved['file_name']}
    with patch.object(module,'agent_tasks',store),patch.object(module,'build_action_preflight',return_value={'ready':True,'checks':[]}),patch.object(service,'_execute_confirmed',side_effect=execute),patch.object(service,'_validate_tool_result',return_value={'status':'success'}):
        result=service._confirm_impl('shared',True)
(root/(name+'.result')).write_text(json.dumps(result),encoding='utf-8')
'''


def wait_for(predicate):
    deadline=time.monotonic()+20
    while not predicate():
        if time.monotonic()>deadline:raise AssertionError('process probe timeout')
        time.sleep(.01)


def run_pair(tmp_path,mode,check):
    env=dict(os.environ);env['PYTHONPATH']=str(Path(__file__).resolve().parents[1])
    processes=[subprocess.Popen([sys.executable,'-c',WORKER,str(tmp_path),name,mode],env=env,
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE) for name in ('a','b')]
    try:
        wait_for(lambda:all((tmp_path/(n+'.ready')).exists() for n in ('a','b')))
        (tmp_path/'go').write_text('go')
        check()
        for process in processes:
            out,err=process.communicate(timeout=20)
            assert process.returncode==0,(out+err).decode(errors='replace')
        return [json.loads((tmp_path/(n+'.result')).read_text(encoding='utf-8')) for n in ('a','b')]
    finally:
        for process in processes:
            if process.poll() is None:process.kill();process.wait()


def test_process_confirmations_save_once_and_startup_does_not_interrupt_live_owner(tmp_path):
    from app.drawing_versions import DrawingVersionStore
    from tests.test_frozen_context_handoff import context
    store=AgentTaskStore(tmp_path/'tasks.json')
    store.create_pending('shared','drive_robot',{'linear':.1,'angular':0,'duration_seconds':1},
        datetime.now(timezone.utc)+timedelta(minutes=2),execution_context=context())
    def check():
        wait_for(lambda:len(list(tmp_path.glob('*.executing')))==1 and len(list(tmp_path.glob('*.result')))==1)
        assert AgentTaskStore(tmp_path/'tasks.json').get('shared')['state']=='executing'
        (tmp_path/'finish').write_text('finish')
    results=run_pair(tmp_path,'confirm',check)
    assert sum(bool(r.get('in_progress')) for r in results)==1
    assert sum(r.get('task_state')=='completed' for r in results)==1
    assert len(DrawingVersionStore(tmp_path/'versions.json').list())==1
    assert store.get('shared')['state']=='completed'  # An already-loaded instance refreshes.


def test_concurrent_registration_preserves_both_processes_tasks(tmp_path):
    store=AgentTaskStore(tmp_path/'tasks.json')
    run_pair(tmp_path,'create',lambda:None)
    assert {t['id'] for t in store.list()}=={'a','b'}


def test_abrupt_process_exit_releases_transaction_lock(tmp_path):
    store=AgentTaskStore(tmp_path/'tasks.json')
    store.create_pending('kept','drive_robot',{},datetime.now(timezone.utc)+timedelta(minutes=2))
    env=dict(os.environ);env['PYTHONPATH']=str(Path(__file__).resolve().parents[1])
    result=subprocess.run([sys.executable,'-c',
        "import os,sys;from pathlib import Path;from app.task_store import AgentTaskStore;s=AgentTaskStore(Path(sys.argv[1]));\nwith s._transaction():os._exit(7)",
        str(tmp_path/'tasks.json')],env=env,timeout=15)
    assert result.returncode==7
    assert store.get('kept')['state']=='pending_confirmation'
