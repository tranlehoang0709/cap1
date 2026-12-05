import asyncio

import pytest

from app.core.llm_config import LLMSettings
from app.models.audio import TranscriptionResult
from app.models.llm import (LLMError, NativeToolCall, ProviderDelta, ProviderDone,
                            ProviderToolCall, TextChunk)
from app.services.llm import LLMRunner
from tests.test_llm import make_conversation, make_turn
from tests.test_native_tools_31l9a import TOOLS


@pytest.mark.parametrize('mode', ['mixed', 'timeout', 'cancel', 'truncated', 'trailing'])
def test_native_uncommitted_text_never_reaches_tts(mode):
    async def run():
        emitted=[]; executed=[]; closed=[]
        class Adapter:
            async def stream(self,request,context):
                try:
                    yield ProviderDelta('Đã lưu lịch. ')
                    if mode=='mixed':
                        yield ProviderToolCall(NativeToolCall('id','schedule_query','{}'))
                        yield ProviderDone(True,'tool_calls')
                    elif mode=='timeout':
                        from app.models.audio import AudioError, ErrorCode
                        raise AudioError(ErrorCode.TIMEOUT)
                    elif mode=='cancel': raise asyncio.CancelledError()
                    elif mode=='truncated': yield ProviderDone(False,'token_limit')
                    else:
                        yield ProviderDone(True,'completed')
                        yield ProviderDelta('Unexpected data.')
                finally: closed.append(True)
        async def handler(*args):
            executed.append(True)
            return [dict(status='read',reply='No events.')]
        conv=make_conversation();turn=make_turn();runner=LLMRunner(LLMSettings())
        try:
            try:
                async for e in runner.stream(Adapter(),conv,conv.key,turn,
                        TranscriptionResult('query',True),'System',turn.audio.context,
                        tools=TOOLS,tool_handler=handler):
                    if isinstance(e,TextChunk):emitted.append(e)
            except (LLMError,asyncio.CancelledError):pass
            assert not emitted
            assert not executed
            assert closed and not runner._slots.locked()
        finally: await turn.aclose();conv.release(turn,interrupted=True)
    asyncio.run(run())


@pytest.mark.parametrize('native',[False,True])
def test_text_only_release_boundary_and_stream_close(native):
    async def run():
        closed=[]; finished=[]
        class Adapter:
            async def stream(self,request,context):
                try:
                    yield ProviderDelta('Xin chào. ')
                    finished.append(True)
                    yield ProviderDone(True,'completed')
                finally:closed.append(True)
        conv=make_conversation();turn=make_turn()
        async def handler(*args):raise AssertionError('No tool requested')
        stream=LLMRunner(LLMSettings()).stream(Adapter(),conv,conv.key,turn,
            TranscriptionResult('hello',True),'System',turn.audio.context,
            tools=TOOLS if native else (),tool_handler=handler if native else None)
        try:
            first=await anext(stream)
            assert isinstance(first,TextChunk) and first.tts_safe
            assert bool(closed)==native and bool(finished)==native
            rest=[e async for e in stream]
            assert rest[-1].complete
        finally:await stream.aclose();await turn.aclose();conv.release(turn)
    asyncio.run(run())


def test_native_read_continuation_is_checked_before_any_text_is_released():
    async def run():
        closed=[];executed=[]
        class Adapter:
            async def stream(self,request,context):
                try:
                    if not request.continuation:
                        yield ProviderToolCall(NativeToolCall('id','schedule_query','{}'))
                        yield ProviderDone(True,'tool_calls')
                    else:
                        assert request.history[-1].role=='tool'
                        yield ProviderDelta('Không có lịch. ')
                        yield ProviderDone(True,'completed')
                finally:closed.append(True)
        async def handler(*args):
            assert len(closed)==1
            executed.append(True)
            return [dict(status='workflow_read',reply='Không có lịch.',mutated=False)]
        conv=make_conversation();turn=make_turn()
        try:
            async for event in LLMRunner(LLMSettings()).stream(Adapter(),conv,conv.key,turn,
                    TranscriptionResult('query',True),'System',turn.audio.context,
                    tools=TOOLS,tool_handler=handler):
                if isinstance(event,TextChunk):assert len(closed)==2 and executed
        finally:await turn.aclose();conv.release(turn)
    asyncio.run(run())


@pytest.mark.parametrize('tail',['tool_calls','length'])
def test_real_provider_fragmented_mixed_stream_has_no_tts_or_execution(tail):
    async def run():
        import json
        import httpx
        from pydantic import SecretStr
        from app.clients.local.llama import LlamaServerAdapter
        from app.core.runtime_config import LocalLLMSettings
        packets=[{'choices':[{'delta':{'content':'Đã lưu lịch. '}}]},
            {'choices':[{'delta':{'tool_calls':[{'index':0,'id':'call','type':'function',
                'function':{'name':'schedule_','arguments':'{"qu'}}]}}]},
            {'choices':[{'delta':{'tool_calls':[{'index':0,'function':{'name':'query',
                'arguments':'ery":"today"}'}}]}}]},
            {'choices':[{'delta':{},'finish_reason':tail}]}]
        async def respond(request):
            if request.url.path.endswith('/models'):
                return httpx.Response(200,json={'data':[{'id':'fixture'}]})
            return httpx.Response(200,text=''.join('data: '+json.dumps(p)+'\n\n' for p in packets)+'data: [DONE]\n\n')
        provider=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('fixture')))
        provider._client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
        conv=make_conversation();turn=make_turn();emitted=[];executed=[]
        async def handler(*args):
            executed.append(True)
            return [dict(status='read',reply='No events.')]
        try:
            with pytest.raises(LLMError):
                async for e in LLMRunner(LLMSettings(model='fixture')).stream(provider,conv,conv.key,
                        turn,TranscriptionResult('query',True),'System',turn.audio.context,
                        tools=TOOLS,tool_handler=handler):
                    if isinstance(e,TextChunk):emitted.append(e)
            assert not emitted and not executed
        finally:await provider.aclose();await turn.aclose();conv.release(turn,interrupted=True)
    asyncio.run(run())
