"""Read-only PA-06 bridge to the existing device and schedule readers."""
from dataclasses import dataclass
from datetime import datetime, time
from types import SimpleNamespace
import re
from uuid import uuid4

from app.models.llm import ConversationKey
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.planning_engine import Habit, Interval, PERIODS, PlanningContext
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.core.logging import get_logger, log_event
import logging


@dataclass(frozen=True)
class Occurrence:
    """One effective occurrence after Backend recurrence and exception expansion."""
    key: str
    interval: Interval
    cancelled: bool = False


class PlanningCommitError(ValueError):
    def __init__(self, status):
        super().__init__(f'Planning save unverified ({status})')
        self.status = status


def busy_occurrences(period, occurrences):
    return tuple(overlap for item in occurrences if not item.cancelled
                 if (overlap := period.intersection(item.interval)))


def _time(value):
    if value:
        try:
            clock = time.fromisoformat(value)
        except ValueError:
            return None
        if clock.tzinfo is None:
            return clock
    return None


def _memory(result):
    metadata = result.habitMetadata or {}
    values = {}
    for row in result.items:
        key, value = row.get('key'), row.get('value')
        if key and value:
            values.setdefault(key, value)
    habits = []
    daily_times = {'wake_time': set(), 'sleep_time': set()}
    for key, value in values.items():
        if key.startswith('habit.item.'):
            details = metadata.get(key, {})
            period = (details.get('period') or '').upper()
            activity = details.get('activity') or value
            habits.append(Habit(key, activity, period if period in PERIODS else None,
                                _time(details.get('time')), details.get('frequency'),
                                details.get('recurrence')))
            # Voice memories already store these routines as consented habits.
            # Reuse the time reader rather than expecting unwriteable profile keys.
            structured = _time(details.get('time'))
            if structured and activity.casefold() in ('thức dậy', 'ngủ dậy', 'dậy', 'đi ngủ', 'ngủ'):
                field = 'sleep_time' if activity.casefold() in ('đi ngủ', 'ngủ') else 'wake_time'
                daily_times[field].add(structured)
                continue
            routine = re.fullmatch(r'(thức dậy|ngủ dậy|dậy|đi ngủ|ngủ)\s+(?:lúc\s+)?(.+?)[.!]?', value, re.I)
            if routine:
                from app.services.calendar_voice import CalendarVoiceWorkflow
                clock = re.fullmatch(CalendarVoiceWorkflow._CLOCK,routine[2],re.I)
                parsed = CalendarVoiceWorkflow._clock_value(*clock.groups()) if clock else None
                explicit_clock = _time(routine[2])
                if explicit_clock is not None:
                    parsed = (explicit_clock.hour,explicit_clock.minute)
                field = 'wake_time' if routine[1].casefold() in ('thức dậy', 'ngủ dậy', 'dậy') else 'sleep_time'
                if parsed:
                    daily_times[field].add(time(*parsed))
    return dict(habits=tuple(habits),
                preferences=tuple(value for key, value in values.items()
                                  if key.startswith('preference.item.')),
                profile=tuple((key, value) for key, value in values.items()
                              if key.startswith('profile.')),
                wake_time=_time(values.get('profile.wake_time')) or (
                    next(iter(daily_times['wake_time'])) if len(daily_times['wake_time']) == 1 else None),
                sleep_time=_time(values.get('profile.sleep_time')) or (
                    next(iter(daily_times['sleep_time'])) if len(daily_times['sleep_time']) == 1 else None))


