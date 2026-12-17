"""Phase 5G.1: a spoken refusal or stop must never execute a pending write.

"Đúng" (yes), "Đừng" (don't) and "Dừng" (stop) all fold to "dung". Every domain
is driven through the production post-STT entry point with a fake Backend, and
each has a positive control so that "zero writes" cannot pass vacuously.
"""

import asyncio
import time
import unicodedata
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.models.llm import ConversationKey
from app.personal_assistant.confirmation import (
    ConfirmationKind, classify_confirmation, validate_semantic_confirmation,
)
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from app.services.local_chat import LocalChatSessions

NFD = lambda text: unicodedata.normalize('NFD', text)

REFUSALS = [
    'Đừng.', 'Dừng', 'Dừng lại', 'Đừng xóa', 'Đừng xóa đi', 'Đừng cập nhật', 'Đừng lưu',
    'Đừng xóa nữa', 'Không xóa nữa', 'Không cần lưu', 'Thôi hủy', 'Đúng nhưng đừng lưu',
    'Đồng ý, à thôi hủy', NFD('ĐỪNG XÓA ĐI!'), '  dừng   lại .  ',
]
# No write; the pending proposal may stay for clarification.
AMBIGUOUS = ['dung', 'dung roi', 'dung xoa di', 'Đừng hủy', 'Đừng làm vậy']
ACCEPTS = ['Đúng', 'Đúng rồi', 'Đồng ý', 'Xác nhận', NFD('Đúng rồi'), 'ĐÚNG RỒI!', '  đúng   rồi . ']
OPERATIONS = [None, 'calendar.create', 'calendar.update', 'calendar.delete', 'memory.create']


@pytest.mark.parametrize('text', REFUSALS)
def test_classifier_treats_refusal_as_terminal(text):
    for operation in OPERATIONS:
        assert classify_confirmation(text, pending_operation=operation) in (
            ConfirmationKind.REJECT, ConfirmationKind.CANCEL), operation


@pytest.mark.parametrize('text', AMBIGUOUS + ['Dùng', 'Đứng', 'Đông y', 'Dược', 'Đừng nhé bạn ơi làm đi'])
def test_classifier_never_accepts_lookalike_or_unaccented_words(text):
    for operation in OPERATIONS:
        assert classify_confirmation(text, pending_operation=operation) != ConfirmationKind.CONFIRM, operation


@pytest.mark.parametrize('text', ACCEPTS + [
    'Đúng rồi ạ', 'Vâng, đúng', 'Dạ đúng', 'Đúng, lưu đi', 'Được rồi', 'Ừ, được', 'OK', 'dong y', 'xac nhan',
])
def test_classifier_keeps_valid_acceptance(text):
    assert classify_confirmation(text) == ConfirmationKind.CONFIRM


def test_quoted_or_questioned_refusal_words_are_not_controls():
    for text in ['Từ "đừng" nghĩa là gì?', 'Đừng à?', 'Nếu đừng xóa thì sao']:
        assert classify_confirmation(text) == ConfirmationKind.OTHER


@pytest.mark.parametrize('text', ['Đừng làm vậy', 'dung', 'Dừng cái đó lại giúp'])
def test_semantic_model_cannot_confirm_a_negative_utterance(text):
    pending = 'domain=calendar; operation=calendar.delete; status=WAITING_CONFIRMATION'
    raw = ('{"decision":"CONFIRM","target_domain":"calendar","speech_act":"affirmative","semantic_evidence":['
           '{"role":"ACTION","text":"%s","source":"current","slot":"none"},'
           '{"role":"CONTEXT_REFERENCE","text":"%s","source":"context","slot":"none"}]}') % (text, pending)
    assert validate_semantic_confirmation(raw, text, pending, 'calendar') is None


class _Silent:
    """Model stand-in that grants nothing."""

    async def discover_model(self):
        return 'fixture-model'

    async def stream(self, request, context, *, response_schema):
        from app.models.llm import ProviderDelta, ProviderDone
        yield ProviderDelta('{"kind": "clarify"}')
        yield ProviderDone(True, 'completed')


