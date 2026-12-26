"""Authenticated Backend adapter for PA read/write tools (PA-01, PA-04, PA-06, PA-08, PA-15, PA-18, PA-22)."""
import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import time
import httpx
import os
import logging
import re
from app.core.logging import get_logger, log_event, trace_event
from app.personal_assistant.execution_contracts import ToolAvailability, BackendReceipt
from app.personal_assistant.tool_boundary import BackendToolReply
from app.personal_assistant.tool_contracts import TaskCreateArgs, TaskQueryArgs, TaskReadOutput, TaskUpdateArgs, DeadlineConfigureArgs

_PA_TASK_READ_TOOLS = frozenset({'task.unfinished_query', 'report.generate', 'deadline.query'})
_NO_READBACK = object()


def _resolve_tz(tz_name: str | None) -> tuple[str, ZoneInfo]:
    candidate = (tz_name or '').strip() or 'Asia/Ho_Chi_Minh'
    try:
        return candidate, ZoneInfo(candidate)
    except ZoneInfoNotFoundError:
        return 'Asia/Ho_Chi_Minh', ZoneInfo('Asia/Ho_Chi_Minh')


def _temporal_to_utc(value, tz: ZoneInfo, end: bool = False) -> datetime | None:
    if value is None:
        return None
    date_part = getattr(value, 'date', None) if not isinstance(value, dict) else value.get('date')
    time_part = getattr(value, 'time', None) if not isinstance(value, dict) else value.get('time')
    if not date_part:
        return None
    clock = time_part or ('23:59:59' if end else '00:00:00')
    local_dt = datetime.fromisoformat(f'{date_part}T{clock}').replace(tzinfo=tz)
    if end and not time_part:
        local_dt = local_dt + timedelta(seconds=1)
    return local_dt.astimezone(timezone.utc)


def _report_window(arguments, now_utc: datetime) -> tuple[str, str, datetime, datetime]:
    tz_name, tz = _resolve_tz(
        arguments.get('timezone') if isinstance(arguments, dict) else getattr(arguments, 'timezone', None)
    )
    query_text = (
        arguments.get('query', '') if isinstance(arguments, dict) else getattr(arguments, 'query', '') or ''
    ).casefold()
    start_val = arguments.get('start') if isinstance(arguments, dict) else getattr(arguments, 'start', None)
    end_val = arguments.get('end') if isinstance(arguments, dict) else getattr(arguments, 'end', None)
    start_utc = _temporal_to_utc(start_val, tz, end=False)
    end_utc = _temporal_to_utc(end_val, tz, end=True)

    local_now = now_utc.astimezone(tz)
    local_today = local_now.replace(hour=0, minute=0, second=0, microsecond=0)

    if start_utc is not None and end_utc is not None and end_utc > start_utc:
        span_days = (end_utc - start_utc).total_seconds() / 86400.0
        period = 'day' if span_days <= 1.1 else ('week' if span_days <= 8 else 'month')
        return period, tz_name, start_utc, end_utc

    if 'tháng' in query_text or 'month' in query_text:
        month_start = local_today.replace(day=1)
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year + 1, month=1)
        else:
            month_end = month_start.replace(month=month_start.month + 1)
        return 'month', tz_name, month_start.astimezone(timezone.utc), month_end.astimezone(timezone.utc)

    if 'tuần' in query_text or 'week' in query_text:
        # Monday-start week (weekday(): Mon=0 .. Sun=6)
        week_start = local_today - timedelta(days=local_today.weekday())
        week_end = week_start + timedelta(days=7)
        return 'week', tz_name, week_start.astimezone(timezone.utc), week_end.astimezone(timezone.utc)

    # Default: daily report (today in Asia/Ho_Chi_Minh)
    anchor = start_utc.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0) if start_utc else local_today
    return 'day', tz_name, anchor.astimezone(timezone.utc), (anchor + timedelta(days=1)).astimezone(timezone.utc)


def _normalize_task_record(row: dict, now_utc: datetime | None = None, *, with_deadline_state: bool = False) -> dict | None:
    status = str(row.get('status') or 'pending')
    if status in ('completed', 'cancelled'):
        return None
    raw_id = row.get('id')
    if raw_id is None or str(raw_id).strip() == '':
        return None
    due_raw = row.get('due_at')
    due_str = str(due_raw) if due_raw is not None else None
    item: dict = {
        'id': str(raw_id),
        'title': str(row.get('title') or ''),
        'status': status,
    }
    if row.get('daily_outcome') in ('completed','not_completed'):
        item['daily_outcome']=row['daily_outcome']
    if row.get('priority') is not None:
        item['priority'] = str(row['priority'])
    if due_str:
        item['due_at'] = due_str
    if row.get('progress_percent') is not None:
        try:
            item['progress_percent'] = max(0, min(100, int(row['progress_percent'])))
        except (TypeError, ValueError):
            pass
    if with_deadline_state and due_str and now_utc is not None:
        try:
            due_dt = datetime.fromisoformat(due_str.replace('Z', '+00:00'))
            if due_dt.tzinfo is None:
                due_dt = due_dt.replace(tzinfo=timezone.utc)
            delta = (due_dt - now_utc).total_seconds()
            if delta < 0:
                item['deadline_state'] = 'overdue'
            elif delta <= 86400:
                item['deadline_state'] = 'within_1_day'
            elif delta <= 3 * 86400:
                item['deadline_state'] = 'within_3_days'
            else:
                item['deadline_state'] = 'upcoming'
        except ValueError:
            item['deadline_state'] = 'upcoming'
    return item

