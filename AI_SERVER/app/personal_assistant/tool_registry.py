"""Allowlisted proposed contracts; no PA HTTP bindings exist yet."""
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel

from app.personal_assistant import tool_contracts as c
from app.personal_assistant.schema import Feature
from app.personal_assistant.execution_contracts import AvailabilityStatus
from app.personal_assistant.memory_contracts import MemoryQueryArgs, MemoryQueryOutput


@dataclass(frozen=True)
class ToolSpec:
    tool_id: str
    pa_codes: tuple[Feature, ...]
    action: str
    purpose: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    access: Literal['READ', 'WRITE', 'PROPOSAL']
    preconditions: tuple[str, ...] = ()
    validation_rules: tuple[str, ...] = ()
    status: AvailabilityStatus = 'NOT_IMPLEMENTED'

    @property
    def confirmation_required(self):
        return self.access != 'READ'

    def contract(self):
        value = dict(tool_id=self.tool_id, pa_codes=list(self.pa_codes), action=self.action,
                    purpose=self.purpose, access=self.access, status=self.status,
                    confirmation_required=self.confirmation_required,
                    preconditions=list(self.preconditions),
                    validation_rules=list(self.validation_rules),
                    required_fields=[name for name, field in self.input_model.model_fields.items()
                                     if field.is_required()],
                    input_schema=self.input_model.model_json_schema(),
                    output_schema=self.output_model.model_json_schema())
        if self.tool_id.startswith('memory.'):
            value['security_context'] = dict(ownership='authenticated_user_session_correlation',
                consent='trusted_memory_authorizations_and_backend_record_consent',
                confirmation='exact_call_key_and_proposal_revision',
                revision='verified_record_or_topic_snapshot_for_update_delete',
                idempotency='stable_context_call_key_for_writes_reused_on_retry',
                backend_requirements=dict(authenticated_ack=True, idempotency_verified=self.access == 'WRITE',
                    revision_verified=self.tool_id in ('memory.update', 'memory.delete')),
                backend_required=self.access != 'PROPOSAL',
                execution_allowed=self.access != 'PROPOSAL')
            if self.tool_id == 'memory.create':
                value['security_context']['backend_requirements']['initial_authenticated_voice_create_only'] = (
                    'A single confirmed dispatch may proceed without Backend idempotency; retries require verification.')
        return value


_RULES = {
    c.EventCreateArgs: ('Ngày/giờ bắt đầu và giờ kết thúc hoặc thời lượng là bắt buộc.',),
    c.ConflictCheckArgs: ('Cần khoảng thời gian; chỉ Backend trả dữ liệu xung đột thật.',),
    c.ReminderCreateArgs: ('Nội dung + thời điểm, hoặc tham chiếu thao tác + offset.',
                         'Tham chiếu thao tác chưa phải ID bản ghi; cần kết quả tạo thành công.'),
    c.PlanCreateArgs: ('Ngày kết thúc không trước ngày bắt đầu; chỉ học tập/cá nhân.',),
    c.TaskCreateArgs: ('Mọi công việc mới bắt buộc có deadline.',),
    c.UpdateArgs: ('Ít nhất một thay đổi tường minh; không áp dụng default như thay đổi.',),
    c.ReminderUpdateArgs: ('Ít nhất một thay đổi tường minh.',),
    c.TaskUpdateArgs: ('Ít nhất một thay đổi tường minh; Backend quyết định trạng thái hợp lệ.',),
    c.PlanUpdateArgs: ('Ít nhất một thay đổi; đổi ngày kết thúc giữ nguyên lịch hiện tại.',
                       'Chỉ phân bổ lại sau yêu cầu và xác nhận riêng.'),
    c.ProgressArgs: ('Mỗi buổi chỉ completed/not_completed; không nhận phần trăm thủ công.',),
}
_SUBJECTS = {'event': 'lịch cá nhân', 'reminder': 'nhắc nhở', 'memory': 'trí nhớ đã được đồng ý lưu',
             'plan': 'kế hoạch cá nhân/học tập', 'task': 'công việc', 'schedule': 'lịch trình',
             'report': 'báo cáo từ dữ liệu thật', 'deadline': 'cảnh báo thời hạn'}
_VERBS = {'create': 'Đề nghị tạo', 'query': 'Truy vấn', 'update': 'Đề nghị cập nhật',
          'cancel': 'Đề nghị hủy', 'delete': 'Đề nghị xóa', 'acknowledge': 'Xác nhận đã nhận',
          'check_conflict': 'Kiểm tra chồng lấn', 'configure': 'Đề nghị cấu hình',
          'set_status': 'Đề nghị đổi trạng thái', 'update_priority': 'Đề nghị đổi mức ưu tiên',
          'update_progress': 'Đề nghị cập nhật kết quả buổi', 'unfinished_query': 'Truy vấn mục chưa hoàn thành của',
          'progress_query': 'Truy vấn tiến độ của', 'priority_query': 'Truy vấn mức ưu tiên của',
          'generate': 'Tổng hợp'}


def _spec(tool_id, pa, model, *, read=False, output=None, prerequisites=(), status='NOT_IMPLEMENTED'):
    subject, action = tool_id.split('.', 1)
    return ToolSpec(tool_id, (pa,) if isinstance(pa, str) else pa,
                    action, _VERBS[action] + ' ' + _SUBJECTS[subject], model,
                    output or (c.QueryOutput if read else c.RecordOutput),
                    'READ' if read else 'WRITE', prerequisites, _RULES.get(model, ()), status)


