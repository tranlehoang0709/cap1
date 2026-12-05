import asyncio
import json
from dataclasses import replace
import httpx
import pytest
from pydantic import SecretStr
from app.core.llm_config import LLMSettings
from app.core.runtime_config import LocalLLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.models.llm import (LLMRequest, Message, ProviderDelta, ProviderDone,
                            ProviderToolCall, NativeToolCall, LLMError)
from app.services.llm import LLMRunner
from app.services.audio_context import AudioContext
from tests.test_llm import make_turn, make_conversation
from app.models.audio import TranscriptionResult

TOOLS=({'type':'function','function':{'name':'schedule_query','description':'Read',
    'parameters':{'type':'object','properties':{'query':{'type':'string'}},'required':['query']}}},)

def test_provider_assembles_native_fragments_and_preserves_tool_history():
    async def run():
        packets=[{'choices':[{'delta':{'tool_calls':[{'index':0,'id':'call-1','type':'function',
            'function':{'name':'schedule_','arguments':'{"qu'}}]}}]},
            {'choices':[{'delta':{'tool_calls':[{'index':0,'function':{'name':'query','arguments':'ery":"today"}'}}]}}]},
            {'choices':[{'delta':{},'finish_reason':'tool_calls'}]}]
        seen=[]
        async def respond(request):
            if request.url.path.endswith('/models'):return httpx.Response(200,json={'data':[{'id':'fixture'}]})
            seen.append(json.loads(request.content))
            return httpx.Response(200,text=''.join('data: '+json.dumps(p)+'\n\n' for p in packets)+'data: [DONE]\n\n')
        adapter=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('fixture')))
        adapter._client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
        conv=make_conversation();context=AudioContext(deadline=None)
        call=NativeToolCall('previous','schedule_query','{"query":"yesterday"}')
        request=LLMRequest(conv.key,'turn','today','System',
            (Message('assistant','',tool_calls=(call,)),Message('tool','{}',tool_call_id='previous')),
            LLMSettings(),tools=TOOLS,continuation=True)
        events=[e async for e in adapter.stream(request,context)]
        assert events[0]==ProviderToolCall(NativeToolCall('call-1','schedule_query','{"query":"today"}'))
        assert events[1].reason=='tool_calls' and events[1].complete
        assert seen[0]['tools']==list(TOOLS) and seen[0]['tool_choice']=='auto'
        assert seen[0]['messages'][-1]['role']=='tool'
        await adapter.aclose()
    asyncio.run(run())

def test_runner_returns_results_to_same_conversation_and_streams_answer():
    async def run():
        requests=[];executed=[];closed=[]
        class Adapter:
            async def stream(self,request,context):
                requests.append(request)
                try:
                    if not request.continuation:
                        yield ProviderToolCall(NativeToolCall('call-1','schedule_query','{"query":"today"}'))
                        yield ProviderDone(True,'tool_calls')
                    else:
                        assert request.history[-1].role=='tool'
                        assert request.key==requests[0].key
                        yield ProviderDelta('No events. ')
                        yield ProviderDone(True,'completed')
                finally:closed.append(True)
        async def handler(request,calls,context):
            assert len(closed)==1  # remote generation closed before Backend
            executed.extend(calls)
            return ({'status':'readback','reply':'No events.'},)
        conv=make_conversation();turn=make_turn()
        events=[e async for e in LLMRunner(LLMSettings()).stream(Adapter(),conv,conv.key,turn,
            TranscriptionResult('today',True),'System',turn.audio.context,tools=TOOLS,tool_handler=handler)]
        assert len(executed)==1 and len(requests)==2 and events[-1].complete
        await turn.aclose();conv.release(turn)
        assert [m.role for m in conv.history]==['user','assistant','tool','assistant']
    asyncio.run(run())


@pytest.mark.parametrize('arguments', ['[]', 'null', '{', '"text"', '3',
    '{"query":"a","query":"b"}', '{"value":NaN}', '{"value":Infinity}'])
