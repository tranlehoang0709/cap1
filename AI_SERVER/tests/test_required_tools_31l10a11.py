import asyncio
import json
from dataclasses import replace
import httpx
import pytest
from pydantic import SecretStr
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.audio import TranscriptionResult
from app.models.llm import LLMRequest, LLMError, ProviderToolCall, ProviderDone, NativeToolCall
from app.personal_assistant.tool_registry import native_tool_definitions, native_conversation_result
from app.services.audio_context import AudioContext
from app.services.llm import LLMRunner
from tests.test_llm import make_conversation, make_turn
from app.personal_assistant.tool_registry import native_tool_analysis
from app.models.llm import Message
from app.personal_assistant.understanding import UnderstandingError


def test_required_contract_and_default_auto():
    c=make_conversation()
    request=LLMRequest(c.key,'turn','hello','System',(),LLMSettings())
    assert request.tool_choice=='auto'
    tools=native_tool_definitions(set(),controls=True)
    assert len(tools)==3 and replace(request,tools=tools,tool_choice='required').tool_choice=='required'
    for choice in ('required',{'type':'function','function':{'name':'conversation_reply'}},'none'):
        with pytest.raises(LLMError):replace(request,tool_choice=choice)


@pytest.mark.parametrize('name',['conversation_reply','clarification_request','unsupported_request'])
def test_dialogue_choices_are_terminal_without_backend_authority(name):
    call=NativeToolCall('call',name,json.dumps({'text':'A useful reply.'}))
    with pytest.raises(ValueError):native_conversation_result(call)
    result=native_conversation_result(call,enabled=True)
    assert result['terminal'] and not result['mutated']
    with pytest.raises(ValueError):native_conversation_result(NativeToolCall('bad',name,'{"text":"ok","confirmed":true}'),enabled=True)


def test_provider_sends_required_and_rejects_text_only_success():
    async def run():
        seen=[]
        async def respond(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'Done.'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n\n')
        adapter=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('offline')))
        adapter._model_id='fixture';adapter._client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
        request=LLMRequest(make_conversation().key,'turn','hello','System',(),LLMSettings(),tools=native_tool_definitions(set(),controls=True),tool_choice='required')
        try:
            with pytest.raises(LLMError):
                _=[e async for e in adapter.stream(request,AudioContext(deadline=None))]
            assert seen[0]['tool_choice']=='required'
        finally:await adapter.aclose()
    asyncio.run(run())


def test_required_dialogue_uses_one_inference_and_preserves_tool_history():
    async def run():
        requests=[]
        class Adapter:
            async def stream(self,request,context):
                requests.append(request)
                yield ProviderToolCall(NativeToolCall('call','conversation_reply','{"text":"A helpful answer."}'))
                yield ProviderDone(True,'tool_calls')
        async def handler(request,calls,context):
            assert request.tool_choice=='required'
            return [native_conversation_result(calls[0],enabled=True)]
        c=make_conversation();turn=make_turn()
        events=[e async for e in LLMRunner(LLMSettings()).stream(Adapter(),c,c.key,turn,
            TranscriptionResult('hello',True),'System',turn.audio.context,
            tools=native_tool_definitions(set(),controls=True),tool_handler=handler,tool_choice='required')]
        assert len(requests)==1 and events[-1].text=='A helpful answer.'
        await turn.aclose();c.release(turn)
        assert [m.role for m in c.history]==['user','assistant','tool','assistant']
    asyncio.run(run())


def test_required_sparse_create_and_case_grounding():
    tools=native_tool_definitions({'event.create','schedule.query'},proposals=True,controls=True)
    definition=next(t for t in tools if t['function']['name']=='event_create_proposal')
    assert 'start' not in definition['function']['parameters']['properties']
    req=LLMRequest(make_conversation().key,'turn','Ngày mai tôi có lịch gì?','System',(),LLMSettings(),tools=tools,tool_choice='required')
    result=native_tool_analysis(NativeToolCall('read','schedule_query','{"period_text":"ngày mai"}'),req,{'schedule.query'},controls=True)
    assert result.operations[0].entities.start.raw=='Ngày mai'


def test_clarification_context_uses_only_user_evidence():
    tools=native_tool_definitions({'event.create'},proposals=True,controls=True)
    history=(Message('user','Tạo lịch học nhiếp ảnh.'),Message('tool','{"status":"clarification_request"}',tool_call_id='clarify'),Message('assistant','Bạn muốn học bơi lúc nào?'))
    req=LLMRequest(make_conversation().key,'turn','Ngày 22/12/2026 từ 14:00 đến 15:00.','System',history,LLMSettings(),tools=tools,tool_choice='required')
    result=native_tool_analysis(NativeToolCall('create','event_create_proposal','{"title":"học nhiếp ảnh"}'),req,{'event.create'},proposals=True,controls=True)
    assert result.operations[0].entities.title=='học nhiếp ảnh'
    with pytest.raises((ValueError, UnderstandingError)):
        native_tool_analysis(NativeToolCall('bad','event_create_proposal','{"title":"học bơi"}'),req,{'event.create'},proposals=True,controls=True)
