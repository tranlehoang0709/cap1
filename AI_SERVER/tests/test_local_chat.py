import asyncio
import json
import time

import httpx

from app.models.llm import ProviderDelta, ProviderDone, Usage

TOKEN = "L" * 43


def test_nova_preview_is_bound_to_idle_robot_and_ack(monkeypatch):
    from types import SimpleNamespace
    from app.models.llm import ConversationKey
    from app.services.reminder_voice import ReminderNotifyConsumer, take_notify_audio
    app, _ = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    async def run():
        sent=[]
        async def synthesize(request, context):
            yield SimpleNamespace(payload=b'packet')
        async def send(event):
            sent.append(event)
            assert take_notify_audio(event['attempt']).startswith(b'OggS')
            assert take_notify_audio(event['attempt']) is None
            ack=dict(event,state='completed')
            consumer.acknowledge(dict(ack,attempt='wrong'))
            assert not consumer.current[2].done()
            assert await consumer.preview('test')=='busy'
            consumer.acknowledge(ack)
        session=SimpleNamespace(valid=True,key=ConversationKey('2','s','3'))
        orch=SimpleNamespace(reminder_adapter=None,tts=SimpleNamespace(synthesize=synthesize),tts_config=SimpleNamespace())
        consumer=ReminderNotifyConsumer(session,orch,SimpleNamespace(json=send),SimpleNamespace(correlation_id='s'),'https://local',lambda:idle)
        app.state.nova_previews={('2','3'):consumer}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
            path='/internal/robot/nova-preview'
            data=dict(user_id='2',device_id='3',pose='wave')
            assert (await c.post(path,json=data)).status_code==401
            c.headers['X-AI-Tool-Service']=TOKEN
            assert (await c.post(path,json=dict(data,text='injected'))).status_code==422
            assert (await c.post(path,json=dict(data,user_id='1'))).json()['status']=='offline'
            idle=False
            assert (await c.post(path,json=data)).json()['status']=='busy'
            idle=True
            assert (await c.post(path,json=data)).json()['status']=='completed'
            assert (await c.post(path,json=data)).json()['status']=='busy'
            assert len(sent)==1 and sent[0]['session_id']=='s'
    asyncio.run(run())


class RecordingLocalLLM:
    def __init__(self):
        self.requests = []

    async def discover_model(self):
        return "ggml-org/gemma-4-e4b-it-GGUF:Q4_0"

    async def stream(self, request, context, *, enable_thinking=None):
        assert enable_thinking is False
        self.requests.append(request)
        yield ProviderDelta(f"Lượt {len(request.history) // 2 + 1}: {request.transcript}")
        yield ProviderDone(True, "completed", Usage(10, 4, 14))


def local_app(monkeypatch):
    monkeypatch.setenv("AI_RUNTIME", "local")
    monkeypatch.setenv("LOCAL_LLM_API_KEY", "llama-key")
    monkeypatch.setenv("LOCAL_LLM_CHAT_TOKEN", TOKEN)
    from app.main import create_app
    app = create_app()
    fake = RecordingLocalLLM()
    app.state.local_llm = fake
    return app, fake


def test_local_chat_three_turns_isolated_by_user_and_session(monkeypatch):
    app, fake = local_app(monkeypatch)

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.post("/local/chat", json={"user_id": "u", "session_id": "s",
                "content": "xin chào", "stream": False})).status_code == 401
            headers = {"Authorization": "Bearer " + TOKEN}
            for content in ("Tôi tên An", "Tôi tên gì?", "Hãy nhắc lại"):
                response = await client.post("/local/chat", headers=headers,
                    json={"user_id": "u", "session_id": "s", "content": content, "stream": False})
                assert response.status_code == 200
                assert response.json()["model"].endswith(":Q4_0")
                assert response.json()["usage"]["total_tokens"] == 14
            other = await client.post("/local/chat", headers=headers,
                json={"user_id": "u", "session_id": "other", "content": "Tôi là ai?", "stream": False})
            assert other.status_code == 200
    asyncio.run(run())
    assert [len(item.history) for item in fake.requests] == [0, 2, 4, 0]
    assert fake.requests[2].history[0].text == "Tôi tên An"