class Case:
    """say(text), writes() and pending() over one authenticated conversation."""

    def __init__(self, calendar, context, adapter, writes, pending, *, planning=None, workflows=None):
        self.calendar, self.context, self.adapter = calendar, context, adapter
        self.writes, self.pending, self.planning = writes, pending, planning
        self.session_extra = {}
        self.sessions = LocalChatSessions(max_sessions=4, max_turns=8, max_history_chars=10000, ttl_seconds=60)
        self.manager = DialogueManager(IntentUnderstanding(_Silent()), workflows or WorkflowOrchestrator())

    async def say(self, text, *, session_id=None, device_id=None):
        key = ConversationKey(self.context.user_id, session_id or self.context.session_id,
                              device_id or self.context.device_id)
        speaker = SimpleNamespace(key=key, valid=True, delegation_token='fixture', **self.session_extra)
        return await handle_local_voice_transcript(
            speaker, text, AudioContext(deadline=time.monotonic() + 30), self.adapter, self.calendar,
            key.session_id, self.manager, self.sessions, self.planning)


def _count(calls, *names):
    return lambda: sum(call in names for call in calls())


def _calendar_case(operation):
    from tests.test_phase5c_semantic_confirmation import _Harness

    harness = _Harness()
    harness.payload['operation'] = operation
    if operation == 'create':
        harness.payload.pop('event_id')
    draft = harness.add_pending()
    draft['operation'] = operation
    if operation == 'create':
        draft.update(title='Fixture', starts_at=harness.payload['starts_at'], ends_at=harness.payload['ends_at'],
                     timezone=harness.payload['timezone'], conflict_checked=True)
    return Case(harness.flow, harness.context, harness,
                _count(lambda: harness.calls, 'event.create', 'event.update', 'event.delete'), harness.pending)


async def calendar_create():
    from tests.test_calendar_entity_boundary import RecordingSchedule

    calendar = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 26, 8))
    context = SimpleNamespace(user_id='7', session_id='create', device_id='9')
    schedule = RecordingSchedule()
    case = Case(calendar, context, schedule,
                _count(lambda: [tool for tool, _ in schedule.calls], 'event.create'),
                lambda: calendar._key(context) in calendar._drafts)
    await case.say('Tạo lịch học toán ngày mai lúc 8 giờ sáng trong 1 tiếng')
    return case


async def calendar_delete():
    return _calendar_case('delete')


async def calendar_update():
    return _calendar_case('update')


async def calendar_recurring_delete():
    from tests.test_recurring_delete import fixture

    calendar, context, request, backend, _, _ = fixture()
    await calendar.handle('Xóa một buổi lịch Toán ngày 11 tháng 12 năm 2030', context, backend, request)
    return Case(calendar, context, backend,
                _count(lambda: [tool for tool, _ in backend.calls], 'event.delete'),
                lambda: calendar._key(context) in calendar._drafts)


async def memory_create():
    from tests.test_pa_memory_workflow import engine

    workflows, memory = engine(_PATCH)
    calendar = CalendarVoiceWorkflow()
    context = SimpleNamespace(user_id='u', session_id='s', device_id='device')
    case = Case(calendar, context, object(), lambda: sum(c[0] != 'memory.query' for c in memory.calls),
                None, workflows=workflows)
    await case.say('Tôi thích uống cà phê')

    async def pending():
        return await case.sessions.pending('u', 's', device_id='device') is not None

    case.pending = pending
    return case


