import asyncio
import json
from types import SimpleNamespace
import pytest
from app.clients.backend import BackendCode, BackendError
from app.services.orchestrator import SessionState
from tests.test_lan_bootstrap import configured, secure_client, hello, PROOF
from tests.test_native_pending_31l10a14 import fixture
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript, handle_native_tool_calls
from app.personal_assistant.tool_registry import native_tool_definitions
from app.models.llm import LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings


@pytest.mark.parametrize('error',[
    BackendError(BackendCode.NETWORK), BackendError(BackendCode.TIMEOUT),
    BackendError(BackendCode.HTTP,status=503), BackendError(BackendCode.HTTP,status=429),
    BackendError(BackendCode.HTTP,status=409,reason='AUTHORIZATION_RETRY'),
    BackendError(BackendCode.HTTP,status=409,reason='HEARTBEAT_CONFLICT'),
])
def test_transient_heartbeat_keeps_same_socket_then_recovers(configured,error):
    app,backend=configured
    with secure_client(app) as client:
        with client.websocket_connect('wss://testserver/ws/robot',headers=PROOF) as ws:
            sid=hello(ws);backend.fail=error
            ws.send_json({'type':'heartbeat','session_id':sid})
            reply=ws.receive_json()
            assert reply['accepted'] is False and reply['session_id']==sid
            backend.fail=None
            ws.send_json({'type':'heartbeat','session_id':sid})
            assert ws.receive_json()=={'type':'heartbeat','session_id':sid,'accepted':True}


def test_idle_over_45_seconds_processing_does_not_close_valid_socket(configured,monkeypatch):
    from app.api import lan_robot
    from starlette.websockets import WebSocket
    app,backend=configured
    real_wait=asyncio.wait_for;injected=[]
    async def wait(coro,timeout):
        if getattr(coro,'__qualname__','')==WebSocket.receive.__qualname__ and timeout==1 and not injected:
            injected.append(True);coro.close()
            raise TimeoutError()
        return await real_wait(coro,timeout)
    tick=iter([0,100,101,102,103,104,105,106,107,108])
    monkeypatch.setattr(lan_robot,'time',SimpleNamespace(monotonic=lambda:next(tick,109)))
    monkeypatch.setattr(asyncio,'wait_for',wait)
    with secure_client(app) as client:
        with client.websocket_connect('wss://testserver/ws/robot',headers=PROOF) as ws:
            sid=hello(ws)
            ws.send_json({'type':'heartbeat','session_id':sid})
            assert ws.receive_json()['accepted'] is True
            assert injected


