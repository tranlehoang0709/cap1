"""PLN-01: a stated preference stays a preference, and wake/sleep answers reach the draft."""
import asyncio
from dataclasses import replace
from datetime import time
from types import SimpleNamespace

import pytest

from app.personal_assistant.planning import PlanningEngine
from app.personal_assistant.planning_engine import Schedule
from app.personal_assistant.planning_semantic import PlanningSemantic, _PlanningDetails
from app.personal_assistant.schema import Interpretation, Temporal
from app.personal_assistant.understanding import UnderstandingError
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript, planning_routine_evidence
from app.services.planning_voice import PlanningVoiceFlow
from tests.test_native_planning_31l10d import analysis as native_analysis
from tests.test_planning_engine import CTX, KEY, NOW, analysis

# The arguments Gemma produced for the first PLN-01 sentence.
MODEL_ARGUMENTS = {
    'goal': 'ôn thi chứng chỉ Google Cloud', 'title': 'Ôn thi chứng chỉ Google Cloud',
    'start': 'ngày 10 tháng 8 năm 2027', 'end': 'ngày 25 tháng 8 năm 2027',
    'session_count': 4, 'duration_minutes': 60, 'preferred_period': 'EVENING',
    'planning': {'planning_type': 'date_range', 'required_period': 'EVENING'},
}
SENTENCE = ('Lập kế hoạch ôn thi chứng chỉ Google Cloud từ ngày 10 tháng 8 năm 2027 đến ngày 25 tháng 8 '
            'năm 2027, tổng cộng 4 buổi, mỗi buổi 60 phút, {}.')


@pytest.mark.parametrize('wish', ['ưu tiên buổi tối', 'học buổi tối'])
def test_an_evening_wish_is_kept_as_a_preference(wish):
    operation = native_analysis(SENTENCE.format(wish), 'plan_create_proposal', MODEL_ARGUMENTS).operations[0]
    # The planning flow builds its schedule with the same validator.
    incoming, schedule = PlanningSemantic.validate_proposal(
        Interpretation(scope='pa', operations=[operation.model_copy(deep=True)]),
        _PlanningDetails.model_validate(operation.planning), operation.source_text, NOW,
        'Asia/Ho_Chi_Minh', 'native')
    assert schedule.required_period is None
    assert incoming.operations[0].entities.preferred_period == 'EVENING'


def test_a_mandatory_evening_without_evidence_is_still_refused():
    with pytest.raises(UnderstandingError):
        native_analysis(SENTENCE.format('chỉ học buổi tối'), 'plan_create_proposal', MODEL_ARGUMENTS)


@pytest.mark.parametrize('text,missing,expected', [
    ('Tôi thường đi ngủ lúc 23 giờ.', ['wake_time', 'sleep_time'], {'sleep_evidence': '23 giờ'}),
    ('Tôi thức dậy lúc 6 giờ sáng', ['wake_time', 'sleep_time'], {'wake_evidence': '6 giờ sáng'}),
    ('mình ngủ dậy lúc 6 giờ', ['wake_time'], {'wake_evidence': '6 giờ'}),
    ('thức dậy lúc 6 giờ sáng và đi ngủ lúc 11 giờ đêm', ['wake_time', 'sleep_time'],
     {'wake_evidence': '6 giờ sáng', 'sleep_evidence': '11 giờ đêm'}),
    ('6 giờ sáng', ['wake_time', 'sleep_time'], {'wake_evidence': '6 giờ sáng'}),
    ('mười một giờ đêm', ['sleep_time'], {'sleep_evidence': '11 giờ đêm'}),
])
def test_routine_answers_are_read(text, missing, expected):
    assert planning_routine_evidence(text, missing) == expected


@pytest.mark.parametrize('text,missing', [
    ('Tôi thường đi ngủ lúc 23 giờ.', []),
    ('Đặt lịch đi ngủ lúc 23 giờ', ['sleep_time']),
    ('Nhớ giúp tôi là tôi đi ngủ lúc 23 giờ', ['sleep_time']),
    ('Tôi không ngủ lúc 23 giờ', ['sleep_time']),
    ('Mỗi buổi 60 phút', ['wake_time']),
    ('Hủy đề xuất', ['wake_time']),
])
def test_other_requests_are_left_to_the_model(text, missing):
    assert planning_routine_evidence(text, missing) == {}


def test_sleep_then_wake_answers_complete_the_plan_without_saving():
    class Reader:
        async def read(self, session, period, request_context):
            return replace(CTX, wake_time=None, sleep_time=None)

        async def commit(self, *args):
            raise AssertionError('Nothing is saved without confirmation')

    async def run():
        session = SimpleNamespace(key=KEY, valid=True, delegation_token='fixture')
        flow = PlanningVoiceFlow(PlanningEngine(session, Reader()), clock=lambda: NOW,
                                 calendar=CalendarVoiceWorkflow(clock=lambda: NOW))
        await flow.engine.propose(analysis(session_count=1, start=Temporal(raw='01/12/2026', date='2026-12-01'),
                                           end=Temporal(raw='03/12/2026', date='2026-12-03')),
                                  Schedule('date_range'), request_context=AudioContext(deadline=None))
        assert set(flow.engine.current.allocation.missing) == {'wake_time', 'sleep_time'}

        async def say(text):
            return await handle_local_voice_transcript(
                session, text, AudioContext(deadline=None), SimpleNamespace(supports=lambda name: False),
                flow.calendar, 'ws', planning_flow=flow, native_mode=True, native_required=True)

        reply = await say('Tôi thường đi ngủ lúc 23 giờ.')
        assert reply and 'thức dậy' in reply, reply
        assert flow.engine.current.schedule.sleep_time == time(23)
        reply = await say('Tôi thức dậy lúc 6 giờ sáng')
        assert flow.engine.current.schedule.wake_time == time(6)
        assert not flow.engine.current.allocation.missing and flow.engine.current.allocation.slots, reply
    asyncio.run(run())


def test_the_first_sentence_survives_both_answers():
    class Reader:
        async def read(self, session, period, request_context):
            return replace(CTX, wake_time=None, sleep_time=None)

    async def run():
        session = SimpleNamespace(key=KEY, valid=True, delegation_token='fixture')
        flow = PlanningVoiceFlow(PlanningEngine(session, Reader()), clock=lambda: NOW,
                                 calendar=CalendarVoiceWorkflow(clock=lambda: NOW))
        adapter = SimpleNamespace(supports=lambda name: False)
        first = await flow.native_operation(
            native_analysis(SENTENCE.format('ưu tiên buổi tối'), 'plan_create_proposal', MODEL_ARGUMENTS),
            AudioContext(deadline=None), tool_context=None, adapter=adapter)
        before = flow.engine.current.dialogue.analysis.operations[0].entities
        assert (before.session_count, before.duration_minutes) == (4, 60), (first, before)
        for text in ('Tôi thường đi ngủ lúc 23 giờ.', 'Tôi thức dậy lúc 6 giờ sáng.'):
            reply = await handle_local_voice_transcript(
                session, text, AudioContext(deadline=None), adapter, flow.calendar, 'ws',
                planning_flow=flow, native_mode=True, native_required=True)
        draft = flow.engine.current
        after = draft.dialogue.analysis.operations[0].entities
        assert (after.title, after.session_count, after.duration_minutes) == (
            'ôn thi chứng chỉ Google Cloud', 4, 60), (reply, after)
        assert len(draft.allocation.slots) == 4, reply
    asyncio.run(run())
