import asyncio

import pytest

from app.personal_assistant.tool_boundary import BackendToolReply
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript
from tests.test_multi_intent_dispatch import Fixture, task


@pytest.mark.parametrize('utterance', [
    'Hello! Bạn có thể giúp gì được cho tôi.',
    'Trợ lý có thể hỗ trợ những gì?',
])
def test_capability_question_admits_general_chat(utterance):
    fixture = Fixture([task(1, 'Report')])
    context = AudioContext(deadline=None)
    reply = asyncio.run(handle_local_voice_transcript(
        fixture.session, utterance, context, fixture.adapter,
        fixture.calendar, 'multi', understanding=fixture))
    assert reply is None
    assert context.general_chat_admission == (fixture.session.key, utterance)
    assert fixture.analyzer_calls == 0


@pytest.mark.parametrize('utterance', [
    'Hello, hôm nay đã có lịch trình gì?',
    'Ngày mai tôi còn có lịch nào không?',
])
def test_day_question_does_not_treat_question_as_title(utterance):
    fixture = Fixture([task(1, 'Report')])
    calls = []

    async def read(tool, args, *_, **kwargs):
        calls.append((tool, vars(args)))
        return BackendToolReply('SUCCESS', {'items': []})

    fixture.adapter.execute = read
    reply = asyncio.run(fixture.say(utterance))
    assert reply in ('Hôm nay bạn chưa có lịch.', 'Ngày mai bạn chưa có lịch.')
    assert calls[0][0] == 'schedule.query'
    assert set(calls[0][1]) == {'from_iso', 'to_iso'}
    assert fixture.analyzer_calls == 0
