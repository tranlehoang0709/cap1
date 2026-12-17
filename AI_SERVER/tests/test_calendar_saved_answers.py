"""In native mode, the answer to a saved-event question must reach that draft."""
import asyncio
import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.personal_assistant.tool_registry import native_tool_definitions
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript, handle_native_tool_calls
from app.personal_assistant.tool_boundary import TrustedToolContext

MISHEARD = 'Đổi lịch chặp giảng viên ngày 5 tháng 1 năm 2027 sang 2 giờ chiều.'


def row(event_id, hour):
    return {'id': str(event_id), 'title': 'gặp giảng viên', 'version': 'b' * 64,
            'starts_at': f'2027-01-05T{hour:02d}:00:00+07:00',
            'ends_at': f'2027-01-05T{hour + 1:02d}:00:00+07:00'}


class Adapter:
    def __init__(self, rows):
        self.rows = rows

    def supports(self, tool):
        return True

    async def execute(self, tool, *args, **kwargs):
        data = ({'items': self.rows} if tool == 'event.query'
                else {'has_conflict': False, 'conflict_version': 'a' * 64})
        return SimpleNamespace(status='SUCCESS', data=data)

    async def prepare_confirmation(self, *args):
        return {'pending_id': 'pending-1'}


async def board(text, rows):
    flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 14, 10, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
    session = SimpleNamespace(valid=True, key=ConversationKey('9', 'saved', '6'), delegation_token='fixture')
    ctx = TrustedToolContext('9', 'saved', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
    adapter = Adapter(rows)
    await flow.handle(text, ctx, adapter, AudioContext(deadline=None))

    async def say(reply):
        audio = AudioContext(deadline=None)
        result = await handle_local_voice_transcript(
            session, reply, audio, adapter, flow, 'ws', native_mode=True, native_required=True)
        return result, audio

    def draft():
        return flow._drafts.get(flow._key(ctx))

    return draft, say


@pytest.mark.parametrize('answer', ['Gặp giảng viên.', 'Tên lịch là gặp giảng viên.'])
def test_the_title_answer_reaches_the_update_draft(answer):
    async def run():
        draft, say = await board(MISHEARD, [row(29, 9)])
        assert draft()['selection'] == 'fuzzy_candidate'
        reply, _ = await say(answer)
        assert reply and draft()['state'] != 'SELECTING_EVENT', (reply, draft())
    asyncio.run(run())


@pytest.mark.parametrize('command', [
    'Dời lịch gặp giảng viên sang ngày 8 tháng 1 năm 2027.',
    'Đời lịch gặp giảng viên sang ngày 8 tháng 1 năm 2027.',
    'Xóa lịch gặp giảng viên ngày 5 tháng 1 năm 2027.',
])
def test_a_restated_command_replaces_the_unprepared_draft(command):
    async def run():
        draft, say = await board(MISHEARD, [row(29, 9)])
        reply, audio = await say(command)
        assert draft() is None or draft()['state'] != 'CLARIFYING_UPDATE_TITLE', (reply, draft())
        # Nothing is left pending: the sentence is handled as a fresh request.
        assert getattr(audio, 'native_pending_snapshot', None) is None or draft() is not None
    asyncio.run(run())


def test_other_speech_keeps_the_title_question():
    async def run():
        draft, say = await board(MISHEARD, [row(29, 9)])
        await say('hôm nay có gì vui')
        assert draft()['state'] == 'SELECTING_EVENT' and not draft().get('pending_id')
    asyncio.run(run())


@pytest.mark.parametrize('answer', ['số 1', 'Chọn số một.', 'Lịch đầu tiên.'])
def test_an_ordinal_answer_chooses_among_saved_events(answer):
    async def run():
        draft, say = await board('Xóa lịch gặp giảng viên ngày 5 tháng 1 năm 2027.', [row(29, 9), row(30, 15)])
        assert draft()['state'] == 'SELECTING_EVENT', draft()
        reply, _ = await say(answer)
        assert reply and len(draft()['candidates']) == 1, (reply, draft())
    asyncio.run(run())


@pytest.mark.parametrize('answer,expected', [
    ('số 1', 'selected'),
    ('Xóa buổi số 2 của kế hoạch học tranh màu.', 'restarted'),
])
def test_the_saved_plan_list_is_answered_or_replaced(answer, expected):
    class Plans(Adapter):
        async def execute(self, tool, *args, **kwargs):
            return SimpleNamespace(status='SUCCESS', data={'plans': [
                {'id': '9', 'title': 'học tranh màu', 'status': 'active'}]})

        async def saved_plan_update(self, action, payload, *_):
            if payload['reference'] != 'học tranh màu':
                return {'matches': []}
            return {'pending_id': 'proof', 'preview': {
                'id': '9', 'title': 'học tranh màu', 'completed_sessions': 0, 'cancelling_sessions': 1,
                'tasks': 1, 'events': 1, 'reminders': 0, 'queued_deliveries': 0}}

    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 14, 10, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        session = SimpleNamespace(valid=True, key=ConversationKey('9', 'saved', '6'), delegation_token='fixture')
        ctx = TrustedToolContext('9', 'saved', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        adapter = Plans([])
        first = await flow.start_saved_plan_cancellation(
            'Xóa buổi số 4 của kế hoạch học trăn màu.', ctx, adapter, AudioContext(deadline=None))
        assert 'Bạn chọn số mấy' in first
        reply = await handle_local_voice_transcript(
            session, answer, AudioContext(deadline=None), adapter, flow, 'ws',
            native_mode=True, native_required=True)
        draft = flow._task_drafts[flow._key(ctx)]
        assert reply.startswith('Hủy buổi') and 'plan_matches' not in draft, (expected, reply, draft)
        assert draft['saved_plan']['session_number'] == (4 if expected == 'selected' else 2)

    asyncio.run(run())


def meeting(event_id=29, title='họp phụ huynh', hour=14):
    return dict(row(event_id, hour), title=title, version='b' * 64)


@pytest.mark.parametrize('command', [
    'Xóa lịch hoặc phụ huynh ngày 5 tháng 1 năm 2027.',
    'Xóa lịch học phụ huy ngày 5 tháng 1 năm 2027.',
])
def test_a_misheard_name_offers_the_saved_events_and_picks_none(command):
    async def run():
        draft, _ = await board(command, [meeting()])
        assert draft()['state'] == 'SELECTING_EVENT' and draft()['selection'] == 'fuzzy_candidate', draft()
        assert [item['title'] for item in draft()['candidates']] == ['họp phụ huynh']
        assert not draft().get('pending_id')
    asyncio.run(run())


def test_the_closest_names_are_offered_and_unrelated_ones_left_out():
    async def run():
        rows = [meeting(1, 'đi bơi', 7), meeting(2, 'họp phụ huynh', 14)]
        draft, say = await board('Xóa lịch hoặc phụ huynh ngày 5 tháng 1 năm 2027.', rows)
        assert [item['id'] for item in draft()['candidates']] == ['2']
        reply, _ = await say('Số một.')
        assert 'họp phụ huynh' in reply and draft()['pending_id'] == 'pending-1', reply
    asyncio.run(run())


@pytest.mark.parametrize('command', ['Xóa lịch mua vé.', 'Xóa lịch mua vé ngày 5 tháng 1 năm 2027.'])
def test_an_unrelated_name_finds_nothing(command):
    async def run():
        draft, _ = await board(command, [meeting()])
        assert draft() is None
    asyncio.run(run())


def refused_by_the_model_path(command, rows, name='event_delete_proposal'):
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 14, 10, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        session = SimpleNamespace(valid=True, key=ConversationKey('9', 'saved', '6'), delegation_token='fixture')
        ctx = TrustedToolContext('9', 'saved', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        allowed = {'event.delete', 'event.update'}
        request = LLMRequest(session.key, 'turn', command, 'System', (), LLMSettings(),
                             tools=native_tool_definitions(allowed, proposals=True, controls=True), tool_choice='required')
        # A time the user never said: the arguments are refused.
        call = NativeToolCall('c', name, json.dumps(
            {'target_selector': {'title': 'họp phụ huynh', 'time_text': '14 giờ'}, 'changes': {'start_text': '16 giờ'}}))
        result = await handle_native_tool_calls(
            request, (call,), AudioContext(deadline=None), session=session, schedule=Adapter(rows),
            calendar_workflow=flow, voice_session_id='ws', allowed_tools=allowed, proposals=True, controls=True)
        return result[0]['reply'], flow._drafts.get(flow._key(ctx))
    return asyncio.run(run())


def test_a_refused_delete_is_read_again_from_the_words_and_offers_the_close_name():
    reply, draft = refused_by_the_model_path('Xóa lịch học phụ huynh ngày 5 tháng 1 năm 2027.', [meeting()])
    assert 'họp phụ huynh' in reply and draft['selection'] == 'fuzzy_candidate', (reply, draft)
    assert not draft.get('pending_id')


def test_a_refused_call_for_words_that_ask_nothing_stays_refused():
    reply, draft = refused_by_the_model_path('Đừng xóa lịch họp phụ huynh.', [meeting()])
    assert draft is None, (reply, draft)


@pytest.mark.parametrize('command', [
    'Hãy dời lịch học toán ngày mai từ 2 giờ chiều đến 4 giờ chiều.',
    'Dời lịch học toán ngày mai sang 2 giờ chiều.',
])
def test_a_saved_name_with_a_lead_pronoun_is_matched_without_a_choice(command):
    # Board 17/12: saved "tôi đi học toán"; "học toán" asked to pick "số 1" from a single row.
    async def run():
        row_ = {'id': '119', 'title': 'tôi đi học toán', 'version': 'b' * 64,
                'starts_at': '2026-12-18T07:00:00+07:00', 'ends_at': '2026-12-18T09:00:00+07:00'}
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 17, 17, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        ctx = TrustedToolContext('9', 'saved', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        reply = await flow.handle(command, ctx, Adapter([row_]), AudioContext(deadline=None))
        assert 'số 1' not in reply and 'chưa khớp' not in reply, reply
        assert '14' in reply or '2 giờ' in reply, reply
    asyncio.run(run())


def test_a_follow_up_question_is_not_read_as_an_event_name():
    # Board 17/12: "Ngày mai thì sao." answered "Mình không thấy lịch nào tên thì sao."
    class Day(Adapter):
        async def execute(self, tool, *args, **kwargs):
            return SimpleNamespace(status='SUCCESS', data={'items': self.rows})

    async def run():
        from datetime import timedelta
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 17, 17, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        ctx = TrustedToolContext('9', 'saved', 'ws', device_id='6', delegation_token='fixture', dialogue_ready=True)
        start = datetime(2026, 12, 18, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
        rows = [{'id': '119', 'title': 'đi học toán', 'status': 'scheduled',
                 'starts_at': '2026-12-18T07:00:00+07:00', 'ends_at': '2026-12-18T09:00:00+07:00'}]
        reply = await flow._read_schedule(start, start + timedelta(days=1), 'Ngày mai', 'thì sao',
                                          ctx, Day(rows), AudioContext(deadline=None))
        assert 'không thấy' not in reply and 'đi học toán' in reply, reply
    asyncio.run(run())
