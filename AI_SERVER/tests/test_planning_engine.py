"""PA-06 isolated fixtures; no service, credential, device or database access."""
import asyncio
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
import json
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.models.llm import ConversationKey
from app.personal_assistant.planning import PlanningEngine, format_draft
from app.personal_assistant.planning_context import (
    Occurrence, PlanningCommitError, PlanningContextReader, busy_occurrences,
)
from app.personal_assistant.planning_engine import (
    Activity, Habit, Interval, PlanningContext, Schedule, allocate, merge, subtract,
)
from app.personal_assistant.planning_semantic import PlanningSemantic
from app.personal_assistant.schema import Analysis, Entities, Operation, Temporal
from app.personal_assistant.tool_boundary import BackendToolReply
from app.personal_assistant.execution_contracts import BackendReceipt
from app.personal_assistant.understanding import UnderstandingError


ZONE = ZoneInfo('Asia/Ho_Chi_Minh')
KEY = ConversationKey('1', 'session', 'device')
NOW = datetime(2026, 11, 30, 6, tzinfo=ZONE)
CTX = PlanningContext(KEY, wake_time=time(7), sleep_time=time(22))


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=ZONE)


def interval(day, start, end):
    return Interval(at(day, start), at(day, end))


def analysis(**kwargs):
    fields = dict(goal='Tập piano', start=Temporal(raw='01/12/2026', date='2026-12-01'),
                  end=Temporal(raw='01/12/2026', date='2026-12-01'), duration_minutes=30)
    operation = Operation(id='op1', intent='plan.create', feature='PA-06', action='create',
                          source_text='Tập piano', entities=Entities(**(fields | kwargs)))
    return Analysis(scope='pa', operations=[operation], raw_input='Tập piano',
                    reference_time=NOW, timezone=ZONE.key, model='fixture')


def plan(schedule=Schedule('daily'), context=CTX, habit=None, **kwargs):
    return allocate(analysis(**kwargs).operations[0], schedule, context,
                    reference=NOW, zone=ZONE, habit=habit)


def test_pa06_b01_merge_overlap_nested_adjacent_and_half_open():
    assert merge((interval(1, 9, 11), interval(1, 7, 9), interval(1, 8, 9),
                  interval(1, 10, 12))) == (interval(1, 7, 12),)
    assert interval(1, 7, 8).intersection(interval(1, 8, 9)) is None
    assert subtract((interval(1, 7, 12),), (interval(1, 8, 10),)) == (
        interval(1, 7, 8), interval(1, 10, 12))


def test_direct_availability_and_numbered_plan_share_allocator_without_model():
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.planning_voice import PlanningVoiceFlow

    class ContextReader:
        async def read(self, session, period, request_context):
            return PlanningContext(KEY, busy=(interval(1, 7, 9), interval(1, 8, 10)))

        async def commit(self, *args):
            raise AssertionError('Preview must not write')

    async def run():
        engine = PlanningEngine(SimpleNamespace(key=KEY,valid=True), ContextReader())
        flow = PlanningVoiceFlow(engine,clock=lambda:NOW,calendar=CalendarVoiceWorkflow(clock=lambda:NOW))
        reply = await flow.handle('Tìm khung giờ rảnh 30 phút ngày mai', RequestContext())
        assert '00:00 đến 00:30' in reply and '10:00 đến 10:30' in reply
        assert engine.current is None
        request = 'Lập kế hoạch Piano 2 buổi, mỗi buổi 30 phút vào buổi sáng ngày mai'
        reply = await flow.handle(request,RequestContext())
        assert '2/2 buổi' in reply
        assert [slot.duration_minutes for slot in engine.current.allocation.slots] == [30,30]
        slots = engine.current.allocation.slots
        assert all(not slot.interval.intersection(interval(1,7,10)) for slot in slots)
        assert slots[0].interval.end <= slots[1].interval.start
        assert engine.current.dialogue.confirmation=='UNCONFIRMED'
        assert 'hủy' in await flow.handle('Không đồng ý',RequestContext())
    asyncio.run(run())