_specs = [
    ToolSpec('memory.propose', ('PA-04',), 'propose', 'Đề xuất ghi nhớ, chờ đồng ý; không thực thi',
             c.MemoryProposalArgs, c.MemoryProposalOutput, 'PROPOSAL'),
    _spec('event.create', 'PA-01', c.EventCreateArgs,
          status='AVAILABLE',
          prerequisites=('conflict_checked', 'conflict_decision_if_needed', 'never_overwrite')),
    _spec('event.query', 'PA-01', c.QueryArgs, read=True, status='AVAILABLE'),
    _spec('event.update', 'PA-01', c.UpdateArgs,
          status='AVAILABLE',
          prerequisites=('target_resolved', 'conflict_checked', 'conflict_decision_if_needed', 'never_overwrite')),
    _spec('event.cancel', 'PA-01', c.TargetArgs, prerequisites=('target_resolved',)),
    _spec('event.delete', 'PA-01', c.TargetArgs, prerequisites=('target_resolved',), status='AVAILABLE'),
    _spec('event.check_conflict', 'PA-14', c.ConflictCheckArgs, read=True, output=c.ConflictOutput, status='AVAILABLE'),
    _spec('reminder.create', 'PA-02', c.ReminderCreateArgs),
    _spec('reminder.query', 'PA-02', c.QueryArgs, read=True),
    _spec('reminder.update', 'PA-02', c.ReminderUpdateArgs, status='AVAILABLE', prerequisites=('target_resolved',)),
    _spec('reminder.cancel', 'PA-02', c.ReminderTargetArgs, status='AVAILABLE', prerequisites=('target_resolved',)),
    _spec('reminder.delete', 'PA-02', c.ReminderTargetArgs, status='AVAILABLE', prerequisites=('target_resolved',)),
    _spec('reminder.acknowledge', 'PA-02', c.TargetArgs, prerequisites=('target_resolved',)),
    _spec('memory.create', 'PA-04', c.MemoryCreateArgs,
          output=c.MemoryCreateOutput, status='AVAILABLE',
          prerequisites=('sensitive_data_checked', 'memory_consent', 'content_read_back')),
    _spec('memory.query', 'PA-04', MemoryQueryArgs, read=True, output=MemoryQueryOutput,
          status='AVAILABLE'),
    _spec('memory.update', 'PA-04', c.MemoryUpdateArgs,
          output=c.MemoryMutationOutput, status='AVAILABLE',
          prerequisites=('target_resolved', 'sensitive_data_checked', 'memory_consent', 'content_read_back')),
    _spec('memory.delete', 'PA-04', c.MemoryDeleteArgs, output=c.MemoryMutationOutput, status='AVAILABLE',
          prerequisites=('target_resolved', 'content_read_back')),
    _spec('plan.create', 'PA-06', c.PlanCreateArgs,
          prerequisites=('conflict_checked', 'conflict_decision_if_needed', 'content_read_back')),
    _spec('plan.query', 'PA-06', c.QueryArgs, read=True),
    _spec('plan.update', 'PA-06', c.PlanUpdateArgs, prerequisites=('target_resolved', 'preserve_existing_schedule')),
    _spec('plan.cancel', 'PA-06', c.TargetArgs, prerequisites=('target_resolved', 'cascade_cancellation_confirmed')),
    _spec('task.create', 'PA-10', c.TaskCreateArgs, status='AVAILABLE'),
    _spec('task.query', 'PA-10', c.TaskQueryArgs, read=True, output=c.TaskReadOutput, status='AVAILABLE'),
    _spec('task.update', 'PA-10', c.TaskUpdateArgs, prerequisites=('target_resolved',), status='AVAILABLE'),
    _spec('task.cancel', ('PA-10', 'PA-15'), c.TargetArgs, prerequisites=('target_resolved',)),
    _spec('task.delete', 'PA-10', c.TargetArgs, prerequisites=('target_resolved',)),
    _spec('task.set_status', ('PA-10', 'PA-15'), c.StatusArgs,
          prerequisites=('target_resolved', 'explicit_user_status')),
    _spec('task.update_priority', 'PA-11', c.PriorityArgs, prerequisites=('target_resolved',)),
    _spec('task.priority_query', 'PA-11', c.QueryArgs, read=True),
    _spec('task.update_progress', 'PA-12', c.ProgressArgs,
          prerequisites=('target_resolved', 'explicit_user_status', 'derive_plan_progress_in_backend')),
    _spec('task.progress_query', 'PA-12', c.QueryArgs, read=True),
    _spec('task.unfinished_query', 'PA-15', c.QueryArgs, read=True, output=c.TaskQueryOutput, status='AVAILABLE'),
    _spec('schedule.query', 'PA-08', c.QueryArgs, read=True, status='AVAILABLE'),
    _spec('report.generate', 'PA-18', c.QueryArgs, read=True, output=c.ReportOutput, status='AVAILABLE'),
    _spec('deadline.query', 'PA-22', c.QueryArgs, read=True, output=c.TaskQueryOutput, status='AVAILABLE'),
    _spec('deadline.acknowledge', 'PA-22', c.TargetArgs, prerequisites=('target_resolved',)),
    _spec('deadline.configure', 'PA-22', c.DeadlineConfigureArgs, prerequisites=('target_resolved',), status='AVAILABLE'),
]
TOOLS = MappingProxyType({spec.tool_id: spec for spec in _specs})
CAPABILITIES = MappingProxyType({
    'PA-05': ('DISABLED', 'Read-only AI_SERVER personalization; not a Backend tool; PA-04 integration unavailable'),
    'PA-09': ('DISABLED', 'AI_SERVER understanding capability, not a Backend tool'),
    'PA-23': ('DISABLED', 'AI_SERVER workflow capability, not a Backend tool; Backend APIs unavailable'),
})


def get_tool(tool_id):
    return TOOLS.get(tool_id)


