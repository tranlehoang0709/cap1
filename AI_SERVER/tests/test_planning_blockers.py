"""Voice planning must not dead-end: past dates are asked again, routine answers reach the plan."""
import asyncio
import json
from dataclasses import replace
from datetime import time
from types import SimpleNamespace

import pytest

from app.clients.local.stt import restore_session_word
from app.core.llm_config import LLMSettings
from app.models.llm import LLMRequest, Message, NativeToolCall
from app.personal_assistant.tool_registry import native_tool_analysis, native_tool_definitions
from app.personal_assistant.planning import PlanningEngine, format_draft
from app.personal_assistant.planning_engine import Schedule
from app.personal_assistant.schema import Temporal
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import (
    handle_local_voice_transcript, handle_native_tool_calls, planning_date_correction,
    planning_routine_evidence, answers_save_question,
)
from app.services.planning_voice import PlanningVoiceFlow
from tests.test_planning_engine import CTX, KEY, NOW, analysis
from tests.test_reminder_mutations import setup as reminder_setup

PAST = dict(session_count=2, start=Temporal(raw='10/01/2017', date='2017-01-10'),
            end=Temporal(raw='25/01/2017', date='2017-01-25'), duration_minutes=60)


def board(wake=time(7), sleep=time(22), tasks=()):
    class Reader:
        async def read(self, session, period, request_context):
            return replace(CTX, wake_time=wake, sleep_time=sleep, tasks=tasks, source_version='a' * 64)

        async def commit(self, *args):
            raise AssertionError('Nothing is saved without confirmation')

    session = SimpleNamespace(key=KEY, valid=True, delegation_token='fixture')
    flow = PlanningVoiceFlow(PlanningEngine(session, Reader()), clock=lambda: NOW,
                             calendar=CalendarVoiceWorkflow(clock=lambda: NOW))

    async def say(text):
        return await handle_local_voice_transcript(
            session, text, AudioContext(deadline=None), SimpleNamespace(supports=lambda name: False),
            flow.calendar, 'ws', planning_flow=flow, native_mode=True, native_required=True)

    async def start(**entities):
        return await flow.engine.propose(analysis(**entities), Schedule('date_range'),
                                         request_context=AudioContext(deadline=None))

    return flow, say, start


def test_a_past_period_asks_for_new_dates_instead_of_reporting_no_room():
    async def run():
        flow, _, start = board()
        draft = await start(**PAST)
        assert draft.allocation.missing == ('future_dates',)
        reply = format_draft(draft, max_slots=0)
        assert 'đã qua' in reply and '10/01/2017' in reply and '25/01/2017' in reply, reply
        assert 'mở rộng khung giờ' not in reply, reply
    asyncio.run(run())


def test_a_period_that_is_still_running_is_scheduled():
    async def run():
        _, _, start = board()
        draft = await start(session_count=1, start=Temporal(raw='29/11/2026', date='2026-11-29'),
                            end=Temporal(raw='03/12/2026', date='2026-12-03'))
        assert not draft.allocation.missing and len(draft.allocation.slots) == 1
    asyncio.run(run())


@pytest.mark.parametrize('text', [
    'Từ ngày 10 tháng 1 năm 2027 đến ngày 25 tháng 1 năm 2027.',
    'Đổi thành từ ngày 10 tháng 1 đến ngày 25 tháng 1 năm 2027',
    'Ý tôi là năm 2027.',
    'Năm 2027',
    'từ 10/01/2027 đến 25/01/2027',
])
def test_new_dates_complete_the_waiting_plan(text):
    async def run():
        flow, say, start = board()
        await start(**PAST)
        reply = await say(text)
        draft = flow.engine.current
        entities = draft.dialogue.analysis.operations[0].entities
        assert (entities.start.date, entities.end.date) == ('2027-01-10', '2027-01-25'), reply
        assert len(draft.allocation.slots) == 2 and 'lưu kế hoạch' in reply, reply
    asyncio.run(run())


@pytest.mark.parametrize('text', [
    'Lập kế hoạch tập đàn từ ngày 10 tháng 1 năm 2027 đến ngày 25 tháng 1 năm 2027',
    'Ngày 10 tháng 1 năm 2027 tôi có lịch gì',
    'Năm 2027 tôi muốn đi du lịch',
    'Hủy đề xuất',
])
def test_other_sentences_with_dates_are_left_to_the_model(text):
    assert planning_date_correction(text, '2017-01-10', '2017-01-25') is None


