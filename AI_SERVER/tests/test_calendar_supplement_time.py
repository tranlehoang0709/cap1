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


@pytest.mark.parametrize('text', ['Vào lúc 3 giờ.', 'Vào lúc 3 giờ sáng.', 'vào 3 giờ'])
def test_an_end_answer_with_vao_luc_fills_the_end_not_the_start(text):
    # Board 2026-12-16: "Vào lúc 3 giờ sáng" replaced the 2:20 start instead of filling the end.
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 16, 1, 16, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        session = SimpleNamespace(valid=True, key=ConversationKey('9', 'supplement', '6'), delegation_token='fixture')
        ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        adapter = Adapter()
        await flow.handle('Hãy đặt lịch đi ngủ vào lúc 2 giờ 20 buổi sáng ngày hôm nay.', ctx, adapter, AudioContext(deadline=None))
        assert flow.collection_recovery_context(ctx)['missing'] == ('ends_at',)
        await say(flow, session, adapter, text)
        draft = flow._drafts[flow._key(ctx)]
        assert str(draft['starts_at']).startswith('2026-12-16T02:20'), draft
        assert str(draft['ends_at']).startswith('2026-12-16T03:00'), draft
    asyncio.run(run())


def _night_flow():
    flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 16, 1, 24, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
    ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
    return flow, ctx


def test_the_start_minute_is_not_read_as_a_duration_and_a_stray_o_keeps_the_title():
    # Board 2026-12-16: "2 giờ 26 phút sáng ở hôm nay" gave no title and an end at 2:52.
    async def run():
        flow, ctx = _night_flow()
        reply = await flow.handle('Hãy đặt lịch đi ngủ vào lúc 2 giờ 26 phút sáng ở hôm nay.', ctx, Adapter(), AudioContext(deadline=None))
        recovery = flow.collection_recovery_context(ctx)
        assert recovery['missing'] == ('ends_at',), (reply, recovery)
        assert recovery['fields']['title'] == 'đi ngủ'
        assert recovery['fields']['starts_at'].startswith('2026-12-16T02:26')
    asyncio.run(run())


def test_a_spoken_duration_still_sets_the_end():
    flow, _ = _night_flow()
    parsed = flow._parse('Tạo lịch đi bộ lúc 6 giờ sáng ngày mai kéo dài 30 phút.')
    assert parsed['title'] == 'đi bộ'
    assert parsed['starts_at'].endswith('06:00:00+07:00') and parsed['ends_at'].endswith('06:30:00+07:00')


# Batch g1 (2026-12-16): spoken answers with fillers and STT slips, through the same collecting draft.
@pytest.mark.parametrize('answer,field,expected', [
    ('Ngày 23 tháng 12 nha.', 'date', '2026-12-23'),
    ('Vào lúc 7 giờ tối đi.', 'starts_at', '2026-12-14T19:00'),
    ('Kiểu buổi sáng lúc 8 giờ ấy.', 'starts_at', '2026-12-14T08:00'),
    ('Gương tầm 9 giờ sáng á.', 'starts_at', '2026-12-14T09:00'),
    ('Lúc 9 giờ 30 phút sáng nhé.', 'starts_at', '2026-12-14T09:30'),
])
def test_a_date_or_start_answer_with_fillers_fills_the_draft(answer, field, expected):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        if field == 'date':
            flow._drafts[flow._key(ctx)].pop('date', None)
        await say(flow, session, adapter, answer)
        assert str(flow._drafts[flow._key(ctx)].get(field)).startswith(expected), flow._drafts[flow._key(ctx)]
    asyncio.run(run())


@pytest.mark.parametrize('answer,end', [
    ('Kéo dài 1 tiếng nga.', '11:00'),
    ('Ờ chắc là đến 11 giờ thôi.', '11:00'),
    ('Tầm 1 tiếng dưới á.', '11:30'),
    ('Kết thúc lúc 11 giờ sáng nhà.', '11:00'),
    ('Đến 10 giờ 45 phút sáng.', '10:45'),
    ('Ừm đến tầm 11 giờ rưỡi sáng nha.', '11:30'),
])
def test_an_end_answer_with_fillers_and_stt_slips_fills_the_end(answer, end):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        await say(flow, session, adapter, '10 giờ sáng')
        await say(flow, session, adapter, answer)
        draft = flow._drafts[flow._key(ctx)]
        assert str(draft.get('ends_at'))[11:16] == end, draft
    asyncio.run(run())