# Native names are aliases of existing operations, never arbitrary API names.
# Publication requires an explicit per-session capability allowlist.
_NATIVE = {
    'schedule_query': ('schedule.query', 'PA-08', 'query', ('target_query',)),
    'memory_query': ('memory.query', 'PA-04', 'query', ('target_query', 'category')),
    'task_query': ('task.query', 'PA-10', 'query', ('target_query', 'status', 'priority')),
    'task_progress_query': ('task.query', 'PA-12', 'query', ('target_query',)),
    'task_unfinished_query': ('task.unfinished_query', 'PA-15', 'query', ('target_query',)),
    'reminder_query': ('reminder.query', 'PA-02', 'query', ('target_query',)),
    'planning_query': ('plan.query', 'PA-06', 'query', ('target_query',)),
    'plan_create_proposal': ('plan.create','PA-06','create',('title','goal','target_query','start','end','deadline','session_count','sessions_per_week','duration_minutes','preferred_period')),
    'plan_update_proposal': ('plan.update','PA-06','update',('target_query','title','content','start','end','deadline','session_count','duration_minutes','preferred_period','reschedule_requested')),
    'plan_delete_proposal': ('plan.cancel','PA-06','cancel',('target_query',)),
    'reporting_query': ('report.generate', 'PA-18', 'query', ()),
    'memory_create_proposal': ('memory.create', 'PA-04', 'propose', ('content', 'category')),
    'memory_update_proposal': ('memory.update', 'PA-04', 'update', ('target_query', 'content', 'category')),
    'memory_delete_proposal': ('memory.delete', 'PA-04', 'delete', ('target_query', 'category')),
    'event_create_proposal': ('event.create', 'PA-01', 'create', ('title', 'start', 'end')),
    'event_update_proposal': ('event.update', 'PA-01', 'update', ('target_query',)),
    'event_delete_proposal': ('event.delete', 'PA-01', 'delete', ('target_query',)),
    'task_create_proposal': ('task.create', 'PA-10', 'create', ('title', 'priority')),
    'task_update_proposal': ('task.update', 'PA-10', 'update', ('target_query', 'content', 'status', 'priority')),
    'reminder_update_proposal': ('reminder.update', 'PA-02', 'update', ('target_query', 'reminder_offset_minutes')),
}


_NATIVE_CONVERSATION = {
    'conversation_reply': 'Answer ordinary conversation or general knowledge without Backend access. For stored personal data or business actions use the relevant business tool instead. Do not claim a business action was performed.',
    'clarification_request': 'Ask a focused clarification when the domain or requested action is genuinely unclear. For a known business action use its proposal tool even with incomplete fields so the Server workflow retains the draft and collects missing details. This includes Calendar and multi-session Planning. No Backend authority.',
    'unsupported_request': 'Explain briefly when the requested capability is unavailable. Do not claim execution or access to unavailable data.',
}


def native_conversation_result(call, *, enabled=False):
    """Terminal dialogue choices inside the shared Registry, without execution rights."""
    if call.name not in _NATIVE_CONVERSATION:
        return None
    if not enabled:
        raise ValueError('Conversation tool not enabled')
    import json
    from pydantic import BaseModel, ConfigDict, Field
    class Reply(BaseModel):
        model_config = ConfigDict(extra='forbid', strict=True)
        text: str = Field(min_length=1, max_length=2400)
    reply = Reply.model_validate(json.loads(call.arguments)).text
    if not reply.strip():
        raise ValueError('Empty conversation response')
    return {'status': call.name, 'reply': reply, 'terminal': True, 'mutated': False}


def native_pending_context(snapshot):
    """Public workflow facts only; binding/proof stays exclusively on the Server."""
    public={k:snapshot[k] for k in ('domain','operation','state','missing','conflict') if k in snapshot}
    public['fields']={k:v for k,v in snapshot.get('fields',{}).items() if k in (
        'title','date','starts_at','ends_at','timezone','recurrence_rule','content','deadline','priority','offset',
        'goal','session_count','duration_minutes','start','end','required_period')}
    return public