class BackendScheduleAdapter:
    def __init__(self, base_url: str, service_token: str, *, timeout_seconds: float = 10,
                 delegation_provider=None, device_service_token: str | None = None):
        self.base_url = base_url.rstrip('/'); self.service_token = service_token; self.timeout_seconds = timeout_seconds
        self.delegation_provider = delegation_provider
        self.device_service_token = device_service_token
        self.last_http_status = None
        self.last_error = None
        self.error_trace = []
        self.http_trace = []
    async def _token(self, scope, context, request_context):
        if self.delegation_provider is not None:
            return await self.delegation_provider(scope, request_context)
        return context.delegation_token
    def supports(self, tool_id):
        if tool_id in ('plan.create','plan.update','plan.cancel'):
            return self.supports('planning.commit')
        if tool_id == 'memory.query':
            return bool(self.base_url)
        if tool_id in ('deadline.configure', 'task.query', 'task.create', 'task.update', 'reminder.query', 'reminder.create', 'reminder.update', 'reminder.delete', 'reminder.cancel', 'reminder.delivery'):
            return bool(self.base_url and self.service_token and self.delegation_provider)
        if tool_id == 'memory.create':
            # The trusted session's BackendClient supplies the device-service credentials.
            return bool(self.base_url)
        return tool_id in {'schedule.query','assistant.query','report.query','plan.query','planning.context','planning.commit','event.query','event.check_conflict','event.create','event.update','event.delete','memory.update','memory.delete','task.unfinished_query','report.generate','deadline.query'} and bool(self.base_url and self.service_token)
    def supports_idempotency(self, tool_id): return False
    async def execution_receipt(self, scope, arguments, context, request_context):
        """Read-only reconciliation. Missing evidence never permits a write."""
        allowed = {'task.create','task.update','task.delete','deadline.configure','reminder.create','reminder.update',
                   'reminder.delete','plan.update','planning.commit','event.create','event.update','event.delete'}
        if scope not in allowed or not context.device_id or not context.dialogue_ready:
            return {'status':'UNKNOWN'}
        token = await self._token('task.update' if scope in ('deadline.configure','task.delete') else
                                  'planning.commit' if scope=='plan.update' else scope,context,request_context)
        if not token:
            return {'status':'UNKNOWN'}
        body = {'scope':scope}
        if scope.startswith('event.') or scope=='planning.commit':
            body['arguments'] = arguments
        else:
            body['pending_id'] = arguments.get('pending_id')
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds,trust_env=False) as client:
                response = await request_context.run(lambda: client.post(
                    self.base_url+'/internal/tool-execution/execution-receipt',json=body,
                    params={'session_id':context.session_id,'device_id':context.device_id},
                    headers={'Authorization':'Bearer '+token,'X-AI-Tool-Service':self.service_token}))
            data = response.json() if response.status_code==200 else None
            if (not isinstance(data,dict) or data.get('status') not in ('SUCCESS','FAILED','UNKNOWN')
                    or (data.get('user_id'),data.get('device_id'),data.get('session_id'),data.get('scope'))
                    != (context.user_id,context.device_id,context.session_id,scope)):
                return {'status':'UNKNOWN'}
            if data['status']=='SUCCESS' and (not data.get('execution_id') or not isinstance(data.get('data'),dict)):
                return {'status':'UNKNOWN'}
            expected=body.get('pending_id') or arguments.get('operation_id') or arguments.get('idempotency_key')
            if data['status']=='SUCCESS' and data['execution_id']!=expected:
                return {'status':'UNKNOWN'}
            return data
        except (httpx.HTTPError,ValueError,TypeError):
            return {'status':'UNKNOWN'}
    def availability(self, tool_id):
        ok = self.supports(tool_id)
        return ToolAvailability(status='AVAILABLE' if ok else 'UNAVAILABLE', endpoint_verified=ok, contract_verified=ok,
                                auth_verified=ok, revision_verified=ok and tool_id in ('memory.update','memory.delete'))

    async def reminder_exchange(self, action, payload, context, request_context):
        scope = ('reminder.delivery' if action in ('voice-claim', 'voice-ready', 'voice-complete', 'voice-fail')
                 else 'reminder.query' if action in ('query', 'events')
                 else ('reminder.delete' if payload.get('action') == 'delete' else 'reminder.update')
                 if action in ('change-prepare', 'change-confirm', 'change-reject') else 'reminder.create')
        if not self.supports(scope) or not context.dialogue_ready or not context.device_id or context.device_id == 'web':
            return None
        token = await self._token(scope, context, request_context)
        if not token:
            return None
        params = {'session_id': context.session_id, 'device_id': context.device_id}
        headers = {'Authorization': 'Bearer ' + token, 'X-AI-Tool-Service': self.service_token}
        url = self.base_url + '/internal/tool-execution/reminders'
        async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=False) as client:
            if action in ('query', 'events'):
                response = await request_context.run(lambda: client.get(
                    url + ('/events' if action == 'events' else ''),
                    params={**params, **payload}, headers=headers))
            elif action in ('create-prepare', 'create-confirm', 'series-prepare', 'series-confirm', 'series-reject', 'change-prepare', 'change-confirm', 'change-reject', 'standalone-prepare', 'standalone-confirm', 'standalone-reject', 'voice-claim', 'voice-ready', 'voice-complete', 'voice-fail'):
                endpoint = action
                response = await request_context.run(lambda: client.post(
                    f'{url}/{endpoint}', params=params, headers=headers, json=payload))
            else:
                raise ValueError('Unknown reminder operation')
        if response.status_code == 409 and action != 'query':
            return {'uncertain':True} if action in ('create-confirm','change-confirm') else {'conflict': True}
        if response.status_code != 200:
            return None
        data = response.json()
        return data if isinstance(data, dict) else None
    async def prepare_confirmation(self, operation, payload, context, request_context=None):
        token = await self._token('event.'+operation.split('.')[-1], context, request_context)
        if not token or not self.base_url: return None
        params={'session_id':context.session_id,'device_id':context.device_id,'scope':'event.'+operation.split('.')[-1]}
        headers={'Authorization':'Bearer '+token,'X-AI-Tool-Service':self.service_token}
        async with httpx.AsyncClient(timeout=self.timeout_seconds,trust_env=False) as client:
            response=await client.post(self.base_url+'/internal/tool-execution/event-prepare',params=params,json={'operation':operation,'payload':payload},headers=headers)
        self.last_http_status=response.status_code; self.http_trace.append(('event-prepare', response.status_code))
        if response.status_code==409 and operation=='delete' and response.json().get('code')=='REMINDER_OCCURRENCE_UNBOUND':
            return {'blocker':'REMINDER_OCCURRENCE_UNBOUND'}
        return response.json() if response.status_code < 300 else None
    async def confirm_confirmation(self, pending_id, payload, context, request_context=None):
        scope='event.'+payload.get('operation','create')
        token = await self._token(scope, context, request_context)
        if not token or not self.base_url: return None
        params={'session_id':context.session_id,'device_id':context.device_id,'scope':scope}
        headers={'Authorization':'Bearer '+token,'X-AI-Tool-Service':self.service_token}
        async with httpx.AsyncClient(timeout=self.timeout_seconds,trust_env=False) as client:
            response=await client.post(self.base_url+'/internal/tool-execution/event-confirm',params=params,json={'pending_id':pending_id,'payload':payload},headers=headers)
        self.last_http_status=response.status_code; self.http_trace.append(('event-confirm', response.status_code))
        return response.json() if response.status_code < 300 else None
    async def execute(self, tool_id, arguments, context, *, operation_id, idempotency_key=None, request_context):
        started = time.monotonic()
        outcome = 'END'
        try:
            return await self._execute(tool_id, arguments, context, operation_id=operation_id,
                                       idempotency_key=idempotency_key, request_context=request_context)
        except asyncio.CancelledError:
            outcome = 'CANCELLED'
            raise
        except Exception:
            outcome = 'ERROR'
            raise
        finally:
            trace_event('voice.backend_tool', outcome, started_at=started, context=request_context,
                        operation=tool_id)
            if getattr(request_context, 'response_started_at', None) is not None:
                log_event(get_logger('orchestrator'), logging.INFO, 'voice.backend_tool',
                          'Backend tool finished', operation=tool_id, status=outcome,
                          latency_ms=(time.monotonic() - started) * 1000)

    async def _execute(self, tool_id, arguments, context, *, operation_id, idempotency_key=None, request_context):
        if not self.supports(tool_id): return BackendToolReply('UNAVAILABLE')
        if tool_id == 'memory.query':
            if not callable(context.voice_memory_writer) or not context.device_id:
                return BackendToolReply('UNAVAILABLE')
            from app.services.voice_memory import _fold_query, _matches_memory_target
            from app.personal_assistant.memory_contracts import query_digest
            import hashlib
            result = await context.voice_memory_writer(request_context, write=None)
            query = _fold_query(arguments.query)
            profile = ('profile.residence' if re.search(r'noi|song|cu tru', query) else
                       'profile.education' if re.search(r'nganh hoc|hoc nganh|chuyen nganh|\bnganh\b', query) else
                       'profile.name' if re.search(r'\bten\b', query) else None)
            group = 'preference' if 'so thich' in query else 'habit' if re.search(r'thoi quen|thuc day|di ngu', query) else None
            target = re.sub(r'\b(?:hay|quen|xoa|toan bo|tat ca|so thich|thoi quen|gio|cua toi|da ghi nho)\b', ' ', query)
            rows = []
            for item in result.items:
                kind = item['key']
                if query.startswith('id:'):
                    if item.get('id') != query[3:]:
                        continue
                if query.startswith('key:') and kind != query[4:]:
                    continue
                if profile and kind != profile or group and not kind.startswith(group + '.'):
                    continue
                if not profile and not query.startswith(('id:','key:')) and target.strip() and not _matches_memory_target(target, item['value']):
                    continue
                if not item.get('id') or not item.get('updated_at'):
                    return BackendToolReply('UNAVAILABLE')
                revision = int(hashlib.sha256((kind+'\0'+item['value']+'\0'+item['updated_at']).encode()).hexdigest()[:15],16)+1
                if arguments.memory_id and arguments.memory_id != item['id']:
                    continue
                rows.append(dict(id=item['id'], owner_user_id=context.user_id, memory_type=kind,
                    category='personal_information' if kind.startswith('profile.') else kind.split('.')[0],
                    content=item['value'], consent_to_store=True, consent_to_use=True, active=True,
                    sensitivity_reviewed=True, relevance=1.0, revision=revision, updated_at=item['updated_at']))
            if len(rows) > arguments.limit:
                return BackendToolReply('UNAVAILABLE')
            return BackendToolReply('SUCCESS',dict(query_digest=query_digest(arguments.query),items=rows),True,
                BackendReceipt(execution_id='memory-read-'+operation_id,tool_id=tool_id,operation_id=operation_id,
                    user_id=context.user_id,session_id=context.session_id,correlation_id=context.correlation_id))
        if tool_id in ('reminder.update', 'reminder.cancel', 'reminder.delete'):
            if not arguments.pending_id or request_context is None:
                return BackendToolReply('FORBIDDEN')
            action = ('delete' if tool_id in ('reminder.cancel','reminder.delete') else
                      arguments.changes.reminder_action or 'update')
            row = await self.reminder_exchange('change-confirm',
                {'pending_id':arguments.pending_id,'action':action},context,request_context)
            if row and row.get('conflict'): return BackendToolReply('CONFLICT')
            expected = 'disabled' if action == 'disable' else 'cancelled' if action == 'delete' else 'pending'
            if (not row or row.get('id') != arguments.target_id or row.get('user_id') != context.user_id
                    or row.get('status') not in (('pending','disabled') if action == 'update' else (expected,)) or not row.get('revision')):
                return BackendToolReply('UNAVAILABLE')
            receipt = BackendReceipt(execution_id='reminder-'+arguments.pending_id,tool_id=tool_id,
                operation_id=operation_id,user_id=context.user_id,session_id=context.session_id,
                correlation_id=context.correlation_id)
            return BackendToolReply('SUCCESS',{'id':row['id'],'title':row.get('message'),'status':row['status']},True,receipt)
        if tool_id == 'task.query':
            return await self._read_tasks(arguments, context, operation_id, request_context)
        if tool_id == 'task.create':
            return await self._create_task(arguments, context, operation_id, request_context)
        if tool_id == 'deadline.configure':
            return await self._configure_deadline(arguments, context, operation_id, request_context)
        if tool_id == 'task.update':
            return await self._update_task(arguments, context, operation_id, request_context)
        if tool_id == 'memory.create':
            writer = context.voice_memory_writer
            facts = arguments.voice_facts
            if not (callable(writer) and context.device_id and context.device_uid and context.device_credential
                    and idempotency_key and facts):
                return BackendToolReply('FORBIDDEN')
            # BackendClient signs the established device request and binds expectedOwner.
            # The local call key correlates the receipt only. The endpoint cannot deduplicate it.
            write = {key.removeprefix('profile.'): value for key, value in facts.items()}
            started = time.monotonic()
            trace_event('pa04.memory.adapter', 'START', started_at=started,
                        context=request_context, operation=tool_id,
                        endpoint='/internal/devices/personal-memory', expected_count=len(write),
                        owner_bound=True)
            try:
                result = await writer(request_context, write=write,
                                      habit_metadata=getattr(arguments, 'habit_metadata', None))
            except Exception as error:
                trace_event('pa04.memory.adapter', 'ERROR', started_at=started,
                            context=request_context, operation=tool_id,
                            endpoint='/internal/devices/personal-memory', owner_bound=True, error=error)
                raise
            if result.saved is not True:
                trace_event('pa04.memory.adapter', 'END', started_at=started,
                            context=request_context, operation=tool_id, status='UNVERIFIED',
                            endpoint='/internal/devices/personal-memory', owner_bound=True,
                            readback_match=False, returned_count=len(result.items))
                return BackendToolReply('UNAVAILABLE')
            acknowledged = {}
            for row in result.items:
                key = row.get('key')
                if key in facts:
                    if key in acknowledged:
                        return BackendToolReply('UNAVAILABLE')
                    acknowledged[key] = row.get('value')
            if acknowledged != facts:
                trace_event('pa04.memory.adapter', 'END', started_at=started,
                            context=request_context, operation=tool_id, status='UNVERIFIED',
                            endpoint='/internal/devices/personal-memory', owner_bound=True,
                            readback_match=False, returned_count=len(acknowledged))
                return BackendToolReply('UNAVAILABLE')
            expected_metadata = getattr(arguments, 'habit_metadata', None)
            if expected_metadata is not None and (
                    not isinstance(result.habitMetadata, dict)
                    or any(k not in result.habitMetadata or any(
                        result.habitMetadata[k].get(field) != value and not (
                            field == 'time' and result.habitMetadata[k].get(field) == value + ':00')
                        for field, value in v.items() if value is not None)
                        for k, v in expected_metadata.items())):
                return BackendToolReply('UNAVAILABLE')
            trace_event('pa04.memory.adapter', 'END', started_at=started,
                        context=request_context, operation=tool_id, status='SAVED',
                        endpoint='/internal/devices/personal-memory', owner_bound=True,
                        readback_match=True, expected_count=len(facts), returned_count=len(acknowledged))
            receipt = BackendReceipt(execution_id='device-memory-ack-' + idempotency_key, tool_id=tool_id,
                operation_id=operation_id, user_id=context.user_id, session_id=context.session_id,
                correlation_id=context.correlation_id, idempotency_key=idempotency_key)
            return BackendToolReply('SUCCESS', dict(saved=True, owner_user_id=context.user_id,
                proposal_revision=arguments.proposal_revision,
                items=[{'key': key, 'value': value} for key, value in acknowledged.items()],
                habitMetadata=result.habitMetadata), True, receipt)
        # Memory mutation requires the server-side device proof bridge. Never
        # substitute a delegation token or inferred identity for credentials.
        if tool_id in ('memory.update', 'memory.delete'):
            uid = getattr(context, 'device_uid', None)
            credential = getattr(context, 'device_credential', None)
            expected_type = getattr(arguments, 'expected_memory_type', None)
            expected_content = getattr(arguments, 'expected_content', None)
            proof = getattr(arguments, 'confirmation_proof', None)
            if not all(isinstance(v, str) and v for v in (uid, credential, expected_type, expected_content, proof)):
                return BackendToolReply('UNAVAILABLE')
            if not callable(context.voice_memory_writer) or not self.device_service_token:
                return BackendToolReply('UNAVAILABLE')
            body = {'deviceUid': uid, 'credential': credential,
                    'expectedOwner': context.user_id, 'memory_id': arguments.memory_id,
                    'expected_memory_type': expected_type, 'expected_content': expected_content,
                    'confirmation_proof': proof}
            if tool_id == 'memory.update': body['new_content'] = arguments.content
            for field in ('expected_updated_at','expires_at'):
                if getattr(arguments,field,None): body[field]=getattr(arguments,field)
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=False) as client:
                    response = await client.post(self.base_url +
                        ('/internal/ai/memories/update' if tool_id == 'memory.update'
                         else '/internal/devices/personal-memory/delete'),
                        json=body, headers={'Authorization': 'Bearer ' + (self.device_service_token or ''),
                                            'X-AI-Tool-Service': self.service_token})
                self.last_http_status = response.status_code
                self.http_trace.append((tool_id, response.status_code))
                if response.status_code in (401, 403): return BackendToolReply('FORBIDDEN')
                if response.status_code == 404: return BackendToolReply('NOT_FOUND')
                if response.status_code == 409: return BackendToolReply('CONFLICT')
                if response.status_code >= 400: return BackendToolReply('UNAVAILABLE')
                data = response.json()
                verified = await context.voice_memory_writer(request_context, write=None)
                matching = [row for row in verified.items if row.get('id') == arguments.memory_id]
                if tool_id == 'memory.delete':
                    if data.get('deleted') is not True or matching:
                        return BackendToolReply('UNAVAILABLE')
                elif (data.get('updated') is not True or len(matching)!=1
                      or matching[0]['value']!=arguments.content or data.get('content')!=arguments.content):
                    return BackendToolReply('UNAVAILABLE')
                data = dict(owner_user_id=context.user_id,memory_id=arguments.memory_id,
                            revision=arguments.expected_revision+1,proposal_revision=arguments.proposal_revision)
                receipt = BackendReceipt(execution_id='memory-' + operation_id, tool_id=tool_id,
                    operation_id=operation_id, user_id=context.user_id,
                    session_id=context.session_id, correlation_id=context.correlation_id,idempotency_key=idempotency_key)
                return BackendToolReply('SUCCESS', data, True, receipt)
            except (httpx.HTTPError, ValueError, TypeError):
                return BackendToolReply('UNAVAILABLE')
        if tool_id in _PA_TASK_READ_TOOLS:
            return await self._execute_pa_task_read(
                tool_id, arguments, context, operation_id=operation_id, request_context=request_context
            )
        token = await self._token('schedule.query' if tool_id in ('assistant.query','report.query','plan.query','planning.context') else tool_id, context, request_context)
        if not token: return BackendToolReply('UNAVAILABLE')
        _, query_tz = _resolve_tz(getattr(arguments, 'timezone', None))
        def bound(value, end=False):
            resolved = _temporal_to_utc(value, query_tz, end=end)
            return resolved.isoformat() if resolved is not None else None
        params = {'session_id': context.session_id}
        if context.device_id and context.device_id != 'web': params['device_id'] = context.device_id
        if tool_id in ('schedule.query', 'assistant.query', 'report.query', 'event.query', 'planning.context'):
            start = getattr(arguments, 'from_iso', None) or bound(getattr(arguments, 'start', None))
            end = getattr(arguments, 'to_iso', None) or bound(getattr(arguments, 'end', None), True)
            if start: params['from'] = start
            if end: params['to'] = end
        if tool_id not in ('schedule.query', 'assistant.query', 'report.query', 'plan.query', 'planning.context', 'planning.commit'):
            params['scope'] = tool_id
        if tool_id == 'event.query' and getattr(arguments, 'event_id', None):
            params['event_id'] = arguments.event_id
        if tool_id == 'assistant.query':
            params['mode'] = getattr(arguments, 'mode', 'date')
        if tool_id=='plan.query' and getattr(arguments,'reference',None):
            params['reference']=arguments.reference
        if tool_id=='plan.query' and getattr(arguments,'include_sessions',False):
            params['include_sessions']='true'

        async def exchange(operation):
            return await request_context.run(operation) if request_context is not None else await operation()

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=False) as client:
                headers={'Authorization': 'Bearer ' + token, 'X-AI-Tool-Service': self.service_token}
                if tool_id in ('schedule.query','assistant.query','report.query','plan.query','event.query','planning.context'):
                    path=('/internal/tool-execution/schedule' if tool_id == 'schedule.query' else
                          '/internal/tool-execution/assistant-summary' if tool_id == 'assistant.query' else
                          '/internal/tool-execution/assistant-report' if tool_id == 'report.query' else
                          '/internal/tool-execution/assistant-plan-progress' if tool_id == 'plan.query' else
                          '/internal/tool-execution/planning-context' if tool_id == 'planning.context' else
                          '/internal/tool-execution/event-query')
                    response = await exchange(lambda: client.get(self.base_url + path, params=params, headers=headers))
                elif tool_id == 'event.check_conflict':
                    body = {key: arguments[key] for key in ('starts_at', 'ends_at', 'event_id', 'edit_scope', 'occurrence_start', 'exceptions_policy','title','description','location','recurrence_rule','timezone') if key in arguments}
                    response = await exchange(lambda: client.post(self.base_url + '/internal/tool-execution/event-check-conflict', params=params, json=body, headers=headers))
                elif tool_id == 'planning.commit':
                    response = await exchange(lambda: client.post(
                        self.base_url + '/internal/tool-execution/planning-commit',
                        params=params, json=arguments, headers=headers))
                elif tool_id in ('event.create','event.update'):
                    body = {key: arguments[key] for key in ('title', 'starts_at', 'ends_at',
                            'timezone', 'confirmed', 'idempotency_key', 'confirmation_proof',
                            'expected_version', 'conflict_version', 'allow_conflict', 'edit_scope',
                            'description', 'location', 'occurrence_start', 'exceptions_policy','recurrence_rule') if key in arguments}
                    if tool_id == 'event.update': params['event_id'] = arguments['event_id']
                    path = '/internal/tool-execution/event-update' if tool_id == 'event.update' else '/internal/tool-execution/event-create'
                    response = await exchange(lambda: client.post(self.base_url + path, params=params, json=body, headers=headers))
                else:
                    body = {key: arguments[key] for key in ('event_id', 'idempotency_key', 'confirmed', 'confirmation_proof', 'expected_version', 'edit_scope','occurrence_start','title','starts_at','ends_at','timezone') if key in arguments}
                    response = await exchange(lambda: client.post(self.base_url + '/internal/tool-execution/event-delete', params=params, json=body, headers=headers))
            self.last_http_status = response.status_code
            self.http_trace.append((tool_id, response.status_code))
            if os.getenv('PA01_TRACE_DEBUG', '').lower() == 'true':
                log_event(get_logger('pa01_trace'), logging.INFO, 'pa01.trace.backend',
                          f'tool={tool_id} status={response.status_code}',
                          session_id=context.session_id, device_ref=context.device_id,
                          http_status=response.status_code)
            self.last_error = response.text[:500] if response.status_code >= 400 else None
            if self.last_error: self.error_trace.append((tool_id, self.last_error))
            if response.status_code in (401, 403): return BackendToolReply('FORBIDDEN')
            if response.status_code == 404: return BackendToolReply('NOT_FOUND')
            if response.status_code == 409:
                if tool_id == 'event.create' and response.json().get('code') == 'CALENDAR_CONFLICT_CHANGED':
                    return BackendToolReply('CONFLICT', {'blocker': 'CALENDAR_CONFLICT_CHANGED'})
                if tool_id == 'event.check_conflict':
                    blocker = response.json().get('code')
                    if blocker in ('REMINDER_TIME_INVALID','REMINDER_DELIVERY_UNCERTAIN','REMINDER_OCCURRENCE_UNBOUND','RECURRENCE_POLICY_REQUIRED'):
                        return BackendToolReply('CONFLICT',{'blocker':blocker})
                return BackendToolReply('CONFLICT')
            if response.status_code in (400, 422): return BackendToolReply('INVALID')
            if response.status_code >= 500: return BackendToolReply('UNAVAILABLE')
            response.raise_for_status(); data = response.json(); items = data.get('items') if isinstance(data, dict) else None
            if tool_id in ('schedule.query','event.query') and not isinstance(items, list): return BackendToolReply('UNAVAILABLE')
            if tool_id == 'schedule.query':
                # The Backend remains authoritative for ownership. Preserve only
                # the verified calendar fields consumed by the shared formatter.
                if any(not isinstance(row, dict) or
                       (row.get('user_id') is not None and str(row['user_id']) != context.user_id)
                       for row in items):
                    return BackendToolReply('FORBIDDEN')
                from app.personal_assistant.tool_contracts import CalendarRecordOutput
                fields = CalendarRecordOutput.model_fields
                data = {'items': [{key: row[key] for key in fields if key in row} for row in items]}
            if tool_id == 'assistant.query' and (not isinstance(data, dict)
                    or not isinstance(data.get('events'), list) or not isinstance(data.get('tasks'), list)):
                return BackendToolReply('UNAVAILABLE')
            if tool_id == 'report.query' and (not isinstance(data, dict)
                    or not isinstance(data.get('items'), list)):
                return BackendToolReply('UNAVAILABLE')
            if tool_id == 'plan.query' and (not isinstance(data, dict)
                    or not isinstance(data.get('plans'), list)):
                return BackendToolReply('UNAVAILABLE')
            if tool_id == 'planning.context' and (not isinstance(data, dict)
                    or any(not isinstance(data.get(field), list)
                           for field in ('events', 'tasks', 'plans', 'occurrences', 'blockers'))):
                return BackendToolReply('UNAVAILABLE')
            if tool_id == 'planning.commit' and (not isinstance(data, dict)
                    or not isinstance(data.get('plan_id'), str) or not data['plan_id'].isdecimal()
                    or type(data.get('replay')) is not bool):
                return BackendToolReply('UNAVAILABLE')
            if tool_id == 'event.check_conflict' and (not isinstance(data, dict)
                    or type(data.get('has_conflict')) is not bool
                    or not isinstance(data.get('conflict_version'), str)
                    or not re.fullmatch(r'[a-f0-9]{64}', data['conflict_version'])):
                return BackendToolReply('UNAVAILABLE')
            receipt = BackendReceipt(execution_id='schedule-' + operation_id, tool_id=tool_id, operation_id=operation_id,
                user_id=context.user_id, session_id=context.session_id, correlation_id=context.correlation_id)
            return BackendToolReply('SUCCESS', data, True, receipt)
        except httpx.TimeoutException: return BackendToolReply('TIMEOUT')
        except (httpx.HTTPError, ValueError, TypeError): return BackendToolReply('UNAVAILABLE')

    @staticmethod
    def _task_due(args):
        return datetime.fromisoformat(f'{args.deadline.date}T{args.deadline.time}').replace(
            tzinfo=ZoneInfo(args.timezone))

    async def _task_write_exchange(self, action, payload, context, request_context, *, scope='task.create'):
        if (not self.supports(scope) or not context.dialogue_ready
                or not context.device_id or context.device_id == 'web' or request_context is None):
            return None
        token = await self.delegation_provider(scope, request_context)
        if not token:
            return None
        headers = {'Authorization': 'Bearer ' + token, 'X-AI-Tool-Service': self.service_token}
        params = {'session_id': context.session_id, 'device_id': context.device_id}
        async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=False) as client:
            response = await request_context.run(lambda: client.post(
                self.base_url + '/internal/tool-execution/tasks/' + action,
                params=params, headers=headers, json=payload))
        if scope in ('task.update', 'planning.commit') and response.status_code == 409:
            if action.endswith('-confirm'):
                return {'uncertain':True}
            result = {'conflict': True}
            if action == 'plan-update-prepare' and response.json().get('code') == 'PLAN_END_BEFORE_SESSIONS':
                result['end_before_sessions'] = True
            return result
        if response.status_code != 200:
            return None
        data = response.json()
        return data if isinstance(data, dict) else None

    async def saved_plan_update(self, action, payload, context, request_context):
        if action not in ('prepare', 'confirm'):
            raise ValueError('Unknown saved plan operation')
        return await self._task_write_exchange(
            'plan-update-' + action, payload, context, request_context, scope='planning.commit')

    async def prepare_planning_conflict(self, payload, context, request_context):
        return await self._task_write_exchange(
            'plan-conflict-prepare', payload, context, request_context, scope='planning.commit')

    async def deadline_receipt(self, context, request_context, target=None):
        action = 'deadline-acknowledge' if target else 'deadline-receipts'
        return await self._task_write_exchange(action, target or {}, context, request_context,
                                               scope='reminder.update' if target else 'reminder.query')

    async def deadline_configuration(self, task_id, context, request_context):
        return await self._task_write_exchange('deadline-query', {'task_id': task_id},
                                               context, request_context, scope='task.query')

    async def prepare_deadline_configuration(self, arguments, context, request_context):
        args = DeadlineConfigureArgs.model_validate(arguments)
        return await self._task_write_exchange('deadline-prepare', {
            'task_id': args.target_id, 'expected_revision': args.expected_revision,
            'timezone': args.timezone,
            **({'enabled': args.enabled} if args.enabled is not None else {}),
            **({'minutes': args.minutes} if args.minutes is not None else {}),
        }, context, request_context, scope='task.update')

    async def reject_deadline_configuration(self, pending_id, context, request_context):
        return await self._task_write_exchange('deadline-reject', {'pending_id': pending_id},
                                               context, request_context, scope='task.update')

    async def _configure_deadline(self, arguments, context, operation_id, request_context, *, readback=_NO_READBACK):
        try:
            args = DeadlineConfigureArgs.model_validate(arguments)
            if not args.pending_id:
                return BackendToolReply('VALIDATION_ERROR')
            row = readback if readback is not _NO_READBACK else await self._task_write_exchange('deadline-confirm', {'pending_id': args.pending_id},
                                                  context, request_context, scope='task.update')
            if row and row.get('conflict'):
                return BackendToolReply('CONFLICT')
            if (not row or row.get('id') != args.target_id or row.get('user_id') != context.user_id
                    or not re.fullmatch(r'[a-f0-9]{64}', row.get('revision', ''))
                    or (args.enabled is not None and row.get('enabled') != args.enabled)
                    or (args.minutes is not None and row.get('minutes') != sorted(args.minutes, reverse=True))
                    or row.get('timezone') != args.timezone):
                return BackendToolReply('UNAVAILABLE')
        except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
            return BackendToolReply('UNAVAILABLE')
        receipt = BackendReceipt(execution_id='deadline-' + args.pending_id, tool_id='deadline.configure',
            operation_id=operation_id, user_id=context.user_id, session_id=context.session_id,
            correlation_id=context.correlation_id)
        return BackendToolReply('SUCCESS', {'id': row['id'], 'title': row['title'], 'status': 'configured'}, True, receipt)

    async def prepare_task_creation(self, arguments, context, request_context):
        args = TaskCreateArgs.model_validate(arguments)
        if args.pending_id or not args.deadline.time:
            return None
        return await self._task_write_exchange('create-prepare', {
            'title': args.title, 'due_at': self._task_due(args).isoformat(),
            **({'priority':args.priority.upper()} if args.priority else {}),
            **({'description': args.content} if args.content else {}),
            **({'parent_task_id': args.parent_task_id} if args.parent_task_id else {}),
        }, context, request_context)

    async def _create_task(self, arguments, context, operation_id, request_context, *, readback=_NO_READBACK):
        try:
            args = TaskCreateArgs.model_validate(arguments)
            if not args.pending_id or not args.deadline.time:
                return BackendToolReply('VALIDATION_ERROR')
            row = readback if readback is not _NO_READBACK else await self._task_write_exchange('create-confirm', {
                'pending_id': args.pending_id,
            }, context, request_context)
            if (not row or not re.fullmatch(r'[1-9]\d{0,18}', str(row.get('id', '')))
                    or row.get('user_id') != context.user_id or row.get('title') != args.title
                    or not isinstance(row.get('status'), str)
                    or (args.priority and str(row.get('priority','')).lower()!=args.priority)
                    or (row.get('parent_task_id') or None) != args.parent_task_id
                    or datetime.fromisoformat(row['due_at'].replace('Z', '+00:00')) != self._task_due(args)):
                return BackendToolReply('UNAVAILABLE')
        except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
            return BackendToolReply('UNAVAILABLE')
        receipt = BackendReceipt(execution_id='task-' + args.pending_id, tool_id='task.create',
            operation_id=operation_id, user_id=context.user_id, session_id=context.session_id,
            correlation_id=context.correlation_id)
        return BackendToolReply('SUCCESS', {'id': row['id'], 'title': row['title'], 'status': row['status']},
                                True, receipt)

    @staticmethod
    def _task_update_payload(args):
        fields = args.changes.model_dump(exclude_none=True, exclude_defaults=True)
        if not fields or fields.keys() - {'title', 'content', 'deadline', 'priority', 'transition'}:
            raise ValueError('Unsupported task update')
        result = {}
        if 'transition' in fields:
            if len(fields) != 1:
                raise ValueError('Task transition requires separate confirmation')
            if fields['transition'] == 'delete':
                result['action'] = 'delete'
            else:
                result['transition'] = fields['transition']
        if 'priority' in fields:
            if len(fields) != 1 or fields['priority'] == 'urgent':
                raise ValueError('URGENT is unsupported')
            result['priority'] = fields['priority'].upper()
        if 'title' in fields:
            result['title'] = args.changes.title.strip()
        if 'content' in fields:
            result['description'] = args.changes.content.strip()
        if 'deadline' in fields:
            deadline = args.changes.deadline
            if not deadline.time:
                raise ValueError('Deadline requires a time')
            result['due_at'] = datetime.fromisoformat(f'{deadline.date}T{deadline.time}').replace(
                tzinfo=ZoneInfo(args.timezone)).isoformat()
        return result

    async def prepare_task_update(self, arguments, context, request_context):
        args = TaskUpdateArgs.model_validate(arguments)
        if args.pending_id or not args.expected_version:
            return None
        return await self._task_write_exchange('update-prepare', {
            'task_id': args.target_id, 'expected_version': args.expected_version,
            **self._task_update_payload(args),
        }, context, request_context, scope='task.update')

    async def _update_task(self, arguments, context, operation_id, request_context, *, readback=_NO_READBACK):
        try:
            args = TaskUpdateArgs.model_validate(arguments)
            if not args.pending_id or not args.expected_version:
                return BackendToolReply('VALIDATION_ERROR')
            changes = self._task_update_payload(args)
            confirm_payload = {'pending_id': args.pending_id}
            if changes.get('action') == 'delete':
                confirm_payload['action'] = 'delete'
            row = readback if readback is not _NO_READBACK else await self._task_write_exchange('update-confirm', confirm_payload,
                                                  context, request_context, scope='task.update')
            if row and row.get('conflict') is True:
                return BackendToolReply('CONFLICT')
            if changes.get('action') == 'delete':
                if not row or row.get('id') != args.target_id or row.get('deleted') is not True:
                    return BackendToolReply('UNAVAILABLE')
                if not self.supports('task.query'):
                    return BackendToolReply('UNAVAILABLE')
                readback_result = await self._read_tasks({'task_id': args.target_id}, context, operation_id, request_context)
                if readback_result.status == 'FORBIDDEN':
                    return BackendToolReply('FORBIDDEN')
                if readback_result.status != 'NOT_FOUND':
                    return BackendToolReply('UNAVAILABLE')
                receipt = BackendReceipt(execution_id='task-' + args.pending_id, tool_id='task.delete',
                    operation_id=operation_id, user_id=context.user_id, session_id=context.session_id,
                    correlation_id=context.correlation_id)
                return BackendToolReply('SUCCESS', {'id': args.target_id, 'deleted': True}, True, receipt)
            if (not row or row.get('id') != args.target_id or row.get('user_id') != context.user_id
                    or not isinstance(row.get('title'), str) or not isinstance(row.get('status'), str)):
                return BackendToolReply('UNAVAILABLE')
            for field, value in changes.items():
                if field == 'transition':
                    matches = (row['status']=='pending' and row.get('daily_outcome')=='not_completed'
                        if value=='not_completed' else row['status'] == {'complete': 'completed', 'reopen': 'pending', 'cancel': 'cancelled'}[value])
                elif field == 'due_at':
                    matches = (datetime.fromisoformat(row[field].replace('Z', '+00:00'))
                               == datetime.fromisoformat(value))
                else:
                    matches = row.get(field) == (None if field == 'description' and not value else value)
                if not matches:
                    return BackendToolReply('UNAVAILABLE')
        except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
            return BackendToolReply('UNAVAILABLE')
        receipt = BackendReceipt(execution_id='task-' + args.pending_id, tool_id='task.update',
            operation_id=operation_id, user_id=context.user_id, session_id=context.session_id,
            correlation_id=context.correlation_id)
        return BackendToolReply('SUCCESS', {k: row[k] for k in ('id', 'title', 'status','daily_outcome') if k in row}, True, receipt)

    async def _read_tasks(self, arguments, context, operation_id, request_context):
        if (request_context is None or not context.dialogue_ready
                or not context.device_id or context.device_id == 'web'):
            return BackendToolReply('FORBIDDEN')
        try:
            args = TaskQueryArgs.model_validate(arguments)
        except ValueError:
            return BackendToolReply('VALIDATION_ERROR')
        token = await self.delegation_provider('task.query', request_context)
        if not token:
            return BackendToolReply('FORBIDDEN')
        headers = {'Authorization': 'Bearer ' + token, 'X-AI-Tool-Service': self.service_token}
        params = {'session_id': context.session_id, 'device_id': context.device_id}
        if args.task_id is not None:
            params['task_id'] = args.task_id
        if args.priority is not None:
            params['priority'] = args.priority
        url = self.base_url + '/internal/tool-execution/tasks'
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=False) as client:
                if args.reference is None:
                    response = await request_context.run(lambda: client.get(url, params=params, headers=headers))
                else:
                    response = await request_context.run(lambda: client.post(
                        url + '/resolve', params=params, headers=headers,
                        json={k:v for k,v in args.model_dump(exclude_none=True).items()
                            if k in ('reference','start_at','end_at','start_time','session_number')}))
            if response.status_code in (401, 403):
                return BackendToolReply('FORBIDDEN')
            if response.status_code == 404:
                return BackendToolReply('NOT_FOUND')
            if response.status_code not in (200, 409):
                return BackendToolReply('UNAVAILABLE')
            payload = response.json()
            ambiguous = args.reference is not None and payload.get('error') == 'AMBIGUOUS_TASK_REFERENCE'
            if response.status_code == 409 and not ambiguous:
                return BackendToolReply('UNAVAILABLE')
            rows = payload['candidates' if ambiguous else 'items']
            def project(row):
                if row.get('user_id', context.user_id) != context.user_id:
                    raise ValueError('Task owner mismatch')
                return {**{name: row[name] for name in (
                    'id', 'title', 'status', 'parent_task_id', 'parent_task_title', 'due_at', 'version',
                    'priority', 'effective_progress_percent','daily_outcome') if name in row},
                    'subtasks': [project(child) for child in (row.get('subtasks') or [])]}
            result = TaskReadOutput.model_validate({
                'items': [project(row) for row in rows],
                'total': len(rows) if ambiguous else payload['total'],
            })
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return BackendToolReply('UNAVAILABLE')
        if args.task_id is not None and [row.id for row in result.items] != [args.task_id]:
            return BackendToolReply('UNAVAILABLE')
        if args.reference is not None and (
                (ambiguous and len(result.items) < 2) or (not ambiguous and len(result.items) != 1)):
            return BackendToolReply('UNAVAILABLE')
        data = result.model_dump()
        if ambiguous:
            return BackendToolReply('CONFLICT', data)
        receipt = BackendReceipt(execution_id='task-' + operation_id, tool_id='task.query',
            operation_id=operation_id, user_id=context.user_id, session_id=context.session_id,
            correlation_id=context.correlation_id)
        return BackendToolReply('SUCCESS', data, True, receipt)

    async def _execute_pa_task_read(self, tool_id, arguments, context, *, operation_id, request_context):
        deadline_mode = getattr(arguments, 'deadline_mode', None) if tool_id == 'deadline.query' else None
        if deadline_mode is not None and (not self.delegation_provider or not context.device_id
                                          or context.device_id == 'web'):
            return BackendToolReply('FORBIDDEN')
        token = await self._token('schedule.query', context, request_context)
        if not token:
            return BackendToolReply('UNAVAILABLE')

        headers = {'Authorization': 'Bearer ' + token, 'X-AI-Tool-Service': self.service_token}
        base_params: dict[str, str] = {'session_id': context.session_id}
        if context.device_id and context.device_id != 'web':
            base_params['device_id'] = context.device_id

        async def exchange(operation):
            return await request_context.run(operation) if request_context is not None else await operation()

        def map_http_error(response):
            self.last_http_status = response.status_code
            self.http_trace.append((tool_id, response.status_code))
            self.last_error = response.text[:500] if response.status_code >= 400 else None
            if self.last_error:
                self.error_trace.append((tool_id, self.last_error))
            if response.status_code in (401, 403):
                return BackendToolReply('FORBIDDEN')
            if response.status_code == 404:
                return BackendToolReply('NOT_FOUND')
            if response.status_code == 409:
                return BackendToolReply('CONFLICT')
            if response.status_code in (400, 422):
                return BackendToolReply('INVALID')
            if response.status_code >= 500:
                return BackendToolReply('UNAVAILABLE')
            return None

        now_utc = datetime.now(timezone.utc)
        tz_name, tz = _resolve_tz(
            arguments.get('timezone') if isinstance(arguments, dict) else getattr(arguments, 'timezone', None)
        )
        query_text = (
            arguments.get('query', '') if isinstance(arguments, dict) else getattr(arguments, 'query', '') or ''
        ).casefold()

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=False) as client:
                if tool_id == 'task.unfinished_query':
                    params = {**base_params, 'mode': 'incomplete', 'include_events': 'false', 'include_tasks': 'true'}
                    start_val = arguments.get('start') if isinstance(arguments, dict) else getattr(arguments, 'start', None)
                    end_val = arguments.get('end') if isinstance(arguments, dict) else getattr(arguments, 'end', None)
                    start_utc = _temporal_to_utc(start_val, tz, end=False)
                    end_utc = _temporal_to_utc(end_val, tz, end=True)
                    if start_utc is not None or end_utc is not None:
                        params['mode'] = 'date'
                        if start_utc is not None:
                            params['from'] = start_utc.isoformat()
                        if end_utc is not None:
                            params['to'] = end_utc.isoformat()
                    response = await exchange(
                        lambda: client.get(self.base_url + '/internal/tool-execution/assistant-summary', params=params, headers=headers)
                    )
                    err = map_http_error(response)
                    if err is not None:
                        return err
                    data = response.json()
                    if not isinstance(data, dict) or not isinstance(data.get('tasks'), list):
                        return BackendToolReply('UNAVAILABLE')
                    items = []
                    for row in data['tasks']:
                        if isinstance(row, dict):
                            norm = _normalize_task_record(row)
                            if norm is not None:
                                items.append(norm)
                    if not items:
                        summary = 'Bạn không có công việc nào chưa hoàn thành.'
                    else:
                        titles = ', '.join(it['title'] for it in items[:5] if it.get('title'))
                        summary = f'Bạn còn {len(items)} công việc chưa hoàn thành: {titles}.'
                    payload = {'items': items, 'summary': summary}
                    missed_plans = data.get('missed_plans')
                    if isinstance(missed_plans, list):
                        payload['missed_plans'] = [
                            item for item in missed_plans
                            if isinstance(item, dict)
                        ]

                elif tool_id == 'report.generate':
                    period, rep_tz, start_utc, end_utc = _report_window(arguments, now_utc)
                    params = {**base_params, 'from': start_utc.isoformat(), 'to': end_utc.isoformat()}
                    response = await exchange(
                        lambda: client.get(self.base_url + '/internal/tool-execution/assistant-report', params=params, headers=headers)
                    )
                    err = map_http_error(response)
                    if err is not None:
                        return err
                    data = response.json()
                    if not isinstance(data, dict) or not isinstance(data.get('items'), list):
                        return BackendToolReply('UNAVAILABLE')
                    total = int(data.get('total_tasks', len(data['items'])))
                    completed = int(data.get('completed_tasks', 0))
                    incomplete = int(data.get('incomplete_tasks', max(0, total - completed)))
                    pct = int(data.get('completion_percent', round(completed * 100 / total) if total else 0))
                    period_label = {'day': 'hôm nay', 'week': 'tuần này', 'month': 'tháng này'}.get(period, period)
                    if total == 0:
                        content = f'Không có công việc nào có hạn trong kỳ báo cáo {period_label} (0/0, 0%).'
                    else:
                        content = (
                            f'Báo cáo công việc {period_label}: tổng {total} công việc, '
                            f'đã hoàn thành {completed}, chưa hoàn thành {incomplete} ({pct}%).'
                        )
                    payload = {
                        'content': content,
                        'source_ids': [str(r['id']) for r in data['items'] if isinstance(r, dict) and r.get('id') is not None],
                        'period': period,
                        'timezone': rep_tz,
                        'start_at': start_utc.isoformat(),
                        'end_at': end_utc.isoformat(),
                        'total_tasks': total,
                        'completed_tasks': completed,
                        'incomplete_tasks': incomplete,
                        'completion_percent': pct,
                    }

                else:  # deadline.query (PA-22)
                    only_overdue = ('quá hạn' in query_text or 'overdue' in query_text) and not (
                        'sắp' in query_text or 'tới' in query_text or 'upcoming' in query_text
                    )
                    only_upcoming = ('sắp đến hạn' in query_text or 'ngày tới' in query_text or 'upcoming' in query_text) and not (
                        'quá hạn' in query_text or 'overdue' in query_text
                    )
                    from_iso = to_iso = None
                    if deadline_mode is not None:
                        if deadline_mode not in {'upcoming', 'overdue', 'both'}:
                            return BackendToolReply('INVALID')
                        only_overdue = deadline_mode == 'overdue'
                        only_upcoming = deadline_mode == 'upcoming'
                        from_iso, to_iso = arguments.from_iso, arguments.to_iso
                    raw_tasks: list[dict] = []
                    if not only_upcoming and not from_iso:
                        p_over = {**base_params, 'mode': 'overdue', 'include_events': 'false', 'include_tasks': 'true'}
                        resp_over = await exchange(
                            lambda: client.get(self.base_url + '/internal/tool-execution/assistant-summary', params=p_over, headers=headers)
                        )
                        err = map_http_error(resp_over)
                        if err is not None:
                            return err
                        d_over = resp_over.json()
                        if not isinstance(d_over, dict) or not isinstance(d_over.get('tasks'), list):
                            return BackendToolReply('UNAVAILABLE')
                        raw_tasks.extend(r for r in d_over['tasks'] if isinstance(r, dict))

                    if not only_overdue or from_iso:
                        start_val = arguments.get('start') if isinstance(arguments, dict) else getattr(arguments, 'start', None)
                        end_val = arguments.get('end') if isinstance(arguments, dict) else getattr(arguments, 'end', None)
                        win_start = _temporal_to_utc(start_val, tz, end=False) or now_utc
                        win_end = _temporal_to_utc(end_val, tz, end=True) or (now_utc + timedelta(days=3))
                        p_up = {
                            **base_params,
                            'mode': 'date',
                            'from': from_iso or win_start.isoformat(),
                            'to': to_iso or win_end.isoformat(),
                            'include_events': 'false',
                            'include_tasks': 'true',
                        }
                        resp_up = await exchange(
                            lambda: client.get(self.base_url + '/internal/tool-execution/assistant-summary', params=p_up, headers=headers)
                        )
                        err = map_http_error(resp_up)
                        if err is not None:
                            return err
                        d_up = resp_up.json()
                        if not isinstance(d_up, dict) or not isinstance(d_up.get('tasks'), list):
                            return BackendToolReply('UNAVAILABLE')
                        raw_tasks.extend(r for r in d_up['tasks'] if isinstance(r, dict))

                    seen: set[str] = set()
                    items = []
                    for row in raw_tasks:
                        norm = _normalize_task_record(row, now_utc=now_utc, with_deadline_state=True)
                        if norm is not None and norm['id'] not in seen and norm.get('due_at'):
                            if deadline_mode is not None:
                                past = norm.get('deadline_state') == 'overdue'
                                if (only_upcoming and past) or (only_overdue and not past):
                                    continue
                            seen.add(norm['id'])
                            items.append(norm)
                    overdue_cnt = sum(1 for it in items if it.get('deadline_state') == 'overdue')
                    upcoming_cnt = len(items) - overdue_cnt
                    if not items:
                        summary = 'Bạn không có công việc nào quá hạn hoặc sắp đến hạn.'
                    else:
                        summary = f'Bạn có {overdue_cnt} công việc quá hạn và {upcoming_cnt} công việc sắp đến hạn.'
                    payload = {'items': items, 'summary': summary}

            receipt = BackendReceipt(
                execution_id='pa-task-' + operation_id,
                tool_id=tool_id,
                operation_id=operation_id,
                user_id=context.user_id,
                session_id=context.session_id,
                correlation_id=context.correlation_id,
            )
            return BackendToolReply('SUCCESS', payload, True, receipt)
        except httpx.TimeoutException:
            return BackendToolReply('TIMEOUT')
        except (httpx.HTTPError, ValueError, TypeError):
            return BackendToolReply('UNAVAILABLE')