@pytest.mark.parametrize('text', [
    'Hãy nhớ, tôi thường thức dậy lúc 6 giờ sáng.',
    'Hãy nhớ tao thường thức dậy lúc 6h sáng.',
    'Hãy nhớ, tôi thường thức dạy lúc 6h sáng.',
    'Hãy nhớ, tôi thường ngủ dậy lúc 6h sáng',
    'Tao dậy lúc 6 giờ sáng',
])
def test_a_wake_answer_reaches_the_plan_even_when_said_as_a_memory_request(text):
    async def run():
        flow, say, start = board(wake=None)
        draft = await start(session_count=1)
        assert draft.allocation.missing == ('wake_time',)
        reply = await say(text)
        draft = flow.engine.current
        assert draft.schedule.wake_time == time(6) and draft.allocation.slots, reply
        if 'nhớ' in text:
            assert 'chưa lưu' in reply.casefold(), reply
        else:
            assert 'chưa lưu vào thói quen' not in reply.casefold(), reply
    asyncio.run(run())


def test_the_routine_reader_still_leaves_memory_requests_alone():
    assert planning_routine_evidence('Nhớ giúp tôi là tôi đi ngủ lúc 23 giờ', ['sleep_time']) == {}


WAITING_TASK = {'id': '48', 'title': 'đi học thêm', 'status': 'pending', 'deadline': None}
UNNAMED = dict(goal=None, session_count=6, duration_minutes=60,
               start=Temporal(raw='10/01/2027', date='2027-01-10'),
               end=Temporal(raw='25/01/2027', date='2027-01-25'))


def test_sessions_without_a_name_ask_for_it_instead_of_planning_waiting_tasks():
    async def run():
        _, _, start = board(tasks=(WAITING_TASK,))
        draft = await start(**UNNAMED)
        assert draft.allocation.missing == ('goal',), draft.allocation
        assert 'mục tiêu' in format_draft(draft, max_slots=0)
    asyncio.run(run())


def test_waiting_tasks_are_still_planned_when_no_session_count_is_described():
    async def run():
        _, _, start = board(tasks=(WAITING_TASK,))
        draft = await start(**(UNNAMED | {'session_count': None, 'duration_minutes': None}))
        assert not draft.allocation.missing and draft.allocation.required == 1
    asyncio.run(run())


def test_an_unrelated_sentence_repeats_what_the_plan_still_needs():
    async def run():
        flow, say, start = board(tasks=(WAITING_TASK,))
        await start(**UNNAMED)
        context = AudioContext(deadline=None)
        # The model gets the pending draft first; here it cannot tell what was meant.
        await handle_local_voice_transcript(
            flow.engine.session, 'Xác nhận lưu thông tin', context,
            SimpleNamespace(supports=lambda name: False), flow.calendar, 'ws',
            planning_flow=flow, native_mode=True, native_required=True)
        reply = await context.native_pending_dispatch(SimpleNamespace(kind='clarify', operations=()))
        assert 'mục tiêu' in reply, reply
        assert flow.engine._saved is None
    asyncio.run(run())


def test_an_ungrounded_model_answer_repeats_what_the_plan_still_needs():
    async def run():
        flow, _, start = board()
        await start(**UNNAMED)
        heard = 'Bục tiêu là tập tràn tiên o'
        adapter = SimpleNamespace(supports=lambda name: False)
        audio = AudioContext(deadline=None)
        await handle_local_voice_transcript(flow.engine.session, heard, audio, adapter, flow.calendar,
                                            'ws', planning_flow=flow, native_mode=True, native_required=True)
        tools = native_tool_definitions({'plan.create'}, proposals=True, controls=True,
                                        pending=audio.native_pending_snapshot)
        request = LLMRequest(flow.engine.session.key, 'turn', heard, 'System', (), LLMSettings(),
                             tools=tools, tool_choice='required')
        call = NativeToolCall('c', 'pending_response', json.dumps(
            {'kind': 'supplement', 'evidence': heard, 'planning_arguments': {'goal': 'tập đàn piano'}}))
        result = await handle_native_tool_calls(
            request, (call,), audio, session=flow.engine.session, schedule=adapter,
            calendar_workflow=flow.calendar, voice_session_id='ws', allowed_tools={'plan.create'},
            proposals=True, controls=True, planning_flow=flow)
        assert 'mục tiêu' in result[0]['reply'], result
        assert flow.engine.current.dialogue.analysis.operations[0].entities.goal is None
        assert flow.engine._saved is None
    asyncio.run(run())