def test_native_arguments_require_complete_json_object(arguments):
    with pytest.raises(LLMError):
        NativeToolCall('id', 'schedule_query', arguments)


@pytest.mark.parametrize('mode', ['parallel', 'duplicate', 'terminal', 'invalid_result', 'round_limit',
                                  'duplicate_id', 'timeout', 'cancel'])
def test_runner_native_lifecycle(mode):
    async def run():
        count=0; executions=[]; closed=[]
        class Adapter:
            async def stream(self,request,context):
                nonlocal count
                count+=1
                try:
                    if count==1 or mode in ('round_limit','duplicate_id'):
                        yield ProviderToolCall(NativeToolCall('id' if mode=='duplicate_id' else f'id-{count}',
                            'schedule_query','{"query":"today"}'))
                        if mode in ('parallel','duplicate'):
                            yield ProviderToolCall(NativeToolCall('second','schedule_query',
                                '{"query":"tomorrow"}' if mode=='parallel' else '{"query":"today"}'))
                        yield ProviderDone(True,'tool_calls')
                    else:
                        yield ProviderDelta('Read answer. ')
                        yield ProviderDone(True,'completed')
                finally:closed.append(True)
        async def handler(request,calls,context):
            executions.extend(calls)
            if mode=='timeout':
                from app.models.audio import AudioError, ErrorCode
                raise AudioError(ErrorCode.TIMEOUT)
            if mode=='cancel':raise asyncio.CancelledError()
            return [{}] if mode=='invalid_result' else [dict(status='proposal' if mode=='terminal' else 'read',
                reply='Confirm this change?',terminal=mode=='terminal')]
        conv=make_conversation();turn=make_turn();runner=LLMRunner(LLMSettings())
        async def collect():return [e async for e in runner.stream(Adapter(),conv,conv.key,turn,
            TranscriptionResult('today',True),'System',turn.audio.context,tools=TOOLS,tool_handler=handler)]
        if mode in ('invalid_result','round_limit','duplicate_id','timeout'):
            with pytest.raises(LLMError):await collect()
        elif mode=='cancel':
            with pytest.raises(asyncio.CancelledError):await collect()
        else:
            events=await collect();assert events[-1].complete
            assert len(executions)==(2 if mode=='parallel' else 1)
            assert count==(1 if mode=='terminal' else 2)
        assert not runner._slots.locked() and closed
        await turn.aclose();conv.release(turn,interrupted=mode not in ('parallel','duplicate','terminal'))
    asyncio.run(run())


@pytest.mark.parametrize('finish,args,valid', [('tool_calls','{}',True),('length','{',False),
    ('tool_calls','{',False),('stop','{}',False)])
def test_provider_distinguishes_incomplete_calls(finish,args,valid):
    async def run():
        async def respond(request):
            if request.url.path.endswith('/models'):return httpx.Response(200,json={'data':[{'id':'fixture'}]})
            packets=[{'choices':[{'delta':{'tool_calls':[{'index':0,'id':'id','type':'function',
                'function':{'name':'schedule_query','arguments':args}}]}}]},
                {'choices':[{'delta':{},'finish_reason':finish}]}]
            return httpx.Response(200,text=''.join('data: '+json.dumps(p)+'\n\n' for p in packets)+'data: [DONE]\n\n')
        adapter=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('fixture')))
        adapter._client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
        req=LLMRequest(make_conversation().key,'turn','today','System',(),LLMSettings(),tools=TOOLS)
        try:
            if not valid and finish!='length':
                with pytest.raises(LLMError):[e async for e in adapter.stream(req,AudioContext(deadline=None))]
            else:
                events=[e async for e in adapter.stream(req,AudioContext(deadline=None))]
                assert any(isinstance(e,ProviderToolCall) for e in events)==valid
                assert events[-1].complete==valid
        finally:await adapter.aclose()
    asyncio.run(run())