def _memory_change(command, category):
    async def build():
        from tests.test_pa_memory_workflow import engine

        # Fake signing value for the test only; the real secret is never read.
        _PATCH.setenv('AI_SERVER_MEMORY_CONFIRMATION_SECRET', 'phase5g-test-only')
        workflows, memory = engine(_PATCH, memory_category=category)
        execute = memory.execute

        async def single_record(tool, *args, **kwargs):
            reply = await execute(tool, *args, **kwargs)
            if tool == 'memory.query':
                reply.data['items'] = reply.data['items'][:1]
            return reply

        memory.execute = single_record
        context = SimpleNamespace(user_id='u', session_id='s', device_id='device')
        case = Case(CalendarVoiceWorkflow(), context, object(),
                    lambda: sum(c[0] != 'memory.query' for c in memory.calls), None, workflows=workflows)

        async def personal_memory(request_context, *, write=None, habit_metadata=None):
            raise AssertionError('The fixture adapter owns memory reads')

        from pydantic import SecretStr
        case.session_extra = {'personal_memory': personal_memory,
                              '_proof': SimpleNamespace(deviceUid='device', credential=SecretStr('x' * 43))}
        await case.say(command)

        async def pending():
            state = await case.sessions.pending('u', 's', device_id='device')
            return state is not None and state.status == 'AWAITING_CONFIRMATION'

        case.pending = pending
        return case

    return build


async def planning_create():
    from tests.test_multi_intent_dispatch import Fixture, task

    fixture = Fixture([task(1, 'Report')])
    case = Case(fixture.calendar, SimpleNamespace(user_id='7', session_id='multi', device_id='9'),
                fixture.adapter, lambda: fixture.plan_count,
                lambda: bool(fixture.flow.engine.current
                             and fixture.flow.engine.current.dialogue.confirmation != 'DECLINED'),
                planning=fixture.flow)
    await case.say('Lập kế hoạch Piano 2 buổi, mỗi buổi 30 phút vào buổi sáng ngày mai')
    return case


async def planning_patched():
    case = await planning_create()
    await case.say('Đổi mỗi buổi 45 phút')
    return case


def _saved_plan(command, start='start_saved_plan_update'):
    async def build():
        calendar = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-12-03T10:00:00+07:00'))
        from app.personal_assistant.tool_boundary import TrustedToolContext
        context = TrustedToolContext('1', 'session', 'turn', device_id='2', dialogue_ready=True)
        calls = []

        class Adapter:
            def supports(self, tool):
                return True

            async def saved_plan_update(self, action, payload, *_):
                calls.append((action, payload))
                if action == 'confirm':
                    return {'id': '8', 'user_id': '1'}
                if not payload.get('plan_id'):
                    return {'matches': [{'id': '8', 'title': 'Toán', 'start_date': '2026-12-05'}]}
                return {'pending_id': 'server-proof', 'preview': {
                    'id': '8', 'title': 'Toán', 'moved_sessions': 1, 'moved_tasks': 1, 'completed_sessions': 3,
                    'cancelling_sessions': 1, 'tasks': 1, 'events': 1, 'reminders': 1, 'queued_deliveries': 0,
                    'conflicting_sessions': [], 'suggest_alternative': False}}

        adapter = Adapter()
        request = AudioContext(deadline=time.monotonic() + 30)
        await getattr(calendar, start)(command, context, adapter, request)
        if calendar._task_drafts[calendar._key(context)].get('plan_matches'):
            await calendar.continue_task_creation('số 1', context, adapter, request, other_pending=False)
        return Case(calendar, context, adapter,
                    lambda: sum(action == 'confirm' and not payload.get('rejected') for action, payload in calls),
                    lambda: calendar.has_task_draft(context))

    return build


async def task_create():
    from tests.test_multi_intent_dispatch import Fixture, task

    fixture = Fixture([task(1, 'Report')])
    case = Case(fixture.calendar, SimpleNamespace(user_id='7', session_id='multi', device_id='9'),
                fixture.adapter, _count(lambda: [a for a, _ in fixture.calls], 'create-confirm'),
                lambda: fixture.calendar.has_task_draft(
                    SimpleNamespace(user_id='7', session_id='multi', device_id='9')))
    await case.say('Tạo công việc Report hạn ngày 06/12/2030 lúc 9 giờ sáng')
    return case


