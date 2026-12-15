"""Phase 5B item 1: a refusal must end the pending action it answers."""

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.personal_assistant.confirmation import ConfirmationKind, classify_confirmation
from app.personal_assistant.planning import PlanningEngine
from app.personal_assistant.planning_engine import PlanningContext
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from app.services.planning_voice import PlanningVoiceFlow
from tests.test_planning_engine import KEY, NOW, RequestContext, interval
from tests.test_voice_memory_create_fsm import (
    ConversationKey, DialogueManager, LocalChatSessions, engine as memory_engine,
)

REFUSALS = ['Thôi hủy', 'Không cần lưu']
CREATE = 'Tạo lịch học tiếng Anh ngày mai lúc 8 giờ sáng trong 2 tiếng'
CLOCK = lambda: datetime(2026, 11, 26, 8)
ROW = {'id': 'c', 'version': 'v1', 'title': 'Bữa sáng',
       'starts_at': '2026-11-27T08:00:00+07:00', 'ends_at': '2026-11-27T09:00:00+07:00'}
MUTATIONS = {'event.create', 'event.update', 'event.delete'}


@pytest.mark.parametrize('text,kind', [
    ('Thôi hủy', ConfirmationKind.CANCEL), ('THÔI, HỦY!', ConfirmationKind.CANCEL),
    ('thôi hủy nhé.', ConfirmationKind.CANCEL), ('Thôi bỏ đi', ConfirmationKind.CANCEL),
    ('Không cần lưu', ConfirmationKind.REJECT), ('KHÔNG CẦN LƯU.', ConfirmationKind.REJECT),
    ('Thôi, không cần lưu', ConfirmationKind.REJECT), ('Không cần lưu nữa', ConfirmationKind.REJECT),
    ('Thôi hủy lịch họp ngày mai', ConfirmationKind.OTHER),
    ('Không cần lưu nhưng đổi sang 9 giờ', ConfirmationKind.OTHER),
    ('Không cần lưu à?', ConfirmationKind.OTHER),
    ('Đồng ý', ConfirmationKind.CONFIRM),
])
def test_refusal_classification(text, kind):
    assert classify_confirmation(text) == kind


class Schedule:
    def __init__(self, rows=()):
        self.calls, self.rows = [], list(rows)

    async def execute(self, tool, args, context, **kwargs):
        self.calls.append(tool)
        return SimpleNamespace(status='SUCCESS', backend_confirmed=True, data={
            'items': self.rows, 'has_conflict': False, 'conflict_version': 'a' * 64})

    async def prepare_confirmation(self, *args, **kwargs):
        return {'pending_id': 'pending'}

    async def confirm_confirmation(self, *args, **kwargs):
        return {'confirmation_proof': 'proof'}


def calendar(utterance, rows=(), **options):
    flow, schedule = CalendarVoiceWorkflow(clock=CLOCK, **options), Schedule(rows)

    def say(text, session_id='s', device_id='9', voice=False):
        if voice:
            session = SimpleNamespace(key=ConversationKey('7', session_id, device_id),
                                      valid=True, delegation_token='d')
            return handle_local_voice_transcript(session, text, AudioContext(deadline=None),
                                                 schedule, flow, 'c')
        context = TrustedToolContext('7', session_id, 'c', delegation_token='d',
                                     device_id=device_id, dialogue_ready=True)
        return flow.handle(text, context, schedule, AudioContext(deadline=None))

    return flow, schedule, say, utterance


@pytest.mark.parametrize('refusal', REFUSALS)
@pytest.mark.parametrize('voice', [False, True])
@pytest.mark.parametrize('utterance,rows', [(CREATE, ()), ('Xóa lịch bữa sáng ngày mai', (ROW,))],
                         ids=['create', 'delete'])
def test_calendar_refusal_ends_pending_before_any_mutation(utterance, rows, voice, refusal):
    async def run():
        flow, schedule, say, text = calendar(utterance, rows)
        await say(text, voice=voice)
        assert flow._drafts
        reply = await say(refusal, voice=voice)
        assert not flow._drafts, reply
        for again in ('Đồng ý', refusal, 'Đồng ý'):
            await say(again, voice=voice)
        assert not MUTATIONS & set(schedule.calls)

    asyncio.run(run())