@pytest.mark.parametrize('answer,title', [
    ('Là lịch đi khám răng á.', 'đi khám răng'),
    ('Tên là họp lớp nha.', 'họp lớp'),
    ('Lịch ăn tối với gia đình đó.', 'ăn tối với gia đình'),
    ('À cứ gọi là đi chợ thôi.', 'đi chợ'),
    ('Kiểu là tập thể dục ấy.', 'tập thể dục'),
])
def test_a_name_answer_with_fillers_is_read_as_the_name(answer, title):
    flow = CalendarVoiceWorkflow()
    draft = {'operation': 'create', 'state': 'COLLECTING_INFO', 'date': '2026-12-22',
             'starts_at': '2026-12-22T09:00:00+07:00'}
    assert flow.collecting_answer(draft, answer) == f'đặt tên là {title}'


@pytest.mark.parametrize('answer', ['Thôi hủy đi nha.', 'Tên là 9 giờ', 'Không phải', 'Lịch ngày mai thì sao'])
def test_other_speech_is_not_read_as_a_name(answer):
    flow = CalendarVoiceWorkflow()
    draft = {'operation': 'create', 'state': 'COLLECTING_INFO', 'date': '2026-12-22',
             'starts_at': '2026-12-22T09:00:00+07:00'}
    assert flow.collecting_answer(draft, answer) is None


def test_a_filled_name_answer_keeps_the_rest_of_the_draft():
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 16, 3, 0, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        session = SimpleNamespace(valid=True, key=ConversationKey('9', 'supplement', '6'), delegation_token='fixture')
        ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        adapter = Adapter()
        await flow.handle('Tạo lịch lúc 9 giờ sáng ngày 22 tháng 12', ctx, adapter, AudioContext(deadline=None))
        assert flow.collection_recovery_context(ctx)['missing'][0] == 'title'
        await say(flow, session, adapter, 'Là lịch đi khám răng á.')
        fields = flow.collection_recovery_context(ctx)['fields']
        assert fields['title'] == 'đi khám răng' and fields['starts_at'].startswith('2026-12-22T09:00'), fields
    asyncio.run(run())


@pytest.mark.parametrize('answer,ends', [
    ('Chắc tầm 1 tiếng thôi.', '2026-12-15T00:00'), ('Chất đầm 1 tiếng thôi.', '2026-12-15T00:00'),
    ('Kéo dài 90 phút nha.', '2026-12-15T00:30'), ('Đến 12 giờ đêm nhé.', '2026-12-15T00:00'),
    ('Tới 6 giờ sáng nha.', '2026-12-15T06:00'),
])
def test_an_end_after_midnight_is_understood(answer, ends):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        await say(flow, session, adapter, 'lúc 11 giờ tối')
        reply = await say(flow, session, adapter, answer)
        pending = flow.pending_confirmation_context(ctx)
        assert pending is not None, (reply, flow._drafts)
        assert pending['fields']['starts_at'].startswith('2026-12-14T23:00'), pending
        assert pending['fields']['ends_at'].startswith(ends), pending
    asyncio.run(run())


@pytest.mark.parametrize('text', ['Tôi hủy đi nhà.', 'Thôi hủy đi nha.'])
def test_a_bare_stop_drops_the_collecting_draft(text):
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        await say(flow, session, adapter, text)
        assert flow._key(ctx) not in flow._drafts and adapter.calls == []
    asyncio.run(run())