def test_naming_the_goal_completes_the_waiting_plan():
    async def run():
        flow, _, start = board()
        await start(**UNNAMED)
        heard = 'Mục tiêu là học tiếng Anh'
        adapter = SimpleNamespace(supports=lambda name: False)
        audio = AudioContext(deadline=None)
        await handle_local_voice_transcript(flow.engine.session, heard, audio, adapter, flow.calendar,
                                            'ws', planning_flow=flow, native_mode=True, native_required=True)
        tools = native_tool_definitions({'plan.create'}, proposals=True, controls=True,
                                        pending=audio.native_pending_snapshot)
        request = LLMRequest(flow.engine.session.key, 'turn', heard, 'System', (), LLMSettings(),
                             tools=tools, tool_choice='required')
        call = NativeToolCall('c', 'pending_response', json.dumps(
            {'kind': 'supplement', 'evidence': heard, 'planning_arguments': {'goal': 'học tiếng Anh'}}))
        result = await handle_native_tool_calls(
            request, (call,), audio, session=flow.engine.session, schedule=adapter,
            calendar_workflow=flow.calendar, voice_session_id='ws', allowed_tools={'plan.create'},
            proposals=True, controls=True, planning_flow=flow)
        draft = flow.engine.current
        entities = draft.dialogue.analysis.operations[0].entities
        assert (entities.goal, entities.session_count) == ('học tiếng Anh', 6), result
        assert (entities.start.date, entities.end.date) == ('2027-01-10', '2027-01-25'), result
        assert not draft.allocation.missing and len(draft.allocation.slots) == 6, result
        assert flow.engine._saved is None
    asyncio.run(run())


@pytest.mark.parametrize('heard,expected', [
    ('Lập kế hoạch ôn thi từ ngày 10 tháng 1 đến ngày 25 tháng 1 năm 2027 Tổng cộng 6 bụi, mỗi bụi 60 phút.',
     'Lập kế hoạch ôn thi từ ngày 10 tháng 1 đến ngày 25 tháng 1 năm 2027 Tổng cộng 6 buổi, mỗi buổi 60 phút.'),
    ('tổng cộng 6 bồi, mỗi bồi 60 phút', 'tổng cộng 6 buổi, mỗi buổi 60 phút'),
    ('Kế hoạch này sáu buội thôi', 'Kế hoạch này sáu buổi thôi'),
    ('Nhắc tôi mua 6 bụi hoa hồng', 'Nhắc tôi mua 6 bụi hoa hồng'),
    ('Ngoài vườn có nhiều bụi cỏ', 'Ngoài vườn có nhiều bụi cỏ'),
])
def test_a_misheard_session_word_is_restored_only_in_planning_sentences(heard, expected):
    assert restore_session_word(heard) == expected


def test_an_unclear_session_count_keeps_the_rest_of_the_plan():
    async def run():
        flow, _, _ = board()
        adapter = SimpleNamespace(supports=lambda name: False)

        async def model(heard, name, arguments):
            audio = AudioContext(deadline=None)
            await handle_local_voice_transcript(
                flow.engine.session, heard, audio, adapter, flow.calendar, 'ws',
                planning_flow=flow, native_mode=True, native_required=True)
            tools = native_tool_definitions({'plan.create'}, proposals=True, controls=True,
                                            pending=getattr(audio, 'native_pending_snapshot', None))
            request = LLMRequest(flow.engine.session.key, 'turn', heard, 'System', (), LLMSettings(),
                                 tools=tools, tool_choice='required')
            result = await handle_native_tool_calls(
                request, (NativeToolCall('c', name, json.dumps(arguments)),), audio,
                session=flow.engine.session, schedule=adapter, calendar_workflow=flow.calendar,
                voice_session_id='ws', allowed_tools={'plan.create'}, proposals=True, controls=True,
                planning_flow=flow)
            return result[0]['reply']

        heard = ('Lập kế hoạch ôn thi từ ngày 10 tháng 1 năm 2027 đến ngày 25 tháng 1 năm 2027, '
                 'tổng cộng xáu buổi, mỗi buổi 60 phút.')
        reply = await model(heard, 'plan_create_proposal', {
            'goal': 'ôn thi', 'session_count': 6, 'duration_minutes': 60,
            'start': 'ngày 10 tháng 1 năm 2027', 'end': 'ngày 25 tháng 1 năm 2027'})
        draft = flow.engine.current
        assert draft is not None, reply
        entities = draft.dialogue.analysis.operations[0].entities
        assert (entities.goal, entities.duration_minutes, entities.session_count) == ('ôn thi', 60, None), reply
        assert (entities.start.date, entities.end.date) == ('2027-01-10', '2027-01-25'), reply
        assert draft.allocation.missing == ('session_count',) and 'bao nhiêu buổi' in reply, reply

        answer = 'Tổng cộng 6 buổi'
        reply = await model(answer, 'pending_response', {
            'kind': 'supplement', 'evidence': answer, 'planning_arguments': {'session_count': 6}})
        draft = flow.engine.current
        assert not draft.allocation.missing and len(draft.allocation.slots) == 6, reply
        assert flow.engine._saved is None
    asyncio.run(run())