def test_natural_cancel_collecting_draft_clears_state_without_business_mutation():
    async def run():
        flow,session,ctx,adapter=await fixture()
        key=flow._key(ctx)
        flow._drafts[key]={'operation':'create','state':'COLLECTING_INFO','title':'bản nháp',
                           'created':flow._now(),'timezone':flow.timezone}
        text='Tôi muốn bỏ đề xuất đang soạn, chuyển sang chuyện khác.'
        audio=AudioContext(deadline=None)
        assert await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True) is None
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=audio.native_pending_snapshot)
        req=LLMRequest(session.key,'cancel',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        calls=(NativeToolCall('control','pending_response',json.dumps({'kind':'cancel','evidence':text})),)
        before=list(adapter.calls)
        result=await handle_native_tool_calls(req,calls,audio,session=session,schedule=adapter,
            calendar_workflow=flow,voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        assert flow.stop_snapshot(ctx,'calendar') is None
        assert adapter.calls==before
        assert result[0]['mutated'] is False
        following=AudioContext(deadline=None)
        await handle_local_voice_transcript(session,'Giải thích cách học ngoại ngữ.',following,adapter,flow,'ws',native_mode=True,native_required=True)
        assert getattr(following,'native_pending_snapshot',None) is None
    asyncio.run(run())


def test_cancelled_chain_and_clarification_cannot_resurrect_draft():
    async def run():
        flow,session,ctx,adapter=await fixture()
        key=flow._key(ctx);draft=flow._drafts[key]
        flow._multi_intent[key]={'status':'RUNNING','index':0,'created':flow._now(),
            'steps':[{'status':'PREPARED','pending':draft},{'status':'NOT_STARTED','pending':None}]}
        flow._recent_queries[key]=(flow._now(),'create_clarification',[],None,{})
        snapshot=flow.stop_snapshot(ctx,'calendar')
        assert flow.stop_draft(ctx,snapshot)
        assert draft['state']=='CANCELLED'
        assert flow._multi_intent[key]['status']=='CANCELLED'
        assert all(x['status']=='CANCELLED' for x in flow._multi_intent[key]['steps'])
        assert key not in flow._recent_queries
        assert flow.stop_snapshot(ctx,'calendar') is None
        assert not flow.stop_draft(ctx,snapshot)
    asyncio.run(run())


def test_draft_over_100_turns_keeps_revision_and_can_cancel():
    from tests.test_pa_dialogue import manager,initial,turn,INITIAL
    async def run():
        service=manager(initial(), *[{'kind':'explain'} for _ in range(105)], {'kind':'cancel'})
        state=await turn(service,INITIAL)
        original=state.analysis.model_dump();revision=state.revision
        for _ in range(105):
            state=await turn(service,'Explain',state)
        assert state.turns>100 and state.analysis.model_dump()==original
        assert state.revision==revision and state.confirmation=='UNCONFIRMED'
        state=await turn(service,'Cancel',state)
        assert state.status=='CANCELLED'
    asyncio.run(run())


def test_transient_config_refresh_rejects_only_turn_not_authenticated_session(configured):
    app,backend=configured
    with secure_client(app) as client:
        with client.websocket_connect('wss://testserver/ws/robot',headers=PROOF) as ws:
            sid=hello(ws);backend.fail=BackendError(BackendCode.NETWORK)
            ws.send_json({'type':'listen','state':'start','mode':'manual','session_id':sid})
            reply=ws.receive_json()
            assert reply['state']=='cancelled' and reply['turn_id']==''
            backend.llm.prepare.assert_not_awaited()
            backend.fail=None
            ws.send_json({'type':'heartbeat','session_id':sid})
            assert ws.receive_json()['accepted'] is True
            ws.send_json({'type':'listen','state':'start','mode':'manual','session_id':sid})
            assert ws.receive_json()['state']=='listening'


def test_slow_heartbeat_does_not_block_turn_admission(configured):
    import threading
    app,backend=configured
    entered=threading.Event();release=threading.Event()
    original=backend.heartbeat
    async def slow(request,context):
        entered.set()
        await asyncio.to_thread(release.wait,3)
        return await original(request,context)
    backend.heartbeat=slow
    with secure_client(app) as client:
        with client.websocket_connect('wss://testserver/ws/robot',headers=PROOF) as ws:
            sid=hello(ws)
            ws.send_json({'type':'heartbeat','session_id':sid})
            assert entered.wait(2)
            try:
                ws.send_json({'type':'listen','state':'start','mode':'manual','session_id':sid})
                assert ws.receive_json()['state']=='listening'
            finally:release.set()
            assert ws.receive_json()['accepted'] is True


def test_cancelled_draft_does_not_return_after_disconnect_or_new_session():
    async def run():
        flow,session,ctx,adapter=await fixture()
        snapshot=flow.stop_snapshot(ctx,'calendar')
        assert flow.stop_draft(ctx,snapshot)
        flow.disconnect(ctx)
        assert flow.stop_snapshot(ctx,'calendar') is None
        from app.personal_assistant.tool_boundary import TrustedToolContext
        new=TrustedToolContext('9','new-authenticated-session','new-ws',device_id='6',delegation_token='fixture',dialogue_ready=True)
        assert flow.stop_snapshot(new,'calendar') is None
        assert not flow._drafts and not flow._multi_intent
    asyncio.run(run())


@pytest.mark.parametrize('state',['EXECUTING','CONFIRMED','RECONCILING'])
def test_cancel_cannot_discard_inflight_or_uncertain_execution(state):
    async def run():
        flow,session,ctx,adapter=await fixture()
        key=flow._key(ctx);draft=flow._drafts[key];draft['state']=state
        snapshot=flow.stop_snapshot(ctx,'calendar')
        assert not flow.stop_draft(ctx,snapshot)
        assert flow._drafts[key] is draft and draft['state']==state
    asyncio.run(run())