def _datetime(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.utcoffset() is None:
        raise ValueError('Backend timestamp requires timezone')
    return result



class PlanningContextReader:
    def __init__(self, adapter, *, planning_context_api=False):
        self.adapter = adapter
        self.planning_context_api = planning_context_api

    @classmethod
    def for_session(cls, session, backend_url, tool_service_token):
        return cls(BackendScheduleAdapter(
            backend_url, tool_service_token, delegation_provider=session.calendar_delegation),
            planning_context_api=True)

    async def read(self, session, period: Interval | None, request_context, *, replacing=frozenset()) -> PlanningContext:
        if not session.valid:
            raise PermissionError('Planning context requires an authorized session')
        key: ConversationKey = session.key
        context = TrustedToolContext(key.user_id, key.session_id, uuid4().hex,
                                     device_id=key.device_id,
                                     delegation_token=getattr(session, 'delegation_token', None)
                                     if key.device_id == 'web' else None)
        memory = await session.personal_memory(request_context)
        if memory.saved:
            raise ValueError('Planning expected a read-only memory response')
        facts = _memory(memory)
        if not session.valid or session.key != key:
            raise PermissionError('Planning session changed during memory read')
        if period is None:
            return PlanningContext(key, **facts)

        # The existing range query misses recurrence masters before the range.
        # Read raw events without a lower bound to detect that coverage gap.
        calendar_args = SimpleNamespace(to_iso=period.end.isoformat(), mode='incomplete')
        replies = {}
        queries = (('planning.context', SimpleNamespace(from_iso=period.start.isoformat(),
                    to_iso=period.end.isoformat())),) if self.planning_context_api else (
            ('assistant.query', calendar_args), ('plan.query', SimpleNamespace()))
        for tool, arguments in queries:
            replies[tool] = await self.adapter.execute(
                tool, arguments, context, operation_id='op1', request_context=request_context)
        blockers = []
        for tool, reply in replies.items():
            receipt = reply.receipt
            if (reply.status != 'SUCCESS' or not reply.backend_confirmed or receipt is None
                    or (receipt.user_id, receipt.session_id, receipt.correlation_id, receipt.tool_id)
                    != (key.user_id, key.session_id, context.correlation_id, tool)):
                blockers.append(tool)
                # Fixed codes only: why a Backend read could not be used for planning.
                log_event(get_logger('planning'), logging.WARNING, 'planning.context_blocked',
                          'Planning context read unusable', reason_code=f'{tool}:{reply.status}',
                          status='confirmed' if reply.backend_confirmed else 'unconfirmed')
        if blockers:
            return PlanningContext(key, blockers=tuple(blockers), **facts)
        if self.planning_context_api:
            summary = replies['planning.context'].data
            plans = summary['plans']
        else:
            summary, plans = replies['assistant.query'].data, replies['plan.query'].data['plans']
        rows = (*summary['events'], *summary['tasks'], *plans)
        if any(str(row.get('user_id')) != key.user_id for row in rows):
            raise PermissionError('Planning context owner mismatch')
        occurrences = []
        if self.planning_context_api:
            blockers.extend(summary['blockers'])
            occurrences.extend(Occurrence(row['key'], Interval(_datetime(row['starts_at']),
                                                               _datetime(row['ends_at'])))
                               for row in summary['occurrences'])
        else:
            for row in summary['events']:
                if row.get('deleted_at') or row.get('status') in ('cancelled', 'canceled'):
                    continue
                if row.get('recurrence_rule'):
                    blockers.append('calendar_occurrences_and_exceptions')
                elif row.get('ends_at'):
                    interval = Interval(_datetime(row['starts_at']), _datetime(row['ends_at']))
                    occurrences.append(Occurrence(str(row['id']), interval))
                elif _datetime(row['starts_at']) >= period.start:
                    blockers.append('calendar_event_end_time')
        if not self.planning_context_api and any(plan.get('status') not in ('completed', 'cancelled', 'canceled')
               and plan.get('total_sessions') and (
                   not plan.get('start_at') or _datetime(plan['start_at']) < period.end)
               for plan in plans):
            blockers.append('existing_plan_session_times')
        event_ids = {str(row['id']) for row in summary['events']
                     if not row.get('deleted_at') and row.get('status') not in ('cancelled', 'canceled')}
        tasks = tuple({**row, 'deadline': _datetime(row['due_at']) if row.get('due_at') else None,
                       'priority': str(row.get('priority') or 'medium').lower()}
                      for row in summary['tasks'])
        tasks = tuple(row for row in tasks if str(row.get('event_id')) not in event_ids)
        if not session.valid or session.key != key:
            raise PermissionError('Planning session changed during context read')
        version = summary.get('version') if self.planning_context_api else None
        if self.planning_context_api and (not isinstance(version, str) or not re.fullmatch('[a-f0-9]{64}', version)):
            blockers.append('planning_context_version')
        if blockers:
            log_event(get_logger('planning'), logging.WARNING, 'planning.context_blocked',
                      'Planning context has blockers', reason_code=','.join(dict.fromkeys(blockers))[:120])
        return PlanningContext(key, busy=busy_occurrences(period, [item for item in occurrences if item.key not in replacing]), tasks=tasks,
                               plans=tuple(plans), blockers=tuple(dict.fromkeys(blockers)),
                               source_version=version, **facts)

    async def prepare_conflict(self, session, proposal, request_context):
        if not self.planning_context_api or not session.valid:
            raise PermissionError('Planning conflict preview requires an authorized device session')
        key = session.key
        context = TrustedToolContext(key.user_id,key.session_id,proposal.operation_id,
                                     device_id=key.device_id,dialogue_ready=True)
        result = await self.adapter.prepare_planning_conflict(proposal.payload(),context,request_context)
        if not session.valid or session.key != key:
            raise PermissionError('Planning session changed')
        if not result or result.get('conflict'):
            raise PlanningCommitError('CONFLICT')
        if result.get('conflicting_sessions'):
            bounds=SimpleNamespace(from_iso=min(start for _,start,_ in proposal.sessions).isoformat(),
                                   to_iso=max(end for _,_,end in proposal.sessions).isoformat())
            read=await self.adapter.execute('event.query',bounds,context,operation_id='op1',request_context=request_context)
            if not session.valid or session.key!=key:
                raise PermissionError('Planning session changed')
            receipt=read.receipt
            if (read.status=='SUCCESS' and read.backend_confirmed and receipt and
                    (receipt.user_id,receipt.session_id,receipt.correlation_id,receipt.tool_id)==
                    (key.user_id,key.session_id,context.correlation_id,'event.query')):
                hits=[]
                for row in read.data.get('items',[]):
                    if not row.get('title') or row.get('status')!='scheduled' or str(row.get('user_id',key.user_id))!=key.user_id:
                        continue
                    if not row.get('starts_at') or not row.get('ends_at'):continue
                    start,end=_datetime(row['starts_at']),_datetime(row['ends_at'])
                    if start<end and any(start<right and end>left for _,left,right in proposal.sessions):
                        hits.append((row['title'],start,end))
                result={**result,'calendar_details':tuple(hits)}
        return result

    async def commit(self, session, proposal, request_context):
        if not self.planning_context_api or not session.valid:
            raise PermissionError('Planning write requires an authorized device session')
        key = session.key
        context = TrustedToolContext(key.user_id, key.session_id, proposal.operation_id,
                                     device_id=key.device_id)
        reply = await self.adapter.execute('planning.commit', proposal.payload(), context,
                                           operation_id='op1', request_context=request_context)
        receipt = reply.receipt
        if (reply.status != 'SUCCESS' or not reply.backend_confirmed or receipt is None
                or (receipt.tool_id, receipt.user_id, receipt.session_id, receipt.correlation_id)
                != ('planning.commit', key.user_id, key.session_id, proposal.operation_id)):
            raise PlanningCommitError(reply.status if reply.status != 'SUCCESS' else 'UNVERIFIED')
        self.saved_events = self.verified_events(proposal,reply.data)
        return reply.data['plan_id']

    @staticmethod
    def verified_events(proposal,data):
        if not isinstance(data,dict) or not str(data.get('plan_id','')).isdecimal():
            raise PlanningCommitError('UNVERIFIED')
        events = data.get('events', [])
        try:
            expected = proposal.sessions
            if not isinstance(events, list) or (
                    len(events)!=len(expected) or any(not isinstance(row, dict) or not row.get('id') for row in events)
                    or len({row['id'] for row in events})!=len(events)
                    or any(row['title']!=slot[0] or _datetime(row['starts_at'])!=slot[1]
                           or _datetime(row['ends_at'])!=slot[2] for row,slot in zip(events,expected))):
                raise PlanningCommitError('UNVERIFIED')
        except (KeyError, TypeError, ValueError) as error:
            raise PlanningCommitError('UNVERIFIED') from error
        return tuple(events)

    async def reconcile(self,session,proposal,request_context):
        if not session.valid:
            raise PermissionError('Planning session expired')
        key=session.key
        context=TrustedToolContext(key.user_id,key.session_id,proposal.operation_id,
                                   device_id=key.device_id,dialogue_ready=True)
        result=await self.adapter.execution_receipt('planning.commit',proposal.payload(),context,request_context)
        if result['status']=='SUCCESS':
            try:self.saved_events=self.verified_events(proposal,result['data'])
            except PlanningCommitError:return {'status':'UNKNOWN'}
        return result