ASKED = 'Bạn muốn tập đàn, gồm 2/2 buổi.\nBạn có muốn lưu kế hoạch này không?'
ASKED_UPDATE = 'Cập nhật kế hoạch tập đàn: tên thành ôn thi. Bạn có đồng ý lưu không?'


@pytest.mark.parametrize('text', ['Có', 'Có.', 'Dạ có ạ', 'Có, có.', 'Có chứ', 'Có lưu đi nhé', 'Co.'])
@pytest.mark.parametrize('question', [ASKED, ASKED_UPDATE])
def test_a_bare_yes_answers_the_save_question_just_asked(text, question):
    assert answers_save_question(text, (Message('user', 'x'), Message('assistant', question)))


@pytest.mark.parametrize('text,last', [
    ('Có?', ASKED), ('Cô', ASKED), ('Cỏ', ASKED), ('Con', ASKED), ('Có lịch gì không', ASKED),
    ('Có nhưng đổi sang buổi tối', ASKED), ('Không', ASKED),
    ('Có', 'Bạn có muốn lưu dù trùng lịch không?'),
    ('Có', 'Bạn có muốn xem lịch hôm nay không?'),
    ('Có', 'Bản nháp vẫn được giữ. Bạn muốn xác nhận, sửa thông tin hay hủy đề xuất?'),
])
def test_anything_else_is_not_read_as_consent(text, last):
    assert not answers_save_question(text, (Message('assistant', last),))


def test_a_yes_without_a_question_before_it_is_not_consent():
    assert not answers_save_question('Có', ())
    assert not answers_save_question('Có', (Message('user', ASKED),))


def test_saying_yes_to_the_save_question_saves_the_plan():
    async def run():
        flow, _, start = board()
        draft = await start(session_count=1, start=Temporal(raw='01/12/2026', date='2026-12-01'),
                            end=Temporal(raw='01/12/2026', date='2026-12-01'))
        saved = []

        async def commit(session, pending, request_context):
            saved.append(pending)
            return '7'

        flow.engine.reader.commit = commit
        reply = await handle_local_voice_transcript(
            flow.engine.session, 'Có', AudioContext(deadline=None),
            SimpleNamespace(supports=lambda name: False), flow.calendar, 'ws', planning_flow=flow,
            history=(Message('assistant', format_draft(draft, max_slots=0)),),
            native_mode=True, native_required=True)
        assert len(saved) == 1 and '7' in reply, reply
    asyncio.run(run())


@pytest.mark.parametrize('text', [
    'Ừ', 'Vâng ạ', 'Ừ, lưu đi', 'Đồng ý', 'Đồng ý luôn', 'Được', 'Được rồi, lưu nhé', 'Đúng rồi',
    'OK', 'Oke luôn', 'Ô kê', 'Chốt', 'Chốt đi', 'Chuẩn rồi', 'Nhất trí', 'Chắc chắn rồi',
    'Lưu đi', 'Lưu luôn đi', 'Lưu giúp tôi nhé', 'Cứ lưu đi', 'Lưu kế hoạch này', 'Có, lưu giúp mình',
    'Xác nhận lưu', 'Sát nhận lưu', 'Đồng ý nưu',
])
def test_other_ways_of_saying_yes_answer_the_save_question(text):
    assert answers_save_question(text, (Message('assistant', ASKED),))


