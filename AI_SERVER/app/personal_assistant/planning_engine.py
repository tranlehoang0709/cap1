"""Read-only PA-06 scheduling over verified context and grounded entities."""
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from app.models.llm import ConversationKey
from app.personal_assistant.schema import Operation


Period = Literal['MORNING', 'NOON', 'AFTERNOON', 'EVENING']
PERIODS = {
    'MORNING': (time(6), time(12)), 'NOON': (time(12), time(14)),
    'AFTERNOON': (time(14), time(18)), 'EVENING': (time(18), time(23)),
}
Priority = Literal['low', 'medium', 'high', 'urgent']
PRIORITIES = ('urgent', 'high', 'medium', 'low')


@dataclass(frozen=True, order=True)
class Interval:
    start: datetime
    end: datetime

    def __post_init__(self):
        if self.start.utcoffset() is None or self.end.utcoffset() is None:
            raise ValueError('Planning intervals must be timezone-aware')
        object.__setattr__(self, 'start', self.start.astimezone(timezone.utc))
        object.__setattr__(self, 'end', self.end.astimezone(timezone.utc))
        if self.start >= self.end:
            raise ValueError('Planning interval must have positive length')

    def intersection(self, other):
        start, end = max(self.start, other.start), min(self.end, other.end)
        return Interval(start, end) if start < end else None


def merge(intervals):
    merged = []
    for interval in sorted(intervals):
        if merged and interval.start <= merged[-1].end:
            merged[-1] = Interval(merged[-1].start, max(merged[-1].end, interval.end))
        else:
            merged.append(interval)
    return tuple(merged)


def subtract(windows, busy):
    blocked = merge(busy)
    free = []
    for window in merge(windows):
        cursor = window.start
        for interval in blocked:
            overlap = window.intersection(interval)
            if overlap:
                if cursor < overlap.start:
                    free.append(Interval(cursor, overlap.start))
                cursor = overlap.end
        if cursor < window.end:
            free.append(Interval(cursor, window.end))
    return tuple(free)


@dataclass(frozen=True)
class Activity:
    key: str
    title: str
    duration_minutes: int | None = None
    deadline: datetime | None = None
    priority: Priority = 'medium'
    required_window: Interval | None = None
    preferred_period: Period | None = None
    optional: bool = False
    excluded_dates: frozenset[date] = frozenset()

    def __post_init__(self):
        if not self.key.strip() or not self.title.strip():
            raise ValueError('Activity key and title are required')
        if self.duration_minutes is not None and (
                type(self.duration_minutes) is not int or self.duration_minutes < 1):
            raise ValueError('Activity duration must be a positive integer')
        if self.deadline is not None and self.deadline.utcoffset() is None:
            raise ValueError('Activity deadline requires a timezone')
        if self.priority not in PRIORITIES or (
                self.preferred_period is not None and self.preferred_period not in PERIODS):
            raise ValueError('Invalid activity priority or period')


@dataclass(frozen=True)
class Habit:
    key: str
    content: str
    period: Period | None = None
    time: time | None = None
    frequency: str | None = None
    recurrence: str | None = None


@dataclass(frozen=True)
class PlanningContext:
    key: ConversationKey
    busy: tuple[Interval, ...] = ()
    tasks: tuple[dict, ...] = ()
    plans: tuple[dict, ...] = ()
    habits: tuple[Habit, ...] = ()
    preferences: tuple[str, ...] = ()
    profile: tuple[tuple[str, str], ...] = ()
    wake_time: time | None = None
    sleep_time: time | None = None
    blockers: tuple[str, ...] = ()
    source_version: str | None = None