def test_pa06_b02_occurrence_exceptions_and_overnight_utc_boundary():
    overnight = Interval(at(1, 21), at(2, 1))
    boundary = interval(2, 0, 8)
    cancelled = Occurrence('series-exception', interval(2, 6, 7), True)
    result = busy_occurrences(boundary, (Occurrence('series-1', overnight), cancelled))
    assert result == (interval(2, 0, 1),)
    assert result[0].start.isoformat() == '2026-12-01T17:00:00+00:00'
    with pytest.raises(ValueError, match='timezone-aware'):
        Interval(at(1, 7).replace(tzinfo=None), at(1, 8))


@pytest.mark.parametrize('minutes, expected', [(60, 1), (61, 0)])
def test_pa06_b03_exact_fit_and_insufficient(minutes, expected):
    result = plan(context=replace(CTX, busy=(interval(1, 8, 22),)), duration_minutes=minutes)
    assert len(result.slots) == expected
    assert result.feasible == bool(expected)


def test_pa06_b04_empty_and_fully_occupied_calendar():
    assert plan().slots[0].interval.start == at(1, 7)
    full = plan(context=replace(CTX, busy=(interval(1, 7, 22),)))
    assert full.status == 'INSUFFICIENT_SLOTS' and full.required == 1 and not full.slots


def test_pa06_b05_overnight_awake_window_and_local_dates():
    result = plan(Schedule('date_range', wake_time=time(20), sleep_time=time(2)),
                  end=Temporal(raw='02/12/2026', date='2026-12-02'), duration_minutes=120,
                  context=replace(CTX, busy=(interval(1, 0, 2), interval(1, 20, 23))))
    assert result.slots[0].interval == Interval(at(1, 23), at(2, 1))


@pytest.mark.parametrize('count, weekly, end_day, expected', [
    (3, None, 6, 3), (10, None, 28, 10), (None, 3, 13, 6), (4, 3, 13, 4),
])
def test_pa06_c01_total_and_weekly_are_distinct(count, weekly, end_day, expected):
    end = Temporal(raw='end', date=at(end_day, 0).date().isoformat())
    result = plan(Schedule('date_range'), session_count=count, sessions_per_week=weekly, end=end)
    assert result.feasible and result.required == expected
    assert len(result.slots) == expected and all(slot.duration_minutes == 30 for slot in result.slots)
    if weekly:
        first_week = sum(slot.interval.start < at(7, 0) for slot in result.slots)
        assert first_week <= weekly
    assert all(left.interval.end <= right.interval.start
               for left, right in zip(result.slots, result.slots[1:]))


def test_pa06_c02_deadline_priority_and_hard_window():
    activities = (
        Activity('low', 'Bản nháp', 30, at(1, 9), 'low'),
        Activity('high', 'Bài tập', 30, at(1, 9), 'high'),
        Activity('urgent', 'Nộp bài', 30, at(1, 8), 'low'),
    )
    schedule = Schedule('deadline', activities=activities, required_window=interval(1, 7, 8))
    result = plan(schedule)
    assert [slot.activity.key for slot in result.slots] == ['urgent', 'high']
    assert result.unscheduled == ('low',)
    assert activities[0].deadline == at(1, 9)


def test_pa06_c03_retry_recovers_slot_for_constrained_activity():
    activities = (Activity('flex', 'Linh hoạt', 60, preferred_period='MORNING'),
                  Activity('fixed', 'Giờ cố định', 60, required_window=interval(1, 7, 8)))
    result = plan(Schedule('daily', activities=activities, required_window=interval(1, 7, 9)))
    assert result.feasible
    assert [slot.activity.key for slot in result.slots] == ['fixed', 'flex']


def test_pa06_c04_deadline_and_forbidden_intervals_are_hard():
    deadline = Temporal(raw='trước 8 giờ', date='2026-12-01', time='08:00')
    result = plan(Schedule('deadline', forbidden=(interval(1, 7, 8),)),
                  preferred_period='EVENING', deadline=deadline)
    assert result.required == 1 and not result.slots
    assert result.period.end == at(1, 8)