def native_tool_definitions(allowed_tools, *, proposals=False, controls=False, pending=None):
    """Expose only caller-verified workflow capabilities; no authority in JSON."""
    from app.personal_assistant.schema import Entities, MemoryUnderstanding
    entity_schema = Entities.model_json_schema()
    properties = entity_schema['properties']
    tools = []
    for name, (tool_id, feature, action, fields) in _NATIVE.items():
        if tool_id not in allowed_tools or (action != 'query' and not proposals):
            continue
        # The original transcript already belongs to the request. Do not ask
        # the model to regenerate it as an argument or make it authoritative.
        args = {'query': dict(c.QueryArgs.model_json_schema()['properties']['query'])}
        for field in fields:
            schema = properties[field]
            if 'anyOf' in schema:
                schema = next(v for v in schema['anyOf'] if v.get('type') != 'null')
            if '$ref' in schema:
                schema = entity_schema['$defs'][schema['$ref'].rsplit('/', 1)[-1]]
            args[field] = {k: v for k, v in schema.items() if k not in ('default', 'title')}
        if name == 'memory_query':
            # Scope belongs to the existing reader. An omitted scope is a
            # general recall; omitted fields request content, never IDs.
            args['category'] = {'type': 'string', 'enum': [
                'all', 'personal_information', 'addressing', 'preference', 'habit']}
            args['query_fields'] = dict(MemoryUnderstanding.model_json_schema()['properties']['query_fields'])
            args['query_fields'].update(minItems=1, uniqueItems=True)
        elif name.startswith('memory_') and 'category' in args:
            args['category'] = {'type': 'string', 'enum': [
                'personal_information', 'addressing', 'preference', 'habit']}
        args['period_text'] = {'type': 'string', 'maxLength': 300,
                              'description': 'Exact date/period words from the request; omit if absent.'}
        if controls and name == 'event_create_proposal':
            # Reuse the proven sparse create_9 contract. The workflow owns time normalization.
            args.pop('start', None)
            args.pop('end', None)
        description = get_tool(tool_id).purpose
        required = []
        if name=='planning_query':
            args['attribute']={'type':'string','enum':['summary','sessions','next_session','unfinished','completed','progress','deadline','overdue']}
            args['status']={'type':'string','enum':['active','completed','cancelled']}
            description += '. Read saved plans, their verified sessions, progress and deadline. Use attribute for the requested information. No mutation.'
        if name in ('planning_query','plan_update_proposal','plan_delete_proposal'):
            args['reference_text']={'type':'string','maxLength':255,
                'description':'Quote a reference to a plan verified in the previous read; omit target_query when using this. Server re-reads the bound owner and identity. Omit if uncertain.'}
        if name in ('plan_create_proposal', 'plan_update_proposal'):
            # Native arguments carry evidence, not the internal normalized Temporal.
            # Reuse the existing Calendar/Planning normalization after grounding.
            for field in ('start', 'end', 'deadline'):
                args[field] = {'type': 'string', 'minLength': 1, 'maxLength': 300,
                    'description': 'Quote only the user date words for this boundary; Server computes the date. Omit if unknown.'}
            if 'goal' in args:
                args['goal']['description'] = 'Quote the requested activity or objective. Omit when only supplementing an existing draft.'
            if 'sessions_per_week' in args:
                args['sessions_per_week']['description'] = 'Only an explicitly stated number of sessions EACH WEEK. Omit when only a total session count was stated.'
        if name=='plan_create_proposal':
            from app.personal_assistant.planning_semantic import _PlanningDetails
            details=_PlanningDetails.model_json_schema()
            # Native selection needs user facts, not the allocator's full
            # schedule model. Keep legacy internal evidence support in the
            # adapter, but do not ask the model to construct scheduling windows.
            args['planning'] = {'type': 'object', 'properties': {
                'planning_type': {'type': 'string', 'enum': list(details['properties']['planning_type']['enum'])},
                'required_period': {'type': 'string', 'enum': ['MORNING', 'NOON', 'AFTERNOON', 'EVENING'],
                    'description': 'Only for an explicit restriction to morning/noon/afternoon/evening. Not a date range.'},
                'required_period_evidence': {'type': 'string', 'maxLength': 150,
                    'description': 'Quote the complete user restriction, including only/must/negation.'}},
                'required': ['planning_type'], 'additionalProperties': False}
            description += '. Build a multi-session plan with the existing scheduling engine, not a single or recurring Calendar event. Only include facts supplied by the user; omit unknown fields so the Server collects them. start/end/deadline contain original raw date words, never invented dates. session_count is total; sessions_per_week is frequency. planning describes quoted scheduling constraints; no IDs.'
        if name in ('plan_update_proposal','plan_delete_proposal'):
            args['scope_text']={'type':'string','maxLength':255,'description':'Quote affected scope: one session, outstanding work or entire plan. Omit if unclear.'}
            args['session_number']={'type':'integer','minimum':1,'maximum':365}
            args['session_evidence']={'type':'string','maxLength':255,'description':'Exact user words identifying the numbered session.'}
            if name=='plan_delete_proposal':
                args['cancel_scope']={'type':'string','enum':['remaining','session'],
                    'description':'remaining cancels only outstanding work and preserves completed history; session cancels one verified numbered session. Must include quoted scope_text. Omit if scope is unclear.'}
            description += '. Resolve the owned saved plan, prepare before/after proposal only. Preserve completed work and all unchanged fields. Use scope_text for one session vs remaining plan; never guess scope.'
        if name in ('event_update_proposal','event_delete_proposal'):
            from app.personal_assistant.schema import UpdateSelector, UpdateChanges
            args = {'target_selector': UpdateSelector.model_json_schema(),
                    'reference_text': {'type':'string','maxLength':255,
                        'description':'Exact reference to an event verified in the previous conversation; omit otherwise.'}}
            required = ['target_selector']
            description += '. Quote original user words in each field. target_selector identifies the EXISTING event (old title/date/time), never the new values. No IDs or execution authority.'
            if name == 'event_update_proposal':
                args['changes'] = UpdateChanges.model_json_schema()
                required.append('changes')
                description += ' changes contains only requested NEW values; scope_text specifies one occurrence or the whole series. Omit unchanged fields. Server resolves time and asks for missing data.'
            else:
                args.update(occurrence_scope={'type':'string','enum':['single','series']},
                            scope_text={'type':'string','maxLength':255,'description':'Exact user words specifying occurrence scope. Omit scope when unclear; Server asks.'})
        if name == 'task_progress_query':
            # Without a task selector the shared PA-12 handler lists plans;
            # that is not a valid answer about a particular task's progress.
            description = 'Đọc tiến độ của một công việc; dùng tên hoặc tham chiếu nguyên văn của người dùng.'
            required = ['target_query']
        if name == 'memory_create_proposal':
            required = ['content']
        if name == 'memory_update_proposal':
            # Require the replacement/addition value as user-grounded evidence.
            required = ['target_query', 'content']
            description += '. Update only personal information, addressing, or habits. Preferences do not support UPDATE; delete the exact preference and create a separate new one.'
        if name == 'memory_delete_proposal':
            # Delete always starts from a descriptive target; IDs remain server-owned.
            required = ['target_query']
            description += '. For a preference the user no longer likes, propose DELETE of that exact preference; do not update it or infer a replacement. Keep the existing target-resolution and confirmation flow.'
        if action != 'query':
            description += '. Prepare a proposal only. Server asks for consent/confirmation before writing.'
        tools.append({'type': 'function', 'function': {'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': args, 'required': required,
                           'additionalProperties': False}}})
    if controls:
        for name, description in _NATIVE_CONVERSATION.items():
            tools.append({'type': 'function', 'function': {'name': name, 'description': description,
                'parameters': {'type': 'object', 'properties': {'text': {
                    'type': 'string', 'minLength': 1, 'maxLength': 2400}},
                    'required': ['text'], 'additionalProperties': False}}})
        if pending:
            import json
            public = native_pending_context(pending)
            tools.append({'type':'function','function':{'name':'pending_response',
                'description':('Interpret the current user reply to this Server pending proposal: '+
                    json.dumps(public,ensure_ascii=False)+'. confirm=authorize now, reject=decline, cancel=withdraw, '
                    'correct=edit draft, supplement=fill missing fields, explain=read proposal, clarify=uncertain. '
                    'confirm_conflict requires explicit acceptance of overlap. Questions, quoted or conditional consent are never confirm. '
                    'Quote the shortest complete user evidence; do not omit negation. This tool grants no write authority.'),
                'parameters':{'type':'object','properties':{
                    'kind':{'type':'string','enum':['confirm','confirm_conflict','reject','cancel','correct','supplement','explain','clarify']},
                    'evidence':{'type':'string','minLength':1,'maxLength':500},
                    'title':{'type':'string','maxLength':255},'period_text':{'type':'string','maxLength':500}},
                    'required':['kind'],'additionalProperties':False}}})
            if pending.get('domain')=='planning':
                proposal=next((t for t in tools if t['function']['name']=='plan_create_proposal'),None)
                if proposal:
                    tools[-1]['function']['parameters']['properties']['planning_arguments']={
                        **proposal['function']['parameters'],
                        'description':'Only newly supplied Planning fields, grounded in this user reply. Server retains the existing draft and revises it; no execution authority.'}
    return tuple(tools)