@pytest.mark.parametrize('text,title', [
    ('Mình muốn tạo lịch chạy bộ vào lúc 5 giờ 30 phút sáng ngày 26 tháng 12 á.', 'chạy bộ'),
    ('Cường đặt lịch lúc 7 giờ tối ngày 24 tháng 12 giúp mình.', None),
])
def test_fillers_neither_hide_nor_become_the_title(text, title):
    parsed = CalendarVoiceWorkflow(
        clock=lambda: datetime(2026, 12, 13, 14, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))._parse(text, partial=True)
    assert parsed['title'] == title and parsed['starts_at'], parsed


def test_a_free_worded_clarification_keeps_the_create_draft():
    from app.models.llm import NativeToolCall
    from app.services.live_local import handle_native_tool_calls

    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 13, 14, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        key = ConversationKey('9', 'supplement', '6')
        session = SimpleNamespace(valid=True, key=key, delegation_token='fixture')
        ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        request = SimpleNamespace(key=key, transcript='Tạo lịch lúc 2 giờ chiều ngày 28 tháng 12.', tool_choice='required')
        call = NativeToolCall('c1', 'clarification_request', '{"text": "Bạn muốn tạo lịch cho hoạt động gì?"}')
        adapter = Adapter()
        result = await handle_native_tool_calls(
            request, [call], AudioContext(deadline=None), session=session, schedule=adapter, calendar_workflow=flow,
            voice_session_id='ws', allowed_tools={'event.create'}, proposals=True, controls=True)
        assert 'tên' in result[0]['reply'] and not result[0]['mutated'], result
        assert flow._drafts[flow._key(ctx)]['starts_at'].startswith('2026-12-28T14:00')
        await say(flow, session, adapter, 'Kiểu là tập thể dục ấy.')
        assert flow._drafts[flow._key(ctx)]['title'] == 'tập thể dục'
        assert adapter.calls == []
    asyncio.run(run())


async def dialog(*turns):
    flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 16, 11, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
    session = SimpleNamespace(valid=True, key=ConversationKey('9', 'supplement', '6'), delegation_token='fixture')
    ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
    adapter = Adapter()
    await flow.handle(turns[0], ctx, adapter, AudioContext(deadline=None))
    for turn in turns[1:]:
        await say(flow, session, adapter, turn)
    return flow._drafts[flow._key(ctx)]


@pytest.mark.parametrize('end', ['2 tiếng nha.', 'Đến 8 giờ tối nha.', 'Kéo dài 120 phút.'])
def test_an_hour_said_before_its_day_moves_to_that_day(end):
    draft = asyncio.run(dialog('Tạo lịch gặp bạn lúc 6 giờ chiều', 'Ngày 26 tháng 12 nhé.', end))
    assert draft['starts_at'].startswith('2026-12-26T18:00') and draft['ends_at'].startswith('2026-12-26T20:00'), draft


def test_times_given_while_the_name_is_asked_are_kept():
    draft = asyncio.run(dialog('Tạo lịch ngày 29 tháng 12', 'Lúc 9 giờ 30 phút sáng nhé.',
                               'Đến 10 giờ 30 phút sáng.', 'Là lịch đi khám bệnh nha.'))
    assert draft['title'] == 'đi khám bệnh', draft
    assert draft['starts_at'].startswith('2026-12-29T09:30') and draft['ends_at'].startswith('2026-12-29T10:30'), draft


@pytest.mark.parametrize('first,answer,field,value', [
    ('Tạo lịch thăm bà ngày 24 tháng 12', 'Cưng tầm 9 giờ sáng á.', 'starts_at', '2026-12-24T09:00'),
    ('Tạo lịch đi xem phim lúc 8 giờ tối', 'Càng ngày 25 tháng 12 đó.', 'date', '2026-12-25'),
    ('Tạo lịch đi siêu thị ngày 22 tháng 12', 'Ở lúc 4 giờ chiều đi.', 'starts_at', '2026-12-22T16:00'),
])
def test_misheard_lead_fillers_do_not_hide_the_answer(first, answer, field, value):
    draft = asyncio.run(dialog(first, answer))
    assert str(draft[field]).startswith(value), draft