def _task_update(command, *, deleted=False, said=True):
    async def build():
        from app.personal_assistant.tool_boundary import BackendToolReply
        from tests.test_multi_intent_dispatch import Fixture, task

        fixture = Fixture([task(1, 'Report')])
        row = {'id': '21', 'user_id': '7', 'title': 'Report', 'status': 'pending', 'priority': 'HIGH',
               'version': 'a' * 64, 'due_at': '2030-12-06T02:00:00+00:00'}
        calls = []

        async def read(*args):
            return BackendToolReply('SUCCESS', {'items': [dict(row)]})

        async def exchange(action, payload, *args, **kwargs):
            calls.append(action)
            if action == 'update-prepare':
                return {'pending_id': '11111111-1111-4111-8111-111111111111'}
            if deleted:
                return {'id': row['id'], 'deleted': True}
            return dict(row, status='completed', priority='LOW')

        async def gone(*args):
            # Read-after-delete: the task no longer exists.
            return BackendToolReply('NOT_FOUND')

        fixture.calendar._read_task_tool = read
        fixture.adapter._task_write_exchange = exchange
        if deleted:
            fixture.adapter._read_tasks = gone
        context = SimpleNamespace(user_id='7', session_id='multi', device_id='9')
        case = Case(fixture.calendar, context, fixture.adapter, _count(lambda: calls, 'update-confirm'),
                    lambda: fixture.calendar.has_task_draft(context))
        if said:
            await case.say(command)
        return case

    return build


async def reminder_create():
    from tests.test_reminder_voice import reminder_fixture

    calendar, context, row, backend, request = reminder_fixture()
    await calendar.reminders._prepare(row, 10, context, backend, request, proactive=False)
    return Case(calendar, context, backend,
                _count(lambda: [a for a, _ in backend.calls], 'create-confirm'),
                lambda: calendar.reminders.pending(context) is not None)


def _reminder_change(command):
    async def build():
        from tests.test_reminder_mutations import setup

        flow, context, backend, request, _ = setup()
        await flow.handle(command, context, backend, request, other_pending=False)
        return Case(flow.calendar, context, backend,
                    _count(lambda: [a for a, _ in backend.calls], 'change-confirm'),
                    lambda: flow.pending(context) is not None)

    return build


async def deadline_configure():
    from tests.test_deadline_warning import fixture

    calendar, context, request, backend = fixture()
    await calendar.configure_deadline_warning(
        'Tắt cảnh báo deadline công việc Report', context, backend, request)
    return Case(calendar, context, backend,
                _count(lambda: [name for name, _ in backend.calls], 'deadline.configure'),
                lambda: calendar.has_task_draft(context))


CASES = {
    'calendar-create': calendar_create,
    'calendar-update': calendar_update,
    'calendar-delete': calendar_delete,
    'calendar-recurring-delete': calendar_recurring_delete,
    'memory-create': memory_create,
    'memory-update': _memory_change('Tôi chuyển đến sống ở Huế rồi', 'personal_information'),
    'memory-delete': _memory_change('Xóa toàn bộ sở thích đã ghi nhớ', 'preference'),
    'planning-create': planning_create,
    'planning-patched': planning_patched,
    'saved-plan-update': _saved_plan(
        'Dời buổi 2 của kế hoạch Toán sang ngày 6 tháng 12 năm 2026 từ 10 giờ sáng đến 11 giờ sáng'),
    'saved-plan-cancel': _saved_plan('Hủy buổi 4 của kế hoạch Toán', 'start_saved_plan_cancellation'),
    'task-create': task_create,
    'task-status': _task_update('Đánh dấu hoàn thành công việc Report'),
    'task-priority': _task_update('Đổi mức ưu tiên của công việc Report sang thấp'),
    'task-delete': _task_update('Xóa công việc Report', deleted=True),
    'reminder-create': reminder_create,
    'reminder-update': _reminder_change('Đổi nhắc lịch Toán trước 5 phút'),
    'reminder-delete': _reminder_change('Xóa nhắc lịch Toán'),
    'deadline-configure': deadline_configure,
}
_PATCH = None


@pytest.fixture(autouse=True)
def _tool_patch(monkeypatch):
    global _PATCH
    _PATCH = monkeypatch


async def _pending(case):
    value = case.pending()
    return await value if asyncio.iscoroutine(value) else value


