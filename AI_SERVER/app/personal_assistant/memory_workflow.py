"""PA-23 memory stages. All reads/writes still cross the existing tool boundary."""
from dataclasses import replace
import asyncio
import hashlib
import json
import re
import unicodedata
from typing import Literal
from uuid import uuid4

from pydantic import Field

from app.personal_assistant.schema import StrictModel, Operation, Entities
from app.personal_assistant.memory_contracts import MemoryAuthorization, MemoryQueryOutput, MemoryRecord, query_digest
from app.personal_assistant.tool_contracts import MemoryTarget
from app.personal_assistant.memory_understanding import prepare_memory, guard_memory
from app.personal_assistant.tool_boundary import InitialMemoryCreateDispatch, ToolCall, ToolResult, argument_errors
from app.personal_assistant.tool_registry import get_tool


class MemoryOperation(StrictModel):
    operation_id: str
    action: Literal['create', 'propose', 'update', 'delete']
    depends_on: list[str] = Field(default_factory=list)
    content: str | None = None
    query: str | None = None
    mode: Literal['replace', 'append'] | None = None
    stage: Literal['PROPOSED', 'PROHIBITED', 'CLARIFICATION', 'LOOKUP', 'SELECT_SCOPE',
                   'SELECT_MODE', 'READBACK', 'CONFIRMED', 'ACKNOWLEDGED'] = 'PROPOSED'
    candidates: list[MemoryRecord] = Field(default_factory=list, repr=False)
    selected_ids: list[str] = Field(default_factory=list)
    lookup_operation_id: str | None = None
    write_operation_ids: list[str] = Field(default_factory=list)
    readback_revision: int | None = None
    voice_facts: dict[str, str] | None = Field(default=None, repr=False)
    habit_metadata: dict[str, dict[str, str | None]] | None = Field(default=None, repr=False)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def _memory_type_for_update(current_type: str, content: str) -> str:
    if current_type.startswith(('preference.item.', 'habit.item.', 'addressing.item.',
                                'communication_style.item.', 'personal_information.item.')):
        category = current_type.split('.', 1)[0]
        normalized = re.sub(r'\s+', ' ', unicodedata.normalize('NFC', content).casefold().strip())
        return category + '.item.' + hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:16]
    return current_type