@pytest.mark.parametrize('refusal', REFUSALS)
@pytest.mark.parametrize('voice', [False, True])
def test_calendar_refusal_without_pending_never_starts_a_delete(voice, refusal):
    async def run():
        flow, schedule, say, _ = calendar(None, (ROW,))
        reply = await say(refusal, voice=voice)
        assert not flow._drafts and not schedule.calls
        assert 'xóa' not in str(reply).casefold()

    asyncio.run(run())


@pytest.mark.parametrize('refusal', REFUSALS)
@pytest.mark.parametrize('other', [{'session_id': 'other'}, {'device_id': 'other'}])
def test_calendar_refusal_from_another_session_or_device_leaves_owner_pending(other, refusal):
    async def run():
        flow, schedule, say, _ = calendar(None)
        await say(CREATE)
        await say(refusal, **other)
        await say('Đồng ý', **other)
        assert flow._drafts and 'event.create' not in schedule.calls

    asyncio.run(run())


def test_after_refusal_only_the_new_calendar_proposal_is_confirmable_once():
    async def run():
        flow, schedule, say, _ = calendar(None)
        await say(CREATE)
        await say('Thôi hủy')
        await say('Tạo lịch học toán ngày mai lúc 9 giờ sáng trong 1 tiếng')
        (draft,) = flow._drafts.values()
        assert draft['title'] == 'học toán'
        await say('Đồng ý')
        await say('Đồng ý')
        assert schedule.calls.count('event.create') == 1

    asyncio.run(run())


def test_expired_calendar_proposal_stays_unconfirmable():
    async def run():
        now = [100]
        flow, schedule, say, _ = calendar(None, ttl_seconds=5, now=lambda: now[0])
        await say(CREATE)
        now[0] = 200
        await say('Thôi hủy')
        await say('Đồng ý')
        assert not flow._drafts and 'event.create' not in schedule.calls

    asyncio.run(run())


@pytest.mark.parametrize('refusal', REFUSALS)
def test_memory_refusal_discards_proposal_and_later_yes_writes_nothing(monkeypatch, refusal):
    async def run():
        workflows, backend = memory_engine(monkeypatch)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=5, max_turns=5, max_history_chars=10000,
                                     ttl_seconds=60)
        flow = CalendarVoiceWorkflow()

        def turn(text, device='device'):
            session = SimpleNamespace(key=ConversationKey('u', 's', device), valid=True)
            return handle_local_voice_transcript(session, text, AudioContext(deadline=None),
                                                 object(), flow, 'transport', manager, sessions)

        await turn('Tôi thích uống cà phê')
        await turn(refusal, device='other-device')
        assert await sessions.pending('u', 's', device_id='device') is not None
        reply = await turn(refusal)
        assert await sessions.pending('u', 's', device_id='device') is None, reply
        await turn('Đồng ý')
        await turn(refusal)
        assert not backend.calls

    asyncio.run(run())


@pytest.mark.parametrize('refusal', REFUSALS)
@pytest.mark.parametrize('voice', [False, True])
def test_planning_refusal_declines_draft_and_never_commits(voice, refusal):
    class Reader:
        async def read(self, session, period, request_context):
            return PlanningContext(KEY, busy=(interval(1, 7, 9),))

        async def commit(self, *args):
            raise AssertionError('A refused plan must not be written')

    async def run():
        planner = PlanningEngine(SimpleNamespace(key=KEY, valid=True), Reader())
        flow = CalendarVoiceWorkflow(clock=lambda: NOW)
        planning = PlanningVoiceFlow(planner, clock=lambda: NOW, calendar=flow)

        def turn(text):
            if not voice:
                return planning.handle(text, RequestContext())
            return handle_local_voice_transcript(
                SimpleNamespace(key=KEY, valid=True), text, AudioContext(deadline=None),
                Schedule(), flow, 'transport', planning_flow=planning)

        await planning.handle('Lập kế hoạch Piano 2 buổi, mỗi buổi 30 phút vào buổi sáng ngày mai',
                              RequestContext())
        assert planner.current.dialogue.confirmation == 'UNCONFIRMED'
        reply = await turn(refusal)
        current = planner.current
        assert current is None or current.dialogue.confirmation == 'DECLINED', reply
        await turn('Đồng ý')
        current = planner.current
        assert current is None or current.dialogue.confirmation != 'CONFIRMED'

    asyncio.run(run())