def test_pa06_d01_habit_soft_preference_and_direct_override():
    habit = Habit('habit.item.1', 'Tập nhạc buổi tối', 'EVENING')
    context = replace(CTX, habits=(habit,))
    proposed = plan(context=context, habit=habit)
    assert proposed.slots[0].interval.start == at(1, 18)
    assert proposed.applied_habit == habit.key and habit.time is None
    override = plan(context=context, habit=habit, preferred_period='MORNING')
    assert override.slots[0].interval.start == at(1, 7) and override.applied_habit is None
    fallback = plan(context=replace(context, busy=(interval(1, 18, 22),)), habit=habit)
    assert fallback.slots[0].interval.start == at(1, 7)
    assert fallback.preference_misses == ('session-1',)
    with pytest.raises(ValueError, match='verified planning context'):
        plan(habit=habit)


def test_pa06_d02_missing_memory_and_optional_preferences():
    result = plan(context=PlanningContext(KEY, wake_time=time(7)))
    assert result.missing == ('sleep_time',)
    result = plan(context=replace(CTX, preferences=('Tập piano', 'Xem phim')),
                  duration_minutes=None)
    assert result.slots[0].proposed_duration
    assert result.optional_preferences == ('Tập piano',)


def test_pa06_c05_free_time_does_not_invent_activities():
    result = plan(Schedule('free_time'), context=replace(CTX, busy=(interval(1, 8, 21),)),
                  start=Temporal(raw='ngày mai', date='2026-12-01'), end=None, goal=None)
    assert result.feasible and not result.slots
    assert result.free == (interval(1, 7, 8), interval(1, 21, 22))


def test_pa06_c06_prioritize_visible_tasks_without_making_deadlines_busy():
    context = replace(CTX, tasks=(
        {'id': 'low', 'title': 'Nghiên cứu', 'status': 'in_progress',
         'priority': 'low', 'deadline': at(1, 10), 'progress_percent': 40},
        {'id': 'urgent', 'title': 'Sửa bài', 'status': 'in_progress',
         'priority': 'urgent', 'deadline': at(1, 8), 'remaining_minutes': 60},
        {'id': 'done', 'title': 'Đã hoàn thành', 'status': 'completed'},
    ))
    output = plan(Schedule('daily'), context=context, goal=None)
    assert [slot.activity.key for slot in output.slots] == ['urgent', 'low']
    assert output.slots[0].interval == interval(1, 7, 8)
    assert output.slots[1].interval.start == at(1, 8)
    assert output.slots[1].proposed_duration


def test_pa06_e04_conflict_proposal_stays_outside_confirmable_slots():
    context = replace(CTX, busy=(interval(1, 7, 22),))
    assert not plan(context=context).conflict_proposals
    result = plan(Schedule('daily', consider_conflicts=True), context=context)
    assert not result.feasible and not result.slots
    assert result.conflict_proposals[0].start == at(1, 7)
    assert result.conflict_proposals[0].end == at(1, 7, 30)


class FakeGemma:
    max_output_tokens = 2048

    def __init__(self, *answers):
        self.adapter = self
        self.answers = iter(answers)
        self.calls = []

    async def discover_model(self):
        return 'fixture'

    async def structured(self, request, context, schema):
        if set(schema.get('properties', ())) == {'period'}:
            return json.dumps({'period': 'NONE'})  # usual part of the day: no hint
        self.calls.append((request, schema))
        return json.dumps(next(self.answers))


from app.services.audio_context import AudioContext

def RequestContext():
    return AudioContext(deadline=None)


def proposal(text, planning_type, entities=None, **details):
    return dict(scope='pa', operations=[dict(id='op1', intent='plan.create', feature='PA-06',
                                              action='create', source_text=text, entities=entities or {})],
                planning=dict(planning_type=planning_type, **details))