def native_pending_turn(call, request, snapshot):
    """Validate native disposition, without accepting IDs or execution authority."""
    import json
    from typing import Literal
    from pydantic import BaseModel, ConfigDict, Field
    from app.personal_assistant.dialogue import RecoveryTurn
    from app.personal_assistant.understanding import quoted_span
    from app.personal_assistant.confirmation import has_explicit_question_or_conditional_form
    from app.personal_assistant.semantic_roles import evidence_is_quoted
    from app.personal_assistant.confirmation import classify_confirmation, ConfirmationKind
    from app.personal_assistant.schema import Temporal
    class Arguments(BaseModel):
        model_config=ConfigDict(extra='forbid',strict=True)
        kind:Literal['confirm','confirm_conflict','reject','cancel','correct','supplement','explain','clarify']
        evidence:str|None=Field(default=None,min_length=1,max_length=500)
        title:str|None=Field(default=None,max_length=255)
        period_text:str|None=Field(default=None,max_length=500)
        planning_arguments:dict|None=None
    args=Arguments.model_validate_json(call.arguments)
    if request.tool_choice!='required' or not any(t['function']['name']=='pending_response' for t in request.tools):
        raise ValueError('Pending tool not offered')
    evidence=quoted_span(args.evidence,request.transcript) if args.evidence else request.transcript
    if args.evidence and evidence.casefold()!=args.evidence.casefold():raise ValueError('Noncontiguous pending evidence')
    if args.kind in ('confirm','confirm_conflict') and (
            has_explicit_question_or_conditional_form(request.transcript) or evidence_is_quoted(request.transcript,
                evidence if args.evidence else None)):
        return RecoveryTurn(kind='clarify')
    if args.kind=='confirm_conflict' and snapshot.get('conflict') is not True:
        raise ValueError('No conflict proposal')
    fast=classify_confirmation(request.transcript)
    if args.kind in ('confirm','confirm_conflict') and fast in (ConfirmationKind.REJECT,ConfirmationKind.CANCEL):
        raise ValueError('Native decision contradicts explicit refusal')
    if args.kind not in ('correct','supplement'):
        if args.title is not None:
            verified=snapshot.get('fields',{}).get('title')
            if not isinstance(verified,str) or args.title.casefold()!=verified.casefold():
                raise ValueError('Control cannot replace proposal target')
            # Repeated verified target is descriptive metadata, never a patch.
            args.title=None
        if args.period_text is not None:raise ValueError('Control cannot patch proposal')
    turn=RecoveryTurn(kind=args.kind,conflict_evidence=evidence if args.kind=='confirm_conflict' else None)
    if args.planning_arguments is not None:
        if snapshot.get('domain')!='planning' or args.kind not in ('correct','supplement'):
            raise ValueError('Planning patch requires the current Planning draft')
        from app.models.llm import NativeToolCall
        allowed={_NATIVE['plan_create_proposal'][0]}
        analysis=native_tool_analysis(NativeToolCall(call.id,'plan_create_proposal',json.dumps(args.planning_arguments)),
            request,allowed,proposals=True,controls=True)
        turn.operations=analysis.operations
    if (args.title is not None and args.title.casefold()==str(snapshot.get('fields',{}).get('title','')).casefold()
            and args.title.casefold() not in request.transcript.casefold()):
        args.title=None  # Unchanged verified draft fact, not a newly supplied edit.
    for field in ('title','period_text'):
        value=getattr(args,field)
        if value is not None:
            quote=quoted_span(value,request.transcript)
            if quote.casefold()!=value.casefold():raise ValueError('Ungrounded pending patch')
            if field=='title':turn.entities.title=quote
            else:turn.entities.start=Temporal(raw=quote)
    return turn