def test_local_chat_sse_stream(monkeypatch):
    app, _ = local_app(monkeypatch)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/local/chat", headers={"Authorization": "Bearer " + TOKEN},
                json={"user_id": "u", "session_id": "s", "content": "Chào", "stream": True})
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            assert "event: delta" in response.text and "event: done" in response.text
    asyncio.run(run())


def test_backend_history_restores_after_cache_loss_without_cross_user_context(monkeypatch):
    app,fake=local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN',TOKEN)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            payload={'user_id':'2','session_id':'web_conv_42','content':'What did I say?',
                     'history':[{'role':'user','content':'My project is Orion'},{'role':'assistant','content':'Understood'}]}
            denied=await client.post('/local/chat',headers={'Authorization':'Bearer '+TOKEN},json=payload)
            assert denied.status_code==400
            reply=await client.post('/internal/pa08-chat',headers={'X-AI-Tool-Service':TOKEN},json=payload)
            assert reply.status_code==200
            assert fake.requests[-1].history[0].text=='My project is Orion'
            other=await client.post('/local/chat',headers={'Authorization':'Bearer '+TOKEN},json={'user_id':'3','session_id':'web_conv_42','content':'Hello'})
            assert other.status_code==200 and not fake.requests[-1].history
    asyncio.run(run())


def test_history_refresh_preserves_pending_and_rejects_concurrent_claim():
    from pydantic import BaseModel
    from app.services.local_chat import LocalChatSessions
    from app.models.llm import Message,LLMError
    import pytest
    class Pending(BaseModel):
        revision:int
        confirmed:bool=False
    async def run():
        sessions=LocalChatSessions(max_sessions=4,max_turns=20,max_history_chars=10000,ttl_seconds=300)
        await sessions.claim('2','conversation')
        await sessions.save_pending('2','conversation',Pending(revision=3))
        await sessions.finish('2','conversation','Create request','Which time?')
        history=await sessions.claim('2','conversation',initial_history=(Message('user','Verified context'),))
        assert history[0].text=='Verified context'
        pending=await sessions.pending('2','conversation')
        assert pending.revision==3 and not pending.confirmed
        with pytest.raises(LLMError):await sessions.claim('2','conversation',initial_history=())
        assert await sessions.pending('3','conversation') is None
    asyncio.run(run())


def test_web_streams_once_without_tools_even_with_legacy_delegation(monkeypatch):
    app, fake = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN',TOKEN)
    async def stream(request, context, *, enable_thinking=None):
        fake.requests.append(request)
        assert not request.tools and not request.pending_context
        assert request.config.max_output_tokens == 2048
        yield ProviderDelta('**Xin ch\u00e0o**')
        yield ProviderDone(True,'completed',Usage(20,4,24))
    fake.stream=stream
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            reply=await client.post('/internal/pa08-chat',headers={'X-AI-Tool-Service':TOKEN},
                json={'user_id':'2','session_id':'web_conv_42','content':'Hi','stream':True,'delegation':'test'})
            assert reply.text.count('event: delta') == reply.text.count('event: done') == 1
            assert 'conversation_reply' not in reply.text
            assert len(fake.requests)==1
    asyncio.run(run())


def test_web_required_returns_only_validated_reply_once(monkeypatch):
    from app.models.llm import NativeToolCall, ProviderToolCall
    app, fake = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    async def stream(request, context, **kwargs):
        fake.requests.append(request)
        assert request.tool_choice == 'required'
        assert {t['function']['name'] for t in request.tools} == {
            'conversation_reply','clarification_request','unsupported_request',
            'schedule_query','planning_query','task_unfinished_query','reporting_query','itinerary_draft','memory_card'}
        yield ProviderToolCall(NativeToolCall('id','conversation_reply',json.dumps({'text':'**Hello**'})))
        yield ProviderDone(True,'tool_calls',Usage(100,12,112))
    fake.stream=stream
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            headers={'X-AI-Tool-Service':TOKEN}
            payload=dict(user_id='2', session_id='web_conv_42', content='Hi',stream=True,required_tools=True)
            assert (await client.post('/internal/pa08-chat',headers=headers,json=payload)).status_code == 403
            reply=await client.post('/internal/pa08-chat',headers=headers,json=dict(payload,delegation='test'))
            assert reply.text.count('event: done') == reply.text.count('event: delta') == 1
            assert json.loads(reply.text.split('data: ')[1].splitlines()[0])['content']=='**Hello**'
            assert len(fake.requests)==1
    asyncio.run(run())


