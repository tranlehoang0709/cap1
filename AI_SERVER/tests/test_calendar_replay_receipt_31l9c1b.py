import asyncio
import httpx
import pytest
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.audio_context import AudioContext

@pytest.mark.parametrize('operation_id,expected',[('replay-test','UNAVAILABLE'),('op1','SUCCESS')])
def test_same_backend_replay_response_requires_valid_internal_operation_id(monkeypatch,operation_id,expected):
    async def run():
        calls=[]
        original=httpx.AsyncClient
        async def respond(request):
            calls.append(request)
            assert request.url.path=='/internal/tool-execution/event-create'
            return httpx.Response(201,json={'id':'86','replay':True})
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(respond),**kw))
        adapter=BackendScheduleAdapter('http://127.0.0.1:43000','fixture')
        context=TrustedToolContext('9','fresh','correlation',delegation_token='fixture',device_id='4',dialogue_ready=True)
        reply=await adapter.execute('event.create',{'idempotency_key':'unchanged'},context,
            operation_id=operation_id,request_context=AudioContext(deadline=None))
        assert reply.status==expected and len(calls)==1
        if expected=='SUCCESS':
            assert reply.data=={'id':'86','replay':True}
            assert reply.receipt.operation_id=='op1'
            assert b'unchanged' in calls[0].content
    asyncio.run(run())