@pytest.mark.parametrize('heard,title,start,end', [
    (['Tạo lịch đi xem phim lúc 8 giờ tối nga.', 'Càng ngày 25 tháng 10 hài đó.', 'Tới 10 sợ tôi nhé.'],
     'đi xem phim', '2026-12-25T20:00', '2026-12-25T22:00'),
    (['Tạo lịch họp nhóm lúc 9 giờ sáng ngày 22 tháng 12 nhé.', 'Hưng chắc đầm 2 tiếng thôi.'],
     'họp nhóm', '2026-12-22T09:00', '2026-12-22T11:00'),
    (['Đặc liệt học tiếng anh ngày 23 tháng 12 nhé.', 'Ta lúc 7 giờ tối đó.', 'Tới 8 giờ giới tôi nha.'],
     'học tiếng anh', '2026-12-23T19:00', '2026-12-23T20:30'),
])
def test_voice_run_g5_as_it_was_heard_fills_the_whole_draft(heard, title, start, end):
    from app.clients.local.stt import restore_session_word
    draft = asyncio.run(dialog(*map(restore_session_word, heard)))
    assert draft['title'] == title, draft
    assert draft['starts_at'].startswith(start) and draft['ends_at'].startswith(end), draft


@pytest.mark.parametrize('command,kept', [
    ('Tạo lịch lúc 2 giờ chiều ngày 28 tháng 12.', None),
    ('Tạo lịch học tiếng anh lúc 2 giờ chiều ngày 28 tháng 12.', 'học tiếng anh'),
])
def test_the_whole_command_is_never_the_event_name(command, kept):
    """Voice run g3a01: the model sent the full sentence as title and the robot offered to save it."""
    from app.core.llm_config import LLMSettings
    from app.models.llm import LLMRequest, NativeToolCall
    from app.services.live_local import handle_native_tool_calls
    import json

    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 16, 11, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        key = ConversationKey('9', 'supplement', '6')
        session = SimpleNamespace(valid=True, key=key, delegation_token='fixture')
        ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        request = LLMRequest(key, 'turn', command, 'System', (), LLMSettings())
        call = NativeToolCall('c1', 'event_create_proposal', json.dumps({'title': command}))
        result = await handle_native_tool_calls(
            request, [call], AudioContext(deadline=None), session=session, schedule=Adapter(), calendar_workflow=flow,
            voice_session_id='ws', allowed_tools={'event.create'}, proposals=True, controls=True)
        draft = flow._drafts[flow._key(ctx)]
        assert draft.get('title') == kept and draft['starts_at'].startswith('2026-12-28T14:00'), (result, draft)
        if kept is None:
            await say(flow, session, Adapter(), 'Kiểu là tập thể dục ấy.')
            assert flow._drafts[flow._key(ctx)]['title'] == 'tập thể dục'
    asyncio.run(run())


def test_a_stop_with_nothing_waiting_says_nothing_was_saved():
    async def run():
        flow, session, ctx, adapter = await collecting_draft()
        await say(flow, session, adapter, 'Thôi hủy đi nha.')
        reply = await say(flow, session, adapter, 'Thôi hủy đi nha.')
        assert 'chưa lưu' in reply and adapter.calls == [], reply
    asyncio.run(run())


@pytest.mark.parametrize('answer', [
    'Bắt đầu vào lúc 10 giờ sáng và kết thúc lúc 11 giờ sáng.',
    'Bắt đầu vào 10 giờ sáng và kết thúc lúc 11 giờ sáng nha.',
    'Ờ bắt đầu lúc 10 giờ sáng, kết thúc lúc 11 giờ.',
    'Từ 10 giờ sáng đến 11 giờ sáng nhé.',
])
def test_one_answer_with_start_and_end_fills_both(answer):
    """Board 16/12 22:49: this answer got "chưa nghe rõ" twice; the start alone was then understood."""
    draft = asyncio.run(dialog('Tạo lịch học tiếng anh ngày 20 tháng 12', answer))
    assert draft['starts_at'].startswith('2026-12-20T10:00') and draft['ends_at'].startswith('2026-12-20T11:00'), draft


