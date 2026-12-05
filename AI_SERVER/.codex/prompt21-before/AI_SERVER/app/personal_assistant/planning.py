"""PA-06 entry point for authenticated callers. Drafts have no tool authority."""
from dataclasses import dataclass, replace
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from app.models.llm import ConversationKey
from app.personal_assistant.confirmation import (
    ConfirmationKind, classify_confirmation, normalize_confirmation,
)
from app.personal_assistant.dialogue import DialogueManager, DialogueState
from app.personal_assistant.planning_context import PlanningCommitError
from app.personal_assistant.planning_engine import (
    Activity, Allocation, PlanningContext, Schedule, allocate, planning_period,
)
from app.personal_assistant.schema import Analysis


@dataclass(frozen=True)
class PlanningDraft:
    dialogue: DialogueState
    schedule: Schedule
    allocation: Allocation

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

    def payload(self):
        return {
            'confirmed': True, 'operation_id': self.operation_id, 'revision': self.revision,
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

    @property
    def current(self):
        self._check_session()
        return self._snapshot() if self._draft else None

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
            habit = await self.semantic.habit(goal, context.habits, analysis.model,
                                             self.key, request_context)
        allocation = allocate(operation, schedule, context, reference=analysis.reference_time,
                              zone=zone, habit=habit, retained=retained)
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
        self._draft = PlanningDraft(state, schedule, allocation)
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

    def confirm(self, revision: int, text: str):
        draft = self._current(revision)
        if draft.dialogue.confirmation == 'CONFIRMED':
            return self._snapshot()
        decision = planning_control(text)
        if (draft.dialogue.confirmation == 'DECLINED' or not draft.allocation.feasible
                or decision != ConfirmationKind.CONFIRM):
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
        operation = analysis.operations[0]
        slots = draft.allocation.slots
        schedule = replace(draft.schedule, activities=tuple(slot.activity for slot in slots))
        check = allocate(operation, schedule, context, reference=reference_time,
                         zone=ZoneInfo(analysis.timezone), retained=slots)
        if not check.feasible:
            raise ValueError('Calendar or plan changed before commit')
        goal = operation.entities.goal or operation.entities.title or slots[0].activity.title
        return PlanningCommitProposal(
            f'{draft.dialogue.correlation_id}-{revision}', revision, context.source_version,
            operation.entities.title or goal, goal, analysis.timezone, period.start, period.end,
            tuple((slot.activity.title, slot.interval.start, slot.interval.end) for slot in slots),
        )

    async def save(self, revision, *, reference_time, request_context):
        """Persist a confirmed draft. The same frozen payload is sent after an uncertain reply."""
        draft = self._current(revision)
        if self._saved is not None:
            return self._saved
        if self._saving:
            raise ValueError('Planning save is in progress')
        self._saving = True
        try:
            if self._pending_commit is None:
                self._pending_commit = await self.prepare_commit(
                    revision, reference_time=reference_time, request_context=request_context)
            result = await self.reader.commit(self.session, self._pending_commit, request_context)
            self._check_session()
            if self._draft is not draft:
                raise ValueError('Planning revision changed while saving')
            self._saved = result
            return result
        except PlanningCommitError as error:
            if error.status in ('CONFLICT', 'INVALID', 'FORBIDDEN', 'NOT_FOUND'):
                self._pending_commit = None
            raise
        finally:
            self._saving = False


def format_draft(draft: PlanningDraft):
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
    }
    if allocation.blockers:
        return 'Chưa đủ dữ liệu lịch hoặc kế hoạch hiện có để kiểm tra trùng giờ.'
    if allocation.missing:
        return ' '.join(questions[field] for field in allocation.missing)

    def hours(interval):
        left, right = interval.start.astimezone(zone), interval.end.astimezone(zone)
        end_format = '%H:%M' if left.date() == right.date() else '%d/%m %H:%M'
        return f'{left:%d/%m %H:%M}–{right:{end_format}}'

    scheduled = sum(not slot.activity.optional for slot in allocation.slots)
    lines = [f'{goal} · Bản dự thảo {draft.revision} · {scheduled}/{allocation.required} buổi']
    for slot in allocation.slots:
        duration_note = ' đề xuất' if slot.proposed_duration else ''
        optional = ' (tùy chọn)' if slot.activity.optional else ''
        lines.append(f'{hours(slot.interval)} · {slot.activity.title}{optional} '
                     f'({slot.duration_minutes} phút{duration_note})')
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
                     'Bạn muốn giảm số buổi, kéo dài khoảng thời gian, đổi khung giờ ưu tiên '
                     'hay điều chỉnh thời lượng?')
    elif draft.dialogue.confirmation == 'CONFIRMED':
        lines.append('Bạn đã xác nhận bản dự thảo này.')
    else:
        lines.append('Bạn có đồng ý với toàn bộ bản dự thảo này không?')
    return '\n'.join(lines)