@pytest.mark.parametrize('text', [
    'Dạ', 'Ừm', 'Chưa', 'Đừng lưu', 'Không lưu', 'Được không', 'Đúng không', 'Thôi', 'Thôi được rồi hủy đi',
    'Đồng ý nhưng đổi giờ', 'Lưu vào buổi tối', 'Ừ để tôi xem đã', 'Đừng', 'Lưu dù trùng lịch',
])
def test_hesitation_or_refusal_is_not_read_as_yes(text):
    assert not answers_save_question(text, (Message('assistant', ASKED),))


@pytest.mark.parametrize('heard,expected', [
    ('Lập kế hoạch tập đoàn từ ngày 10 tháng 1 năm 2027 đến ngày 25 tháng 1, 2027. Tổng còn 4 búi, '
     'mỗi búi 60 phút vào búi tối.',
     'Lập kế hoạch tập đoàn từ ngày 10 tháng 1 năm 2027 đến ngày 25 tháng 1 năm 2027. Tổng còn 4 buổi, '
     'mỗi buổi 60 phút vào buổi tối.'),
    ('Đập kế hoạch tập đàn từ ngày 10 tháng 1 năm 2027 Để ngày 25 tháng 1 năm 2027 Tổng cộng 4 buổi, '
     'mỗi buổi 60 phút vào bụi tối',
     'Lập kế hoạch tập đàn từ ngày 10 tháng 1 năm 2027 đến ngày 25 tháng 1 năm 2027 Tổng cộng 4 buổi, '
     'mỗi buổi 60 phút vào buổi tối'),
    ('Lập kế hoạch trồng 3 bụi hoa', 'Lập kế hoạch trồng 3 bụi hoa'),
    ('Đập con lợn để ngày 25 mua quà', 'Đập con lợn để ngày 25 mua quà'),
])
def test_the_heard_planning_words_are_restored(heard, expected):
    assert restore_session_word(heard) == expected


# What Gemma really returned for the spoken goal: the goal is the user's words,
# the extra title is its own invention and the planning draft never uses it.
@pytest.mark.parametrize('heard,goal,title', [
    ('Mục tiêu tập đàn.', 'tập đàn', 'Kế hoạch tập đàn'),
    ('Mục tiêu tập đánh đàn.', 'tập đánh đàn', 'Kế hoạch tập đánh đàn'),
    ('Mục tiêu là đi chơi.', 'đi chơi', 'Kế hoạch tập đà'),
])
def test_an_invented_side_title_does_not_reject_the_named_goal(heard, goal, title):
    async def run():
        flow, _, start = board()
        await start(**UNNAMED)
        adapter = SimpleNamespace(supports=lambda name: False)
        audio = AudioContext(deadline=None)
        await handle_local_voice_transcript(flow.engine.session, heard, audio, adapter, flow.calendar,
                                            'ws', planning_flow=flow, native_mode=True, native_required=True)
        tools = native_tool_definitions({'plan.create'}, proposals=True, controls=True,
                                        pending=audio.native_pending_snapshot)
        request = LLMRequest(flow.engine.session.key, 'turn', heard, 'System', (), LLMSettings(),
                             tools=tools, tool_choice='required')
        call = NativeToolCall('c', 'pending_response', json.dumps(
            {'kind': 'supplement', 'evidence': heard, 'planning_arguments': {'goal': goal}, 'title': title}))
        result = await handle_native_tool_calls(
            request, (call,), audio, session=flow.engine.session, schedule=adapter,
            calendar_workflow=flow.calendar, voice_session_id='ws', allowed_tools={'plan.create'},
            proposals=True, controls=True, planning_flow=flow)
        draft = flow.engine.current
        entities = draft.dialogue.analysis.operations[0].entities
        assert (entities.goal, entities.session_count) == (goal, 6), result
        assert entities.title in (None, goal) and title not in result[0]['reply'], result
        assert not draft.allocation.missing and len(draft.allocation.slots) == 6, result
        assert flow.engine._saved is None
    asyncio.run(run())