def test_web_itinerary_is_only_an_editable_proposal():
    import pytest
    from app.api.local_chat import _itinerary_reply
    from app.models.llm import NativeToolCall
    draft = dict(destination='calendar', title='Du lịch', activities=[dict(title='Tham quan')])
    def render():
        return _itinerary_reply(NativeToolCall('id','itinerary_draft',json.dumps(draft)))
    assert 'chưa lưu' in render() and '"start":""' in render()
    draft['confirmed'] = True
    with pytest.raises(ValueError):
        render()


def test_web_unsupported_cannot_claim_a_saved_change(monkeypatch):
    from app.models.llm import NativeToolCall, ProviderToolCall
    app, fake = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    async def stream(request, context, **kwargs):
        yield ProviderToolCall(NativeToolCall('id', 'unsupported_request',
            json.dumps({'text': 'Đã cập nhật thành công'})))
        yield ProviderDone(True, 'tool_calls', Usage(100, 12, 112))
    fake.stream = stream
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.post('/internal/pa08-chat', headers={'X-AI-Tool-Service': TOKEN},
                json=dict(user_id='2', session_id='web_conv_42', content='Đổi giờ', stream=True,
                          required_tools=True, delegation='test'))
            answer = json.loads(response.text.split('event: done')[1].split('data: ')[1])['content']
            assert 'chưa thực hiện' in answer and 'thành công' not in answer
    asyncio.run(run())


