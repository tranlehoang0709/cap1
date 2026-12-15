"""Web chat must clarify invalid semantic output without executing tools."""
import asyncio
import httpx
import pytest
from test_local_chat import local_app, TOKEN
from app.personal_assistant.understanding import IntentUnderstanding, UnderstandingError

@pytest.mark.parametrize('content', [
    'Giúp tôi lên kế hoạch cho hôm nay',
    'giup toi tao ke hoach hoc python',
])
def test_invalid_interpretation_asks_for_clarification(monkeypatch, content):
    app, fake = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    async def invalid(*args, **kwargs):
        raise UnderstandingError('invalid_interpretation')
    monkeypatch.setattr(IntentUnderstanding, 'analyze', invalid)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.post('/internal/pa08-chat', headers={'X-AI-Tool-Service': TOKEN},
                json={'user_id':'diagnostic', 'session_id':'sample', 'content':content,
                      'delegation':'opaque-backend-delegation'})
            assert response.status_code == 200, response.text
            body = response.json()
            assert body['tool'] is None and body['grounded'] is False
            assert body['clarification_required'] is True
            assert 'Chưa thực hiện thao tác nào' in body['content']
            assert not fake.requests
    asyncio.run(run())

@pytest.mark.parametrize('reason', ['ungrounded_time', 'ungrounded_source',
                                    'invalid_calendar_date', 'ambiguous_calendar_date', None])
def test_web_calendar_request_stops_before_second_generation(monkeypatch, reason):
    from types import SimpleNamespace
    app, fake = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    async def analyze(*args, **kwargs):
        if reason:
            raise UnderstandingError(reason)
        return SimpleNamespace(operations=[SimpleNamespace(feature='PA-01', action='create')])
    monkeypatch.setattr(IntentUnderstanding, 'analyze', analyze)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.post('/internal/pa08-chat', headers={'X-AI-Tool-Service':TOKEN},
                json={'user_id':'diagnostic','session_id':'sample','stream':True,
                      'content':'tao cần lịch học toán ngày mai lúc 9am đến 10 am',
                      'delegation':'opaque-backend-delegation'})
            assert response.status_code == 200
            body = response.json()
            assert body['tool'] is None and body['grounded'] is False
            if reason:
                assert body['clarification_required']
            else:
                assert 'Thêm sự kiện' in body['content'] and 'chưa tạo' in body['content']
            assert not fake.requests
    asyncio.run(run())

def test_inference_failure_still_returns_service_error(monkeypatch):
    app, _ = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    async def unavailable(*args, **kwargs):
        raise UnderstandingError('incomplete_output')
    monkeypatch.setattr(IntentUnderstanding, 'analyze', unavailable)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.post('/internal/pa08-chat', headers={'X-AI-Tool-Service':TOKEN},
                json={'user_id':'diagnostic','session_id':'sample','content':'hello',
                      'delegation':'opaque-backend-delegation'})
            assert response.status_code == 503
    asyncio.run(run())