@pytest.mark.parametrize('text, kind, entities, fields', [
    ('Lập kế hoạch ngày mai', 'daily', {'start': {'raw': 'ngày mai'}},
     {'start': '2026-12-01'}),
    ('Tuần tới luyện đàn ba buổi, mỗi buổi 30 phút, ưu tiên buổi tối', 'weekly',
     {'start': {'raw': 'Tuần tới'}, 'goal': 'luyện đàn', 'duration_minutes': 30,
      'preferred_period': 'EVENING'},
     {'start': '2026-12-07', 'end': '2026-12-13', 'session_count': 3,
      'sessions_per_week': None, 'duration_minutes': 30, 'preferred_period': 'EVENING'}),
    ('Học đàn 10 buổi trong tháng tới', 'date_range',
     {'start': {'raw': 'tháng tới'}, 'end': {'raw': 'tháng tới'}, 'goal': 'Học đàn'},
     {'start': '2026-12-01', 'end': '2026-12-31', 'session_count': 10, 'sessions_per_week': None}),
    ('Luyện đàn hai buổi mỗi tuần', 'goal', {'goal': 'Luyện đàn'},
     {'session_count': None, 'sessions_per_week': 2}),
    ('Lập kế hoạch hoàn thành bài tập trước thứ sáu', 'deadline',
     {'goal': 'hoàn thành bài tập', 'deadline': {'raw': 'thứ sáu'}}, {'deadline': '2026-12-04'}),
    ('Ngày mai tôi còn rảnh khi nào?', 'free_time', {'start': {'raw': 'Ngày mai'}},
     {'start': '2026-12-01'}),
])
def test_pa06_a01_scoped_semantic_contract(text, kind, entities, fields):
    fake = FakeGemma(proposal(text, kind, entities))
    engine = PlanningEngine(SimpleNamespace(key=KEY, valid=True), None, PlanningSemantic(fake))

    async def run():
        kwargs = dict(reference_time=NOW, request_context=RequestContext())
        assert await engine.analyze(text, activated=False, **kwargs) is None
        assert not fake.calls
        result, schedule = await engine.analyze(text, activated=True, **kwargs)
        actual = result.operations[0].entities
        assert schedule.planning_type == kind
        for name, value in fields.items():
            item = getattr(actual, name)
            assert (item.date if isinstance(item, Temporal) else item) == value
        assert len(fake.calls) == 1
        assert fake.calls[0][1]['$defs']['Operation']['properties']['feature']['enum'] == ['PA-06']

    asyncio.run(run())


@pytest.mark.parametrize('entities', [
    {'session_count': 5}, {'sessions_per_week': 2}, {'duration_minutes': 0},
    {'duration_minutes': 25}, {'goal': 'Tự bịa'}, {'start': {'raw': 'ngày kia', 'date': '2026-12-02'}},
])
def test_pa06_a02_reject_ungrounded_values(entities):
    text = 'Ngày mai luyện đàn hai buổi'
    semantic = PlanningSemantic(FakeGemma(proposal(text, 'daily', entities)))
    with pytest.raises((ValueError, UnderstandingError)):
        asyncio.run(semantic.analyze(text, key=KEY, reference_time=NOW,
                                     timezone=ZONE.key, context=RequestContext()))


def test_pa06_a03_required_period_and_missing_constraints():
    text = 'Ngày mai luyện đàn chỉ buổi chiều, ngủ lúc 10 giờ tối'
    fake = FakeGemma(proposal(text, 'daily', {'goal': 'luyện đàn', 'start': {'raw': 'Ngày mai'}},
                              required_period='AFTERNOON', required_period_evidence='chỉ buổi chiều',
                              sleep_evidence='ngủ lúc 10 giờ tối'))
    result, schedule = asyncio.run(PlanningSemantic(fake).analyze(
        text, key=KEY, reference_time=NOW, timezone=ZONE.key, context=RequestContext()))
    output = allocate(result.operations[0], schedule, CTX, reference=NOW, zone=ZONE)
    assert output.slots[0].interval.start == at(1, 14) and schedule.sleep_time == time(22)
    result.operations[0].constraints.append('unresolved_user_constraints')
    output = allocate(result.operations[0], schedule, CTX, reference=NOW, zone=ZONE)
    assert output.missing == ('constraints',)


