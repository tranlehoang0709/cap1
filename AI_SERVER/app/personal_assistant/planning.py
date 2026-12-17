"""PA-06 entry point for authenticated callers. Drafts have no tool authority."""
import asyncio
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
import re
from zoneinfo import ZoneInfo

from app.models.llm import ConversationKey
from app.personal_assistant.confirmation import (
    ConfirmationKind, classify_confirmation, normalize_confirmation,
)
from app.personal_assistant.dialogue import DialogueManager, DialogueState
from app.personal_assistant.planning_context import PlanningCommitError
from app.personal_assistant.planning_engine import (
    Activity, Allocation, Interval, PlanningContext, Schedule, allocate, planning_period,
)
from app.personal_assistant.schema import Analysis, Entities, Operation, Temporal


@dataclass(frozen=True)
class PlanningDraft:
    dialogue: DialogueState
    schedule: Schedule
    allocation: Allocation
    conflict_proposal: 'PlanningCommitProposal | None' = None
    conflicting_sessions: int = 0
    reminder_offset: int | None = None
    calendar_details: tuple[tuple[str,datetime,datetime], ...] = ()
    # Why the sessions sit in their part of the day when the user did not say it.
    period_hint: str | None = None
    period_note: str | None = None

    @property
    def revision(self):
        return self.dialogue.revision


@dataclass(frozen=True)
class PlanningCommitProposal:
    operation_id: str
    revision: int
    context_version: str
    title: str
    goal: str
    timezone: str
    period_start: datetime
    period_end: datetime
    sessions: tuple[tuple[str, datetime, datetime], ...]
    conflict_pending_id: str | None = None

    def payload(self):
        return {
            'confirmed': True, 'operation_id': self.operation_id, 'revision': self.revision,
            **({'conflict_pending_id': self.conflict_pending_id} if self.conflict_pending_id else {}),
            'context_version': self.context_version, 'title': self.title, 'goal': self.goal,
            'timezone': self.timezone, 'period_start': self.period_start.isoformat(),
            'period_end': self.period_end.isoformat(), 'sessions': [
                {'title': title, 'starts_at': start.isoformat(), 'ends_at': end.isoformat()}
                for title, start, end in self.sessions
            ],
        }


def planning_control(text):
    decision = classify_confirmation(text)
    if decision != ConfirmationKind.OTHER:
        return decision
    normalized = normalize_confirmation(text)
    if re.fullmatch(r'(?:(?:dong y|xac nhan) )?luu (?:ban du thao|ke hoach)(?: di)?', normalized):
        return ConfirmationKind.CONFIRM
    if re.fullmatch(r'(?:thoi )?(?:khong|dung) luu(?: (?:ke hoach|ban du thao))?(?: nua)?',
                    normalized):
        return ConfirmationKind.REJECT
    return ConfirmationKind.OTHER


def planning_conflict_consent(text):
    from app.personal_assistant.confirmation import has_explicit_question_or_conditional_form
    from app.services.calendar_voice import CalendarVoiceWorkflow
    if has_explicit_question_or_conditional_form(text):
        return False
    normalized = normalize_confirmation(text)
    normalized = re.sub(r'\bluu ke hoach(?= du trung lich$)','luu',normalized)
    return CalendarVoiceWorkflow._is_conflict_specific_consent(normalized)


_USUAL_PERIOD_TIMEOUT = 3.0
_PERIOD_NAMES = {'MORNING': 'buổi sáng', 'NOON': 'buổi trưa',
                 'AFTERNOON': 'buổi chiều', 'EVENING': 'buổi tối'}
_PERIOD_WORDS = (('MORNING', r'\bsáng\b'), ('NOON', r'\btrưa\b'),
                 ('AFTERNOON', r'\bchiều\b'), ('EVENING', r'\btối\b'))
# Verbs too general to tie a memory to a plan ("đi cà phê" says nothing about "đi bộ").
_GENERIC_VERBS = {'đi', 'làm', 'có', 'là', 'được', 'cho', 'và', 'ăn', 'uống', 'ngủ'}