class MemoryWorkflowMixin:
    async def sync_memory(self, analysis, context, *, workflow_id=None, modes=None, voice_facts=None):
        """Retain the same workflow across dialogue turns; never execute from sync."""
        from app.personal_assistant.workflow_schema import Workflow, topological
        operations = []
        if voice_facts is not None and (len(analysis.operations) != 1 or analysis.operations[0].action != 'create'):
            raise ValueError('Voice memory facts require one CREATE operation')
        if voice_facts is not None and analysis.operations[0].entities.content != '; '.join(voice_facts.values()):
            raise ValueError('Voice memory facts must match the consent readback')
        for original in analysis.operations:
            if original.feature != 'PA-04' or original.action not in ('create', 'propose', 'update', 'delete'):
                raise ValueError('Memory workflow requires memory mutation proposals only')
            op = original.model_copy(deep=True)
            prepare_memory(op)
            guard_memory(op)
            if original.entities.content and op.action != 'delete':
                content_check = original.model_copy(deep=True)
                content_check.source_text = original.entities.content
                guard_memory(content_check)
                op.memory.prohibited_categories = list(set(op.memory.prohibited_categories + content_check.memory.prohibited_categories))
                if op.memory.prohibited_categories:
                    op.memory.storage_policy = 'PROHIBITED'
            prohibited = op.memory.storage_policy == 'PROHIBITED' and op.action != 'delete'
            habit_metadata = None
            if (original.entities.category == 'habit' and voice_facts):
                habit_key = next((key for key in voice_facts if key.startswith('habit.item.')), None)
                if habit_key:
                    entity = original.entities
                    period = entity.habit_period if entity.habit_period in {
                        'MORNING', 'NOON', 'AFTERNOON', 'EVENING'} else None
                    habit_time = entity.habit_time
                    if habit_time and not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', habit_time):
                        habit_time = None
                    habit_metadata = {habit_key: {
                        # A temporal raw span is evidence text, not a named
                        # period. Keep period empty unless semantic analysis
                        # supplied an explicit period field.
                        'period': period,
                        'time': habit_time or (entity.start.time if entity.start else None),
                        'frequency': entity.habit_frequency,
                        'recurrence': entity.habit_recurrence or entity.recurrence,
                    }}
            item = MemoryOperation(operation_id=op.id, action=op.action, depends_on=op.depends_on,
                content=None if prohibited else original.entities.content,
                query=None if prohibited else original.entities.target_query, mode=(modes or {}).get(op.id),
                voice_facts=None if prohibited else voice_facts,
                habit_metadata=None if prohibited else habit_metadata)
            item.stage = ('PROHIBITED' if prohibited else 'CLARIFICATION' if
                any(issue != 'update_mode_unclear' for issue in op.memory.issues) else
                'LOOKUP' if op.action in ('update', 'delete') else 'PROPOSED')
            operations.append(item)
        topological([ToolCall(operation_id=o.operation_id, tool_id='memory.' +
            ('create' if o.action == 'propose' else o.action), feature='PA-04',
            arguments={}, depends_on=o.depends_on) for o in operations])
        fingerprint = digest([o.model_dump(exclude={'candidates'}) for o in operations])
        if workflow_id is None:
            wf = Workflow(id='wf_' + uuid4().hex, user_id=context.user_id, session_id=context.session_id,
                correlation_id=context.correlation_id, steps=[], memory_operations=operations,
                plan_fingerprint=fingerprint)
            self._memory_refresh(wf)
            return await self.store.create(wf)
        async with self.store.edit(workflow_id, context) as wf:
            if not wf.memory_operations:
                raise ValueError('Not a memory workflow')
            if wf.plan_fingerprint != fingerprint:
                if wf.state in ('COMPLETED', 'CANCELLED') or any((s.state == 'SUCCEEDED' and s.call.tool_id != 'memory.query') or s.outcome_uncertain for s in wf.steps):
                    raise ValueError('Executed or uncertain memory workflow cannot be replaced')
                previous = {o.operation_id: o for o in wf.memory_operations}
                kept = set()
                for op in operations:
                    old = previous.get(op.operation_id)
                    if old and op.query == old.query and op.action == old.action and op.stage not in ('PROHIBITED', 'CLARIFICATION'):
                        op.candidates, op.selected_ids = old.candidates, old.selected_ids
                        op.lookup_operation_id = old.lookup_operation_id
                        if op.lookup_operation_id:
                            kept.add(op.lookup_operation_id)
                            op.stage = 'SELECT_SCOPE'
                wf.memory_operations = operations
                wf.steps = [s for s in wf.steps if s.call.operation_id in kept and s.state == 'SUCCEEDED']
                wf.plan_fingerprint = fingerprint
                wf.revision += 1
            self._memory_refresh(wf)
        return await self.store.get(workflow_id, context)

    def _memory_refresh(self, wf):
        if len(wf.steps) > 64 or len(wf.model_dump_json()) + len(wf.steps) * 2048 > self.store.max_chars:
            raise ValueError('Memory workflow state budget exceeded')
        if wf.cancel_requested:
            self._cancel(wf)
            return
        if all(o.stage == 'ACKNOWLEDGED' for o in wf.memory_operations):
            wf.state, wf.code, wf.questions = 'COMPLETED', None, []
            return
        if any(s.outcome_uncertain and not s.retry_authorized for s in wf.steps):
            wf.state, wf.code = 'BLOCKED', 'RECONCILIATION_REQUIRED'
            return
        failed = next((s for s in wf.steps if s.result and s.result.status != 'SUCCESS'), None)
        if failed:
            wf.state, wf.code = 'BLOCKED', failed.result.code
            return
        prohibited = any(o.stage == 'PROHIBITED' for o in wf.memory_operations)
        tools = {'memory.create' if o.action == 'propose' else 'memory.' + o.action for o in wf.memory_operations}
        if any(o.action in ('update', 'delete') for o in wf.memory_operations):
            tools.add('memory.query')
        unavailable = any(self.boundary.availability(t).status != 'AVAILABLE' for t in tools)
        wf.state, wf.code = ('BLOCKED', 'MEMORY_STORAGE_PROHIBITED') if prohibited else (
            ('BLOCKED', 'MEMORY_LOOKUP_NOT_IMPLEMENTED' if any(o.action in ('update', 'delete') for o in wf.memory_operations)
             else 'NOT_IMPLEMENTED') if unavailable else ('WAITING_FOR_INFORMATION', 'MEMORY_PREPARATION_REQUIRED'))
        wf.questions = []
        for op in wf.memory_operations:
            if op.stage == 'PROHIBITED':
                wf.questions.append('Nội dung bị cấm lưu; không thể xác nhận để bỏ qua kiểm tra.')
            elif op.stage == 'CLARIFICATION' or (op.action != 'delete' and not op.content):
                wf.questions.append('Bạn vui lòng nói lại nội dung chính xác cần ghi nhớ.')
            elif op.action in ('create', 'propose'):
                op.stage = op.stage if op.stage in ('CONFIRMED', 'ACKNOWLEDGED') else 'READBACK'
                wf.questions.append('Nội dung dự kiến lưu: ' + op.content + '. Bạn đồng ý lưu chứ?')
            elif not op.selected_ids:
                wf.questions.append('Cần đọc và chọn đúng mục/nhóm trí nhớ: ' + (op.query or '(chưa xác định)'))
            elif op.action == 'update' and not op.mode:
                op.stage = 'SELECT_MODE'
                wf.questions.append('Bạn muốn bổ sung hay thay thế nội dung hiện tại?')
            elif op.stage not in ('CONFIRMED', 'ACKNOWLEDGED'):
                op.stage = 'READBACK'
                for record in op.candidates:
                    if record.id in op.selected_ids:
                        after = self._memory_after(op, record)
                        wf.questions.append('Phạm vi: ' + record.id + '; trước: ' + record.content
                                            + '; sau: ' + (after if after is not None else '(xóa)'))
        if not prohibited and not unavailable and all(o.stage in ('READBACK', 'CONFIRMED', 'ACKNOWLEDGED') for o in wf.memory_operations):
            wf.state = 'READY' if all(o.stage in ('CONFIRMED', 'ACKNOWLEDGED') for o in wf.memory_operations) else 'WAITING_FOR_CONFIRMATION'
            wf.code = None if wf.state == 'READY' else 'CONFIRMATION_REQUIRED'

    @staticmethod
    def _memory_after(op, record):
        if op.action == 'delete':
            return None
        return record.content + '\n' + op.content if op.mode == 'append' else op.content

    async def memory_readback(self, workflow_id, context, *, revision):
        """Caller must show returned questions before requesting confirmation."""
        async with self.store.edit(workflow_id, context) as wf:
            if wf.revision != revision or not wf.memory_operations:
                raise ValueError('Stale memory readback')
            self._memory_refresh(wf)
            for op in wf.memory_operations:
                if op.stage == 'READBACK':
                    op.readback_revision = wf.revision
        return await self.store.get(workflow_id, context)

    async def select_memory(self, workflow_id, context, *, revision, operation_id, record_ids, mode=None):
        async with self.store.edit(workflow_id, context) as wf:
            if wf.revision != revision or wf.state in ('COMPLETED', 'CANCELLED'):
                raise ValueError('Stale memory selection')
            op = next(o for o in wf.memory_operations if o.operation_id == operation_id)
            if op.stage in ('CONFIRMED', 'ACKNOWLEDGED') or any(s.outcome_uncertain for s in wf.steps):
                raise ValueError('Cannot change confirmed or uncertain scope')
            known = {r.id for r in op.candidates}
            if not record_ids or len(set(record_ids)) != len(record_ids) or not set(record_ids) <= known:
                raise ValueError('Select only verified memory records')
            if op.action == 'update' and len(record_ids) != 1:
                raise ValueError('Update one exact memory record')
            if mode not in (None, 'append', 'replace'):
                raise ValueError('Unknown memory update mode')
            op.selected_ids, op.mode = list(record_ids), mode
            op.readback_revision = None
            wf.revision += 1
            self._memory_refresh(wf)
        return await self.store.get(workflow_id, context)

    async def confirm_memory(self, workflow_id, context, *, revision, accept=True):
        from app.personal_assistant.workflow_schema import WorkflowStep
        async with self.store.edit(workflow_id, context) as wf:
            if type(accept) is not bool or wf.revision != revision or not wf.memory_operations:
                raise ValueError('Stale memory confirmation')
            if wf.state == 'CANCELLED':
                raise ValueError('Cancelled memory workflow')
            if not accept:
                self._cancel(wf)
            else:
                for op in wf.memory_operations:
                    if op.stage in ('CONFIRMED', 'ACKNOWLEDGED'):
                        continue
                    if op.stage != 'READBACK' or op.readback_revision != revision:
                        raise ValueError('Verified scope and before/after readback required')
                used = {o.operation_id for o in wf.memory_operations} | {s.call.operation_id for s in wf.steps}
                for op in wf.memory_operations:
                    if op.stage in ('CONFIRMED', 'ACKNOWLEDGED'):
                        continue
                    records = [r for r in op.candidates if r.id in op.selected_ids] if op.action in ('update', 'delete') else [None]
                    for index, record in enumerate(records):
                        operation_id = op.operation_id if index == len(records) - 1 else self._memory_id(used)
                        args = {'proposal_revision': revision}
                        if record:
                            if record.revision is None:
                                raise ValueError('Verified memory revision required before mutation')
                            record_type = getattr(record, 'memory_type', None) or record.category
                            args.update(memory_id=record.id, expected_revision=record.revision)
                            args.update(expected_memory_type=record_type,
                                        expected_content=record.content)
                            if op.action == 'update':
                                args['update_mode'] = op.mode
                            # Proof is issued only after the workflow has passed
                            # readback and the caller explicitly confirmed.
                            if context.device_id:
                                from app.services.memory_confirmation import MemoryConfirmationBinding, MemoryConfirmationIssuer
                                new_content = self._memory_after(op, record) if op.action == 'update' else None
                                args['confirmation_proof'] = MemoryConfirmationIssuer().issue(
                                    MemoryConfirmationBinding(
                                        operation='memory.' + op.action,
                                        ownerId=context.user_id, deviceId=context.device_id,
                                        memoryId=record.id, expectedType=record_type,
                                        expectedContent=record.content,
                                        newType=_memory_type_for_update(record_type, new_content) if op.action == 'update' else None,
                                        newContent=new_content))
                        if op.action != 'delete':
                            args['content'] = op.content
                            if op.voice_facts is not None:
                                args['voice_facts'] = op.voice_facts
                            if op.habit_metadata is not None:
                                args['habit_metadata'] = op.habit_metadata
                            review = Operation(id=op.operation_id, intent='memory review', feature='PA-04',
                                action='create', source_text=self._memory_after(op, record) if record else op.content,
                                entities=Entities(content=self._memory_after(op, record) if record else op.content))
                            guard_memory(review)
                            if review.memory.storage_policy == 'PROHIBITED':
                                raise ValueError('Prohibited memory content cannot be confirmed')
                        deps = op.depends_on + ([op.lookup_operation_id] if op.lookup_operation_id else [])
                        call = ToolCall(operation_id=operation_id, tool_id='memory.' + ('create' if op.action == 'propose' else op.action),
                            feature='PA-04', arguments=args, depends_on=deps)
                        if argument_errors(get_tool(call.tool_id).input_model, args):
                            raise ValueError('Invalid memory mutation arguments')
                        key = context.call_key(call)
                        wf.steps.append(WorkflowStep(call=call, confirmed_key=key, idempotency_key=key))
                        op.write_operation_ids.append(operation_id)
                    op.stage = 'CONFIRMED'
                self._memory_refresh(wf)
        return await self.store.get(workflow_id, context)

    @staticmethod
    def _memory_id(used):
        value = 'op' + str(max((int(s[2:]) for s in used), default=0) + 1)
        used.add(value)
        return value

    async def retry_memory(self, workflow_id, context):
        """Explicit retry only; retain keys and pending reconciliation until a valid ACK."""
        async with self.store.edit(workflow_id, context) as wf:
            if wf.state in ('COMPLETED', 'CANCELLED'):
                raise ValueError('Terminal memory workflow cannot be retried')
            for step in wf.steps:
                if step.state == 'SUCCEEDED':
                    continue
                if step.result and step.result.outcome == 'REJECTED':
                    wf.state, wf.code = 'BLOCKED', 'MEMORY_REQUEST_REVIEW_REQUIRED'
                    wf.questions = ['Backend từ chối yêu cầu; cần đọc lại dữ liệu/quyền hiện tại và xác nhận yêu cầu mới.']
                    return wf.model_copy(deep=True)
                if step.call.tool_id != 'memory.query' and (step.result or step.outcome_uncertain):
                    key = context.call_key(step.call)
                    if (not self.boundary.can_retry_write(step.call.tool_id) or
                            key != step.idempotency_key or key != step.confirmed_key):
                        wf.state, wf.code = 'BLOCKED', 'RECONCILIATION_REQUIRED'
                        wf.questions = ['Kết quả ghi chưa rõ hoặc chưa có đảm bảo idempotency; cần đối soát Backend trước khi thử lại.']
                        return wf.model_copy(deep=True)
            failed_reads = {s.call.operation_id for s in wf.steps if s.call.tool_id == 'memory.query'
                            and s.state != 'SUCCEEDED'}
            wf.steps = [s for s in wf.steps if s.call.operation_id not in failed_reads]
            for op in wf.memory_operations:
                if op.lookup_operation_id in failed_reads:
                    op.lookup_operation_id = None
                    op.candidates, op.selected_ids, op.readback_revision = [], [], None
                    op.stage = 'LOOKUP'
            for step in wf.steps:
                if step.state != 'SUCCEEDED' and (step.result or step.outcome_uncertain):
                    step.retry_authorized = True
                    step.state, step.result = 'PENDING', None
            self._memory_refresh(wf)
        return await self.store.get(workflow_id, context)

    async def run_memory(self, workflow_id, context):
        from app.personal_assistant.workflow_schema import WorkflowStep, topological
        async with self.store.edit(workflow_id, context) as wf:
            if not wf.memory_operations:
                raise ValueError('Not a memory workflow')
            self._memory_refresh(wf)
            if not context.dialogue_ready:
                wf.state, wf.code = 'BLOCKED', 'DIALOGUE_NOT_READY'
                return wf.model_copy(deep=True)
            if wf.state in ('BLOCKED', 'COMPLETED', 'CANCELLED'):
                return wf.model_copy(deep=True)
            used = {o.operation_id for o in wf.memory_operations} | {s.call.operation_id for s in wf.steps}
            for op in wf.memory_operations:
                if wf.cancel_requested:
                    self._cancel(wf)
                    return wf.model_copy(deep=True)
                if op.stage != 'LOOKUP' or not op.query:
                    continue
                call = ToolCall(operation_id=self._memory_id(used), tool_id='memory.query', feature='PA-04',
                    arguments={'query': op.query, 'timezone': 'Asia/Bangkok', 'limit': 8,
                               'purpose': 'management', 'permitted_use_only': False})
                lookup_context = replace(context, satisfied_preconditions=context.satisfied_preconditions |
                                         {(call.operation_id, 'memory_management_lookup')})
                result = await asyncio.wait_for(self.boundary.execute(call, lookup_context), self.step_timeout_seconds)
                step = WorkflowStep(call=call, result=result, attempts=1,
                    state='SUCCEEDED' if result.status == 'SUCCESS' else 'BLOCKED')
                wf.steps.append(step)
                if result.status != 'SUCCESS':
                    wf.state, wf.code = 'BLOCKED', result.code
                    return wf.model_copy(deep=True)
                data = MemoryQueryOutput.model_validate(result.data)
                if (data.query_digest != query_digest(op.query) or any(r.owner_user_id != context.user_id for r in data.items)
                        or len({r.id for r in data.items}) != len(data.items)):
                    step.state = 'BLOCKED'
                    step.result = ToolResult(operation_id=call.operation_id, tool_id=call.tool_id,
                        status='UNAVAILABLE', code='MEMORY_LOOKUP_SCOPE_MISMATCH')
                    wf.state, wf.code = 'BLOCKED', 'MEMORY_LOOKUP_SCOPE_MISMATCH'
                    return wf.model_copy(deep=True)
                op.candidates = [r for r in data.items if r.active and (op.action == 'delete' or r.sensitivity_reviewed)]
                op.lookup_operation_id, op.stage = call.operation_id, 'SELECT_SCOPE'
                wf.revision += 1
            self._memory_refresh(wf)
            if wf.state != 'READY':
                return wf.model_copy(deep=True)
            for call in topological([s.call for s in wf.steps]):
                step = next(s for s in wf.steps if s.call.operation_id == call.operation_id)
                if step.state == 'SUCCEEDED':
                    continue
                if (step.outcome_uncertain and not step.retry_authorized) or step.result:
                    wf.state, wf.code = 'BLOCKED', 'RECONCILIATION_REQUIRED' if step.outcome_uncertain else step.result.code
                    break
                if step.outcome_uncertain and not self.boundary.can_retry_write(call.tool_id):
                    step.retry_authorized = False
                    wf.state, wf.code = 'BLOCKED', 'RECONCILIATION_REQUIRED'
                    break
                done = {s.call.operation_id for s in wf.steps if s.state == 'SUCCEEDED'}
                if any(dep not in done for dep in call.depends_on):
                    wf.state, wf.code = 'BLOCKED', 'DEPENDENCY_NOT_SUCCEEDED'
                    break
                op = next(o for o in wf.memory_operations if call.operation_id in o.write_operation_ids)
                proofs = frozenset((call.operation_id, p) for p in ('sensitive_data_checked', 'memory_consent', 'content_read_back', 'target_resolved'))
                initial_create = (InitialMemoryCreateDispatch(step.confirmed_key)
                                  if call.tool_id == 'memory.create' and call.arguments.get('voice_facts')
                                  and step.attempts == 0 and step.confirmed_key else None)
                ctx = replace(context, dialogue_ready=True, completed_dependencies=frozenset(done),
                    initial_memory_create_dispatch=initial_create,
                    confirmed_call_keys=frozenset({step.confirmed_key}), satisfied_preconditions=proofs,
                    memory_authorizations={call.operation_id: MemoryAuthorization(
                        owner_user_id=context.user_id, session_id=context.session_id,
                        correlation_id=context.correlation_id, proposal_revision=call.arguments['proposal_revision'],
                        target=MemoryTarget(memory_id=call.arguments['memory_id'],
                            expected_revision=call.arguments['expected_revision']) if 'memory_id' in call.arguments else None,
                        update_mode=call.arguments.get('update_mode'), consent_to_store=op.action != 'delete',
                        confirmed_call_key=step.confirmed_key)})
                step.attempts += 1
                step.state = 'RUNNING'
                was_uncertain = step.outcome_uncertain
                await self.store._publish(wf)
                if wf.cancel_requested:
                    self._cancel(wf)
                    break
                try:
                    result = await asyncio.wait_for(self.boundary.execute(call, ctx), self.step_timeout_seconds)
                except BaseException:
                    step.retry_authorized = False
                    step.outcome_uncertain = True
                    step.state = 'FAILED'
                    step.result = ToolResult(operation_id=call.operation_id, tool_id=call.tool_id,
                        status='UNAVAILABLE', code='MEMORY_OUTCOME_UNKNOWN', outcome='UNKNOWN',
                        reconciliation_state='PENDING_RECONCILIATION')
                    wf.state, wf.code = 'BLOCKED', 'RECONCILIATION_REQUIRED'
                    step.execution_outcome = 'UNKNOWN'
                    step.reconciliation_state = wf.reconciliation_state = 'PENDING_RECONCILIATION'
                    await asyncio.shield(self.store._publish(wf))
                    raise
                if (result.status == 'SUCCESS' and 'memory_id' in call.arguments
                        and result.data.get('memory_id') != call.arguments['memory_id']):
                    result = ToolResult(operation_id=call.operation_id, tool_id=call.tool_id,
                        status='UNAVAILABLE', code='MEMORY_ACK_TARGET_MISMATCH', outcome='UNKNOWN',
                        reconciliation_state='PENDING_RECONCILIATION')
                if was_uncertain and result.outcome != 'CONFIRMED':
                    result = ToolResult(operation_id=call.operation_id, tool_id=call.tool_id,
                        status=result.status, code=result.code, outcome='UNKNOWN',
                        reconciliation_state='PENDING_RECONCILIATION')
                step.result = result
                step.retry_authorized = False
                step.outcome_uncertain = result.outcome == 'UNKNOWN'
                step.execution_outcome, step.reconciliation_state = result.outcome, result.reconciliation_state
                wf.reconciliation_state = ('PENDING_RECONCILIATION' if any(s.outcome_uncertain for s in wf.steps)
                                           else 'NOT_REQUIRED')
                if result.status != 'SUCCESS':
                    step.state, wf.state, wf.code = 'BLOCKED', 'BLOCKED', result.code
                    break
                step.state = 'SUCCEEDED'
                if all(s.state == 'SUCCEEDED' for s in wf.steps if s.call.operation_id in op.write_operation_ids):
                    op.stage = 'ACKNOWLEDGED'
            if all(o.stage == 'ACKNOWLEDGED' for o in wf.memory_operations):
                self._memory_refresh(wf)
        return await self.store.get(workflow_id, context)