def test_pa06_a04_grounded_exclusion_and_optional_activity():
    text = ('Lập kế hoạch ngày mai, luyện đàn, đọc sách nếu còn thời gian. '
            'Tránh từ 07:00 ngày mai đến 18:00 ngày mai.')
    fake = FakeGemma(proposal(
        text, 'daily', {'start': {'raw': 'ngày mai'}},
        excluded=[{'evidence': 'Tránh từ 07:00 ngày mai đến 18:00 ngày mai',
                   'start': '07:00 ngày mai', 'end': '18:00 ngày mai'}],
        activities=[{'title': 'luyện đàn'},
                    {'title': 'đọc sách', 'optional_evidence': 'đọc sách nếu còn thời gian'}]))
    result, schedule = asyncio.run(PlanningSemantic(fake).analyze(
        text, key=KEY, reference_time=NOW, timezone=ZONE.key, context=RequestContext()))
    output = allocate(result.operations[0], schedule, CTX, reference=NOW, zone=ZONE)
    assert output.required == 1 and len(output.slots) == 2
    assert schedule.forbidden == (interval(1, 7, 18),)
    assert output.slots[0].interval.start == at(1, 18)
    assert output.slots[1].activity.optional


def test_pa06_a05_unfounded_window_rejected():
    text = 'Lập kế hoạch ngày mai, luyện đàn'
    fake = FakeGemma(proposal(
        text, 'daily', {'start': {'raw': 'ngày mai'}},
        required_window={'evidence': 'Chỉ từ 7h ngày mai tới 8h ngày mai',
                         'start': '7h ngày mai', 'end': '8h ngày mai'}))
    with pytest.raises(UnderstandingError, match='ungrounded_planning_window'):
        asyncio.run(PlanningSemantic(fake).analyze(
            text, key=KEY, reference_time=NOW, timezone=ZONE.key, context=RequestContext()))


def test_pa06_d03_direct_semantic_irrelevant_and_unknown_habits():
    habits = (Habit('habit.item.1', 'Tập piano', 'EVENING'),
              Habit('habit.item.2', 'Luyện kỹ năng âm nhạc', 'AFTERNOON'),
              Habit('habit.item.3', 'Xem phim'),
              Habit('habit.item.4', 'Chạy bộ', 'MORNING'))
    fake = FakeGemma({'matches': [1]}, {'matches': []}, {'matches': [3]})
    semantic = PlanningSemantic(fake)

    async def run():
        ctx = RequestContext()
        assert await semantic.habit('Tập piano', habits, 'fixture', KEY, ctx) == habits[0]
        assert not fake.calls
        assert await semantic.habit('Học đàn', habits, 'fixture', KEY, ctx) == habits[1]
        assert await semantic.habit('Nộp thuế', habits, 'fixture', KEY, ctx) is None
        assert await semantic.habit('Đọc sách', habits, 'fixture', KEY, ctx) is None
        assert len(fake.calls) == 3
    asyncio.run(run())


class Reader:
    async def read(self, session, period, request_context):
        return CTX