def test_web_draft_normalizes_days_without_changing_the_review_card():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.api.local_chat import _itinerary_reply
    from app.models.llm import NativeToolCall
    now = datetime(2026, 12, 29, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
    def reply(day):
        draft = dict(destination='plan', title='Study', activities=[
            dict(title='Study', day=day, start='18:00', end='19:00')])
        return _itinerary_reply(NativeToolCall('id','itinerary_draft',json.dumps(draft)), now)
    for day in ('Thứ Hai tuần sau', '2027-01-04', 'ngày 4 tháng 1 năm 2027'):
        assert json.loads(reply(day).splitlines()[3])['activities'] == [
            dict(title='Study', start='2027-01-04T18:00', end='2027-01-04T19:00')]
    for day in ('tuần sau', '2027-02-30', '2027-01-04, 2027-01-05'):
        assert 'aiva-itinerary' not in reply(day)


def _draft_reply(history, content, **activity):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.api.local_chat import _itinerary_reply
    from app.models.llm import Message, NativeToolCall
    draft = dict(destination='calendar', title='Lịch', activities=[
        {**dict(title='Đi học', day='2026-12-17', start='07:00', end='09:00'), **activity}])
    return _itinerary_reply(NativeToolCall('id', 'itinerary_draft', json.dumps(draft)),
        datetime(2026, 12, 16, 14, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),
        tuple(Message(role, text) for role, text in history), content)


def test_web_draft_asks_for_an_end_time_nobody_gave():
    said = [('user', 'đi học ngày mai lúc 7h sáng'), ('assistant', 'Bạn học ngày nào?')]
    assert _draft_reply(said, 'ngày 17/12/2026') == 'Bạn muốn «Đi học» kết thúc lúc mấy giờ?'
    assert 'kết thúc lúc mấy giờ' in _draft_reply(said, 'học tiếng Anh ngày 17/12')
    assert 'kết thúc lúc mấy giờ' in _draft_reply([('assistant', 'Mình có thể gợi ý lịch trình.')], 'học 7h sáng mai')
    memory = 'Thông tin cá nhân: [{"value":"ngủ lúc 9h"}]\nYêu cầu hiện tại: học 7h sáng mai'
    assert 'kết thúc lúc mấy giờ' in _draft_reply([], memory)
    for answer in ('9h', '9', 'chín giờ', 'đến 9 giờ sáng', '7-9h', 'học 2 tiếng', 'bạn tự chọn giờ đi'):
        assert 'aiva-itinerary' in _draft_reply(said, answer), answer
    assert 'aiva-itinerary' in _draft_reply(said, '8 rưỡi', end='08:30')
    assert 'aiva-itinerary' in _draft_reply(said, '9 giờ kém 15', end='08:45')
    assert 'aiva-itinerary' in _draft_reply([('assistant', 'Gợi ý: 07:00 - 09:00 học')], 'lưu giúp mình')


def test_web_draft_reads_short_dates_and_the_previous_card():
    card = _draft_reply([], '7h đến 9h')
    def start(reply):
        return json.loads(reply.splitlines()[3])['activities'][0]['start']
    for day in ('17/12', 'ngày 17/12', '17 tháng 12', 'Thứ Năm, 17/12', 'Thứ Năm ngày 17/12/2026',
                'Thứ Năm (17-12-2026)', 'ngày mai, 2026-12-17', '2026-12-17T07:00'):
        assert start(_draft_reply([], '7h đến 9h', day=day)) == '2026-12-17T07:00'
    assert start(_draft_reply([], '7h đến 9h', day='3/1')) == '2027-01-03T07:00'
    assert 'ngày cụ thể' in _draft_reply([], '7h đến 9h', day='31/2')
    history = [('assistant', card), ('user', 'xác nhận'), ('assistant', 'Chưa lưu.')]
    save = 'Lưu thành kế hoạch từ lịch trình ngay phía trên. Soạn bản nháp.'
    assert start(_draft_reply(history, save, day='')) == '2026-12-17T07:00'
    assert start(_draft_reply(history, save, day='', title='Buổi học')) == '2026-12-17T07:00'
    assert start(_draft_reply(history, save, day='như trên')) == '2026-12-17T07:00'
    assert 'ngày cụ thể' in _draft_reply(history, 'đổi ngày giúp mình', day='như trên')
    # A different activity must not silently inherit an old date.
    assert 'ngày cụ thể' in _draft_reply(history, 'đá bóng 7h đến 9h', day='', title='Đá bóng')


def test_web_typed_confirmation_returns_the_card_without_saving(monkeypatch):
    from app.api.local_chat import _confirms_draft
    from app.models.llm import NativeToolCall, ProviderToolCall
    for text in ('xác nhận lưu lịch', 'Dữ liệu: []\nYêu cầu hiện tại: lưu lịch', 'Lưu đi', 'ok lưu vào lịch giúp mình nhé', 'Đồng ý.'):
        assert _confirms_draft(text), text
    for text in ('không lưu', 'lưu lúc 8h', 'xóa lịch', 'Lưu vào lịch từ lịch trình ngay phía trên. Soạn lại.'):
        assert not _confirms_draft(text), text
    app, fake = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    async def stream(request, context, **kwargs):
        yield ProviderToolCall(NativeToolCall('id', 'unsupported_request', json.dumps({'text': 'Đã lưu'})))
        yield ProviderDone(True, 'tool_calls', Usage(100, 12, 112))
    fake.stream = stream
    card = _draft_reply([], '7h đến 9h')
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.post('/internal/pa08-chat', headers={'X-AI-Tool-Service': TOKEN},
                json=dict(user_id='2', session_id='web_conv_43', content='xác nhận lưu lịch',
                          required_tools=True, delegation='test',
                          history=[dict(role='user', content='học 7h đến 9h'), dict(role='assistant', content=card)]))
            assert response.json()['content'] == card
    asyncio.run(run())


def test_web_read_question_is_not_a_name():
    from app.api.local_chat import _WEB_READS
    from app.models.llm import ConversationKey, LLMRequest, LLMSettings, NativeToolCall
    from app.personal_assistant.tool_registry import native_tool_analysis, native_tool_definitions
    for name, text, target in (
        ('planning_query', 'Liệt kê các kế hoạch đã lưu của tôi.', None),
        ('task_unfinished_query', 'Các công việc chưa hoàn thành của tôi', None),
        ('schedule_query', 'Hôm nay tôi có bận không?', None),
        ('planning_query', 'Xem kế hoạch học đàn', 'học đàn'),
    ):
        args = {'query': text}
        if target:
            args['target_query'] = target
        request = LLMRequest(ConversationKey('2', 'web_conv_42', 'web'), 'turn', text,
                             'Test', (), LLMSettings(model='local'),
                             tools=tuple(native_tool_definitions(_WEB_READS)), tool_choice='required')
        call = NativeToolCall('id', name, json.dumps(args))
        op, = native_tool_analysis(call, request, _WEB_READS).operations
        assert op.entities.target_query == target


def test_web_auto_allows_only_reads_and_streams_text_in_one_request(monkeypatch):
    app, fake = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            payload = dict(user_id='2', session_id='web_conv_42', content='Hi',stream=True,auto_tools=True)
            headers = {'X-AI-Tool-Service':TOKEN}
            denied = await client.post('/internal/pa08-chat', headers=headers,json=payload)
            assert denied.status_code == 403
            reply = await client.post('/internal/pa08-chat',headers=headers,json=dict(payload,delegation='test'))
            assert reply.text.count('event: done') == 1
            req, = fake.requests
            assert req.tool_choice == 'auto' and req.config.max_output_tokens == 2048
            assert {t['function']['name'] for t in req.tools} == {
                'schedule_query','planning_query','task_unfinished_query','reporting_query'}
    asyncio.run(run())


def test_web_chat_preserves_visible_text_at_token_limit(monkeypatch):
    app, fake = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)

    async def limited(request, context, *, enable_thinking=None):
        yield ProviderDelta('Bước đầu tiên.')
        yield ProviderDone(False, 'token_limit', Usage(56, 256, 312))

    fake.stream = limited
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            reply = await client.post('/internal/pa08-chat', headers={'X-AI-Tool-Service': TOKEN},
                json={'user_id': '2', 'session_id': 'web_conv_42', 'content': 'Explain', 'stream': False})
            assert reply.status_code == 200
            assert reply.json()['content'].startswith('Bước đầu tiên.')
            assert 'giới hạn' in reply.json()['content']
            assert reply.json()['truncated'] is True
    asyncio.run(run())