@dataclass(frozen=True)
class Slot:
    activity: Activity
    interval: Interval
    source_free_interval: Interval
    preference_match: bool
    proposed_duration: bool
    constraint_validation: Literal['VALID'] = 'VALID'

    @property
    def duration_minutes(self):
        return int((self.interval.end - self.interval.start).total_seconds() // 60)


@dataclass(frozen=True)
class Schedule:
    planning_type: Literal['daily', 'weekly', 'date_range', 'goal', 'deadline', 'free_time']
    activities: tuple[Activity, ...] = ()
    forbidden: tuple[Interval, ...] = ()
    required_window: Interval | None = None
    required_period: Period | None = None
    consider_conflicts: bool = False
    earliest_time: time | None = None
    excluded_weekdays: frozenset[int] = frozenset()
    wake_time: time | None = None
    sleep_time: time | None = None
    suggested_duration: int = 30

    def __post_init__(self):
        if self.planning_type not in ('daily', 'weekly', 'date_range', 'goal', 'deadline', 'free_time'):
            raise ValueError('Unsupported planning type')
        if len({activity.key for activity in self.activities}) != len(self.activities):
            raise ValueError('Duplicate activity keys')
        if type(self.suggested_duration) is not int or self.suggested_duration < 1:
            raise ValueError('Suggested duration must be a positive integer')
        if self.required_period is not None and self.required_period not in PERIODS:
            raise ValueError('Unsupported required period')
        if any(type(day) is not int or not 0 <= day <= 6 for day in self.excluded_weekdays):
            raise ValueError('Invalid excluded weekday')
        if self.earliest_time is not None and self.earliest_time.tzinfo is not None:
            raise ValueError('Daily clock must be local')


@dataclass(frozen=True)
class Allocation:
    period: Interval | None = None
    free: tuple[Interval, ...] = ()
    slots: tuple[Slot, ...] = ()
    missing: tuple[str, ...] = ()
    blockers: tuple[str, ...] = ()
    unscheduled: tuple[str, ...] = ()
    required: int = 0
    applied_habit: str | None = None
    preference_misses: tuple[str, ...] = ()
    optional_preferences: tuple[str, ...] = ()
    conflict_proposals: tuple[Interval, ...] = ()

    @property
    def feasible(self):
        return not (self.missing or self.blockers or self.unscheduled)

    @property
    def status(self):
        if self.blockers:
            return 'BLOCKED'
        if self.missing:
            return 'MISSING_INFORMATION'
        return 'FEASIBLE' if self.feasible else 'INSUFFICIENT_SLOTS'


def _at(day, clock, zone):
    return datetime.combine(day, clock, zone)


def planning_period(operation, schedule, reference, zone):
    if reference.utcoffset() is None:
        raise ValueError('Planning reference time requires a timezone')
    entities = operation.entities
    start = date.fromisoformat(entities.start.date) if entities.start and entities.start.date else None
    end = date.fromisoformat(entities.end.date) if entities.end and entities.end.date else None
    deadline = entities.deadline
    if deadline and not deadline.date:
        return None, ('deadline',)
    if deadline and not start:
        start = reference.astimezone(zone).date()
    if not end:
        if deadline:
            end = date.fromisoformat(deadline.date)
        elif schedule.planning_type in ('daily', 'free_time'):
            end = start
        elif start and operation.entities.session_count and operation.entities.sessions_per_week:
            weeks = (operation.entities.session_count + operation.entities.sessions_per_week - 1) // operation.entities.sessions_per_week
            end = start + timedelta(days=weeks * 7 - 1)
    missing = tuple(name for name, value in (('start_date', start), ('end_date', end)) if not value)
    if missing:
        return None, missing
    if start > end:
        raise ValueError('Planning starts after its end date')
    left = _at(start, time.min, zone)
    right = _at(end + timedelta(days=1), time.min, zone)
    if deadline:
        clock = time.fromisoformat(deadline.time) if deadline.time else time.min
        right = min(right, _at(date.fromisoformat(deadline.date), clock, zone))
    if right <= left:
        raise ValueError('Deadline leaves no time in the planning period')
    return Interval(left, right), ()


def _windows(period, reference, wake, sleep, zone):
    day = period.start.astimezone(zone).date()
    if sleep is not None and wake is not None and sleep < wake:
        day -= timedelta(days=1)
    while _at(day, time.min, zone) < period.end:
        overnight = wake is not None and sleep is not None and wake > sleep
        end_day = day + timedelta(days=1 if sleep is None else int(overnight))
        left = max(_at(day, wake or time.min, zone), period.start, reference)
        right = min(_at(end_day, sleep or time.min, zone), period.end)
        if left < right:
            yield Interval(left, right)
        day += timedelta(days=1)


def _week(day):
    return day - timedelta(days=day.weekday())


def _activities(operation, schedule, period, zone):
    entities = operation.entities
    if schedule.activities:
        return schedule.activities, entities.sessions_per_week
    if schedule.planning_type == 'free_time':
        return (), None
    count = entities.session_count
    weekly = entities.sessions_per_week
    first = _week(period.start.astimezone(zone).date())
    last = _week((period.end - timedelta(microseconds=1)).astimezone(zone).date())
    week_count = (last - first).days // 7 + 1
    if count is None:
        count = weekly * week_count if weekly else 1
    title = entities.goal or entities.title
    activities = tuple(Activity(f'session-{index + 1}', title, entities.duration_minutes,
                                priority=entities.priority or 'medium') for index in range(count))
    return activities, weekly


def _candidates(free, activity, duration, preferred, habit_time, zone):
    for source in free:
        usable = source.intersection(activity.required_window) if activity.required_window else source
        if usable is None:
            continue
        end = min(usable.end, activity.deadline) if activity.deadline else usable.end
        day = usable.start.astimezone(zone).date()
        while _at(day, time.min, zone) < end:
            left = max(usable.start, _at(day, time.min, zone))
            next_day = _at(day + timedelta(days=1), time.min, zone)
            starts = {left}
            if preferred:
                starts.add(max(left, _at(day, PERIODS[preferred][0], zone)))
            if habit_time:
                starts.add(_at(day, habit_time, zone))
            for start in sorted(starts):
                if start.second or start.microsecond:
                    start = start.replace(second=0, microsecond=0) + timedelta(minutes=1)
                finish = start.astimezone(timezone.utc) + duration
                if left <= start < next_day and finish <= end and day not in activity.excluded_dates:
                    matches = (not preferred or (_at(day, PERIODS[preferred][0], zone) <= start
                                                 and finish <= _at(day, PERIODS[preferred][1], zone)))
                    yield Interval(start, finish), source, matches, day
            day += timedelta(days=1)


def allocate(operation: Operation, schedule: Schedule, context: PlanningContext, *,
             reference: datetime, zone: ZoneInfo, habit: Habit | None = None,
             retained: tuple[Slot, ...] = (), preserve_order=False) -> Allocation:
    availability = operation.action == 'query' and schedule.planning_type == 'free_time'
    if operation.feature != 'PA-06' or (operation.action not in ('create', 'update') and not availability):
        raise ValueError('Scheduling requires a PA-06 proposal')
    period, missing = planning_period(operation, schedule, reference, zone)
    # A period that already ended has no room by definition: ask for the dates
    # again instead of reporting every session as unscheduled.
    if operation.action == 'create' and period is not None and period.end <= reference:
        return Allocation(period=period, missing=('future_dates',))
    wake = schedule.wake_time if schedule.wake_time is not None else context.wake_time
    sleep = schedule.sleep_time if schedule.sleep_time is not None else context.sleep_time
    calendar_only = availability or (
        operation.action in ('create', 'update')
        and bool(
            schedule.required_period
            or schedule.required_window
        )
    )
    # Explicit windows can supply missing bounds, but never erase known habits.
    # A soft preference cannot authorize an unrestricted 24-hour planning day.
    if wake is None and not calendar_only:
        missing += ('wake_time',)
    if sleep is None and not calendar_only:
        missing += ('sleep_time',)
    pending_tasks = tuple(row for row in context.tasks if row.get('status') not in ('completed', 'cancelled'))
    goal = operation.entities.goal or operation.entities.title
    # "6 buổi" describes one repeated activity; when its name was not understood,
    # the waiting tasks are not a substitute for it.
    described = (operation.entities.session_count or operation.entities.sessions_per_week
                 or operation.entities.duration_minutes)
    if not (goal or schedule.activities or schedule.planning_type == 'free_time'
            or (pending_tasks and not described)):
        missing += ('goal',)
    if any(item != 'preserve_existing_schedule' for item in operation.constraints):
        missing += ('constraints',)
    if missing or context.blockers:
        return Allocation(period=period, missing=missing, blockers=context.blockers)
    if ((wake is not None and sleep is not None and wake == sleep)
            or any(clock is not None and clock.tzinfo is not None for clock in (wake,sleep))):
        raise ValueError('Invalid wake/sleep window')
    preferred = operation.entities.preferred_period
    if preferred is not None and preferred not in PERIODS:
        raise ValueError('Unsupported preferred period')
    if habit is not None and habit not in context.habits:
        raise ValueError('Habit must belong to the verified planning context')
    optional_preferences = tuple(preference for preference in context.preferences
                                 if goal and (goal.casefold() in preference.casefold()
                                              or preference.casefold() in goal.casefold()))
    if operation.action == 'create' and goal and any(plan.get('status') not in ('completed', 'cancelled', 'canceled')
                    and any(str(plan.get(field) or '').strip().casefold() == goal.strip().casefold()
                            for field in ('title', 'goal')) for plan in context.plans):
        return Allocation(period=period, blockers=('matching_existing_plan',))
    if not schedule.activities and not goal:
        if schedule.planning_type != 'free_time' and pending_tasks:
            tasks = tuple(Activity(str(row['id']), row['title'], row.get('remaining_minutes'),
                                   row.get('deadline'), row.get('priority') or 'medium')
                          for row in pending_tasks)
            schedule = replace(schedule, activities=tasks)
    windows = tuple(_windows(period, reference, wake, sleep, zone))
    if schedule.excluded_weekdays or schedule.earliest_time is not None:
        allowed = []
        day = period.start.astimezone(zone).date()
        while _at(day, time.min, zone) < period.end:
            if day.weekday() not in schedule.excluded_weekdays:
                daily = Interval(_at(day, schedule.earliest_time or time.min, zone),
                                 _at(day + timedelta(days=1), time.min, zone))
                allowed.extend(overlap for window in windows if (overlap := window.intersection(daily)))
            day += timedelta(days=1)
        windows = tuple(allowed)
    if schedule.required_window:
        windows = tuple(overlap for window in windows
                        if (overlap := window.intersection(schedule.required_window)))
    if schedule.required_period:
        first, last = PERIODS[schedule.required_period]
        day = period.start.astimezone(zone).date()
        daily = []
        while _at(day, time.min, zone) < period.end:
            daily.append(Interval(_at(day, first, zone), _at(day, last, zone)))
            day += timedelta(days=1)
        windows = tuple(overlap for window in windows for wanted in daily
                        if (overlap := window.intersection(wanted)))
    free = subtract(windows, (*context.busy, *schedule.forbidden))
    activities, weekly = _activities(operation, schedule, period, zone)
    retained_keys = {slot.activity.key for slot in retained}
    if len(retained_keys) != len(retained):
        raise ValueError('Duplicate retained activity')
    for slot in retained:
        if slot.activity not in activities or not any(
                window.intersection(slot.interval) == slot.interval for window in free):
            raise ValueError('Retained activity violates the revised schedule')
        free = subtract(free, (slot.interval,))
    required = sum(not item.optional for item in activities)
    if not activities:
        return Allocation(period=period, free=free, optional_preferences=optional_preferences)

    def rank_activity(item):
        return (item.optional, item.deadline is None, item.deadline or period.end,
                PRIORITIES.index(item.priority))

    ordered = sorted((item for item in activities if item.key not in retained_keys), key=rank_activity)
    if preserve_order:
        ordered = [item for item in activities if item.key not in retained_keys]

    def run(retry=False):
        remaining = free
        slots = list(retained)
        misses, unscheduled = [], []
        days, weeks = {}, {}
        used_habit = False
        for slot in retained:
            day = slot.interval.start.astimezone(zone).date()
            days[day] = days.get(day, 0) + 1
            week = _week(day)
            weeks[week] = weeks.get(week, 0) + 1
        queue = sorted(ordered, key=lambda item: (item.optional, item.required_window is None,
                                                 -int(item.duration_minutes or schedule.suggested_duration))) if retry and not preserve_order else ordered
        cursor = period.start
        for activity in queue:
            direct = activity.preferred_period or preferred
            period_hint = direct or (habit.period if habit else None)
            time_hint = habit.time if habit and not direct else None
            duration = timedelta(minutes=activity.duration_minutes or schedule.suggested_duration)
            candidates = (candidate for candidate in _candidates(
                remaining, activity, duration, period_hint, time_hint, zone)
                if (not preserve_order or candidate[0].start >= cursor)
                and (weekly is None or weeks.get(_week(candidate[3]), 0) < weekly))

            def rank(candidate):
                interval, _, match, day = candidate
                local_time = interval.start.astimezone(zone).time()
                return ((interval.start,) if retry else ()) + (
                    not match, bool(time_hint and local_time != time_hint),
                    days.get(day, 0), weeks.get(_week(day), 0), interval.start)

            chosen = min(candidates, key=rank, default=None)
            if chosen is None:
                if not activity.optional:
                    unscheduled.append(activity.key)
                continue
            interval, source, match, day = chosen
            if not match or (time_hint and interval.start.astimezone(zone).time() != time_hint):
                misses.append(activity.key)
            if habit and not direct and ((habit.period and match) or
                    (time_hint and interval.start.astimezone(zone).time() == time_hint)):
                used_habit = True
            slots.append(Slot(activity, interval, source, match, activity.duration_minutes is None))
            days[day] = days.get(day, 0) + 1
            week = _week(day)
            weeks[week] = weeks.get(week, 0) + 1
            remaining = subtract(remaining, (interval,))
            if preserve_order:
                cursor = interval.end
                remaining = tuple(Interval(max(piece.start, cursor), piece.end)
                                  for piece in remaining if piece.end > cursor)
        return Allocation(period, remaining, tuple(sorted(slots, key=lambda slot: slot.interval)),
                          unscheduled=tuple(unscheduled), required=required,
                          applied_habit=habit.key if used_habit else None,
                          preference_misses=tuple(misses), optional_preferences=optional_preferences)

    result = run()
    if result.unscheduled:
        alternative = run(retry=True)
        if set(alternative.unscheduled) < set(result.unscheduled):
            result = alternative
    if result.unscheduled and schedule.consider_conflicts:
        busy = merge(context.busy)
        review = subtract(windows, (*schedule.forbidden, *(slot.interval for slot in result.slots)))
        proposals = []
        for activity in activities:
            if activity.key not in result.unscheduled:
                continue
            duration = timedelta(minutes=activity.duration_minutes or schedule.suggested_duration)
            candidates = _candidates(review, activity, duration, activity.preferred_period, None, zone)
            match = next((slot for slot, _, _, _ in candidates
                          if any(slot.intersection(existing) for existing in busy)), None)
            if match:
                proposals.append(match)
                review = subtract(review, (match,))
        result = replace(result, conflict_proposals=tuple(proposals))
    return result