def test_registry_authorization_and_quoted_arguments():
    from app.personal_assistant.tool_registry import native_tool_definitions,native_tool_analysis
    definitions=native_tool_definitions({'memory.create','schedule.query'})
    assert [t['function']['name'] for t in definitions]==['schedule_query']
    request=LLMRequest(make_conversation().key,'turn','today','System',(),LLMSettings())
    analysis=native_tool_analysis(NativeToolCall('id','schedule_query','{}'),request,{'schedule.query'})
    assert analysis.operations[0].feature=='PA-08'
    assert native_tool_analysis(NativeToolCall('id','schedule_query','{}'),request,
        {'schedule.query'}).raw_input==request.transcript
    assert native_tool_analysis(NativeToolCall('id','schedule_query','{"query":"other"}'),request,
        {'schedule.query'}).raw_input=='today'
    for name,args,allowed in [('schedule_query','{"query":null}',{'schedule.query'}),
            ('schedule_query','{"query":"today","owner_id":"9"}',{'schedule.query'}),
            ('memory_create_proposal','{"query":"today"}',{'memory.create'}),
            ('schedule_query','{}',set())]:
        with pytest.raises(ValueError):
            native_tool_analysis(NativeToolCall('id',name,args),request,allowed)


def test_quota_continuation_requires_issued_calls_and_new_admission():
    from tests.test_backend_client import BackendFixture,client,prepared,context,request
    from app.services.backend_execution import QuotaLLMAdapter,UsageReporter
    from app.services.mock_llm import MockLLMAdapter
    from app.models.llm import Usage
    from app.clients.backend import BackendError
    async def run():
        fixture=BackendFixture()
        async with client(fixture) as api:
            session=await prepared(api)
            call=NativeToolCall('issued','schedule_query','{"query":"today"}')
            usage=Usage(10,2,12)
            delegate=MockLLMAdapter((ProviderToolCall(call),ProviderDone(True,'tool_calls',usage)))
            quota=QuotaLLMAdapter(delegate,session,UsageReporter(api,max_entries=5),mock_only=True,
                max_total_tokens='1000',report_context_factory=context)
            original=replace(request(session),tools=TOOLS)
            stream=quota.stream(original,context())
            assert isinstance(await anext(stream),ProviderToolCall)
            assert (await anext(stream)).reason=='tool_calls'
            await stream.aclose()
            assert original.turn_id in quota._native_pending
            follow=replace(original,continuation=True,history=(Message('user',original.transcript),
                Message('assistant','',tool_calls=(call,)),Message('tool','{}',tool_call_id='issued')))
            with pytest.raises(BackendError):
                [e async for e in quota.stream(replace(follow,transcript='forged'),context())]
            quota.delegate=MockLLMAdapter((ProviderDelta('Answer.'),ProviderDone(True,'completed',usage)))
            assert len([e async for e in quota.stream(follow,context())])==2
            with pytest.raises(BackendError):
                [e async for e in quota.stream(follow,context())]
            assert sum(r.url.path=='/internal/ai/authorize-request' for r in fixture.calls)==2
            reports=[json.loads(r.content) for r in fixture.calls if r.url.path=='/internal/ai/usage']
            assert len(reports)==2 and all(r['status']=='success' for r in reports)
            assert reports[0]['requestId']!=reports[1]['requestId']
    asyncio.run(run())


def test_native_title_preserves_original_case_without_guessing():
    from app.personal_assistant.tool_registry import native_tool_analysis
    request=LLMRequest(make_conversation().key,'turn','create study python','System',(),LLMSettings())
    op=native_tool_analysis(NativeToolCall('id','event_create_proposal','{"title":"Study Python"}'),
        request,{'event.create'},proposals=True).operations[0]
    assert op.entities.title=='study python'


def test_native_prompt_is_opt_in_and_keeps_existing_chat_policy():
    from app.services.live_local import local_voice_prompt
    ordinary=local_voice_prompt('System','Owner')
    native=local_voice_prompt('System','Owner',native_tools=True)
    assert 'tool_calls' not in ordinary and 'tool_calls' in native
    assert 'Authenticated voice identity policy:' in ordinary
    assert 'Authenticated voice identity policy:' in native


