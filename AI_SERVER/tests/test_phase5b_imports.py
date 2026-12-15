"""Phase 5B item 2: error paths must not fail with NameError."""

import asyncio
import importlib
from types import SimpleNamespace

import httpx
import pytest

from app.personal_assistant.dialogue import DialogueManager
from app.services import live_local, voice_memory
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.local_chat import LocalChatSessions
from app.models.llm import ConversationKey


@pytest.mark.parametrize('module', [
    'app.services.calendar_voice', 'app.services.voice_memory', 'app.services.live_local'])
def test_modules_import(module):
    assert importlib.import_module(module)


def test_semantic_memory_match_failure_is_traced_and_reported(monkeypatch):
    async def explode(*args, **kwargs):
        raise RuntimeError('model unavailable')

    monkeypatch.setattr(voice_memory, '_semantic_memory_match_indices', explode)
    monkeypatch.setattr(voice_memory, '_returned_memory_rows',
                        lambda result: [{'key': 'preference.sport', 'value': 'cầu lông'}])
    monkeypatch.setattr(voice_memory, '_memory_group', lambda key: 'preference')
    monkeypatch.setattr(voice_memory, '_conflicting_memory_rows', lambda rows: False)
    operation = SimpleNamespace(
        entities=SimpleNamespace(category='preference', target_query='môn bơi'),
        memory=SimpleNamespace(query_fields=()))

    reply = asyncio.run(voice_memory._read_semantic_memory(
        SimpleNamespace(), operation, AudioContext(deadline=None),
        understanding=object(), model='fixture', read_result=SimpleNamespace()))

    assert reply == 'Tôi chưa thể xác minh thông tin phù hợp đã ghi nhớ lúc này.'


def test_recovered_memory_create_reports_http_failure_without_writing(monkeypatch):
    operation = SimpleNamespace(feature='PA-04', action='create', questions=())
    turn = SimpleNamespace(kind='new', independent_analysis=SimpleNamespace(operations=(operation,)))

    async def recovered(*args, **kwargs):
        return turn

    async def unreachable(*args, **kwargs):
        raise httpx.ConnectError('backend down')

    monkeypatch.setattr(DialogueManager, 'resolve_recovery', recovered)
    monkeypatch.setattr(live_local, 'voice_memory_create_from_semantic_analysis',
                        lambda analysis: ({'preference.drink': 'trà'}, True))
    monkeypatch.setattr(live_local, 'existing_memory_change', unreachable)

    async def run():
        flow = CalendarVoiceWorkflow()
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=1000,
                                     ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('7', 's', '9'), valid=True,
                                  delegation_token='d', _proof=SimpleNamespace(
                                      deviceUid='uid', credential=SimpleNamespace(
                                          get_secret_value=lambda: 'fixture')))
        context = live_local.TrustedToolContext('7', 's', 'c', device_id='9', dialogue_ready=True)
        flow._drafts[flow._key(context)] = {
            'state': 'WAITING_CONFIRMATION', 'operation': 'create', 'created': flow._now(),
            'title': 'fixture', 'starts_at': '2026-11-27T08:00:00+07:00',
            'ends_at': '2026-11-27T09:00:00+07:00', 'timezone': 'Asia/Ho_Chi_Minh'}
        return await live_local.handle_local_voice_transcript(
            session, 'Thôi, mình thích trà', AudioContext(deadline=None), object(),
            flow, 'c', DialogueManager(object(), None), sessions)

    assert asyncio.run(run()) == 'Chưa xác minh được thông tin đã lưu. Chưa có thay đổi nào được ghi.'