def native_tool_analysis(call, request, allowed_tools, *, proposals=False, controls=False):
    """Adapt grounded arguments to the existing validated semantic bridge."""
    import json
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.personal_assistant.schema import Entities, Temporal, Operation, Interpretation, MemoryUnderstanding
    from app.personal_assistant.understanding import guard, quoted_span, UnderstandingError
    from app.personal_assistant.semantic_roles import grounded_native_value
    definition = next((t for t in native_tool_definitions(allowed_tools, proposals=proposals, controls=controls)
                       if t['function']['name'] == call.name), None)
    if definition is None:
        raise ValueError('Tool is not authorized for this session')
    args = json.loads(call.arguments)
    permitted = definition['function']['parameters']['properties']
    if set(args) - set(permitted):
        raise ValueError('Tool arguments must quote this user turn')
    if any(field not in args or args[field] is None or args[field]==''
           for field in definition['function']['parameters']['required']):
        raise ValueError('Missing native tool selector')
    if 'query' in args and (not isinstance(args['query'], str) or not args['query'].strip()
                            or len(args['query']) > 16000):
        raise ValueError('Invalid query text')
    # A query paraphrase is descriptive only; all lookup dates and grounding
    # below use the original request, never the model's rewritten sentence.
    _, feature, action, fields = _NATIVE[call.name]
    source = request.transcript
    if controls and call.name in ('event_create_proposal','plan_create_proposal'):
        # Reuse the Calendar clarification boundary for native Planning too.
        # Server tool status identifies clarification; only user speech is evidence.
        previous_tool = next((m for m in reversed(request.history) if m.role == 'tool'), None)
        try:
            clarifying = previous_tool is not None and json.loads(previous_tool.text).get('status') == 'clarification_request'
        except (ValueError, AttributeError):
            clarifying = False
        previous_user = next((m for m in reversed(request.history) if m.role == 'user'), None)
        selectors=('title',) if call.name=='event_create_proposal' else ('title','goal','target_query')
        if (clarifying and previous_user and len(previous_user.text)+len(source)<=16000
                and (call.name=='plan_create_proposal' or
                     any(isinstance(args.get(k),str) and args[k].casefold() not in source.casefold()
                         and args[k].casefold() in previous_user.text.casefold() for k in selectors))):
            source=previous_user.text+chr(10)+source
    planning = None
    if call.name=='planning_query':
        planning={k:args[k] for k in ('attribute','status','period_text') if k in args}
    if call.name.startswith('plan_') and call.name.endswith('_proposal'):
        planning={}
        verified_cancel=None
        if call.name=='plan_delete_proposal':
            from app.services.calendar_voice import CalendarVoiceWorkflow
            verified_cancel=CalendarVoiceWorkflow.saved_plan_cancellation_fields(source)
        for field in ('scope_text','session_evidence'):
            if field in args:
                value=args[field]
                try:
                    quoted=isinstance(value,str) and quoted_span(value,source).casefold()==value.casefold()
                except UnderstandingError:
                    quoted=False
                if (not quoted and isinstance(value,str) and len(source)<=255
                        and field=='scope_text' and call.name=='plan_update_proposal' and not args.get('session_number')):
                    from app.personal_assistant.planning_semantic import _verify_count
                    verified_total=Entities()
                    _verify_count(verified_total,source.casefold())
                    if verified_total.session_count is not None:
                        # A count paraphrase in the scope field grants no new
                        # authority. The shared normalizer proves the total
                        # from user words, not from this model paraphrase.
                        value=source
                        quoted=True
                if (not quoted and isinstance(value,str) and len(source)<=255
                        and field=='scope_text' and call.name=='plan_delete_proposal'):
                    if verified_cancel and verified_cancel['cancel_scope']==args.get('cancel_scope'):
                        value=source
                        quoted=True
                if not quoted:
                    raise ValueError('Ungrounded planning scope')
                planning[field]=value
        if 'session_number' in args:
            from app.personal_assistant.planning_semantic import _number
            number=args['session_number'];evidence=args.get('session_evidence') or planning.get('scope_text','')
            if not evidence and verified_cancel and verified_cancel.get('session_number')==number:
                evidence=source
            tokens=evidence.strip().split()
            if type(number) is not int or not 1<=number<=365 or not any(
                    _number(t)==number for t in tokens if t.isdecimal() or t in ('một','hai','ba','bốn','năm','sáu','bảy','tám','chín','mười')):
                raise ValueError('Ungrounded session number')
            planning['session_number']=number
        if 'cancel_scope' in args:
            if verified_cancel and verified_cancel['cancel_scope']!=args['cancel_scope']:
                raise ValueError('Planning cancellation scope contradicts user evidence')
            if not planning.get('scope_text') and len(source)<=255 and call.name=='plan_delete_proposal':
                if verified_cancel and verified_cancel['cancel_scope']==args['cancel_scope']:
                    planning['scope_text']=source
            if args['cancel_scope'] not in ('remaining','session') or not planning.get('scope_text'):
                raise ValueError('Planning cancellation scope needs quoted evidence')
            planning['cancel_scope']=args['cancel_scope']
        if call.name=='plan_create_proposal':
            from app.personal_assistant.planning_semantic import _PlanningDetails,_PERIOD_WORDS
            from app.personal_assistant.confirmation import normalize_confirmation
            details=dict(args.get('planning',{'planning_type':'date_range'}))
            period=details.get('required_period')
            if period and period not in _PERIOD_WORDS:
                period=next((key for key,word in _PERIOD_WORDS.items()
                    if normalize_confirmation(str(period)).removeprefix('buoi ')==normalize_confirmation(word)),period)
                details['required_period']=period
            if period in _PERIOD_WORDS and not details.get('required_period_evidence') and len(source)<=150:
                details['required_period_evidence']=source
            planning=_PlanningDetails.model_validate(details).model_dump(exclude_none=True,exclude_unset=True)
    if call.name in ('planning_query','plan_update_proposal','plan_delete_proposal') and 'reference_text' in args:
        reference=args['reference_text']
        target=args.get('target_query')
        if (not isinstance(reference,str) or not reference.strip()
                or (target and (not isinstance(target,str) or target.casefold()!=reference.casefold()))
                or quoted_span(reference,source).casefold()!=reference.casefold()):
            raise ValueError('Ungrounded or conflicting plan reference')
        if not target:planning['reference_text']=reference
    calendar_update = calendar_delete = None
    if call.name in ('event_update_proposal','event_delete_proposal'):
        from app.personal_assistant.schema import UpdateSelector, UpdateChanges, UpdateEntities, CalendarUpdateProposal, CalendarDeleteProposal
        def grounded_fields(model, value):
            parsed = model.model_validate(value)
            for field, text in parsed.model_dump(exclude_none=True).items():
                try:
                    quote = quoted_span(text, source)
                    if quote.casefold()!=text.casefold():raise UnderstandingError('Non-contiguous calendar evidence')
                except UnderstandingError:
                    if field not in ('start_text','end_text'):raise
                    from app.services.calendar_voice import CalendarVoiceWorkflow
                    import re
                    flow=CalendarVoiceWorkflow()
                    actual=flow._parse(source,partial=True)
                    match=re.fullmatch(flow._CLOCK,text,re.I)
                    expected=actual.get('starts_at' if field=='start_text' else 'ends_at')
                    clock=flow._clock_value(*match.groups(),explicit_24h=':' in text) if match else None
                    if not expected or not clock or expected[11:16]!=f'{clock[0]:02d}:{clock[1]:02d}':raise
                    # Reordered words alone grant no authority: the shared parser
                    # has already proved this exact clock against original speech.
                    grounded_native_value(text,source,independent=True)
                    quote=text
                if quote.casefold() != text.casefold():
                    raise ValueError('Non-contiguous calendar evidence')
                setattr(parsed, field, quote)
                if field=='date_text':
                    from app.services.calendar_voice import CalendarVoiceWorkflow
                    flow=CalendarVoiceWorkflow
                    dates=[m[0] for m in flow._SAVED_RANGE.finditer(flow._fold(source))
                           if flow._fold(quote) in m[0]]
                    if len(dates)==1:
                        spans=flow._calendar_temporal_spans(source,dates[0])
                        if len(spans)==1:setattr(parsed,field,source[slice(*spans[0])])
            return parsed
        selector = grounded_fields(UpdateSelector, args.get('target_selector', {}))
        reference = args.get('reference_text')
        if reference:
            reference = grounded_fields(UpdateSelector, {'title':reference}).title
        if call.name == 'event_update_proposal':
            changes = grounded_fields(UpdateChanges, args.get('changes', {}))
            if changes.start_text and not changes.end_text:
                import re
                from app.services.calendar_voice import CalendarVoiceWorkflow
                flow=CalendarVoiceWorkflow()
                value=changes.start_text
                temporal=flow._parse(value,partial=True)
                clocks=list(re.finditer(flow._CLOCK,value,re.I))
                if temporal.get('starts_at') and temporal.get('ends_at') and len(clocks)==2:
                    changes.start_text=clocks[0][0]
                    changes.end_text=clocks[1][0]
            calendar_update = CalendarUpdateProposal(intent='calendar.update',
                entities=UpdateEntities(reference_text=reference),target_selector=selector,
                changes=changes,ambiguities=[],evidence=[])
        else:
            scope = args.get('occurrence_scope')
            evidence = args.get('scope_text')
            if scope=='single' and not evidence:
                scope=None  # No user evidence of recurrence scope: workflow must ask if recurring.
            if scope:
                if not evidence: raise ValueError('Occurrence scope needs user evidence')
                evidence = grounded_fields(UpdateSelector, {'title':evidence}).title
                from app.services.calendar_voice import CalendarVoiceWorkflow
                _, verified_scope, _ = CalendarVoiceWorkflow._saved_occurrence_scope(source)
                if verified_scope != scope: raise ValueError('Unverified occurrence scope')
            calendar_delete = CalendarDeleteProposal(intent='calendar.delete',scope='single',
                target_selector=selector,reference=reference,explicit_name=bool(selector.title),
                explicit_name_evidence=selector.title,action_evidence=source[:255],
                occurrence_scope=scope,occurrence_scope_evidence=evidence,evidence=[],
                ambiguities=[] if any(selector.model_dump(exclude_none=True).values()) else [
                    {'field':'target_selector','evidence':source[:255]}])
        fields = ()
    values = {k: args[k] for k in fields if k in args}
    if (call.name in ('plan_update_proposal','plan_delete_proposal')
            and not args.get('target_query') and not args.get('reference_text')):
        candidate=args.get('query')
        if isinstance(candidate,str) and 0<len(candidate)<=255:
            try:
                quote=quoted_span(candidate,source)
                if quote.casefold()==candidate.casefold():values['target_query']=quote
            except UnderstandingError:
                pass  # A paraphrased query is never an authoritative target.
    if call.name in ('plan_create_proposal', 'plan_update_proposal'):
        for field in ('start', 'end', 'deadline'):
            if isinstance(values.get(field), str):
                value = values[field]
                if not value.strip() or len(value) > 300 or quoted_span(value, source).casefold() != value.casefold():
                    raise ValueError('Ungrounded planning date')
                values[field] = {'raw': value}
    for field in ('target_query', 'title', 'content'):
        if field in values:
            value = values[field]
            if not isinstance(value, str) or not value:
                raise ValueError('Ungrounded field')
            if controls and field == 'title' and call.name == 'event_create_proposal':
                from app.services.calendar_voice import CalendarVoiceWorkflow
                try:
                    quote = grounded_native_value(value, source, approximate_title=True,
                        candidate=args.get('query') if isinstance(args.get('query'), str) else None,
                        annotation_validator=CalendarVoiceWorkflow.grounded_clock_annotation)
                except UnderstandingError as error:
                    if getattr(error, 'grounded_value', None):
                        error.grounded_entities = {'title': error.grounded_value}
                    raise
            else:
                quote = quoted_span(value, source)
            if quote.casefold() != value.casefold() and not (
                    controls and field == 'title' and call.name == 'event_create_proposal'):
                raise ValueError('Non-contiguous native field')
            values[field] = quote
    period = args.get('period_text')
    if period is not None:
        if not isinstance(period, str) or not period:
            raise ValueError('Ungrounded temporal evidence')
        try:
            quote = grounded_native_value(period, source, independent=True) if controls and call.name == 'event_create_proposal' else quoted_span(period, source)
        except UnderstandingError as error:
            error.grounded_entities = {k: v for k, v in values.items() if k == 'title'}
            raise
        if quote is None:
            period = None
        else:
            if quote.casefold() != period.casefold():
                raise ValueError('Non-contiguous temporal evidence')
            period = quote
    entities = Entities.model_validate(values)
    if call.name=='plan_update_proposal':
        from app.personal_assistant.planning_semantic import _verify_count
        _verify_count(entities,source.casefold())
    if call.name=='plan_update_proposal' and (planning or {}).get('session_number'):
        from app.services.calendar_voice import CalendarVoiceWorkflow
        parsed=CalendarVoiceWorkflow()._parse(source,partial=True,operation='update')
        if not parsed.get('invalid') and all(parsed.get(k) for k in ('date','starts_at','ends_at')):
            for field,name in (('start','starts_at'),('end','ends_at')):
                if getattr(entities,field) is None:
                    setattr(entities,field,Temporal(raw=source,date=parsed['date'],time=parsed[name][11:16]))
    if call.name=='plan_create_proposal':
        if entities.target_query:
            if entities.goal and entities.title is None:entities.title=entities.target_query
            entities.goal=entities.goal or entities.target_query
            entities=Entities.model_validate(entities.model_dump(exclude_none=True,exclude_defaults=True,exclude={'target_query'}))
        if entities.start is None or entities.end is None:
            from app.services.calendar_voice import CalendarVoiceWorkflow
            flow=CalendarVoiceWorkflow()
            value=period or source
            phrases=[m[0] for m in flow._SAVED_RANGE.finditer(flow._fold(value))]
            spans=flow._calendar_temporal_spans(value,*phrases)
            if len(spans)==2 and flow._pa08_window(flow._fold(value),value,default_today=False):
                entities.start=entities.start or Temporal(raw=value[slice(*spans[0])])
                entities.end=entities.end or Temporal(raw=value[slice(*spans[-1])])
            elif len(spans)==1 and entities.start is None:
                entities.start=Temporal(raw=value[slice(*spans[0])])
        if entities.end and entities.deadline and not entities.deadline.time:
            # One quoted range end is not evidence for an additional, stricter
            # deadline. Keep a separately stated third boundary untouched.
            from app.services.calendar_voice import CalendarVoiceWorkflow
            calendar=CalendarVoiceWorkflow()
            phrases=[m[0] for m in calendar._SAVED_RANGE.finditer(calendar._fold(source))]
            spans=calendar._calendar_temporal_spans(source,*phrases)
            try:
                range_window=calendar._pa08_window(calendar._fold(source),source,default_today=False) if len(spans)==2 else None
            except ValueError:
                range_window=None
            if (range_window and (planning or {}).get('planning_type','date_range')!='deadline'
                    and entities.deadline.raw.casefold() in entities.end.raw.casefold()):
                entities.deadline=None
    if call.name.startswith('memory_') and call.name != 'memory_query' and entities.category is not None:
        category_schema = permitted.get('category', {})
        if entities.category not in category_schema.get('enum', ()):
            raise ValueError('Unsupported memory category')
    if period and entities.start is None and not (controls and call.name in ('event_create_proposal','plan_create_proposal')):
        entities.start = Temporal(raw=period)
    memory = None
    if feature == 'PA-04':
        memory = MemoryUnderstanding(interaction={
            'query': 'query_request', 'propose': 'statement',
            'update': 'update_request', 'delete': 'delete_request'}[action])
        if action == 'query':
            category = args.get('category', 'all')
            if category not in permitted['category']['enum']:
                raise ValueError('Unsupported memory query category')
            query_fields = args.get('query_fields', ['content'])
            if (not isinstance(query_fields, list) or not query_fields
                    or any(not isinstance(field, str) for field in query_fields)
                    or len(set(query_fields)) != len(query_fields)):
                raise ValueError('Invalid memory query fields')
            memory.query_fields = MemoryUnderstanding(
                interaction='query_request', query_fields=query_fields).query_fields
            if category != 'habit' and query_fields != ['content']:
                raise ValueError('Memory attributes require a habit query')
            if category == 'all' and entities.target_query:
                raise ValueError('A targeted memory query needs a category')
            entities.category = category
    if call.name in ('memory_update_proposal', 'memory_delete_proposal', 'reminder_update_proposal'):
        # These proposals carry descriptive user evidence only. The existing semantic
        # workflow remains responsible for target resolution, consent and confirmation.
        if 'target_query' in values:
            quote = quoted_span(values['target_query'], source)
            if quote.casefold() != values['target_query'].casefold():
                raise ValueError('Non-contiguous target evidence')
            values['target_query'] = quote
        if call.name.startswith('memory_'):
            memory = MemoryUnderstanding(interaction='update_request' if action == 'update' else 'delete_request')
    if call.name == 'memory_create_proposal':
        # This is a proposal for the existing consent dialogue, never a write.
        action = 'create'
        memory = MemoryUnderstanding(interaction='save_request')
    operation = Operation(id='op1', intent=request.transcript[:300], source_text=source,
                          feature=feature, action=action, entities=entities, memory=memory,
                          calendar_update=calendar_update,calendar_delete=calendar_delete)
    operation.planning=planning
    if call.name=='plan_create_proposal':
        from app.personal_assistant.planning_semantic import PlanningSemantic,_PlanningDetails
        analyzed,_=PlanningSemantic.validate_proposal(Interpretation(scope='pa',operations=[operation]),
            _PlanningDetails.model_validate(planning),source,datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')),
            'Asia/Ho_Chi_Minh',request.config.model)
        analyzed.operations[0].planning=planning
        analyzed.operations[0].entities=Entities.model_validate(analyzed.operations[0].entities.model_dump(exclude_none=True,exclude_defaults=True))
        return analyzed
    analysis = guard(Interpretation(scope='pa', operations=[operation]), source,
                     datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')), 'Asia/Ho_Chi_Minh', request.config.model)
    # Guard hydrates the full internal model. Restore sparse patch semantics
    # before the existing workflows inspect model_fields_set for allowed edits.
    for op in analysis.operations:
        op.entities = Entities.model_validate(op.entities.model_dump(exclude_none=True, exclude_defaults=True))
    return analysis
