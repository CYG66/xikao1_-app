import asyncio
import contextvars
import json
import threading
from app import agent_http_service as http
from app.agent_run_store import AgentRunStore
from app.schemas import AgentChatRequest


def test_disconnected_listener_does_not_stop_execution_or_checkpoint(tmp_path,monkeypatch):
    store=AgentRunStore(tmp_path/'runs.json')
    monkeypatch.setattr(http,'agent_runs',store)
    monkeypatch.setattr(http.conversation_memory,'context',lambda *_: {})
    monkeypatch.setattr(http,'_prepare_run_step',lambda *_: {'route':{}})
    entered=threading.Event();release=threading.Event();done=threading.Event()
    marker=contextvars.ContextVar('background_test',default='missing')
    seen=[]
    def stream(*args,**kwargs):
        seen.append(marker.get());entered.set()
        assert release.wait(5)
        yield json.dumps({'type':'result','ok':True,'message':'后台完成'})+'\n'
    def finalize(run_id,command,result):
        store.transition(run_id,'completed','完成')
        done.set()
        return result
    monkeypatch.setattr(http,'_agent_chat_stream_events',stream)
    monkeypatch.setattr(http,'_finalize_run_result',finalize)
    token=marker.set('request-context')
    try:response=http.agent_chat_stream(AgentChatRequest(message='测试',conversation_id='background-test'))
    finally:marker.reset(token)
    async def disconnect():
        first=json.loads(await anext(response.body_iterator))
        assert first['type']=='run'
        await response.body_iterator.aclose()
    asyncio.run(disconnect())
    assert entered.wait(3)
    release.set()
    assert done.wait(5)
    run=store.list(conversation_id='background-test')[0]
    assert run['state']=='completed'
    assert run['checkpoint']['result']['message']=='后台完成'
    assert seen==['request-context']