# Real Gemma, after a calendar conversation: an omitted number arrives as null.
def test_a_null_argument_means_the_value_was_not_given():
    async def run():
        flow, _, _ = board()
        adapter = SimpleNamespace(supports=lambda name: False)
        heard = ('Lập kế hoạch học vẽ từ ngày 10 tháng 1 năm 2027 đến ngày 25 tháng 1 năm 2027 '
                 'tổng cộng 4 buổi mỗi buổi 60 phút vào buổi tối.')
        audio = AudioContext(deadline=None)
        await handle_local_voice_transcript(flow.engine.session, heard, audio, adapter, flow.calendar,
                                            'ws', planning_flow=flow, native_mode=True, native_required=True)
        tools = native_tool_definitions({'plan.create'}, proposals=True, controls=True, pending=None)
        request = LLMRequest(flow.engine.session.key, 'turn', heard, 'System', (), LLMSettings(),
                             tools=tools, tool_choice='required')
        call = NativeToolCall('c', 'plan_create_proposal', json.dumps(
            {'goal': 'học vẽ', 'session_count': 4, 'sessions_per_week': None, 'duration_minutes': 60,
             'start': 'ngày 10 tháng 1 năm 2027', 'end': 'ngày 25 tháng 1 năm 2027'}))
        result = await handle_native_tool_calls(
            request, (call,), audio, session=flow.engine.session, schedule=adapter,
            calendar_workflow=flow.calendar, voice_session_id='ws', allowed_tools={'plan.create'},
            proposals=True, controls=True, planning_flow=flow)
        assert flow.engine.current is not None, result
        entities = flow.engine.current.dialogue.analysis.operations[0].entities
        assert (entities.goal, entities.session_count, entities.sessions_per_week) == ('học vẽ', 4, None), result
        assert len(flow.engine.current.allocation.slots) == 4 and flow.engine._saved is None, result
    asyncio.run(run())


@pytest.mark.parametrize('heard,expected', [
    ('Giới hạn kế hoạch hụt đàn đến ngày 28 tháng 1 năm 2027.',
     'Dời hạn kế hoạch hụt đàn đến ngày 28 tháng 1 năm 2027.'),
    ('Giới hạn kế hoạch hộp tranh màu từ ngày 28 tháng 2 năm 2027.',
     'Dời hạn kế hoạch hộp tranh màu từ ngày 28 tháng 2 năm 2027.'),
    # Without a day it is not a deadline command: the words stay.
    ('Giới hạn kế hoạch này ở bốn buổi.', 'Giới hạn kế hoạch này ở bốn buổi.'),
])
def test_a_misheard_deadline_move_is_written_back(heard, expected):
    assert restore_session_word(heard) == expected


@pytest.mark.parametrize('heard,rearrange', [
    ('Thay đổi hạn kế hoạch tập đàn đến ngày 28 tháng 2 năm 2027.', False),
    ('Xếp lại lịch kế hoạch tập đàn đến ngày 28 tháng 2 năm 2027.', True),
])
def test_a_new_end_date_alone_does_not_rearrange_the_sessions(heard, rearrange):
    # What Gemma really returned, in some runs, for a sentence that only moves the deadline.
    flow, _, _ = board()
    tools = native_tool_definitions({'plan.update'}, proposals=True, controls=True, pending=None)
    request = LLMRequest(flow.engine.session.key, 'turn', heard, 'System', (), LLMSettings(),
                         tools=tools, tool_choice='required')
    analysis = native_tool_analysis(NativeToolCall('c', 'plan_update_proposal', json.dumps({
        'deadline': '28 tháng 2 năm 2027', 'query': 'tập đàn', 'target_query': 'tập đàn',
        'reschedule_requested': True, 'scope_text': 'toàn bộ kế hoạch'})), request, {'plan.update'},
        proposals=True, controls=True)
    assert analysis.operations[0].entities.reschedule_requested is rearrange


def test_a_misheard_deadline_word_is_written_back():
    heard = 'Thay đổi hạt kế hoạch hợp tranh mẫu đến ngày 28 tháng 2 năm 2027.'
    assert restore_session_word(heard) == heard.replace('hạt', 'hạn')