@pytest.mark.parametrize('turns, start, end', [
    (('Tạo lịch tập yoga lúc 6 giờ tối', 'Mấy 5 tháng 1 đó.', '1 tiếng thôi nhá.'), '2027-01-05T18:00', '2027-01-05T19:00'),
    (('Tạo lịch gọi điện cho mẹ lúc 8 giờ tối ngày 27 tháng 12', '30 phút thời.'), '2026-12-27T20:00', '2026-12-27T20:30'),
    (('Tạo lịch họp lớp lúc 9 giờ sáng ngày 3 tháng 1', '2 tiếng thời.'), '2027-01-03T09:00', '2027-01-03T11:00'),
    (('Tạo lịch đi chạy bộ ngày 31 tháng 12', 'Kiểu 5 giờ rưỡi sáng ấy.', '1 tiếng thôi.'), '2026-12-31T05:30', '2026-12-31T06:30'),
])
def test_misheard_fillers_in_answers_still_fill_the_draft(turns, start, end):
    """Sim 17/12 (g7a09/a11/a05r/a06): "ngày"→"mấy", "thôi"→"thời", "kiểu … ấy" made the robot ask again."""
    draft = asyncio.run(dialog(*turns))
    assert str(draft.get('starts_at', '')).startswith(start) and str(draft.get('ends_at', '')).startswith(end), draft


@pytest.mark.parametrize('answer', ['Cơm 1 tiếng thôi.', 'Hơm 60 phút nha.'])
def test_one_misheard_lead_word_before_the_amount_is_dropped(answer):
    """Sim 17/12 g7a13: "Ừm 1 tiếng thôi" heard as "Cơm 1 tiếng thôi." got "chưa nghe rõ giờ"."""
    draft = asyncio.run(dialog('Tạo lịch đọc sách lúc 9 giờ tối ngày 8 tháng 1', answer))
    assert str(draft.get('ends_at', '')).startswith('2027-01-08T22:00'), draft


def test_a_negation_before_the_amount_is_kept():
    draft = asyncio.run(dialog('Tạo lịch đọc sách lúc 9 giờ tối ngày 8 tháng 1', 'Không 1 tiếng đâu.'))
    assert not draft.get('ends_at'), draft


def test_a_misheard_nha_after_the_date_keeps_the_title():
    """Sim 17/12 g7a16: "… ngày 11 tháng 1 đa." ("nha" heard as "đa") made the robot ask for the title."""
    draft = asyncio.run(dialog('Tạo lịch đi đám cưới lúc 11 giờ trưa ngày 11 tháng 1 đa.'))
    assert draft.get('title') == 'đi đám cưới', draft


@pytest.mark.parametrize('answer', ['Cả không đổi sang 8 giờ sáng đi.', 'À không, đổi sang 8 giờ sáng đi.',
                                    'Ta không 8 giờ sáng mới đúng.'])
def test_a_new_start_said_while_the_end_is_asked_moves_the_start(answer):
    """Sim 17/12 g7a14/g7a05r: the start correction got "chưa nghe rõ giờ" and was lost."""
    draft = asyncio.run(dialog('Đặt lịch sửa xe lúc 7 giờ sáng ngày 9 tháng 1', answer))
    assert str(draft.get('starts_at')).startswith('2027-01-09T08:00') and not draft.get('ends_at'), draft


def test_rưỡi_heard_as_giữ_is_still_half_an_hour():
    """Sim 17/12 g7a19: "1 tiếng rưỡi nha" heard as "1 tiếng giữ nhà." got "chưa nghe rõ giờ"."""
    draft = asyncio.run(dialog('Tạo lịch học đàn lúc 5 giờ chiều ngày 14 tháng 1', '1 tiếng giữ nhà.'))
    assert str(draft.get('ends_at')).startswith('2027-01-14T18:30'), draft


