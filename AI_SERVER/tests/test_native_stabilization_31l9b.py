import asyncio
from dataclasses import replace
from datetime import datetime, timezone, timedelta

import pytest

from app.core.llm_config import LLMSettings
from app.models.audio import TranscriptionResult
from app.models.llm import (LLMRequest, LLMError, NativeToolCall, ProviderToolCall,
                            ProviderDone, ProviderDelta, Message, Usage)
from app.services.llm import LLMRunner
from tests.test_llm import make_turn, make_conversation
from tests.test_native_tools_31l9a import TOOLS


def test_native_runner_keeps_one_server_reference_time_for_tool_continuation():
    async def run():
        seen=[]
        class Adapter:
            async def stream(self, request, context):
                seen.append(request)
                assert request.reference_time is not None
                assert request.reference_time.utcoffset() is not None
                if not request.continuation:
                    yield ProviderToolCall(NativeToolCall('id','schedule_query','{}'))
                    yield ProviderDone(True,'tool_calls')
                else:
                    yield ProviderDelta('Verified read. ')
                    yield ProviderDone(True,'completed')
        async def handler(*args):return [dict(status='read',reply='Verified read.')]
        conversation=make_conversation();turn=make_turn()
        events=[event async for event in LLMRunner(LLMSettings()).stream(Adapter(),conversation,
            conversation.key,turn,TranscriptionResult('today',True),'System',turn.audio.context,
            tools=TOOLS,tool_handler=handler)]
        assert events[-1].complete and len(seen)==2
        assert seen[0].reference_time==seen[1].reference_time
        await turn.aclose();conversation.release(turn)
    asyncio.run(run())


def test_legacy_request_does_not_require_a_reference_time():
    request=LLMRequest(make_conversation().key,'turn','hello','System',(),LLMSettings())
    assert request.reference_time is None


def test_next_native_turn_gets_a_fresh_clock(monkeypatch):
    import app.services.llm as runner_module
    moments=iter([datetime(2026,12,5,tzinfo=timezone.utc),datetime(2026,12,6,tzinfo=timezone.utc)])
    class Clock:
        @staticmethod
        def now(zone):return next(moments)
    monkeypatch.setattr(runner_module,'datetime',Clock)
    async def run():
        seen=[]
        class Adapter:
            async def stream(self,request,context):
                seen.append(request.reference_time)
                yield ProviderDelta('Hello. ')
                yield ProviderDone(True,'completed')
        async def handler(*args):raise AssertionError('Chat must not execute a tool')
        conversation=make_conversation()
        for turn_id in ('t1','t2'):
            turn=make_turn(turn_id)
            [event async for event in LLMRunner(LLMSettings()).stream(Adapter(),conversation,
                conversation.key,turn,TranscriptionResult('hello',True),'System',turn.audio.context,
                tools=TOOLS,tool_handler=handler)]
            await turn.aclose();conversation.release(turn)
        assert seen[0].date().isoformat()=='2026-12-05'
        assert seen[1].date().isoformat()=='2026-12-06'
    asyncio.run(run())


def test_reference_time_requires_a_server_timezone():
    with pytest.raises(LLMError):
        LLMRequest(make_conversation().key,'turn','hello','System',(),LLMSettings(),
                   reference_time=datetime(2026,12,5))


def test_native_task_progress_cannot_silently_read_unrelated_plans():
    from app.personal_assistant.tool_registry import native_tool_analysis
    request=LLMRequest(make_conversation().key,'turn','Progress of Project Alpha','System',(),LLMSettings())
    with pytest.raises(ValueError):
        native_tool_analysis(NativeToolCall('id','task_progress_query',
            '{"query":"Progress of Project Alpha"}'),request,{'task.query'})
    operation=native_tool_analysis(NativeToolCall('id','task_progress_query',
        '{"target_query":"Project Alpha"}'),request,{'task.query'}).operations[0]
    assert operation.entities.target_query=='Project Alpha'


def test_existing_task_progress_formatter_accepts_one_verified_record():
    from app.services.calendar_voice import CalendarVoiceWorkflow
    reply=CalendarVoiceWorkflow()._format_task_progress(dict(
        title='Project Alpha',status='pending',progress_percent=40))
    assert 'Project Alpha' in reply and '40%' in reply


@pytest.mark.parametrize('value',[0,40,100])
def test_task_progress_uses_backend_effective_progress(value):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    reply=CalendarVoiceWorkflow()._format_task_progress(dict(title='Project Alpha',status='pending',
        progress_percent=None,effective_progress_percent=value))
    assert f'{value}%' in reply