def test_pa06_e01_revision_keeps_unaffected_slots_and_never_dispatches():
    fake = FakeGemma({'duration_minutes': 45})
    session = SimpleNamespace(key=KEY, valid=True)
    engine = PlanningEngine(session, Reader(), PlanningSemantic(fake))

    async def run():
        first = await engine.propose(analysis(session_count=3), Schedule('daily'), request_context=None)
        assert first.revision == 1
        assert engine.confirm(1, 'Đúng rồi').dialogue.confirmation == 'CONFIRMED'
        first.dialogue.revision = 99  # Caller snapshots cannot modify stored state.
        selected = first.allocation.slots[-1].activity.key
        revised = await engine.revise_from_text(1, selected, 'Đổi buổi này thành 45 phút',
                                               reference_time=NOW, request_context=RequestContext())
        assert revised.revision == 2 and revised.dialogue.confirmation == 'UNCONFIRMED'
        assert revised.allocation.slots[:2] == first.allocation.slots[:2]
        assert revised.allocation.slots[-1].duration_minutes == 45
        with pytest.raises(ValueError, match='Stale'):
            engine.confirm(1, 'Đúng rồi')
        with pytest.raises(ValueError, match='explicit'):
            engine.confirm(2, 'Có thể sửa tiếp không?')
        formatted = format_draft(engine.confirm(2, 'Đúng rồi'))
        assert '3/3 buổi' in formatted and '45 phút' in formatted and 'đã lưu' not in formatted
        session.valid = False
        with pytest.raises(PermissionError):
            engine.confirm(2, 'Đúng rồi')
    asyncio.run(run())


def test_pa06_e02_concurrent_revision_cannot_overwrite_current_draft():
    class RacingReader(Reader):
        async def read(self, session, period, request_context):
            await asyncio.sleep(0)
            return CTX
    engine = PlanningEngine(SimpleNamespace(key=KEY, valid=True), RacingReader())

    async def run():
        input_analysis = analysis()
        results = await asyncio.gather(*(engine.propose(input_analysis, Schedule('daily'),
                                                       request_context=None) for _ in range(2)),
                                       return_exceptions=True)
        assert sum(isinstance(item, ValueError) for item in results) == 1
    asyncio.run(run())


@pytest.mark.parametrize('foreign, recurring, plans', [(True, False, False), (False, True, True),
                                                     (False, False, False)])
def test_pa06_e03_read_context_owner_and_backend_coverage(foreign, recurring, plans):
    class FixtureSession:
        valid = True
        key = KEY

        async def personal_memory(self, _context, **kwargs):
            assert not kwargs
            # The consent-filtered API supplies only these rows.
            return SimpleNamespace(saved=False, items=[{'key': 'habit.item.1', 'value': 'Tập đàn'}],
                                   habitMetadata={'habit.item.1': {'period': 'EVENING', 'time': None}})

    class Adapter:
        async def execute(self, tool, args, context, *, operation_id, request_context):
            assert tool in ('assistant.query', 'plan.query')
            owner = '2' if foreign else KEY.user_id
            event = dict(id='e', user_id=owner, title='Họp', starts_at=at(1, 8).isoformat(),
                         ends_at=at(1, 9).isoformat(), recurrence_rule='FREQ=DAILY' if recurring else None)
            data = ({'events': [event], 'tasks': []} if tool == 'assistant.query'
                    else {'plans': [{'user_id': owner, 'total_sessions': 3, 'status': 'active'}] if plans else []})
            return BackendToolReply('SUCCESS', data, True, BackendReceipt(
                execution_id='fixture', tool_id=tool, operation_id=operation_id,
                user_id=KEY.user_id, session_id=KEY.session_id, correlation_id=context.correlation_id))

    reader = PlanningContextReader(Adapter())
    result = reader.read(FixtureSession(), interval(1, 7, 22), None)
    if foreign:
        with pytest.raises(PermissionError, match='owner mismatch'):
            asyncio.run(result)
    else:
        facts = asyncio.run(result)
        assert facts.habits[0].period == 'EVENING' and facts.habits[0].time is None
        if recurring:
            assert facts.blockers == ('calendar_occurrences_and_exceptions', 'existing_plan_session_times')
        else:
            assert facts.busy == (interval(1, 8, 9),)


