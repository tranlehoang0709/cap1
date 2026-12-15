"""A spoken time answering "what time?" must reach the collecting calendar draft."""
import asyncio
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.models.llm import ConversationKey
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from app.personal_assistant.tool_boundary import TrustedToolContext


class Adapter:
    def __init__(self):
        self.calls = []

    async def execute(self, tool, *args, **kwargs):
        self.calls.append(tool)
        assert tool == 'event.check_conflict'
        return SimpleNamespace(status='SUCCESS', data={'has_conflict': False, 'conflict_version': 'a' * 64})

    async def prepare_confirmation(self, *args):
        return {'pending_id': 'pending-1'}


async def collecting_draft():
    flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 13, 14, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
    session = SimpleNamespace(valid=True, key=ConversationKey('9', 'supplement', '6'), delegation_token='fixture')
    ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
    adapter = Adapter()
    await flow.handle('Tạo lịch đi khám ngày mai', ctx, adapter, AudioContext(deadline=None))
    assert flow.collection_recovery_context(ctx)['missing'] == ('starts_at', 'ends_at')
    return flow, session, ctx, adapter


async def say(flow, session, adapter, text):
    audio = AudioContext(deadline=None)
    return await handle_local_voice_transcript(
        session, text, audio, adapter, flow, 'ws', native_mode=True, native_required=True)


@pytest.mark.parametrize('start_reply,end_reply', [
    ('bắt đầu lúc 10 giờ sáng ngày mai', 'kết thúc lúc 11 giờ sáng'),
    ('Lịch bắt đầu lúc 10 giờ sáng', '11 giờ sáng'),
    ('10 giờ sáng', '11 giờ sáng'),
    ('10 giờ sáng ngày mai.', 'đến 11 giờ sáng'),
    ('lúc 10 giờ sáng', 'Kết thúc 11 giờ sáng.'),
    ('lúc 10 giờ sáng', 'đến 11 giờ sáng ngày mai'),
])
def test_spoken_time_answers_fill_the_collecting_draft(start_reply, end_reply):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        reply = await say(flow, session, adapter, start_reply)
        assert reply is not None and 'kết thúc' in reply, (reply, flow._drafts)
        fields = flow.collection_recovery_context(ctx)['fields']
        assert fields['title'] == 'đi khám'
        assert fields['starts_at'].startswith('2026-12-14T10:00'), fields
        reply = await say(flow, session, adapter, end_reply)
        pending = flow.pending_confirmation_context(ctx)
        assert pending is not None, (reply, flow._drafts)
        assert pending['fields']['title'] == 'đi khám'
        assert pending['fields']['starts_at'].startswith('2026-12-14T10:00'), pending
        assert pending['fields']['ends_at'].startswith('2026-12-14T11:00'), pending
        assert adapter.calls == ['event.check_conflict']
    asyncio.run(run())


@pytest.mark.parametrize('text', ['đừng đặt lúc 10 giờ sáng', 'hủy lịch lúc 10 giờ sáng', 'hôm nay có gì vui'])
def test_other_speech_does_not_fill_the_time(text):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        await say(flow, session, adapter, text)
        draft = flow._drafts[flow._key(ctx)]
        assert not draft.get('starts_at') and draft['title'] == 'đi khám'
        assert adapter.calls == []
    asyncio.run(run())


@pytest.mark.parametrize('text', ['Tạo lịch đi khám bắt đầu lúc 10 giờ sáng ngày mai'])
def test_a_real_title_is_kept_when_the_start_word_is_used(text):
    parsed = CalendarVoiceWorkflow()._parse(text, partial=True)
    assert 'đi khám' in parsed['title'], parsed
    assert parsed['starts_at'][11:16] == '10:00'


@pytest.mark.parametrize('start_reply,end_reply', [
    ('mươi giờ sáng', 'mười một giờ sáng'),
    ('mươi giờ buổi sáng', 'kết thúc lúc mười một giờ sáng'),
    ('Mười giờ sáng.', 'đến mười một giờ trưa'),
    ('bắt đầu lúc mười giờ sáng ngày mai', 'mươi một giờ sáng'),
])
def test_hours_transcribed_as_words_fill_the_draft(start_reply, end_reply):
    test_spoken_time_answers_fill_the_collecting_draft(start_reply, end_reply)


def test_a_range_spoken_in_words_is_read_like_digits():
    parsed = CalendarVoiceWorkflow()._parse(
        'Tạo lịch đi khám ngày mai từ mười giờ đến mười một giờ sáng', partial=True)
    assert parsed['title'] == 'đi khám', parsed
    assert (parsed['starts_at'][11:16], parsed['ends_at'][11:16]) == ('10:00', '11:00'), parsed


@pytest.mark.parametrize('text,expected', [
    ('mươi giờ sáng', '10 giờ sáng'),
    ('hai mươi giờ', '20 giờ'),
    ('lúc mười lăm giờ', 'lúc 15 giờ'),
    ('mỗi ngày học một giờ', 'mỗi ngày học một giờ'),
    ('lịch xem mười giờ vàng', 'lịch xem mười giờ vàng'),
    ('lúc mười giờ rưỡi', 'lúc mười giờ rưỡi'),
    ('thứ ba giờ chiều', 'thứ ba giờ chiều'),
])
def test_only_clock_readings_are_turned_into_digits(text, expected):
    assert CalendarVoiceWorkflow._spoken_clock(text) == expected


@pytest.mark.parametrize('text', ['11 giờ', 'mười một giờ'])
def test_an_hour_without_morning_or_evening_stays_unfilled(text):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        await say(flow, session, adapter, text)
        assert not flow._drafts[flow._key(ctx)].get('starts_at') and adapter.calls == []
    asyncio.run(run())


@pytest.mark.parametrize('text', ['Bắt đầu lúc 7 giờ.', 'Bắt đầu vào buổi sáng lúc 7 giờ và kết thúc 8 giờ.'])
@pytest.mark.parametrize('kind', ['new', 'query'])
def test_a_time_that_was_not_understood_is_asked_again(text, kind):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        audio = AudioContext(deadline=None)
        # The model gets the pending draft first, and what it answers does not supply a time.
        assert await handle_local_voice_transcript(
            session, text, audio, adapter, flow, 'ws', native_mode=True, native_required=True) is None
        reply = await audio.native_pending_dispatch(SimpleNamespace(
            kind=kind, operations=(), entities=SimpleNamespace(start=None, content=None), independent_analysis=None))
        assert 'Lịch bắt đầu lúc mấy giờ' in reply and 'từ 7 giờ sáng đến 8 giờ sáng' in reply, reply
        assert not flow._drafts[flow._key(ctx)].get('starts_at') and adapter.calls == []
    asyncio.run(run())


def test_a_duration_answer_for_a_draft_without_its_end_does_not_crash_the_turn():
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        await say(flow, session, adapter, '10 giờ sáng')
        reply = await say(flow, session, adapter, 'Kéo dài một tiếng.')
        pending = flow.pending_confirmation_context(ctx)
        assert pending is not None, (reply, flow._drafts)
        assert pending['fields']['ends_at'].startswith('2026-12-14T11:00'), pending
    asyncio.run(run())


@pytest.mark.parametrize('text', ['Thôi để sau đi.', 'Để sau nha.', 'Thôi khỏi nha.'])
def test_putting_the_collecting_draft_off_stops_it(text):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        await say(flow, session, adapter, text)
        assert flow._key(ctx) not in flow._drafts
        assert adapter.calls == []
    asyncio.run(run())