_CONTROL_CHAR_RE = re.compile(r'[\x00-\x1f\x7f-\x9f]')
_MEMORY_UPDATE_MAX_LEN = 120


def _validate_memory_update_content(content: str | None) -> str | None:
    if not isinstance(content, str):
        return None
    cleaned = content.strip()
    if not cleaned or len(cleaned) > _MEMORY_UPDATE_MAX_LEN or _CONTROL_CHAR_RE.search(cleaned):
        return None
    return cleaned


class PendingMemoryUpdate(StrictModel):
    pending_id: str
    operation: Literal['memory.update', 'memory.delete'] = 'memory.update'
    owner_user_id: str = Field(repr=False)
    device_id: str
    session_id: str
    memory_id: str
    category: str
    expected_memory_type: str
    expected_content: str = Field(repr=False)
    new_content: str | None = Field(default=None, repr=False)
    revision: int | None = None
    version: str | None = None
    created_at: float
    used: bool = False


class MemoryUpdateCoordinator:
    """PA-04 Memory UPDATE coordinator reusing Prompt 13 identity resolution and confirmation proofs.

    Consumes structured ParsedOperation/EntityBundle (no keyword/regex intent routing),
    enforces session-isolated pending confirmation, optimistic concurrency, consent fail-closed,
    and explicit readback verification.
    """

    def __init__(self, *, selection_store=None, confirmation_issuer=None,
                 ttl_seconds: float = 300.0, clock=None):
        import time
        from app.personal_assistant.memory_target_resolver import MemorySelectionStore
        from app.services.memory_confirmation import MemoryConfirmationIssuer
        self.selection_store = selection_store or MemorySelectionStore(ttl_seconds=ttl_seconds)
        self.confirmation_issuer = confirmation_issuer or MemoryConfirmationIssuer()
        self._ttl = ttl_seconds
        self._clock = clock or time.monotonic
        self._pending: dict[tuple[str, str, str], PendingMemoryUpdate] = {}
        self._pending_new_content: dict[tuple[str, str, str], str] = {}
        self._pending_disambiguation_op: dict[tuple[str, str, str], Literal['memory.update', 'memory.delete']] = {}

    def _key(self, owner_user_id: str, device_id: str, session_id: str) -> tuple[str, str, str]:
        return (owner_user_id, device_id, session_id)

    def _is_expired(self, pending: PendingMemoryUpdate) -> bool:
        return (self._clock() - pending.created_at) > self._ttl

    def get_pending(self, owner_user_id: str, device_id: str, session_id: str) -> PendingMemoryUpdate | None:
        key = self._key(owner_user_id, device_id, session_id)
        pending = self._pending.get(key)
        if pending is not None and (pending.used or self._is_expired(pending)):
            self._pending.pop(key, None)
            return None
        return pending

    async def prepare_update(
        self,
        *,
        owner_user_id: str,
        device_id: str,
        session_id: str,
        operation,
        fetch_records,
        consent_granted: bool | None = None,
        use_prior_context: bool = False,
    ) -> dict:
        from app.personal_assistant.memory_target_resolver import (
            MemoryTargetStatus, resolve_memory_identity,
        )
        if not owner_user_id or not session_id:
            return {'status': 'FORBIDDEN', 'message': 'Không có quyền cập nhật thông tin ghi nhớ.'}
        if consent_granted is not True:
            return {'status': 'CONSENT_REQUIRED', 'message': 'Cần sự đồng ý lưu trữ hợp lệ trước khi cập nhật trí nhớ.'}

        entities = getattr(operation, 'entities', None)
        raw_new_content = getattr(entities, 'content', None) if entities is not None else None
        target_query = getattr(entities, 'target_query', None) if entities is not None else None
        category = getattr(entities, 'category', None) if entities is not None else None

        # Modify pending update before confirmation (invalidates old pending)
        key = self._key(owner_user_id, device_id, session_id)
        existing = self.get_pending(owner_user_id, device_id, session_id)
        if existing is not None and not target_query and raw_new_content is not None:
            cleaned = _validate_memory_update_content(raw_new_content)
            if cleaned is None:
                return {'status': 'INVALID_CONTENT', 'message': 'Nội dung mới không hợp lệ hoặc vượt quá 120 ký tự.'}
            if cleaned == existing.expected_content:
                return {'status': 'NO_CHANGE', 'message': 'Nội dung mới giống với nội dung đang lưu, không cần cập nhật.'}
            existing.used = True
            revised = PendingMemoryUpdate(
                pending_id=str(uuid4()), owner_user_id=owner_user_id, device_id=device_id,
                session_id=session_id, memory_id=existing.memory_id, category=existing.category,
                expected_memory_type=existing.expected_memory_type,
                expected_content=existing.expected_content, new_content=cleaned,
                revision=existing.revision, version=existing.version, created_at=self._clock(),
            )
            self._pending[key] = revised
            return {
                'status': 'CONFIRM_REQUIRED',
                'pending_id': revised.pending_id,
                'memory_id': revised.memory_id,
                'before': revised.expected_content,
                'after': revised.new_content,
                'message': f'Cập nhật ghi nhớ ({revised.category}) từ "{revised.expected_content}" thành "{revised.new_content}". Bạn có đồng ý không?',
            }

        resolution = await resolve_memory_identity(
            owner_user_id=owner_user_id, device_id=device_id, session_id=session_id,
            fetch_records=fetch_records, target=target_query, category=category,
            consent_granted=consent_granted, purpose='management',
            selection_store=self.selection_store, use_prior_context=use_prior_context,
        )
        if resolution.status is MemoryTargetStatus.FORBIDDEN:
            return {'status': 'FORBIDDEN', 'message': 'Bạn không có quyền cập nhật thông tin ghi nhớ này.'}
        if resolution.status is MemoryTargetStatus.CONSENT_REQUIRED:
            return {'status': 'CONSENT_REQUIRED', 'message': 'Cần sự đồng ý lưu trữ hợp lệ trước khi cập nhật trí nhớ.'}
        if resolution.status is MemoryTargetStatus.UNAVAILABLE:
            return {'status': 'UNAVAILABLE', 'message': 'Hiện không thể truy vấn dữ liệu trí nhớ từ hệ thống.'}
        if resolution.status is MemoryTargetStatus.NOT_FOUND:
            return {'status': 'NOT_FOUND', 'message': 'Không tìm thấy bản ghi trí nhớ phù hợp. Không tự tạo bản ghi mới.'}
        if resolution.status in (MemoryTargetStatus.MISSING_INFO, MemoryTargetStatus.INVALID):
            return {'status': 'MISSING_INFO', 'message': 'Bạn muốn cập nhật thông tin ghi nhớ nào?'}
        if resolution.status in (MemoryTargetStatus.AMBIGUOUS, MemoryTargetStatus.CANDIDATES):
            self._pending_disambiguation_op[key] = 'memory.update'
            if raw_new_content is not None:
                cleaned = _validate_memory_update_content(raw_new_content)
                if cleaned is not None:
                    self._pending_new_content[key] = cleaned
            return {
                'status': 'DISAMBIGUATE',
                'candidates': [c.identity for c in resolution.candidates if c.identity is not None],
                'message': 'Có nhiều bản ghi trí nhớ phù hợp. Bạn muốn chọn mục số mấy?',
            }

        ident = resolution.identity
        if ident is None:
            return {'status': 'NOT_FOUND', 'message': 'Không tìm thấy bản ghi trí nhớ phù hợp.'}
        if raw_new_content is None:
            return {'status': 'MISSING_CONTENT', 'memory_id': ident.memory_id, 'message': 'Bạn muốn cập nhật nội dung mới thành gì?'}
        cleaned = _validate_memory_update_content(raw_new_content)
        if cleaned is None:
            return {'status': 'INVALID_CONTENT', 'message': 'Nội dung mới không hợp lệ hoặc vượt quá 120 ký tự.'}
        if cleaned == ident.content:
            return {'status': 'NO_CHANGE', 'memory_id': ident.memory_id,
                    'message': 'Nội dung mới giống với nội dung đang lưu, không cần cập nhật.'}
        expected_type = ident.memory_key or ident.category
        pending = PendingMemoryUpdate(
            pending_id=str(uuid4()), owner_user_id=owner_user_id, device_id=device_id,
            session_id=session_id, memory_id=ident.memory_id, category=ident.category,
            expected_memory_type=expected_type, expected_content=ident.content,
            new_content=cleaned, revision=ident.revision, version=ident.version,
            created_at=self._clock(),
        )
        self._pending[key] = pending
        return {
            'status': 'CONFIRM_REQUIRED',
            'pending_id': pending.pending_id,
            'memory_id': pending.memory_id,
            'before': pending.expected_content,
            'after': pending.new_content,
            'message': f'Cập nhật ghi nhớ ({pending.category}) từ "{pending.expected_content}" thành "{pending.new_content}". Bạn có đồng ý không?',
        }

    async def select_and_prepare(
        self,
        *,
        owner_user_id: str,
        device_id: str,
        session_id: str,
        index: int,
        fetch_records,
        new_content: str | None = None,
        consent_granted: bool | None = None,
    ) -> dict:
        from app.personal_assistant.memory_target_resolver import (
            MemoryTargetStatus, select_memory_candidate,
        )
        sel = await select_memory_candidate(
            owner_user_id=owner_user_id, device_id=device_id, session_id=session_id,
            index=index, selection_store=self.selection_store, fetch_records=fetch_records,
            consent_granted=consent_granted, purpose='management',
        )
        if sel.status is not MemoryTargetStatus.EXACT_MATCH or sel.identity is None:
            return {'status': sel.status.value, 'message': 'Không thể xác minh bản ghi trí nhớ đã chọn.'}
        key = self._key(owner_user_id, device_id, session_id)
        effective = new_content if new_content is not None else self._pending_new_content.pop(key, None)
        cleaned = _validate_memory_update_content(effective)
        if cleaned is None:
            return {'status': 'MISSING_CONTENT' if effective is None else 'INVALID_CONTENT',
                    'message': 'Bạn muốn cập nhật nội dung mới thành gì?' if effective is None else 'Nội dung mới không hợp lệ.'}
        ident = sel.identity
        if cleaned == ident.content:
            return {'status': 'NO_CHANGE', 'memory_id': ident.memory_id,
                    'message': 'Nội dung mới giống với nội dung đang lưu, không cần cập nhật.'}
        pending = PendingMemoryUpdate(
            pending_id=str(uuid4()), owner_user_id=owner_user_id, device_id=device_id,
            session_id=session_id, memory_id=ident.memory_id, category=ident.category,
            expected_memory_type=ident.memory_key or ident.category,
            expected_content=ident.content, new_content=cleaned,
            revision=ident.revision, version=ident.version, created_at=self._clock(),
        )
        self._pending[key] = pending
        return {
            'status': 'CONFIRM_REQUIRED',
            'pending_id': pending.pending_id,
            'memory_id': pending.memory_id,
            'before': pending.expected_content,
            'after': pending.new_content,
            'message': f'Cập nhật ghi nhớ ({pending.category}) từ "{pending.expected_content}" thành "{pending.new_content}". Bạn có đồng ý không?',
        }

    def cancel_pending(self, *, owner_user_id: str, device_id: str, session_id: str) -> dict:
        key = self._key(owner_user_id, device_id, session_id)
        pending = self._pending.pop(key, None)
        self._pending_new_content.pop(key, None)
        self._pending_disambiguation_op.pop(key, None)
        if pending is not None:
            pending.used = True
        return {'status': 'CANCELLED', 'message': 'Đã hủy yêu cầu thao tác trí nhớ. Không có dữ liệu nào bị thay đổi.'}

    def pending_disambiguation_op(self, owner_user_id: str, device_id: str, session_id: str) -> str | None:
        entry = self.selection_store.get(owner_user_id, device_id, session_id)
        if entry is None or not entry.candidates:
            self._pending_disambiguation_op.pop(self._key(owner_user_id, device_id, session_id), None)
            return None
        return self._pending_disambiguation_op.get(self._key(owner_user_id, device_id, session_id))

    async def confirm_update(
        self,
        *,
        owner_user_id: str,
        device_id: str,
        session_id: str,
        pending_id: str,
        execute_update,
        consent_granted: bool | None = None,
    ) -> dict:
        from app.services.memory_confirmation import MemoryConfirmationBinding
        if not owner_user_id or not session_id:
            return {'status': 'FORBIDDEN', 'message': 'Không có quyền xác nhận cập nhật trí nhớ.'}
        if consent_granted is not True:
            return {'status': 'CONSENT_REQUIRED', 'message': 'Quyền đồng ý lưu trữ không còn hợp lệ.'}
        key = self._key(owner_user_id, device_id, session_id)
        pending = self._pending.get(key)
        if pending is None or pending.pending_id != pending_id:
            return {'status': 'NOT_FOUND', 'message': 'Không tìm thấy yêu cầu cập nhật đang chờ xác nhận.'}
        if pending.operation != 'memory.update' or pending.new_content is None:
            return {'status': 'CONFLICT', 'message': 'Loại xác nhận không khớp với thao tác cập nhật trí nhớ.'}
        if pending.used:
            return {'status': 'CONFLICT', 'message': 'Yêu cầu cập nhật này đã được thực thi hoặc đã bị hủy.'}
        if self._is_expired(pending):
            self._pending.pop(key, None)
            pending.used = True
            return {'status': 'EXPIRED', 'message': 'Yêu cầu cập nhật trí nhớ đã hết hạn. Bạn hãy thực hiện lại.'}
        # Consume synchronously before async write to block replay/double-confirm
        pending.used = True
        self._pending.pop(key, None)
        new_type = _memory_type_for_update(pending.expected_memory_type, pending.new_content)
        binding = MemoryConfirmationBinding(
            operation='memory.update',
            ownerId=owner_user_id,
            deviceId=device_id,
            memoryId=pending.memory_id,
            expectedType=pending.expected_memory_type,
            expectedContent=pending.expected_content,
            newType=new_type,
            newContent=pending.new_content,
        )
        proof = self.confirmation_issuer.issue(binding)
        reply = await execute_update({
            'memory_id': pending.memory_id,
            'expected_memory_type': pending.expected_memory_type,
            'expected_content': pending.expected_content,
            'content': pending.new_content,
            'confirmation_proof': proof,
        })
        if reply.status == 'CONFLICT':
            return {'status': 'CONFLICT', 'message': 'Bản ghi trí nhớ đã thay đổi hoặc trùng lặp trong lúc chờ xác nhận.'}
        if reply.status == 'NOT_FOUND':
            return {'status': 'NOT_FOUND', 'message': 'Bản ghi trí nhớ không còn tồn tại hoặc đã bị thu hồi quyền.'}
        if reply.status == 'FORBIDDEN':
            return {'status': 'FORBIDDEN', 'message': 'Không có quyền cập nhật bản ghi trí nhớ này.'}
        if reply.status != 'SUCCESS' or not getattr(reply, 'backend_confirmed', False):
            unverified = bool((getattr(reply, 'data', None) or {}).get('write_attempted'))
            return {
                'status': 'UNVERIFIED' if unverified else 'UNAVAILABLE',
                'message': ('Đã gửi yêu cầu cập nhật nhưng chưa xác minh được dữ liệu đọc lại. Tôi sẽ không tự gửi lại.'
                            if unverified else 'Chưa cập nhật được trí nhớ do lỗi hệ thống.'),
            }
        return {
            'status': 'SUCCESS',
            'memory_id': pending.memory_id,
            'content': pending.new_content,
            'message': f'Đã cập nhật ghi nhớ thành "{pending.new_content}".',
        }

    async def prepare_delete(
        self,
        *,
        owner_user_id: str,
        device_id: str,
        session_id: str,
        operation,
        fetch_records,
        consent_granted: bool | None = None,
        use_prior_context: bool = False,
    ) -> dict:
        from app.personal_assistant.memory_target_resolver import (
            MemoryTargetStatus, resolve_memory_identity,
        )
        if not owner_user_id or not session_id:
            return {'status': 'FORBIDDEN', 'message': 'Không có quyền xóa thông tin ghi nhớ.'}

        entities = getattr(operation, 'entities', None)
        target_query = getattr(entities, 'target_query', None) or (getattr(entities, 'content', None) if entities is not None else None)
        category = getattr(entities, 'category', None) if entities is not None else None

        resolution = await resolve_memory_identity(
            owner_user_id=owner_user_id, device_id=device_id, session_id=session_id,
            fetch_records=fetch_records, target=target_query, category=category,
            consent_granted=consent_granted, purpose='delete',
            selection_store=self.selection_store, use_prior_context=use_prior_context,
        )
        if resolution.status is MemoryTargetStatus.FORBIDDEN:
            return {'status': 'FORBIDDEN', 'message': 'Bạn không có quyền xóa thông tin ghi nhớ này.'}
        if resolution.status is MemoryTargetStatus.UNAVAILABLE:
            return {'status': 'UNAVAILABLE', 'message': 'Hiện không thể truy vấn dữ liệu trí nhớ từ hệ thống.'}
        if resolution.status is MemoryTargetStatus.NOT_FOUND:
            return {'status': 'NOT_FOUND', 'message': 'Không tìm thấy bản ghi trí nhớ phù hợp để xóa.'}
        if resolution.status in (MemoryTargetStatus.MISSING_INFO, MemoryTargetStatus.INVALID):
            return {'status': 'MISSING_INFO', 'message': 'Bạn muốn xóa thông tin ghi nhớ nào?'}
        key = self._key(owner_user_id, device_id, session_id)
        if resolution.status in (MemoryTargetStatus.AMBIGUOUS, MemoryTargetStatus.CANDIDATES):
            self._pending_disambiguation_op[key] = 'memory.delete'
            return {
                'status': 'DISAMBIGUATE',
                'candidates': [c.identity for c in resolution.candidates if c.identity is not None],
                'message': 'Có nhiều bản ghi trí nhớ phù hợp. Bạn muốn xóa mục số mấy?',
            }
        ident = resolution.identity
        if ident is None:
            return {'status': 'NOT_FOUND', 'message': 'Không tìm thấy bản ghi trí nhớ phù hợp để xóa.'}
        # Invalidate any prior pending mutation in this session before preparing delete
        prev = self._pending.get(key)
        if prev is not None:
            prev.used = True
        pending = PendingMemoryUpdate(
            pending_id=str(uuid4()), operation='memory.delete',
            owner_user_id=owner_user_id, device_id=device_id, session_id=session_id,
            memory_id=ident.memory_id, category=ident.category,
            expected_memory_type=ident.memory_key or ident.category,
            expected_content=ident.content, new_content=None,
            revision=ident.revision, version=ident.version, created_at=self._clock(),
        )
        self._pending[key] = pending
        self._pending_disambiguation_op.pop(key, None)
        return {
            'status': 'CONFIRM_REQUIRED',
            'operation': 'memory.delete',
            'pending_id': pending.pending_id,
            'memory_id': pending.memory_id,
            'content': pending.expected_content,
            'message': f'Xóa ghi nhớ ({pending.category}): "{pending.expected_content}". Bạn có đồng ý xóa không?',
        }

    async def select_and_prepare_delete(
        self,
        *,
        owner_user_id: str,
        device_id: str,
        session_id: str,
        index: int,
        fetch_records,
        consent_granted: bool | None = None,
    ) -> dict:
        from app.personal_assistant.memory_target_resolver import (
            MemoryTargetStatus, select_memory_candidate,
        )
        sel = await select_memory_candidate(
            owner_user_id=owner_user_id, device_id=device_id, session_id=session_id,
            index=index, selection_store=self.selection_store, fetch_records=fetch_records,
            consent_granted=consent_granted, purpose='delete',
        )
        if sel.status is not MemoryTargetStatus.EXACT_MATCH or sel.identity is None:
            return {'status': sel.status.value, 'message': 'Không thể xác minh bản ghi trí nhớ đã chọn để xóa.'}
        key = self._key(owner_user_id, device_id, session_id)
        prev = self._pending.get(key)
        if prev is not None:
            prev.used = True
        ident = sel.identity
        pending = PendingMemoryUpdate(
            pending_id=str(uuid4()), operation='memory.delete',
            owner_user_id=owner_user_id, device_id=device_id, session_id=session_id,
            memory_id=ident.memory_id, category=ident.category,
            expected_memory_type=ident.memory_key or ident.category,
            expected_content=ident.content, new_content=None,
            revision=ident.revision, version=ident.version, created_at=self._clock(),
        )
        self._pending[key] = pending
        self._pending_disambiguation_op.pop(key, None)
        return {
            'status': 'CONFIRM_REQUIRED',
            'operation': 'memory.delete',
            'pending_id': pending.pending_id,
            'memory_id': pending.memory_id,
            'content': pending.expected_content,
            'message': f'Xóa ghi nhớ ({pending.category}): "{pending.expected_content}". Bạn có đồng ý xóa không?',
        }

    async def confirm_delete(
        self,
        *,
        owner_user_id: str,
        device_id: str,
        session_id: str,
        pending_id: str,
        execute_delete,
        on_deleted=None,
    ) -> dict:
        from app.services.memory_confirmation import MemoryConfirmationBinding
        if not owner_user_id or not session_id:
            return {'status': 'FORBIDDEN', 'message': 'Không có quyền xác nhận xóa trí nhớ.'}
        key = self._key(owner_user_id, device_id, session_id)
        pending = self._pending.get(key)
        if pending is None or pending.pending_id != pending_id:
            return {'status': 'NOT_FOUND', 'message': 'Không tìm thấy yêu cầu xóa trí nhớ đang chờ xác nhận.'}
        if pending.operation != 'memory.delete':
            return {'status': 'CONFLICT', 'message': 'Loại xác nhận không khớp với thao tác xóa trí nhớ.'}
        if pending.used:
            return {'status': 'CONFLICT', 'message': 'Yêu cầu xóa này đã được thực thi hoặc đã bị hủy.'}
        if self._is_expired(pending):
            self._pending.pop(key, None)
            pending.used = True
            return {'status': 'EXPIRED', 'message': 'Yêu cầu xóa trí nhớ đã hết hạn. Bạn hãy thực hiện lại.'}
        # Consume synchronously before async write to block replay/double-confirm
        pending.used = True
        self._pending.pop(key, None)
        binding = MemoryConfirmationBinding(
            operation='memory.delete',
            ownerId=owner_user_id,
            deviceId=device_id,
            memoryId=pending.memory_id,
            expectedType=pending.expected_memory_type,
            expectedContent=pending.expected_content,
        )
        proof = self.confirmation_issuer.issue(binding)
        reply = await execute_delete({
            'memory_id': pending.memory_id,
            'expected_memory_type': pending.expected_memory_type,
            'expected_content': pending.expected_content,
            'confirmation_proof': proof,
        })
        if reply.status == 'CONFLICT':
            return {'status': 'CONFLICT', 'message': 'Bản ghi trí nhớ đã thay đổi trong lúc chờ xác nhận xóa.'}
        if reply.status == 'NOT_FOUND':
            return {'status': 'NOT_FOUND', 'message': 'Bản ghi trí nhớ không còn tồn tại hoặc đã bị xóa trước đó.'}
        if reply.status == 'FORBIDDEN':
            return {'status': 'FORBIDDEN', 'message': 'Không có quyền xóa bản ghi trí nhớ này.'}
        if reply.status != 'SUCCESS' or not getattr(reply, 'backend_confirmed', False):
            unverified = bool((getattr(reply, 'data', None) or {}).get('write_attempted'))
            return {
                'status': 'UNVERIFIED' if unverified else 'UNAVAILABLE',
                'message': ('Đã gửi yêu cầu xóa nhưng chưa xác minh được trạng thái đã xóa. Tôi sẽ không tự gửi lại.'
                            if unverified else 'Chưa xóa được trí nhớ do lỗi hệ thống.'),
            }
        # Invalidate deleted memory from selection store & optional session context cache
        self.selection_store.invalidate_memory(owner_user_id, device_id, session_id, pending.memory_id)
        if callable(on_deleted):
            on_deleted(pending.memory_id)
        return {
            'status': 'SUCCESS',
            'memory_id': pending.memory_id,
            'message': f'Đã xóa ghi nhớ "{pending.expected_content}".',
        }


MemoryMutationCoordinator = MemoryUpdateCoordinator