def test_a_day_written_as_ten_and_units_is_one_number():
    """Sim 17/12 g7a20: STT wrote "ngày mười lăm" as "ngày 10 5"; the robot asked for the date."""
    draft = asyncio.run(dialog('Tạo lịch đi khám sức khoẻ lúc 8 giờ sáng ngày 10 5 tháng 1 nga.'))
    assert str(draft.get('starts_at')).startswith('2027-01-15T08:00'), draft


def test_a_full_create_command_said_while_a_name_is_asked_keeps_its_name():
    # Board 17/12: a broken draft was waiting for its name; the full command was asked "tên là gì?" again.
    draft = asyncio.run(dialog('Tạo lịch học tiếng Anh ngày 21 tháng 12 lúc 7 giờ sáng.',
                               'Tạo lịch bắt đầu lúc 7 giờ sáng và kết thúc vào lúc 9 giờ sáng.',
                               'Lịch học tiếng Anh.',
                               'Tạo lịch học tiếng anh ngày 21 tháng 12 lúc 7 giờ sáng và kết thúc lúc 8 giờ sáng.'))
    assert draft['title'].casefold() == 'học tiếng anh', draft
    assert draft['starts_at'].startswith('2026-12-21T07:00') and draft['ends_at'].startswith('2026-12-21T08:00'), draft


@pytest.mark.parametrize('bare', ['Đồng ý.', 'Ok.', 'Đồng ý lưu.'])
def test_an_overlap_is_never_saved_over_and_the_nearest_free_slot_is_offered(bare):
    # 18/12: an overlap must not be saved over; the robot offers a free slot of the same length.
    from tests.test_calendar_entity_boundary import RecordingSchedule

    class Busy(RecordingSchedule):
        async def execute(self, tool, args, context, **kwargs):
            result = await super().execute(tool, args, context, **kwargs)
            if tool == 'event.check_conflict' and str(args.get('starts_at', '')).startswith('2026-12-22T14:00'):
                result.data.update(has_conflict=True, conflict_version='c' * 64)
            return result

    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 17, 17, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        adapter = Busy([{'id': 'busy', 'title': 'họp lớp', 'status': 'scheduled',
                         'starts_at': '2026-12-22T14:00:00+07:00', 'ends_at': '2026-12-22T16:00:00+07:00'}])
        asked = await flow.handle('Tạo lịch họp nhóm ngày 22 tháng 12 từ 2 giờ chiều đến 4 giờ chiều.',
                                  ctx, adapter, AudioContext(deadline=None))
        draft = flow._drafts[flow._key(ctx)]
        assert 'trùng' in asked and 'dù trùng' not in asked and 'đề xuất' in asked, asked
        # 12:00 and 16:00 are both two hours away; the later one is offered.
        assert draft['starts_at'].startswith('2026-12-22T16:00') and draft['ends_at'].startswith('2026-12-22T18:00')
        assert draft['state'] == 'WAITING_CONFIRMATION' and not draft.get('allow_conflict')
        assert not [tool for tool, _ in adapter.calls if tool == 'event.create']
        reply = await flow.handle(bare, ctx, adapter, AudioContext(deadline=None))
        created = [args for tool, args in adapter.calls if tool == 'event.create']
        assert len(created) == 1 and created[0]['starts_at'].startswith('2026-12-22T16:00'), (reply, created)
    asyncio.run(run())


def test_consent_to_overlap_still_never_saves_over():
    from tests.test_calendar_entity_boundary import RecordingSchedule

    class Full(RecordingSchedule):
        async def execute(self, tool, args, context, **kwargs):
            result = await super().execute(tool, args, context, **kwargs)
            if tool == 'event.check_conflict':
                result.data.update(has_conflict=True, conflict_version='c' * 64)
            return result

    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 17, 17, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        adapter = Full([{'id': 'busy', 'title': 'họp lớp', 'status': 'scheduled',
                         'starts_at': '2026-12-22T06:00:00+07:00', 'ends_at': '2026-12-22T23:00:00+07:00'}])
        await flow.handle('Tạo lịch họp nhóm ngày 22 tháng 12 từ 2 giờ chiều đến 4 giờ chiều.',
                          ctx, adapter, AudioContext(deadline=None))
        for said in ('Lưu dù trùng.', 'Đồng ý.'):
            reply = await flow.handle(said, ctx, adapter, AudioContext(deadline=None))
            assert 'Không thể lưu đè' in reply, reply
        assert not [tool for tool, _ in adapter.calls if tool == 'event.create']
    asyncio.run(run())