@pytest.mark.parametrize('excluded', ['Đừng xếp lịch vào thứ Bảy', 'Không học thứ Bảy'])
def test_planning_followups_keep_other_fields_and_cancel_current_revision(excluded):
    fake = FakeGemma({'earliest_time': 'chỉ rảnh sau 6 giờ tối'},
                     {'excluded_weekdays': excluded},
                     {'session_count': 5}, {'deadline_shift': 'thêm một tuần'},
                     {'move_day': 'Chuyển buổi thứ hai sang ngày khác'})
    engine = PlanningEngine(SimpleNamespace(key=KEY, valid=True), Reader(), PlanningSemantic(fake))

    async def run():
        start = analysis(session_count=3, end=Temporal(raw='14/12/2026', date='2026-12-14'),
                         deadline=Temporal(raw='08/12/2026', date='2026-12-08'))
        draft = await engine.propose(start, Schedule('date_range'), request_context=None)
        for transcript in ('Tao chỉ rảnh sau 6 giờ tối', excluded,
                           'Tăng lên 5 buổi', 'Dời deadline thêm một tuần'):
            draft = await engine.revise_plan_from_text(draft.revision, transcript,
                                                       reference_time=NOW, request_context=None)
        assert draft.revision == 5 and len(draft.allocation.slots) == 5
        assert draft.dialogue.analysis.operations[0].entities.deadline.date == '2026-12-15'
        assert draft.dialogue.analysis.operations[0].entities.session_count == 5
        assert all(slot.interval.start.astimezone(ZONE).hour >= 18 and
                   slot.interval.start.astimezone(ZONE).weekday() != 5 for slot in draft.allocation.slots)
        selected = draft.allocation.slots[1]
        revised = await engine.revise_from_text(5, selected.activity.key,
            'Chuyển buổi thứ hai sang ngày khác', reference_time=NOW, request_context=None)
        moved = next(slot for slot in revised.allocation.slots if slot.activity.key == selected.activity.key)
        assert moved.interval.start.astimezone(ZONE).date() != selected.interval.start.astimezone(ZONE).date()
        assert set(draft.allocation.slots) - {selected} <= set(revised.allocation.slots)
        assert engine.decline(6, 'Thôi, không lưu nữa').dialogue.confirmation == 'DECLINED'
        with pytest.raises(ValueError):
            engine.confirm(6, 'Đồng ý, lưu kế hoạch đi')
    asyncio.run(run())


def test_planning_commit_preflight_rejects_a_new_calendar_conflict():
    class MutableReader:
        context = replace(CTX, source_version='a' * 64)

        async def read(self, *args):
            return self.context

    reader = MutableReader()
    engine = PlanningEngine(SimpleNamespace(key=KEY, valid=True), reader)

    async def run():
        draft = await engine.propose(analysis(), Schedule('daily'), request_context=None)
        with pytest.raises(ValueError, match='confirmed'):
            await engine.prepare_commit(draft.revision, reference_time=NOW, request_context=None)
        engine.confirm(draft.revision, 'Đồng ý, lưu kế hoạch đi')
        proposal = await engine.prepare_commit(draft.revision, reference_time=NOW, request_context=None)
        assert proposal.context_version == 'a' * 64
        assert proposal.sessions[0][1:] == (at(1, 7), at(1, 7, 30))
        replay = await engine.prepare_commit(draft.revision, reference_time=NOW, request_context=None)
        assert proposal == replay
        reader.context = replace(reader.context, busy=(interval(1, 7, 8),), source_version='b' * 64)
        with pytest.raises(ValueError, match='violates'):
            await engine.prepare_commit(draft.revision, reference_time=NOW, request_context=None)
    asyncio.run(run())