def memory_period(goal, habits, preferences):
    """(period, memory text) from one saved habit or preference about ``goal``.

    A memory counts when it names the goal or its leading verb ("Tôi thích
    học vào buổi tối" for "học đàn") and names exactly one part of the day.
    Several different parts of the day mean no answer.
    """
    folded = (goal or '').strip().casefold()
    if not folded:
        return None, None
    lead = folded.split()[0]
    found = {}
    items = [(getattr(item, 'content', ''), getattr(item, 'period', None)) for item in habits]
    items += [(item, None) for item in preferences if isinstance(item, str)]
    for content, period in items:
        text = (content or '').casefold()
        if not (folded in text or (lead not in _GENERIC_VERBS
                                   and re.search(rf'(?<!\w){re.escape(lead)}(?!\w)', text))):
            continue
        periods = {period} if period in _PERIOD_NAMES else {
            name for name, pattern in _PERIOD_WORDS if re.search(pattern, text)}
        if len(periods) == 1:
            found.setdefault(next(iter(periods)), content.strip())
    if len(found) != 1:
        return None, None
    return next(iter(found.items()))


class PlanningEngine:
    """One instance per authenticated conversation; the caller owns its lifecycle."""

    def __init__(self, session, context_reader, semantic=None):
        self.session = session
        self.key: ConversationKey = session.key
        self.reader = context_reader
        self.semantic = semantic
        self._draft = None
        self._pending_commit = None
        self._saved = None
        self._saving = False
        self.saved_events = ()

    @property
    def current(self):
        self._check_session()
        return self._snapshot() if self._draft else None

    def set_reminder_offset(self, revision, offset):
        draft = self._current(revision)
        if type(offset) is not int or not 0 <= offset <= 10080:
            raise ValueError('Invalid reminder offset')
        self._draft = replace(draft, reminder_offset=offset)

    def _check_session(self):
        if not self.session.valid or self.session.key != self.key:
            raise PermissionError('Planning session is no longer authorized')

    def _current(self, revision):
        self._check_session()
        if self._draft is None or self._draft.revision != revision:
            raise ValueError('Stale or missing planning revision')
        return self._draft

    def _snapshot(self):
        draft = self._draft
        return replace(draft, dialogue=draft.dialogue.model_copy(deep=True))

    async def analyze(self, transcript, *, activated, reference_time, request_context,
                      timezone='Asia/Ho_Chi_Minh'):
        self._check_session()
        if not activated:
            return None
        if self.semantic is None:
            raise ValueError('Planning semantic analysis is unavailable')
        return await self.semantic.analyze(transcript, key=self.key, reference_time=reference_time,
                                           timezone=timezone, context=request_context)

    async def availability(self, operation, schedule, *, reference, zone, request_context):
        self._check_session()
        period, missing = planning_period(operation,schedule,reference,zone)
        if missing:
            return Allocation(missing=missing)
        if period.end - period.start > timedelta(days=62):
            return Allocation(missing=('shorter_range',))
        context = await self.reader.read(self.session,period,request_context)
        self._check_session()
        if context.key != self.key:
            raise PermissionError('Planning context owner mismatch')
        return allocate(operation,schedule,context,reference=reference,zone=zone)

    async def revise_from_text(self, revision, activity_key, transcript, *, request_context,
                               reference_time):
        previous = self._current(revision)
        slot = next((slot for slot in previous.allocation.slots if slot.activity.key == activity_key), None)
        if (slot is None or self.semantic is None or previous.dialogue.confirmation == 'DECLINED'
                or self._saved is not None):
            raise ValueError('A selected scheduled activity and semantic analyzer are required')
        timezone = previous.dialogue.analysis.timezone
        amended = await self.semantic.revise(
            transcript, slot.activity, previous.dialogue.analysis.model, self.key,
            reference_time, timezone, request_context,
            current_day=slot.interval.start.astimezone(ZoneInfo(timezone)).date())
        return await self.revise_activity(revision, amended, request_context=request_context,
                                          reference_time=reference_time)

    async def revise_plan_from_text(self, revision, transcript, *, request_context, reference_time):
        previous = self._current(revision)
        if previous.dialogue.confirmation == 'DECLINED' or self.semantic is None or self._saved is not None:
            raise ValueError('There is no editable planning draft')
        analysis, schedule = await self.semantic.revise_plan(
            transcript, previous.dialogue.analysis, previous.schedule, self.key,
            reference_time, request_context)
        return await self.propose(analysis, schedule, expected_revision=revision,
                                  request_context=request_context)

    async def propose(self, analysis: Analysis, schedule: Schedule, *, request_context,
                      expected_revision=None):
        self._check_session()
        previous = self._current(expected_revision) if self._draft else None
        if previous is None and expected_revision is not None:
            raise ValueError('No planning draft for that revision')
        return await self._propose(analysis, schedule, previous, (), request_context)

    async def reschedule_saved(self, snapshot, *, reference, zone, from_day=None,
                               preferred=None, required_period=None, request_context):
        """Allocate existing sessions and return UPDATE slots keyed by verified task IDs."""
        self._check_session()
        active = {'pending', 'in_progress', 'partial'}

        def instant(value):
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return parsed.replace(tzinfo=zone) if parsed.tzinfo is None else parsed

        start = max(reference, instant(snapshot['start']))
        if from_day:
            start = max(start, datetime.combine(date.fromisoformat(from_day), time.min, tzinfo=zone))
        end = instant(snapshot['end'])
        if snapshot['inclusive_end']:
            end += timedelta(days=1)
        activities, replacing = [], set()
        for row in sorted(snapshot['sessions'], key=lambda item: item['number'] or 0):
            if row['status'] not in active or not row['number']:
                continue
            event = row['event']
            if not event or not event.get('end_at'):
                return (), 'Có buổi chưa xác minh được lịch liên kết.'
            old_start, old_end = instant(event['start_at']), instant(event['end_at'])
            if from_day and old_start.astimezone(zone).date() < date.fromisoformat(from_day):
                continue
            seconds = (old_end.astimezone(timezone.utc)-old_start.astimezone(timezone.utc)).total_seconds()
            if seconds <= 0 or seconds % 60 or event['id'] in replacing:
                return (), 'Có buổi có thời lượng hoặc liên kết chưa hợp lệ.'
            replacing.add(event['id'])
            deadline = instant(row['due_at']) if row.get('due_at') else None
            if deadline == old_end:
                deadline = None  # A session deadline derived from its original slot moves with it.
            activities.append(Activity(row['task_id'], row['title'], int(seconds//60), deadline=deadline))
        if not activities:
            return (), 'Không còn buổi nào cần xếp lại trong phạm vi này.'
        if end <= start or end-start > timedelta(days=366):
            return (), 'Khoảng thời gian còn lại không phù hợp. Bạn muốn chọn lại phạm vi ngày?'
        window = Interval(start,end)
        op = Operation(id='op1',intent='plan.update',feature='PA-06',action='update',
                       source_text=snapshot['title'],entities=Entities(
                           goal=snapshot.get('goal') or snapshot['title'], preferred_period=preferred,
                           start=Temporal(raw='start',date=start.astimezone(zone).date().isoformat()),
                           end=Temporal(raw='end',date=end.astimezone(zone).date().isoformat())))
        schedule = Schedule('date_range',tuple(activities),required_window=window,required_period=required_period)
        context = await self.reader.read(self.session,window,request_context,replacing=frozenset(replacing))
        self._check_session()
        if context.key != self.key:
            raise PermissionError('Planning context owner mismatch')
        goal = op.entities.goal.casefold()
        matches = [habit for habit in context.habits if habit.content.casefold() == goal]
        allocation = allocate(op,schedule,context,reference=reference,zone=zone,
                              habit=matches[0] if len(matches)==1 else None,preserve_order=True)
        if allocation.blockers:
            return (), 'Chưa xác minh được lịch bận để xếp lại kế hoạch.'
        if allocation.missing:
            return (), 'Bạn hãy cung cấp khung giờ thức và ngủ để tôi xác định giờ có thể xếp lịch.'
        if not allocation.feasible or len(allocation.slots) != len(activities):
            return (), f'Còn {len(activities)-len(allocation.slots)} buổi chưa có chỗ. Bạn muốn mở rộng khung giờ hay gia hạn?'
        return tuple({'task_id':slot.activity.key, 'starts_at':slot.interval.start.isoformat(),
                      'ends_at':slot.interval.end.isoformat()} for slot in allocation.slots), None

    async def resize_saved(self,snapshot,total,*,reference,zone,request_context):
        """Propose a count change with the existing allocator; never mutate saved steps."""
        self._check_session()
        rows=snapshot['sessions']
        if type(total) is not int or not 1<=total<=365:
            return (),(),'Số buổi phải từ 1 đến 365.'
        delta=total-len(rows)
        if delta<=0:
            removable=sorted([r for r in rows if r['status']=='pending' and not r.get('progress_percent')],key=lambda r:r['number'] or 0,reverse=True)
            if len(removable)<-delta:return (),(),'Không thể bỏ buổi đã hoàn thành hoặc đã có tiến độ. Bạn muốn chọn phạm vi khác?'
            return (),tuple(r['task_id'] for r in removable[:max(0,-delta)]),None
        events=[r['event'] for r in rows if r.get('event') and r['event'].get('end_at')]
        if not events:return (),(),'Chưa có thời lượng và khung giờ đã xác minh để đề xuất buổi bổ sung.'
        durations={(datetime.fromisoformat(e['end_at'].replace('Z','+00:00'))-datetime.fromisoformat(e['start_at'].replace('Z','+00:00'))).total_seconds()/60 for e in events}
        if len(durations)!=1:return (),(),'Các buổi có thời lượng khác nhau. Bạn muốn buổi bổ sung dài bao lâu?'
        duration=int(next(iter(durations)))
        start=datetime.fromisoformat(snapshot['start'].replace('Z','+00:00')).replace(tzinfo=zone) if 'T' not in snapshot['start'] else datetime.fromisoformat(snapshot['start'].replace('Z','+00:00'))
        end=datetime.fromisoformat(snapshot['end'].replace('Z','+00:00')).replace(tzinfo=zone) if 'T' not in snapshot['end'] else datetime.fromisoformat(snapshot['end'].replace('Z','+00:00'))
        if snapshot['inclusive_end']:end+=timedelta(days=1)
        window=Interval(max(start,reference),end)
        context=await self.reader.read(self.session,window,request_context)
        first=datetime.fromisoformat(events[0]['start_at'].replace('Z','+00:00')).astimezone(zone).hour
        period='MORNING' if first<12 else 'NOON' if first<14 else 'AFTERNOON' if first<18 else 'EVENING'
        op=Operation(id='op1',intent='plan.update',feature='PA-06',action='create',source_text=snapshot['title'],entities=Entities(
            title=snapshot['title'],goal=snapshot.get('goal') or snapshot['title'],session_count=delta,duration_minutes=duration,
            start=Temporal(raw='start',date=window.start.astimezone(zone).date().isoformat()),
            end=Temporal(raw='end',date=(window.end-timedelta(microseconds=1)).astimezone(zone).date().isoformat())))
        # Existing plan is deliberately being extended, not detected as a duplicate CREATE.
        context=replace(context,plans=tuple(p for p in context.plans if str(p.get('id'))!=str(snapshot['id'])))
        allocation=allocate(op,Schedule('date_range',required_window=window,required_period=period),context,reference=reference,zone=zone)
        if not allocation.feasible or len(allocation.slots)!=delta:return (),(),'Chưa đủ chỗ cho toàn bộ buổi bổ sung. Bạn muốn gia hạn hay đổi khung giờ?'
        return tuple({'title':s.activity.title,'starts_at':s.interval.start.isoformat(),'ends_at':s.interval.end.isoformat()} for s in allocation.slots),(),None

    async def _propose(self, analysis, schedule, previous, retained, request_context):
        if self._saving or (self._pending_commit is not None and self._saved is None):
            raise ValueError('Resolve the pending planning save before revising')
        analysis = Analysis.model_validate(analysis.model_dump())
        (operation,) = analysis.operations
        if operation.feature != 'PA-06' or operation.action != 'create' or analysis.scope != 'pa':
            raise ValueError('Expected one scoped PA-06 create proposal')
        zone = ZoneInfo(analysis.timezone)
        period, _ = planning_period(operation, schedule, analysis.reference_time, zone)
        context: PlanningContext = await self.reader.read(self.session, period, request_context)
        if context.key != self.key:
            raise PermissionError('Planning context is bound to a different owner or session')
        goal = operation.entities.goal or operation.entities.title
        habit = None
        retained_keys = {slot.activity.key for slot in retained}
        needs_habit_hint = (not schedule.activities or any(
            not activity.preferred_period and activity.key not in retained_keys
            for activity in schedule.activities))
        if (goal and not operation.entities.preferred_period and self.semantic
                and not context.blockers and needs_habit_hint):
            candidates = [item for item in context.habits if item.content.casefold()==goal.casefold()]
            habit = candidates[0] if len(candidates)==1 else None
        # Part of the day when the user did not say one: a saved habit or
        # preference first, then the usual time people do it (Gemma). Waking
        # hours, busy time and the spread over weeks stay with the allocator.
        # The hint only ranks free time; it is never written into the user's
        # analysis, and any time limit the user gives later replaces it.
        period = period_note = None
        if (goal and not operation.entities.preferred_period and not schedule.activities
                and not schedule.required_period and not schedule.required_window
                and schedule.earliest_time is None and not context.blockers
                and not (habit and (habit.period or habit.time))):
            # Keep the earlier hint only while the same draft is being revised;
            # a declined or saved draft, or another goal, asks again.
            earlier = previous.dialogue.analysis.operations[0].entities if previous is not None else None
            if (previous is not None and previous.period_hint and self._saved is None
                    and previous.dialogue.confirmation != 'DECLINED'
                    and (earlier.goal or earlier.title or '').casefold() == goal.casefold()):
                period, period_note = previous.period_hint, previous.period_note
            elif not retained:
                period, memory = memory_period(goal, context.habits, context.preferences)
                if period:
                    period_note = f'Theo ghi nhớ “{memory}”, mình xếp vào {_PERIOD_NAMES[period]}.'
                elif callable(getattr(self.semantic, 'usual_period', None)):
                    try:
                        period = await asyncio.wait_for(self.semantic.usual_period(
                            goal, key=self.key, context=request_context), _USUAL_PERIOD_TIMEOUT)
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        period = None
                    if period in _PERIOD_NAMES:
                        name = _PERIOD_NAMES[period]
                        period_note = (f'{goal[:1].upper()}{goal[1:]} thường làm vào {name} '
                                       f'nên mình xếp vào {name}.')
                    else:
                        period = None
        placed = operation
        if period:
            placed = operation.model_copy(update={
                'entities': operation.entities.model_copy(update={'preferred_period': period})})
        allocation = allocate(placed, schedule, context, reference=analysis.reference_time,
                              zone=zone, habit=habit, retained=retained)
        if (operation.planning is not None and not schedule.activities
                and operation.entities.session_count is None and operation.entities.sessions_per_week is None):
            allocation=replace(allocation,missing=tuple(dict.fromkeys((*allocation.missing,'session_count'))))
        if retained and (allocation.missing or allocation.blockers):
            raise ValueError('Current context cannot verify the retained draft activities')
        self._check_session()
        if (previous is not self._draft or self._saving
                or (self._pending_commit is not None and self._saved is None)):
            raise ValueError('Planning revision changed during scheduling')
        if previous:
            state = previous.dialogue.model_copy(update={
                'analysis': analysis, 'revision': previous.revision + 1,
                'turns': previous.dialogue.turns + 1, 'confirmation': 'UNCONFIRMED',
                'status': 'PLANNING_DRAFT',
            })
        else:
            state = DialogueState(owner_ref=DialogueManager._owner(self.key), analysis=analysis,
                                  status='PLANNING_DRAFT')
        draft = PlanningDraft(state, schedule, allocation,
                              reminder_offset=previous.reminder_offset if previous else None,
                              period_hint=period, period_note=period_note)
        if (allocation.unscheduled and not allocation.missing and not allocation.blockers and context.busy
                and context.source_version and getattr(self.reader,'prepare_conflict',None)):
            alternative = allocate(placed,schedule,replace(context,busy=()),reference=analysis.reference_time,
                                   zone=zone,habit=habit,retained=retained)
            if alternative.feasible and alternative.slots:
                proposal = self._commit_payload(replace(draft,allocation=alternative),context.source_version)
                preview = await self.reader.prepare_conflict(self.session,proposal,request_context)
                total, conflicts = preview.get('total_sessions'), preview.get('conflicting_sessions')
                pending = preview.get('pending_id')
                if (total != len(alternative.slots) or type(conflicts) is not int or not 0 < conflicts <= total
                        or not isinstance(pending,str) or not re.fullmatch(r'[a-f0-9-]{36}',pending)):
                    raise ValueError('Invalid Backend conflict preview')
                draft = replace(draft,allocation=alternative,
                    calendar_details=preview.get('calendar_details',()),
                    conflict_proposal=replace(proposal,conflict_pending_id=pending),conflicting_sessions=conflicts)
        self._check_session()
        if previous is not self._draft or self._saving:
            raise ValueError('Planning revision changed during conflict preparation')
        self._draft = draft
        self._pending_commit = None
        self._saved = None
        return self._snapshot()

    async def revise_activity(self, revision: int, activity: Activity, *, request_context,
                              reference_time: datetime | None = None):
        previous = self._current(revision)
        if previous.dialogue.confirmation == 'DECLINED' or self._saved is not None:
            raise ValueError('There is no editable planning draft')
        analysis = previous.dialogue.analysis
        if reference_time is not None:
            if reference_time.utcoffset() is None or reference_time < analysis.reference_time:
                raise ValueError('Revision reference must be aware and cannot move backwards')
            analysis = analysis.model_copy(update={'reference_time': reference_time})
        schedule = previous.schedule
        activities = {item.key: item for item in schedule.activities}
        activities.update({slot.activity.key: slot.activity for slot in previous.allocation.slots})
        if activity.key not in activities:
            raise ValueError('Unknown draft activity')
        if not schedule.activities and previous.allocation.unscheduled:
            raise ValueError('Supply a full proposal to revise a partial generated plan')
        original = activities[activity.key]
        if original.optional != activity.optional:
            raise ValueError('An activity edit cannot change its required status')
        activities[activity.key] = activity
        retained = tuple(slot for slot in previous.allocation.slots if slot.activity.key != activity.key)
        return await self._propose(analysis, replace(schedule, activities=tuple(activities.values())),
                                   previous, retained, request_context)

    def confirm(self, revision: int, text: str, *, decision=None):
        draft = self._current(revision)
        conflict_consent = bool(draft.conflict_proposal and planning_conflict_consent(text))
        if draft.conflict_proposal and not conflict_consent:
            raise ValueError('Explicit consent to the displayed calendar conflicts is required')
        if draft.dialogue.confirmation == 'CONFIRMED':
            return self._snapshot()
        decision = decision or planning_control(text)
        if (draft.dialogue.confirmation == 'DECLINED' or not draft.allocation.feasible
                or (decision != ConfirmationKind.CONFIRM and not (draft.conflict_proposal and conflict_consent))):
            raise ValueError('A feasible draft and explicit confirmation are required')
        self._draft = replace(draft, dialogue=draft.dialogue.model_copy(
            update={'confirmation': 'CONFIRMED'}))
        return self._snapshot()

    def decline(self, revision: int, text: str):
        return self.decline_pending(revision, planning_control(text))

    def decline_pending(self, revision: int, decision):
        draft = self._current(revision)
        if (self._saving or self._pending_commit is not None or self._saved is not None
                or draft.dialogue.confirmation == 'CONFIRMED'
                or decision not in {ConfirmationKind.REJECT, ConfirmationKind.CANCEL}):
            raise ValueError('Draft rejection requires an unambiguous refusal')
        state = draft.dialogue.model_copy(update={'status': 'CANCELLED', 'confirmation': 'DECLINED'})
        self._draft = replace(draft, dialogue=state)
        return self._snapshot()

    async def prepare_commit(self, revision, *, reference_time, request_context):
        """Recheck the exact confirmed slots before handing them to a write boundary."""
        draft = self._current(revision)
        if (draft.dialogue.confirmation != 'CONFIRMED' or not draft.allocation.feasible
                or not draft.allocation.slots):
            raise ValueError('A confirmed scheduled draft is required')
        analysis = draft.dialogue.analysis
        if reference_time.utcoffset() is None or reference_time < analysis.reference_time:
            raise ValueError('Commit preflight requires the current aware clock')
        period = draft.allocation.period
        context = await self.reader.read(self.session, period, request_context)
        self._check_session()
        if context.key != self.key or self._draft is not draft:
            raise PermissionError('Planning context or confirmed revision changed')
        if not context.source_version or context.blockers:
            raise ValueError('Calendar coverage cannot be verified for commit')
        if draft.conflict_proposal:
            if context.source_version != draft.conflict_proposal.context_version:
                raise PlanningCommitError('CONFLICT')
            context = replace(context,busy=())
        operation = analysis.operations[0]
        slots = draft.allocation.slots
        schedule = replace(draft.schedule, activities=tuple(slot.activity for slot in slots))
        check = allocate(operation, schedule, context, reference=reference_time,
                         zone=ZoneInfo(analysis.timezone), retained=slots)
        if not check.feasible:
            raise ValueError('Calendar or plan changed before commit')
        return draft.conflict_proposal or self._commit_payload(draft,context.source_version)

    @staticmethod
    def _commit_payload(draft, context_version):
        analysis = draft.dialogue.analysis
        operation = analysis.operations[0]
        period,slots = draft.allocation.period,draft.allocation.slots
        goal = operation.entities.goal or operation.entities.title or slots[0].activity.title
        return PlanningCommitProposal(
            f'{draft.dialogue.correlation_id}-{draft.revision}', draft.revision, context_version,
            operation.entities.title or goal, goal, analysis.timezone, period.start, period.end,
            tuple((slot.activity.title, slot.interval.start, slot.interval.end) for slot in slots),
        )

    async def save(self, revision, *, reference_time, request_context):
        """Persist once; reconcile the frozen execution before any further attempt."""
        draft = self._current(revision)
        if self._saved is not None:
            return self._saved
        if self._saving:
            raise ValueError('Planning save is in progress')
        self._saving = True
        try:
            if self._pending_commit is not None:
                reconcile=getattr(self.reader,'reconcile',None)
                receipt=(await reconcile(self.session,self._pending_commit,request_context)
                         if reconcile else {'status':'UNKNOWN'})
                if receipt['status']=='SUCCESS':
                    self._check_session()
                    if self._draft is not draft:
                        raise ValueError('Planning revision changed during reconciliation')
                    self._saved=receipt['data']['plan_id']
                    self.saved_events=getattr(self.reader,'saved_events',())
                    return self._saved
                raise PlanningCommitError('CONFLICT' if receipt['status']=='FAILED' else 'UNKNOWN')
            else:
                self._pending_commit = await self.prepare_commit(
                    revision, reference_time=reference_time, request_context=request_context)
            result = await self.reader.commit(self.session, self._pending_commit, request_context)
            self._check_session()
            if self._draft is not draft:
                raise ValueError('Planning revision changed while saving')
            self._saved = result
            self.saved_events = getattr(self.reader,'saved_events',())
            return result
        except PlanningCommitError as error:
            if error.status in ('CONFLICT', 'INVALID', 'FORBIDDEN', 'NOT_FOUND'):
                self._pending_commit = None
                if draft.conflict_proposal:
                    self._draft = replace(draft,conflict_proposal=None,conflicting_sessions=0,
                        allocation=replace(draft.allocation,blockers=('changed_conflicts',)),
                        dialogue=draft.dialogue.model_copy(update={'confirmation':'UNCONFIRMED'}))
            raise
        finally:
            self._saving = False


def format_draft(draft: PlanningDraft, *, max_slots=None, ask_to_save=True):
    if draft.dialogue.confirmation == 'DECLINED':
        return 'Đã hủy bản dự thảo kế hoạch.'
    allocation = draft.allocation
    entities = draft.dialogue.analysis.operations[0].entities
    zone = ZoneInfo(draft.dialogue.analysis.timezone)
    goal = entities.goal or entities.title or 'Kế hoạch cá nhân'
    questions = {
        'goal': 'Bạn muốn lập kế hoạch cho mục tiêu hoặc hoạt động nào?',
        'start_date': 'Kế hoạch bắt đầu ngày nào?',
        'end_date': 'Kế hoạch kết thúc ngày nào?',
        'deadline': 'Hạn hoàn thành là khi nào?',
        'wake_time': 'Bạn thường thức dậy lúc mấy giờ?',
        'sleep_time': 'Bạn thường đi ngủ lúc mấy giờ?',
        'constraints': 'Bạn muốn giới hạn những ngày hoặc khung giờ nào?',
        'session_count': 'Bạn muốn tổng cộng bao nhiêu buổi hoặc bao nhiêu buổi mỗi tuần?',
    }
    if allocation.blockers == ('matching_existing_plan',):
        # The same plan is already running: say so, not that calendar data is missing.
        return (f'Bạn đã có kế hoạch {goal} đang thực hiện. Bạn muốn đổi kế hoạch đó, '
                f'hay đặt tên khác cho kế hoạch mới?')
    if allocation.blockers:
        return 'Chưa đủ dữ liệu lịch hoặc kế hoạch hiện có để kiểm tra trùng giờ.'
    if 'future_dates' in allocation.missing:
        first = allocation.period.start.astimezone(zone)
        last = (allocation.period.end - timedelta(microseconds=1)).astimezone(zone)
        return (f'Khoảng ngày {first:%d/%m/%Y} đến {last:%d/%m/%Y} đã qua. '
                'Bạn nói lại ngày bắt đầu và ngày kết thúc, kèm năm.')
    if allocation.missing:
        return ' '.join(questions[field] for field in allocation.missing)

    def hours(interval):
        left, right = interval.start.astimezone(zone), interval.end.astimezone(zone)
        end_format = '%H:%M' if left.date() == right.date() else '%d/%m %H:%M'
        return f'{left:%d/%m %H:%M}–{right:{end_format}}'

    scheduled = sum(not slot.activity.optional for slot in allocation.slots)
    if max_slots == 0:
        start = allocation.period.start.astimezone(zone) if allocation.period else None
        end = (allocation.period.end - timedelta(microseconds=1)).astimezone(zone) if allocation.period else None
        period = f' từ {start:%d/%m/%Y} đến {end:%d/%m/%Y}' if start and end else ''
        durations = {slot.duration_minutes for slot in allocation.slots if not slot.activity.optional}
        if not allocation.slots and entities.duration_minutes:
            durations = {entities.duration_minutes}
        duration = f', mỗi buổi {next(iter(durations))} phút' if len(durations) == 1 else ', thời lượng theo từng hoạt động'
        lines = [f'Bạn muốn {entities.title or goal}{period}, gồm {scheduled}/{allocation.required} buổi{duration}.']
        preference = {'MORNING':'buổi sáng','NOON':'buổi trưa','AFTERNOON':'buổi chiều','EVENING':'buổi tối'}.get(entities.preferred_period)
        required = _PERIOD_NAMES.get(draft.schedule.required_period)
        if draft.period_note:
            lines.append(draft.period_note)
        elif required:
            # "mỗi sáng", "chỉ buổi tối": say that the asked part of the day was used.
            lines.append(f'Các buổi được xếp vào {required} như bạn yêu cầu.')
        elif preference:
            lines.append(f'Ưu tiên {preference}.')
    else:
        lines = [f'{entities.title or goal} · Bản dự thảo {draft.revision} · {scheduled}/{allocation.required} buổi']
    for slot in allocation.slots[:max_slots]:
        duration_note = ' đề xuất' if slot.proposed_duration else ''
        optional = ' (tùy chọn)' if slot.activity.optional else ''
        lines.append(f'{hours(slot.interval)} · {slot.activity.title}{optional} '
                     f'({slot.duration_minutes} phút{duration_note})')
    if max_slots and len(allocation.slots)>max_slots:
        lines.append(f'Còn {len(allocation.slots)-max_slots} buổi trong phương án.')
    if draft.schedule.planning_type == 'free_time':
        lines.extend(hours(interval) for interval in allocation.free)
        if not allocation.free:
            lines.append('Khoảng thời gian này đã kín lịch.')
    if allocation.applied_habit:
        lines.append('Một số buổi được xếp theo khung giờ thói quen phù hợp.')
    if allocation.preference_misses:
        lines.append('Khung giờ ưu tiên đã thiếu chỗ. Một số buổi được đề xuất vào khung giờ khác.')
    if allocation.optional_preferences:
        lines.append('Gợi ý tùy chọn chưa xếp giờ: ' + ', '.join(allocation.optional_preferences) + '.')
    for interval in allocation.conflict_proposals:
        lines.append(f'{hours(interval)} có lịch trùng và chỉ được đưa ra để bạn cân nhắc.')
    if allocation.unscheduled:
        lines.append(f'Còn thiếu {len(allocation.unscheduled)} buổi trong giới hạn hiện tại. '
                     'Bạn muốn thêm ngày, mở rộng khung giờ, gia hạn deadline '
                     'hay điều chỉnh thời lượng?')
    elif draft.conflicting_sessions:
        total = len(allocation.slots)
        lines.append(f'{draft.conflicting_sessions}/{total} buổi trùng lịch.')
        for title,start,end in draft.calendar_details:
            lines.append(f'Trùng với {title}, {start.astimezone(zone):%d/%m/%Y %H:%M}–{end.astimezone(zone):%d/%m/%Y %H:%M}.')
        if not draft.calendar_details:
            lines.append('Chưa xác minh được chi tiết lịch trùng.')
        if draft.conflicting_sessions * 10 > total * 3:
            lines.append('Tỷ lệ trùng vượt 30%. Bạn có thể chọn khung giờ khác.')
        if ask_to_save:
            lines.append('Bạn có muốn lưu dù trùng lịch không?')
    elif draft.dialogue.confirmation == 'CONFIRMED':
        lines.append('Bạn đã xác nhận bản dự thảo này.')
    elif ask_to_save:
        lines.append('Bạn có muốn lưu kế hoạch này không?' if max_slots == 0 else 'Bạn có đồng ý với toàn bộ bản dự thảo này không?')
    return '\n'.join(lines)