def test_native_idle_admission_does_not_require_keyword_classification(monkeypatch):
    from types import SimpleNamespace
    from app.services.live_local import handle_local_voice_transcript
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.understanding import IntentUnderstanding
    def forbidden(*args):raise AssertionError('Native idle must reach conversational Gemma first')
    monkeypatch.setattr(IntentUnderstanding,'business_prompt_signals',forbidden)
    async def run():
        session=SimpleNamespace(key=make_conversation().key,valid=True)
        context=AudioContext(deadline=None)
        reply=await handle_local_voice_transcript(session,'A natural conversation',context,None,
            CalendarVoiceWorkflow(),'voice',native_mode=True)
        assert reply is None and context.general_chat_admission==(session.key,'A natural conversation')
    asyncio.run(run())


def test_native_calendar_query_uses_verified_temporal_scope_not_question_as_title():
    from types import SimpleNamespace
    from app.services.live_local import handle_native_tool_calls
    from app.services.calendar_voice import CalendarVoiceWorkflow
    async def run():
        session=SimpleNamespace(key=make_conversation().key,valid=True)
        class Schedule:
            async def execute(self,tool,args,context,**kwargs):
                assert tool=='schedule.query' and context.user_id==session.key.user_id
                return SimpleNamespace(status='SUCCESS',backend_confirmed=True,data={'items':[
                    dict(id='1',title='FixtureA',starts_at=args.from_iso,ends_at=args.to_iso),
                    dict(id='2',title='FixtureB',starts_at=args.from_iso,ends_at=args.to_iso)]})
        text='Hôm nay tôi có bận không?'
        request=LLMRequest(session.key,'turn',text,'System',(),LLMSettings())
        result=await handle_native_tool_calls(request,(NativeToolCall('id','schedule_query','{}'),),
            AudioContext(deadline=None),session=session,schedule=Schedule(),
            calendar_workflow=CalendarVoiceWorkflow(),voice_session_id='voice',allowed_tools={'schedule.query'})
        assert 'FixtureA' in result[0]['reply'] and 'FixtureB' in result[0]['reply']
        assert not result[0]['terminal'] and not result[0]['mutated']
    asyncio.run(run())


def test_native_write_tool_only_prepares_existing_confirmation_workflow():
    from types import SimpleNamespace
    from app.services.live_local import handle_native_tool_calls
    from app.services.calendar_voice import CalendarVoiceWorkflow
    async def run():
        session=SimpleNamespace(key=make_conversation().key,valid=True)
        executed=[]
        class Schedule:
            async def prepare_confirmation(self,operation,payload,context,request_context):
                assert operation=='create' and payload['title']=='học lập trình'
                return {'pending_id':'test-proposal-only'}
            async def execute(self,tool,args,context,**kwargs):
                executed.append(tool)
                assert tool=='event.check_conflict'
                return SimpleNamespace(status='SUCCESS',data={'has_conflict':False,'conflict_version':'a'*64})
        text='Tạo lịch học lập trình ngày mai từ 9 giờ sáng đến 10 giờ sáng.'
        request=LLMRequest(session.key,'turn',text,'System',(),LLMSettings())
        flow=CalendarVoiceWorkflow(schedule_query_only=False)
        result=await handle_native_tool_calls(request,(NativeToolCall('id','event_create_proposal',
            '{"title":"học lập trình"}'),),AudioContext(deadline=None),session=session,
            schedule=Schedule(),calendar_workflow=flow,voice_session_id='voice',
            allowed_tools={'event.create'},proposals=True)
        assert result[0]['terminal'] and not result[0]['mutated']
        assert executed==['event.check_conflict'],result
        assert next(iter(flow._drafts.values()))['state']=='WAITING_CONFIRMATION'
    asyncio.run(run())