@pytest.mark.parametrize('target,expected',[('Project Alpha','Project Alpha'),('Missing Plan','Không tìm thấy')])
def test_shared_plan_reader_respects_verified_target(target,expected):
    from types import SimpleNamespace
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.tool_boundary import TrustedToolContext
    from app.services.audio_context import AudioContext
    async def run():
        calls=[]
        class Backend:
            async def execute(self,tool,args,context,**kwargs):
                assert context.user_id=='owner' and tool=='plan.query'
                calls.append(tool)
                return SimpleNamespace(status='SUCCESS',data={'plans':[
                    {'id':'1','title':'Project Alpha'},{'id':'2','title':'Project Beta'}]})
        flow=CalendarVoiceWorkflow()
        reply=await flow.query_plans('Read saved plans',TrustedToolContext('owner','session','correlation',
            device_id='device',delegation_token='test-delegation'),Backend(),AudioContext(deadline=None),target=target)
        assert expected in reply and 'Project Beta' not in reply
        assert calls==['plan.query']
    asyncio.run(run())


def test_native_plan_read_does_not_reclassify_a_validated_operation():
    from types import SimpleNamespace
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.live_local import handle_native_tool_calls
    from app.services.audio_context import AudioContext
    async def run():
        session=SimpleNamespace(key=make_conversation().key,valid=True,delegation_token='test-delegation')
        class Backend:
            async def execute(self,tool,args,context,**kwargs):
                assert tool=='plan.query' and context.user_id==session.key.user_id
                return SimpleNamespace(status='SUCCESS',data={'plans':[{'id':'1','title':'Project Alpha'}]})
        flow=CalendarVoiceWorkflow()
        async def forbidden(*args,**kwargs):raise AssertionError('Do not reclassify a native plan query')
        flow.query=forbidden
        request=LLMRequest(session.key,'turn','Liệt kê các kế hoạch cá nhân đã lưu của tôi.','System',(),LLMSettings())
        result=await handle_native_tool_calls(request,(NativeToolCall('id','planning_query','{}'),),
            AudioContext(deadline=None),session=session,schedule=Backend(),calendar_workflow=flow,
            voice_session_id='voice',allowed_tools={'plan.query'})
        assert 'Project Alpha' in result[0]['reply'] and not result[0]['mutated']
    asyncio.run(run())


def test_provider_uses_trusted_reference_time_across_local_midnight():
    import json
    import httpx
    from pydantic import SecretStr
    from app.clients.local.llama import LlamaServerAdapter
    from app.core.runtime_config import LocalLLMSettings
    from app.services.audio_context import AudioContext
    async def run():
        captured=[]
        async def reply(request):
            if request.url.path.endswith('/models'):
                return httpx.Response(200,json={'data':[{'id':'fixture'}]})
            captured.append(json.loads(request.content))
            packets=[{'choices':[{'delta':{'content':'Done.'}}]},
                     {'choices':[{'delta':{},'finish_reason':'stop'}]}]
            return httpx.Response(200,text=''.join('data: '+json.dumps(p)+'\n\n' for p in packets)+'data: [DONE]\n\n')
        adapter=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('test')))
        adapter._client=httpx.AsyncClient(transport=httpx.MockTransport(reply))
        try:
            request=LLMRequest(make_conversation().key,'turn','today','System',(),LLMSettings(),
                reference_time=datetime(2030,12,31,23,59,59,tzinfo=timezone.utc))
            [event async for event in adapter.stream(request,AudioContext(deadline=None))]
            system=captured[0]['messages'][0]['content']
            assert '2031-01-01 06:59:59 +0700' in system
            assert '2031-01-02' in system
        finally:await adapter.aclose()
    asyncio.run(run())


def test_quota_continuation_cannot_change_the_reference_clock():
    from tests.test_backend_client import BackendFixture,client,prepared,context,request
    from app.services.backend_execution import QuotaLLMAdapter,UsageReporter
    from app.services.mock_llm import MockLLMAdapter
    from app.clients.backend import BackendError
    async def run():
        fixture=BackendFixture()
        async with client(fixture) as api:
            session=await prepared(api)
            now=datetime.now(timezone.utc)
            call=NativeToolCall('issued','schedule_query','{}')
            quota=QuotaLLMAdapter(MockLLMAdapter((ProviderToolCall(call),
                ProviderDone(True,'tool_calls',Usage(10,2,12)))),session,UsageReporter(api,max_entries=4),
                mock_only=True,max_total_tokens='1000',report_context_factory=context)
            original=replace(request(session),tools=TOOLS,reference_time=now)
            stream=quota.stream(original,context())
            await anext(stream);await anext(stream);await stream.aclose()
            history=(Message('user',original.transcript),Message('assistant','',tool_calls=(call,)),
                     Message('tool','{}',tool_call_id=call.id))
            forged=replace(original,continuation=True,history=history,reference_time=now+timedelta(seconds=1))
            with pytest.raises(BackendError):[event async for event in quota.stream(forged,context())]
            assert original.turn_id in quota._native_pending
    asyncio.run(run())