def test_incomplete_generation_logs_reason_without_private_content(monkeypatch, caplog):
    app, fake = local_app(monkeypatch)

    async def incomplete(request, context, *, enable_thinking=None):
        assert enable_thinking is False
        yield ProviderDone(False, 'token_limit', Usage(56, 256, 312))

    fake.stream = incomplete

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.post('/local/chat', headers={'Authorization': 'Bearer ' + TOKEN},
                json={'user_id': 'u', 'session_id': 's', 'content': 'private-content'})
            assert response.status_code == 503
            assert response.json() == {'detail': 'provider_error'}

    asyncio.run(run())
    records = [r for r in caplog.records if getattr(r, 'event', None) == 'local_chat_incomplete']
    assert len(records) == 1 and records[0].reason == 'token_limit'
    assert records[0].status == 'empty'
    assert 'private-content' not in caplog.text and TOKEN not in caplog.text


def test_llama_openai_compatible_sse_contract(monkeypatch):
    from pydantic import SecretStr
    from app.clients.local.llama import LlamaServerAdapter
    from app.core.llm_config import LLMSettings
    from app.core.runtime_config import LocalLLMSettings
    from app.models.llm import ConversationKey, LLMRequest, Message
    from app.services.audio_context import AudioContext

    bodies = []
    def respond(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "actual-gemma-id"}]})
        bodies.append(json.loads(request.content))
        stream = ('data: {"choices":[{"delta":{"content":"Xin "},"finish_reason":null}]}\n\n'
                  'data: {"choices":[{"delta":{"content":"chào"},"finish_reason":"stop"}]}\n\n'
                  'data: {"choices":[],"usage":{"prompt_tokens":8,"completion_tokens":2,"total_tokens":10}}\n\n'
                  'data: [DONE]\n\n').encode()
        return httpx.Response(200, content=stream, headers={"content-type": "text/event-stream"})

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(
        **kwargs, transport=httpx.MockTransport(respond)))
    settings = LocalLLMSettings(api_key=SecretStr("key"), max_retries=0)
    adapter = LlamaServerAdapter(settings)
    request = LLMRequest(ConversationKey("u", "s", "d"), "turn", "Chào",
        "Trả lời hữu ích", (Message("user", "Tên tôi là An"), Message("assistant", "Đã nhớ")),
        LLMSettings(_env_file=None, model="actual-gemma-id"))

    async def run():
        return [event async for event in adapter.stream(request,
            AudioContext(deadline=time.monotonic() + 5))]
    events = asyncio.run(run())
    assert "".join(event.text for event in events if isinstance(event, ProviderDelta)) == "Xin chào"
    assert events[-1] == ProviderDone(True, "completed", Usage(8, 2, 10))
    assert bodies[0]["model"] == "actual-gemma-id"
    assert bodies[0]["messages"][0]["role"] == "system"
    from dataclasses import replace
    for channel, voice, cap in [('web', False, 2048), ('device', True, 768), ('local-text', False, 256)]:
        request = replace(request, key=ConversationKey('u','s',channel),
            config=request.config.model_copy(update={'max_output_tokens':2048,'voice_chat_streaming':voice}))
        asyncio.run(run())
        assert bodies[-1]['max_tokens'] == cap
    assert bodies[0]["messages"][1]["content"] == "Tên tôi là An"