async def _ready(name):
    case = await CASES[name]()
    assert await _pending(case), 'fixture did not create a pending proposal'
    assert case.writes() == 0
    return case


@pytest.mark.parametrize('name', CASES)
def test_positive_control_accept_writes_exactly_once(name):
    async def run():
        case = await _ready(name)
        await case.say('Đồng ý')
        assert case.writes() == 1
        await case.say('Đồng ý')
        assert case.writes() == 1

    asyncio.run(run())


@pytest.mark.parametrize('text', REFUSALS)
@pytest.mark.parametrize('name', CASES)
def test_refusal_invalidates_pending_and_late_consent_writes_nothing(name, text):
    async def run():
        case = await _ready(name)
        reply = await case.say(text)
        assert case.writes() == 0, reply
        assert not await _pending(case), reply
        await case.say('Đồng ý')
        await case.say('Đúng')
        assert case.writes() == 0

    asyncio.run(run())


@pytest.mark.parametrize('text', AMBIGUOUS)
@pytest.mark.parametrize('name', CASES)
def test_ambiguous_phrase_never_writes(name, text):
    async def run():
        case = await _ready(name)
        reply = await case.say(text)
        assert case.writes() == 0, reply
        assert not str(reply or '').startswith('Đã xóa') and 'đã ghi nhớ' not in str(reply or '')

    asyncio.run(run())


@pytest.mark.parametrize('text', ['Đúng', 'Đúng rồi', 'Xác nhận', NFD('ĐÚNG RỒI!')])
@pytest.mark.parametrize('name', ['calendar-delete', 'memory-create', 'memory-delete', 'task-create', 'reminder-update'])
def test_valid_acceptance_still_executes(name, text):
    async def run():
        case = await _ready(name)
        await case.say(text)
        assert case.writes() == 1

    asyncio.run(run())


@pytest.mark.parametrize('other', [{'session_id': 'foreign'}, {'device_id': 'foreign'}], ids=['session', 'device'])
@pytest.mark.parametrize('name', ['calendar-delete', 'task-create', 'reminder-update'])
def test_foreign_refusal_keeps_the_owner_pending(name, other):
    async def run():
        case = await _ready(name)
        await case.say('Đừng', **other)
        assert await _pending(case) and case.writes() == 0
        await case.say('Đồng ý')
        assert case.writes() == 1

    asyncio.run(run())


@pytest.mark.parametrize('text', ['Đừng xóa lịch họp nhóm', 'Đừng xóa lịch họp nhóm ngày mai',
                                  'Tôi không muốn xóa lịch họp nhóm ngày mai', 'Thôi đừng xóa'])
def test_negated_delete_naming_the_target_invalidates_pending_delete(text):
    async def run():
        case = _calendar_case('delete')
        reply = await case.say(text)
        assert case.writes() == 0 and not case.pending(), reply
        await case.say('Xác nhận')
        assert case.writes() == 0

    asyncio.run(run())


@pytest.mark.parametrize('text', ['Đừng', 'Đừng xóa lịch họp nhóm ngày mai'])
def test_refusal_without_pending_creates_no_operation(text):
    async def run():
        from tests.test_calendar_entity_boundary import RecordingSchedule

        calendar = CalendarVoiceWorkflow()
        context = SimpleNamespace(user_id='7', session_id='idle', device_id='9')
        schedule = RecordingSchedule()
        case = Case(calendar, context, schedule, lambda: 0, lambda: False)
        await case.say(text)
        assert not schedule.calls and not schedule.payload and not calendar._drafts

    asyncio.run(run())



def test_a_spoken_task_delete_asks_first_then_deletes_and_reads_back():
    # 18/12: tasks could not be deleted by voice; reuses the confirmed task.update delete.
    async def run():
        case = await _task_update('Xóa công việc Report', deleted=True)()
        assert case.writes() == 0 and case.pending()
        reply = await case.say('Đồng ý')
        assert case.writes() == 1 and reply == 'Đã xóa công việc Report.', reply
    asyncio.run(run())