@pytest.mark.parametrize('question', [
    'Lịch họp phụ huynh, ngày 8 tháng 1 năm 2027, từ 9 giờ đến 10 giờ. Bạn xác nhận lưu chứ?',
    'Khung giờ không còn trùng. Bạn xác nhận lưu lịch họp từ 9 giờ đến 10 giờ chứ?',
    'Đã lưu lịch. Bạn có muốn tôi nhắc trước 10 phút không?',
    'Bạn có muốn tôi nhắc ngay không?',
])
def test_a_bare_yes_answers_the_calendar_and_reminder_questions(question):
    assert answers_save_question('Có.', (Message('assistant', question),))
    assert not answers_save_question('Không', (Message('assistant', question),))


def test_a_yes_never_overrides_a_calendar_conflict():
    for question in ('Phương án có lịch trùng. Bạn có xác nhận lưu dù trùng lịch không?',
                     'Bạn có muốn lưu lịch họp từ 9 giờ đến 10 giờ dù trùng không?'):
        assert not answers_save_question('Có', (Message('assistant', question),))


@pytest.mark.parametrize('said,saved', [('Có.', True), ('Không.', False)])
def test_the_answer_to_the_offered_reminder_reaches_the_reminder_without_the_model(said, saved):
    async def run():
        reminders, context, backend, _, _ = reminder_setup()
        calls, original = [], backend.reminder_exchange

        async def exchange(name, payload, *args):
            calls.append(name)
            if name == 'events':
                return await original(name, payload, *args)
            if name == 'query':
                return {'items': [], 'total': 0}
            if name == 'create-prepare':
                return {'pending_id': 'offered'}
            if name == 'create-confirm':
                return {'id': '31', 'event_id': '11', 'status': 'scheduled'}
            return {'rejected': True}

        backend.reminder_exchange = exchange
        question = await reminders.offer('11', context, backend, AudioContext(deadline=None))
        assert 'nhắc trước 10 phút không' in question
        session = SimpleNamespace(valid=True, delegation_token=context.delegation_token, key=SimpleNamespace(
            user_id=context.user_id, session_id=context.session_id, device_id=context.device_id))
        reply = await handle_local_voice_transcript(
            session, said, AudioContext(deadline=None), backend, reminders.calendar, 'test',
            history=(Message('assistant', 'Đã lưu lịch. ' + question),), native_mode=True, native_required=True)
        assert ('create-confirm' in calls) is saved, (calls, reply)
        assert saved or 'Đã dừng đề xuất nhắc' in reply, reply
    asyncio.run(run())


@pytest.mark.parametrize('question', [
    'Bạn có muốn lưu lịch học tiếng anh vào hôm nay từ 10 giờ đến 11 giờ không?',
    'Bạn có muốn mình lưu lịch đi bơi ngày 27 tháng 12 không?',
])
def test_a_bare_yes_answers_the_reworded_save_question(question):
    """Board 16/12 22:50: Gemma reworded the save question and "Có." was answered with "Bản nháp vẫn được giữ"."""
    assert answers_save_question('Có.', (Message('assistant', question),))
    assert not answers_save_question('Không', (Message('assistant', question),))
    assert not answers_save_question('Có', (Message('assistant', question.replace(' không?', ' dù trùng không?')),))


def test_a_plan_with_the_name_of_a_running_plan_says_so():
    # Board 17/12: "Lập kế hoạch học bơi …" while "học bơi" was running said calendar data was missing.
    async def run():
        flow, _, start = board()
        reader = flow.engine.reader

        class Running:
            async def read(self, session, period, request_context):
                context = await reader.read(session, period, request_context)
                return replace(context, plans=({'id': '7', 'user_id': KEY.user_id, 'title': 'học bơi',
                                                'goal': 'học bơi', 'status': 'active'},))
        flow.engine.reader = Running()
        draft = await start(goal='học bơi', session_count=6, duration_minutes=45,
                            start=Temporal(raw='01/04/2027', date='2027-04-01'),
                            end=Temporal(raw='14/04/2027', date='2027-04-14'))
        assert draft.allocation.blockers == ('matching_existing_plan',)
        reply = format_draft(draft, max_slots=0)
        assert 'đã có kế hoạch học bơi' in reply and 'Chưa đủ dữ liệu' not in reply, reply
    asyncio.run(run())