def test_llama_reuses_client_and_model_discovery(monkeypatch):
    from pydantic import SecretStr
    from app.clients.local.llama import LlamaServerAdapter
    from app.core.runtime_config import LocalLLMSettings

    calls = []
    clients = []
    original = httpx.AsyncClient

    def respond(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"data": [{"id": "actual-gemma-id"}]})

    def factory(**kwargs):
        client = original(**kwargs, transport=httpx.MockTransport(respond))
        clients.append(client)
        return client

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    adapter = LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr("key"), max_retries=0))

    async def run():
        assert await adapter.discover_model() == "actual-gemma-id"
        assert await adapter.discover_model() == "actual-gemma-id"
        await adapter.aclose()

    asyncio.run(run())
    assert len(clients) == 1
    assert calls == ["/v1/models"]
    assert clients[0].is_closed


def test_llama_generations_from_two_sessions_wait_for_each_other(monkeypatch):
    """B580 16/12: a robot turn and a second robot turn at the same instant both
    failed with llama's "Context size has been exceeded" (one shared 8k KV)."""
    from pydantic import SecretStr
    from app.clients.local.llama import LlamaServerAdapter
    from app.core.llm_config import LLMSettings
    from app.core.runtime_config import LocalLLMSettings
    from app.models.llm import ConversationKey, LLMError, LLMRequest
    from app.services.audio_context import AudioContext

    active, peak = [0], [0]

    async def respond(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gemma"}]})
        active[0] += 1
        peak[0] = max(peak[0], active[0])
        await asyncio.sleep(.05)
        active[0] -= 1
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=(
            'data: {"choices":[{"delta":{"content":"Dạ"},"finish_reason":"stop"}]}\n\n'
            'data: [DONE]\n\n').encode())

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(
        **kwargs, transport=httpx.MockTransport(respond)))
    settings = LocalLLMSettings(api_key=SecretStr("key"), max_retries=0)
    request = LLMRequest(ConversationKey("u", "s", "d"), "turn", "Chào", "Trả lời", (),
                         LLMSettings(_env_file=None, model="gemma"))

    async def turn(adapter, deadline=5):
        return [event async for event in adapter.stream(
            request, AudioContext(deadline=time.monotonic() + deadline))]

    async def run():
        first, second = LlamaServerAdapter(settings), LlamaServerAdapter(settings)
        done = await asyncio.gather(turn(first), turn(second))
        assert all(events[-1] == ProviderDone(True, "completed", None) for events in done)
        # A turn that gives up while queued must not keep the server reserved.
        holder = asyncio.create_task(turn(first))
        await asyncio.sleep(.01)
        try:
            await turn(second, deadline=.01)
            raise AssertionError("queued turn should time out")
        except LLMError:
            pass
        await holder
        assert (await turn(second))[-1] == ProviderDone(True, "completed", None)

    asyncio.run(run())
    assert peak[0] == 1