def test_the_speaker_is_not_part_of_a_new_event_name():
    flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 17, 17, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
    parsed = flow._parse('Tạo lịch ngày mai tôi đi học toán vào lúc 7 giờ sáng và kết thúc lúc 9 giờ sáng.', partial=True)
    assert parsed['title'] == 'đi học toán', parsed
    assert parsed['starts_at'].startswith('2026-12-18T07:00') and parsed['ends_at'].startswith('2026-12-18T09:00')


@pytest.mark.parametrize('said,title,starts,ends', [
    # Board 17/12 19:52: "buổi tối" at the end hid both the name and the hour.
    ('Tạo lịch học toán lúc 8 giờ 5 phút ngày hôm nay cho tôi buổi tối.', 'học toán', '2026-12-16T20:05:00+07:00', None),
    ('Tạo lịch học toán lúc 8 giờ ngày mai vào buổi sáng nhé.', 'học toán', '2026-12-17T08:00:00+07:00', None),
    ('Tạo lịch học toán lúc 8 giờ tối hôm nay buổi tối.', 'học toán', '2026-12-16T20:00:00+07:00', None),
    ('Tạo lịch học toán từ 7 giờ đến 9 giờ ngày mai buổi tối.', 'học toán',
     '2026-12-17T19:00:00+07:00', '2026-12-17T21:00:00+07:00'),
])
def test_a_part_of_the_day_said_at_the_end_belongs_to_the_hour(said, title, starts, ends):
    draft = asyncio.run(dialog(said))
    assert (draft.get('title'), draft.get('starts_at'), draft.get('ends_at')) == (title, starts, ends), draft


def test_board_18_12_start_and_end_wording_keeps_the_name_and_a_timed_name_answer_is_cut():
    # Board 18/12: "… bắt đầu từ 13 giờ và kết thúc lúc 14 giờ" lost the name, the robot kept
    # asking for it; "Đặt tên là lịch học toán bắt đầu từ lúc 13 giờ …" was not taken as the name.
    from app.clients.local.stt import restore_session_word
    from tests.test_calendar_entity_boundary import RecordingSchedule
    assert restore_session_word('Khuỷ bản nháp.') == 'Hủy bản nháp.'
    clock = lambda: datetime(2026, 12, 18, 0, 22, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
    flow = CalendarVoiceWorkflow(clock=clock)
    for said in ('Tạo lịch học tiếng Anh cho ngày hôm nay bắt đầu từ 13 giờ và kết thúc lúc 14 giờ.',
                 'Tạo lịch học tiếng Anh hôm nay bắt đầu từ 13 giờ và kết thúc lúc 14 giờ.',
                 'Tạo lịch học tiếng Anh bắt đầu từ 13 giờ và kết thúc lúc 14 giờ hôm nay.'):
        assert flow._parse(said, partial=True)['title'] == 'học tiếng Anh', said

    async def run():
        ctx = TrustedToolContext('9', 'supplement', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        adapter = RecordingSchedule()
        await flow.handle('Tạo lịch ngày hôm nay bắt đầu từ 13 giờ và kết thúc lúc 14 giờ.', ctx, adapter,
                          AudioContext(deadline=None))
        draft = flow._drafts[flow._key(ctx)]
        answer = 'Đặt tên là lịch học toán bắt đầu từ lúc 13 giờ và kết thúc lúc 14 giờ vào ngày hôm nay.'
        assert flow.collecting_answer(draft, answer) == 'đặt tên là học toán'
        await flow.handle(answer, ctx, adapter, AudioContext(deadline=None))
        assert flow._drafts[flow._key(ctx)]['title'] == 'học toán'
    asyncio.run(run())