@pytest.mark.parametrize('goal,memory,said,model,expected,note', [
    # Board 17/12: "học đàn" without a part of the day was put at 6:00, right after waking up.
    ('tập thể dục', (), None, 'MORNING', 'MORNING', 'Tập thể dục thường làm vào buổi sáng'),
    ('học đàn', ('Tôi thích học vào buổi tối',), None, 'MORNING', 'EVENING', 'Theo ghi nhớ'),
    ('học đàn', ('Tôi thích học vào buổi tối',), 'AFTERNOON', 'MORNING', 'AFTERNOON', None),
    ('học đàn', ('đi cà phê vào buổi sáng',), None, 'slow', None, None),
])
def test_the_part_of_the_day_follows_the_user_then_memory_then_the_usual_time(
        monkeypatch, goal, memory, said, model, expected, note):
    import app.personal_assistant.planning as planning
    from app.personal_assistant.planning_engine import PERIODS
    from tests.test_planning_engine import ZONE as zone
    monkeypatch.setattr(planning, '_USUAL_PERIOD_TIMEOUT', 0.05)

    async def run():
        flow, _, start = board()
        reader, asked = flow.engine.reader, []

        class Memory:
            async def read(self, session, period, request_context):
                context = await reader.read(session, period, request_context)
                return replace(context, preferences=memory)

        class Usual:
            async def usual_period(self, goal, *, key, context=None):
                asked.append(goal)
                if model == 'slow':
                    await asyncio.sleep(1)
                return model
        flow.engine.reader, flow.engine.semantic = Memory(), Usual()
        draft = await start(goal=goal, session_count=4, duration_minutes=45, preferred_period=said,
                            start=Temporal(raw='01/04/2027', date='2027-04-01'),
                            end=Temporal(raw='14/04/2027', date='2027-04-14'))

        starts = [slot.interval.start.astimezone(zone).time() for slot in draft.allocation.slots]
        assert len(starts) == 4
        if expected:
            first, last = PERIODS[expected]
            assert all(first <= item < last for item in starts), starts
        else:
            assert starts[0] == time(7), starts
        assert bool(asked) is (said is None and not note == 'Theo ghi nhớ'), asked
        reply = format_draft(draft, max_slots=0)
        assert (note in reply) if note else ('thường làm vào' not in reply and 'Theo ghi nhớ' not in reply), reply
        assert ' · ' not in reply, reply
    asyncio.run(run())


def test_a_new_plan_after_a_declined_draft_asks_for_the_usual_time_again():
    # Board 17/12 19:35: after "Hủy đề xuất" the next plan kept no part of the day and started at 6:00.
    async def run():
        flow, _, start = board()
        asked = []

        class Usual:
            async def usual_period(self, goal, *, key, context=None):
                asked.append(goal)
                return 'AFTERNOON'
        flow.engine.semantic = Usual()
        dates = dict(start=Temporal(raw='20/12/2026', date='2026-12-20'),
                     end=Temporal(raw='27/12/2026', date='2026-12-27'))
        first = await start(goal='ôn thi cuối kỳ', session_count=3, duration_minutes=60, **dates)
        flow.engine.decline(first.revision, 'Không lưu kế hoạch')
        again = await flow.engine.propose(  # as the voice flow does: the current revision is passed
            analysis(goal='ôn thi cuối kỳ', session_count=3, duration_minutes=60, **dates),
            Schedule('date_range'), request_context=AudioContext(deadline=None), expected_revision=first.revision)
        assert asked == ['ôn thi cuối kỳ', 'ôn thi cuối kỳ'], asked
        assert 'thường làm vào buổi chiều' in format_draft(again, max_slots=0)
        assert all(slot.interval.start.hour >= 7 for slot in again.allocation.slots)
    asyncio.run(run())


def test_a_required_part_of_the_day_is_said_back():
    # Board 17/12 21:38: "tập thể dục mỗi sáng" was placed at 6:00 but the proposal never said morning.
    async def run():
        flow, _, _ = board()
        draft = await flow.engine.propose(
            analysis(goal='tập thể dục', session_count=5, duration_minutes=60,
                     start=Temporal(raw='01/01/2027', date='2027-01-01'),
                     end=Temporal(raw='15/01/2027', date='2027-01-15')),
            Schedule('date_range', required_period='MORNING'), request_context=AudioContext(deadline=None))
        assert len(draft.allocation.slots) == 5
        assert 'Các buổi được xếp vào buổi sáng như bạn yêu cầu.' in format_draft(draft, max_slots=0)
    asyncio.run(run())