def test_web_calendar_read_uses_the_users_words_when_the_arguments_fail(monkeypatch):
    # Web 17/12 21:43: "lịch trình ngày mai của tôi như thế nào" was answered
    # "nói rõ hơn" because the model's schedule_query arguments were refused.
    from datetime import datetime, timedelta
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo
    import app.api.local_chat as web
    import app.personal_assistant.tool_registry as registry
    from app.models.llm import ConversationKey, LLMRequest, LLMSettings, NativeToolCall
    from app.personal_assistant.tool_boundary import BackendToolReply
    from app.services.audio_context import AudioContext

    def refuse(*args, **kwargs):
        raise ValueError('Tool arguments must quote this user turn')
    monkeypatch.setattr(registry, 'native_tool_analysis', refuse)
    day = (datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')) + timedelta(days=1)).date().isoformat()
    calls = []

    class Backend:
        async def execute(self, tool, *args, **kwargs):
            calls.append(tool)
            return BackendToolReply('SUCCESS', {'items': [{
                'id': '1', 'title': 'học tiếng anh', 'status': 'scheduled',
                'starts_at': f'{day}T07:00:00+07:00', 'ends_at': f'{day}T08:00:00+07:00'}]})

    state = SimpleNamespace(pa_workflows=SimpleNamespace(boundary=SimpleNamespace(adapter=Backend())))
    said = 'lịch trình ngày mai của tôi như thế nào'
    data = SimpleNamespace(user_id='4', session_id='web_conv_19', delegation='test', content=said,
                           required_tools=True)
    request = LLMRequest(ConversationKey('4', 'web_conv_19', 'web'), 'turn', said, 'Test', (),
                         LLMSettings(model='local'))

    def read(name):
        return asyncio.run(web._web_read(state, data, request, NativeToolCall('id', name, '{}'),
                                         AudioContext(deadline=None)))
    reply = read('schedule_query')
    assert 'học tiếng anh' in reply and calls == ['schedule.query'], (reply, calls)
    # Other reads still ask again: only the calendar has a reader for the user's own words.
    assert read('planning_query') == 'Bạn có thể nói rõ hơn thông tin cần tra cứu không?'


def test_web_memory_card_keeps_only_the_users_words():
    from app.api.local_chat import _MEMORY_MARKER, _memory_card_reply
    from app.models.llm import NativeToolCall
    def card(args, said):
        reply = _memory_card_reply(NativeToolCall('id', 'memory_card', json.dumps(args)), said)
        return json.loads(reply[len(_MEMORY_MARKER):-4]) if reply.startswith(_MEMORY_MARKER) else reply
    said = 'sửa sở thích uống cà phê sữa thành uống trà sữa'
    assert card({'action': 'update', 'category': 'preference', 'target': 'uống cà phê sữa',
                 'content': 'uống trà sữa'}, said) == {
        'action': 'update', 'category': 'preference', 'target': 'uống cà phê sữa', 'content': 'uống trà sữa'}
    # A value the user never typed is never proposed for saving.
    assert card({'action': 'create', 'category': 'habit', 'target': '', 'content': 'chạy bộ buổi sáng'},
                'thêm thói quen của tôi') == 'Bạn muốn lưu nội dung gì?'
    assert card({'action': 'create', 'category': 'preference', 'target': '', 'content': 'thích ăn phở'},
                'tôi thích ăn phở')['content'] == 'ăn phở'
    assert card({'action': 'query', 'category': 'preference', 'target': '', 'content': 'x'},
                'sở thích của tôi là gì')['content'] == ''


def test_web_calendar_questions_typed_on_17_12(monkeypatch):
    # Web 17/12: "… đúng không" became part of the name, "ngày 20" was searched as a name,
    # free time and "dời lịch" were read as plain lists, and a bare date lost the question.
    from types import SimpleNamespace
    import app.api.local_chat as web
    from app.models.llm import ConversationKey, LLMRequest, LLMSettings, Message, NativeToolCall
    from app.personal_assistant.tool_boundary import BackendToolReply
    from app.services.audio_context import AudioContext
    asked = []

    class Backend:
        async def execute(self, tool, args, *rest, **kwargs):
            asked.append((args.from_iso[:10], args.to_iso[:10]))
            return BackendToolReply('SUCCESS', {'items': [{
                'id': '1', 'title': 'đi đá bóng với đám bạn', 'status': 'scheduled',
                'starts_at': '2027-01-08T17:00:00+07:00', 'ends_at': '2027-01-08T19:00:00+07:00'}]})

    state = SimpleNamespace(pa_workflows=SimpleNamespace(boundary=SimpleNamespace(adapter=Backend())))

    def read(said, history=()):
        data = SimpleNamespace(user_id='2', session_id='web_conv_1', delegation='test', content=said,
                               required_tools=True)
        request = LLMRequest(ConversationKey('2', 'web_conv_1', 'web'), 'turn', said, 'Test', tuple(history),
                             LLMSettings(model='local'))
        return asyncio.run(web._web_read(state, data, request, NativeToolCall('id', 'schedule_query', '{}'),
                                         AudioContext(deadline=None)))
    reply = read('ngày 8 tháng 1 năm 2027 tôi có lịch đi đá bóng đúng không')
    assert 'không thấy' not in reply and 'đi đá bóng với đám bạn' in reply, reply
    read('ngày 20 tôi có lịch gì')  # the next 20th, never a name search
    assert asked[-1][0][8:] == '20' and asked[-1][1][8:] == '21', asked
    free = read('ngày 8 tháng 1 năm 2027 tôi có thể đi uống cafe vào giờ nào')
    assert '06:00–17:00' in free and '19:00–23:00' in free, free
    assert read('dời lịch đi đá bóng ngày 8/1/2027 sang ngày 9/1/2027') == web._WEB_CANNOT_CHANGE
    history = [Message('user', 'tôi có thể đi uống cafe vào giờ nào'),
               Message('assistant', 'Bạn muốn tìm giờ rảnh vào ngày nào?')]
    assert '06:00–17:00' in read('ngày 8 tháng 1 năm 2027', history)
    history[-1] = Message('assistant', 'Bạn muốn xem lịch ngày nào? Hãy nói rõ ngày, tháng và năm.')
    assert '06:00–17:00' in read('ngày 8 tháng 1 năm 2027', history)


def test_web_never_says_it_saved_and_offers_the_card_instead():
    from app.api.local_chat import _CLAIMS_CHANGE, _MEMORY_MARKER, _unsaved_claim_reply
    assert _CLAIMS_CHANGE.search('Mình đã ghi nhận sở thích ăn phở của bạn vào thông tin cá nhân rồi nhé!')
    assert not _CLAIMS_CHANGE.search('Bạn thích ăn phở à? Món đó ngon lắm.')
    card = _unsaved_claim_reply('tôi thích ăn phở')
    assert card.startswith(_MEMORY_MARKER), card
    assert json.loads(card[len(_MEMORY_MARKER):-4]) == {
        'action': 'create', 'category': 'preference', 'target': '', 'content': 'ăn phở'}
    assert json.loads(_unsaved_claim_reply('mình hay chạy bộ buổi sáng')[len(_MEMORY_MARKER):-4])['category'] == 'habit'
    assert _unsaved_claim_reply('chào bạn') == 'Mình chưa lưu hay thay đổi dữ liệu nào trong cuộc trò chuyện này.'