def test_planning_context_expands_daily_rule_and_excludes_cancelled_occurrence():
    class Session:
        key = KEY
        valid = True

        async def personal_memory(self, context):
            return SimpleNamespace(saved=False, items=[], habitMetadata={})

    class Adapter:
        async def execute(self, tool, args, context, *, operation_id, request_context):
            assert tool == 'planning.context'
            master = {'id': '10', 'user_id': '1', 'timezone': ZONE.key,
                      'starts_at': at(1, 8).isoformat(), 'ends_at': at(1, 9).isoformat(),
                      'series_id': 'series', 'recurrence_index': 0,
                      'recurrence_rule': 'FREQ=DAILY;COUNT=3'}
            exception = {'id': '11', 'user_id': '1', 'series_id': 'series', 'recurrence_index': 1,
                         'recurrence_exception': True, 'status': 'cancelled'}
            one_time = {'id': '12', 'user_id': '1', 'plan_id': '9',
                        'starts_at': at(2, 10).isoformat(), 'ends_at': at(2, 11).isoformat()}
            data = {'events': [master, exception, one_time], 'plans': [{'id': '9', 'user_id': '1'}],
                    'tasks': [{'id': '13', 'user_id': '1', 'event_id': '12', 'priority': 'HIGH'}],
                    'occurrences': [
                        {'key': '10:2', 'starts_at': at(3, 8).isoformat(), 'ends_at': at(3, 9).isoformat()},
                        {'key': '12', 'starts_at': at(2, 10).isoformat(), 'ends_at': at(2, 11).isoformat()},
                    ], 'blockers': [],
                    'version': 'c' * 64}
            receipt = BackendReceipt(execution_id='fixture', tool_id=tool, operation_id=operation_id,
                                     user_id=KEY.user_id, session_id=KEY.session_id,
                                     correlation_id=context.correlation_id)
            return BackendToolReply('SUCCESS', data, True, receipt)

    reader = PlanningContextReader(Adapter(), planning_context_api=True)
    result = asyncio.run(reader.read(Session(), Interval(at(2, 0), at(4, 0)), None))
    assert not result.blockers
    assert set(result.busy) == {interval(2, 10, 11), interval(3, 8, 9)}
    assert not result.tasks
    assert result.source_version == 'c' * 64


def test_voice_planning_routes_explicit_input_then_reconciles_without_replay():
    from app.services.planning_voice import PlanningVoiceFlow

    class Writer(Reader):
        def __init__(self):
            self.payloads = []

        async def read(self, session, period, request_context):
            return replace(CTX, source_version='e' * 64)

        async def commit(self, session, proposal, request_context):
            self.payloads.append(proposal.payload())
            if len(self.payloads) == 1:
                raise PlanningCommitError('TIMEOUT')
            return '12'

        async def reconcile(self,session,proposal,request_context):
            assert proposal.payload()==self.payloads[0]
            return {'status':'SUCCESS','data':{'plan_id':'12'}}

    writer = Writer()
    request = 'Lên kế hoạch luyện đàn ngày mai hai buổi, mỗi buổi 30 phút'
    fake = FakeGemma(proposal(request, 'daily', {'goal': 'luyện đàn', 'start': {'raw': 'ngày mai'}}))
    session = SimpleNamespace(key=KEY, valid=True)
    engine = PlanningEngine(session, writer, PlanningSemantic(fake))
    flow = PlanningVoiceFlow(engine, clock=lambda: NOW)

    async def run():
        for text in ('Tạo lịch luyện đàn lúc 2 giờ chiều mai', 'Nhớ rằng tôi thích luyện đàn',
                     'Tôi có kế hoạch gì tuần tới?', 'Lời bài hát này là gì?'):
            assert await flow.handle(text, RequestContext()) is None
        assert 'chưa có bản dự thảo' in await flow.handle('Đồng ý, lưu kế hoạch đi', RequestContext())
        assert not fake.calls
        assert '2/2 buổi' in await flow.handle(request, RequestContext())
        assert not writer.payloads
        assert await flow.handle('Đúng rồi', RequestContext(), other_pending=True) is None
        assert not writer.payloads
        assert 'Chưa nhận được xác nhận' in await flow.handle('Đồng ý, lưu kế hoạch đi', RequestContext())
        assert 'Đã lưu kế hoạch' in await flow.handle('Đồng ý, lưu kế hoạch đi', RequestContext())
        assert len(writer.payloads)==1
        assert 'Mã kế hoạch là 12' in await flow.handle('Xác nhận', RequestContext())
        assert len(writer.payloads) == 1
        session.valid = False
        with pytest.raises(PermissionError):
            await flow.handle('Xác nhận', RequestContext())
    asyncio.run(run())
