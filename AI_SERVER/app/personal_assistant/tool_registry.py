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
    'reminder_create_proposal': ('reminder.create', 'PA-02', 'create', ('content','start')),
    'reminder_delete_proposal': ('reminder.delete', 'PA-02', 'delete', ('target_query',)),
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


def guard_general_chat_business_claim(text: str) -> str:
    """Prevent General Chat from claiming a business mutation without tool execution."""
    import re
    from app.personal_assistant.confirmation import normalize_confirmation
    folded = normalize_confirmation(text)
    if re.search(
        r'\b(?:'
        r'(?:toi )?da (?:luu|tao|cap nhat|doi|sua|xoa|huy|dat|tat|ghi nho) '
        r'(?:lich|su kien|nhac nho|ke hoach|so thich|thoi quen|thong tin|buoi|chuoi)|'
        r'toi se nhac (?:ban|anh|chi|em|chu|bac)|'
        r'da dat nhac nho|'
        r'da luu (?:lich|ke hoach|nhac nho|thong tin)|'
        r'da cap nhat (?:lich|ke hoach|nhac nho|thong tin)'
        r')\b',
        folded,
    ):
        return 'Tôi chưa thực hiện thay đổi dữ liệu nào. Bạn hãy nói rõ yêu cầu lịch, nhắc nhở, ghi nhớ hoặc kế hoạch để tôi xử lý và xác nhận.'
    return text


def native_conversation_result(call, *, enabled=False, max_chars=2400):
    """Terminal dialogue choices inside the shared Registry, without execution rights."""
    if call.name not in _NATIVE_CONVERSATION:
        return None
    if not enabled:
        raise ValueError('Conversation tool not enabled')
    import json
    from pydantic import BaseModel, ConfigDict, Field
    class Reply(BaseModel):
        model_config = ConfigDict(extra='forbid', strict=True)
        text: str = Field(min_length=1, max_length=max_chars)
    reply = Reply.model_validate(json.loads(call.arguments)).text
    if not reply.strip():
        raise ValueError('Empty conversation response')
    if call.name == 'conversation_reply':
        reply = guard_general_chat_business_claim(reply)
    return {'status': call.name, 'reply': reply, 'terminal': True, 'mutated': False}


def native_pending_context(snapshot):
    """Public workflow facts only; binding/proof stays exclusively on the Server."""
    public={k:snapshot[k] for k in ('domain','operation','state','missing','conflict','selection_count') if k in snapshot}
    public['fields']={k:v for k,v in snapshot.get('fields',{}).items() if k in (
        'title','date','starts_at','ends_at','timezone','recurrence_rule','content','deadline','priority','offset',
        'goal','session_count','duration_minutes','start','end','required_period')}
    return public


def native_tool_definitions(allowed_tools, *, proposals=False, controls=False, pending=None, voice_dialogue=False):
    """Expose only caller-verified workflow capabilities; no authority in JSON."""
    from app.personal_assistant.schema import Entities, MemoryUnderstanding
    entity_schema = Entities.model_json_schema()
    properties = entity_schema['properties']
    tools = []
    for name, (tool_id, feature, action, fields) in _NATIVE.items():
        if tool_id not in allowed_tools or (action != 'query' and not proposals):
            continue
        if (pending and pending.get('state') in ('WAITING_CONFIRMATION','WAITING_CONFLICT_CONFIRMATION')
                and action != 'query'):
            # Bound confirmation/edit/explain belongs to pending_response;
            # exposing unrelated writes here lets a read of the draft become
            # a fresh destructive proposal. Collecting drafts retain their tools.
            continue
        if (pending and pending.get('domain') in ('calendar','reminder')
                and pending.get('state') in ('WAITING_CONFIRMATION','WAITING_CONFLICT_CONFIRMATION')
                and action == 'query'):
            continue  # Bound proposal reads use pending_response's existing read dispositions.
        if (pending and pending.get('domain')=='planning' and action!='query'
                and name!='plan_create_proposal'):
            # The active draft uses pending_response; unrelated mutation schemas
            # must not crowd its context. Reads and a new Planning request remain.
            continue
        if (pending and pending.get('domain')=='planning' and pending.get('missing')==[]
                and action!='query'):
            continue  # A complete bound draft is edited/confirmed via pending_response.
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
            args['attribute']={'type':'string','enum':['summary','sessions','next_session','unfinished','completed','progress','deadline','overdue','reminders']}
            args['source']={'type':'string','enum':['draft','saved','recent']}
            args['status']={'type':'string','enum':['active','completed','cancelled']}
            description = ('Read plan details. Use sessions for dates, times or numbered lessons, reminders for alert times. '
                'Use draft for proposed sessions, recent for the last plan just created or discussed, saved for stored plans. '
                'Answer plan-level completion percentage, completed/remaining session counts and plan deadlines here, not with task_progress_query. '
                'Do not use for a request to make a new plan or supply a new plan name/goal; '
                + ('use plan_create_proposal when ready. No mutation.' if voice_dialogue else
                   'use plan_create_proposal for that, including incomplete requests. No mutation.'))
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
            if 'preferred_period' in args:
                args['preferred_period']['description']='Soft preferred time of day explicitly requested by the user; MORNING, NOON, AFTERNOON or EVENING. Keep preferences separate from required_period.'
        if name=='plan_create_proposal':
            from app.personal_assistant.planning_semantic import _PlanningDetails
            details=_PlanningDetails.model_json_schema()
            # Native selection needs user facts, not the allocator's full
            # schedule model. Keep legacy internal evidence support in the
            # adapter, but do not ask the model to construct scheduling windows.
            args['planning'] = {'type': 'object', 'properties': {
                'planning_type': {'type': 'string', 'enum': list(details['properties']['planning_type']['enum'])},
                'required_period': {'type': 'string', 'enum': ['MORNING', 'NOON', 'AFTERNOON', 'EVENING'],
                    'description': 'Only for an explicit hard restriction ("chỉ buổi ..."). Omit for soft preferences.'},
                'required_period_evidence': {'type': 'string', 'maxLength': 150,
                    'description': 'Quote the complete user restriction, including only/must/negation.'},
                'clear_window_evidence': {'type':'string','maxLength':300,
                    'description':'Only for editing an existing draft: quote the current user clause explicitly withdrawing the old exact time-window restriction.'},
                'required_window': {'type':'object','properties':{
                    'evidence':{'type':'string','description':'Exact full user restriction, including only/must.'},
                    'start':{'type':'string','description':'Exact user words for the beginning of the required interval.'},
                    'end':{'type':'string','description':'Exact user words for the end of the required interval.'}},
                    'required':['evidence','start','end'],'additionalProperties':False,
                    'description':'An exact mandatory time window. Use this instead of just required_period when the user specifies start/end hours.'},
                'wake_evidence': {'type': 'string', 'maxLength': 120,
                    'description': 'Exact user words stating wake-up time (e.g. "thức dậy lúc 7 giờ"), only if stated.'},
                'sleep_evidence': {'type': 'string', 'maxLength': 120,
                    'description': 'Exact user words stating bedtime (e.g. "đi ngủ lúc 23 giờ"), only if stated.'}},
                'required': ['planning_type'], 'additionalProperties': False}
            if not voice_dialogue:
                args['planning']['properties'].pop('required_window', None)
            description += ('. Prepare a NEW personal/study plan, even when only its name or goal is supplied. '
                'Call now so Server retains a draft and asks for missing information; do not search for a newly named plan with planning_query. '
                'Quote the complete plan name in title and the activity in goal. Numbers in a name are not session counts. '
                'Only explicit scheduling requirements supply session_count, duration_minutes or sessions_per_week; omit unknown values. '
                'Use start/end for a date range; deadline only for a separate stated deadline. '
                'Fixed recurring Calendar events use event_create_proposal. No IDs.')
            if voice_dialogue:
                # New plans have no saved target to look up. Keep one name field.
                args.pop('target_query', None)
                args['title']['description'] = 'Tên kế hoạch trích nguyên văn từ lời người dùng.'
                required = ['title']
                args['required_window_text']={'type':'string','maxLength':300,
                    'description':'Exact user restriction with mandatory start/end hours. Quote the complete clause, including only/must. Server computes the interval.'}
                args['planning']['properties']={k:v for k,v in args['planning']['properties'].items()
                    if k in ('wake_evidence','sleep_evidence','clear_window_evidence')}
                args['planning']['required']=[]
                description = ('Lập kế hoạch nhiều buổi theo mục tiêu. Một cuộc hẹn hoặc lịch cố định dù học hay tập '
                               'dùng event_create_proposal. Khi thiếu mục tiêu, khoảng ngày, số buổi hoặc thời lượng, '
                               'dùng clarification_request. Khi đủ, trích từ các lượt người dùng: title, period_text, '
                               'session_count, duration_minutes, preferred_period nếu có. Bỏ trường chưa rõ. '
                               'Nếu chỉ được xếp trong một khung giờ chính xác, chép nguyên câu điều kiện vào required_window_text. '
                               'planning chỉ chứa wake_evidence và sleep_evidence nếu người dùng có nói. '
                               'Không tự dựng planning_type, required_window hoặc required_period. '
                               'Không đòi giờ cố định khi người dùng muốn tự phân bổ.')
        if name in ('plan_update_proposal','plan_delete_proposal'):
            args['scope_text']={'type':'string','maxLength':255,'description':'Quote affected scope: one session, outstanding work or entire plan. Omit if unclear.'}
            args['session_number']={'type':'integer','minimum':1,'maximum':365}
            args['session_evidence']={'type':'string','maxLength':255,'description':'Exact user words identifying the numbered session.'}
            if name=='plan_delete_proposal':
                args['cancel_scope']={'type':'string','enum':['remaining','session'],
                    'description':'remaining cancels only outstanding work and preserves completed history; session cancels one verified numbered session. Must include quoted scope_text. Omit if scope is unclear.'}
            if name=='plan_update_proposal':
                description += '. Change an existing PLAN: extend its deadline/end date, rename, resize or reschedule it. Never use for a read-only progress question or reporting a session result. Individual task completion uses task_update_proposal. Resolve the owned saved PA-06 study/work plan; Calendar events use event_update_proposal. Preserve completed work and unchanged fields. Quote the new deadline/end date; use scope_text for affected sessions and never guess scope.'
            else:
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
                description += ' changes contains only requested NEW values; scope_text specifies one occurrence or the whole series (also use for recurring Calendar series updates, not plan_update_proposal). Omit unchanged or empty fields. Server resolves time and asks for missing data.'
            else:
                args.update(occurrence_scope={'type':'string','enum':['single','series']},
                            scope_text={'type':'string','maxLength':255,'description':'Exact user words specifying occurrence scope. Omit scope when unclear; Server asks.'})
        if name == 'event_create_proposal':
            description += '. Create a single Calendar event or a recurring daily/weekly Calendar series ("tạo lịch ... hàng tuần/hằng tuần ... tổng cộng N buổi") at user-specified dates and times, not a Planning schedule. NEVER use when the user asks to set/create/update/toggle a reminder (e.g. "đặt nhắc nhở lịch ...", "tạo nhắc nhở ...", "nhắc trước X phút"); ALWAYS call reminder_update_proposal for any reminder request. '
            if voice_dialogue:
                description = ('Tạo lịch cho một hoạt động vào ngày giờ cụ thể, kể cả buổi học, thể thao hoặc chuỗi lặp cố định. '
                               'Chỉ gọi khi đã biết ngày, giờ bắt đầu cụ thể và giờ kết thúc hoặc thời lượng. '
                               'Chỉ biết buổi trong ngày thì phải hỏi giờ bằng clarification_request. Khi đủ, title là nguyên văn tên '
                               'hoạt động người dùng đã nêu. Giữ ngày giờ và lặp trong period_text. Không dùng cho nhắc nhở.')
            else:
                description += 'Call even on the first turn when only title/date is given so Server opens a multi-turn draft; keep original date/time and recurrence evidence in period_text and omit unknown values.'
        if name == 'task_progress_query':
            # Without a task selector the shared PA-12 handler lists plans;
            # that is not a valid answer about a particular task's progress.
            description = 'Read progress of one individual task, not a whole study/work plan. Plan-level progress and completed-session counts use planning_query. Quote the task target.'
            required = ['target_query']
        if name=='task_update_proposal':
            required=['target_query']
            args['session_number']={'type':'integer','minimum':1,'maximum':365}
            args['session_evidence']={'type':'string','minLength':1,'maxLength':255,'description':'Exact user words identifying the task/session. Include the ordinal phrase when session_number is supplied. Server verifies the number and owned target.'}
            description += '. Prepare completion/reopening/cancellation or edits for an individual task/session. Results are binary: completed or not_completed, only when explicitly stated. not_started reopens and clears a prior result. Quote the original task name in target_query and its related date/time in period_text so Server selects the correct session; ask clarification when ambiguous. A whole plan deadline or schedule change uses plan_update_proposal; plan progress uses planning_query. Never claim execution before confirmation and Backend result.'
        if name == 'memory_create_proposal':
            if voice_dialogue:
                description = ('Chuẩn bị ghi nhớ thông tin cá nhân, sở thích hoặc thói quen người dùng muốn lưu. '
                               'Memory lưu dữ kiện lâu dài về người dùng; một buổi hoạt động cần ngày giờ thuộc Calendar. '
                               'personal_information là họ tên, nơi cư trú hoặc học vấn của người dùng. '
                               'Chỉ một tên hoạt động chưa phải dữ kiện cá nhân: hỏi rõ muốn ghi nhớ điều gì hay đặt lịch. '
                               'Nếu chưa rõ người dùng muốn ghi nhớ dữ kiện hay đặt lịch hoạt động, hỏi làm rõ trước. '
                               'Nếu chưa nêu nội dung thì hỏi bằng clarification_request. '
                               'Khi đã có nội dung, gọi ngay với content nguyên văn phần thông tin và category phù hợp. '
                               'Không hỏi người dùng chọn category hoặc thời điểm lưu. Không tự lưu trước consent.')
                args.pop('period_text',None)
            required = ['content']
            description += '. Use category personal_information for name, residence, or education/major; preference for likes; habit for routines.'
        if name == 'memory_update_proposal':
            # Require the replacement/addition value as user-grounded evidence.
            required = ['target_query', 'content']
            args['category'] = {**args['category'], 'enum': [category for category in args['category']['enum'] if category != 'preference']}
            description += '. Update only personal_information (including residence/education), addressing, or habits. Preferences do not support UPDATE; delete the exact preference and create a separate new one. For residence changes use category personal_information, not addressing.'
        if name == 'memory_delete_proposal':
            # Delete always starts from a descriptive target; IDs remain server-owned.
            required = ['target_query']
            description += '. For a preference the user no longer likes, propose DELETE of that exact preference; do not update it or infer a replacement. Keep the existing target-resolution and confirmation flow.'
        if name == 'reminder_update_proposal':
            required = ['target_query']
            description += '. Create/enable ("đặt nhắc nhở"), update advance time ("đổi nhắc nhở sang trước N phút"), or disable/delete ("tắt/xóa nhắc nhở") a reminder for an existing Calendar event. Quote the event name/date verbatim in target_query; omit reminder_offset_minutes when disabling or deleting.'
            description += ' Also change the date/time of an independent reminder: quote its message in target_query and the new absolute date/time in period_text; omit reminder_offset_minutes.'
        if name == 'reminder_create_proposal':
            args.pop('start',None)
            required=['content','period_text']
            description = ('Prepare a one-time independent reminder without creating a Calendar event. '
                'Quote the reminder message in content and the user date/time in period_text. '
                'Ask clarification if message or time is missing. Do not invent a date or time.')
        if name == 'reminder_delete_proposal':
            required=['target_query']
            description = ('Prepare deletion of an existing reminder. Quote its message/name in target_query '
                'and any identifying date/time in period_text. Server resolves the owned reminder and asks confirmation.')
        if action != 'query':
            description += '. Prepare a proposal only. Server asks for consent/confirmation before writing.'
        tools.append({'type': 'function', 'function': {'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': args, 'required': required,
                           'additionalProperties': False}}})
    if controls:
        for name, description in _NATIVE_CONVERSATION.items():
            if voice_dialogue and name == 'conversation_reply':
                description = ('Trò chuyện tự nhiên bằng tiếng Việt. Khi người dùng chia sẻ, muốn lời khuyên hoặc '
                               'gợi ý, hãy trả lời trực tiếp, có thể hỏi tiếp nhẹ nhàng. Đừng biến lời tâm sự '
                               'thành yêu cầu đặt lịch. Không suy đoán dữ liệu cá nhân hoặc tuyên bố đã thao tác.')
            if voice_dialogue and name == 'clarification_request':
                description = ('Hỏi tiếp như đang trò chuyện, một câu ngắn về điều còn thiếu. '
                               'Một lịch hẹn chỉ cần tên, ngày và khung giờ, không cần mục tiêu hay tần suất. '
                               'Nếu người dùng bổ sung giờ cho một lịch hẹn thì dùng event_create_proposal ngay khi đủ. '
                               'Chỉ dùng plan_create_proposal cho kế hoạch theo mục tiêu nhiều buổi. '
                               'Với yêu cầu ghi nhớ, chỉ hỏi nội dung còn thiếu. Khi người dùng nói sở thích '
                               'hoặc thói quen cần lưu thì gọi memory_create_proposal, không hỏi loại dữ liệu hay thời gian lưu. '
                               'Không tự xác nhận hoặc nói đã lưu.')
            tools.append({'type': 'function', 'function': {'name': name, 'description': description,
                'parameters': {'type': 'object', 'properties': {'text': {
                    'type': 'string', 'minLength': 1, 'maxLength': 2400}},
                    'required': ['text'], 'additionalProperties': False}}})
        if pending:
            tools.append({'type':'function','function':{'name':'pending_response',
                'description':('Interpret the current user reply to the separate Trusted Server pending proposal. '
                    'The proposal supplies the target and state, never the user action evidence. '
                    'confirm=authorize now, reject=decline, cancel=withdraw, '
                    'When selection_count is present, an ordinal chooses a candidate using correct/supplement; it never authorizes the mutation. Confirmation comes after the selected candidate is prepared. '
                    'correct=edit draft, supplement=fill fields listed in pending.missing from the current reply; '
                    'For a reply giving only a new start/end time, use correct or supplement, never confirm. '
                    'Omit title and period_text when not changing them. Do not copy their old values from the pending proposal. '
                    'retain all other verified draft fields. To fill missing title, set the title argument to the supplied object name; '
                    'do not include conversational framing in title. explain=read proposal, '
                    + ('explain_conflicts=read actual overlapping events, explain_availability=read free time on the proposed day, '
                       if pending.get('domain') == 'calendar' else
                       'Use planning_query for draft session details. '
                       if pending.get('domain')=='planning' else '') + 'clarify=uncertain. '
                    'confirm_conflict requires explicit acceptance of overlap. Questions, quoted or conditional consent are never confirm. '
                    'Quote the shortest complete user evidence; do not omit negation. This tool grants no write authority.'),
                'parameters':{'type':'object','properties':{
                    'kind':{'type':'string','enum':['confirm','confirm_conflict','reject','cancel','correct','supplement','explain','clarify']},
                    'evidence':{'type':'string','minLength':1,'maxLength':500,
                        'description':'Verbatim action or response from the current user message only, including negation. '
                            'Never quote the proposal title, scheduled time, history or assistant text as action evidence. '
                            'Omit this optional field if no exact quote can be supplied; do not invent one.'},
                    'title':{'type':'string','maxLength':255,
                        'description':'NEW name only when supplied in this current user reply. Omit when editing time or confirming. Never copy the existing target.'},
                    'period_text':{'type':'string','maxLength':500}},
                    'required':['kind','evidence'],'additionalProperties':False}}})
            if pending.get('domain') == 'calendar':
                function = tools[-1]['function']
                function['parameters']['properties']['kind']['enum'][-1:-1] = [
                    'explain_conflicts', 'explain_availability']
            if pending.get('domain') == 'reminder':
                tools[-1]['function']['parameters']['properties']['reminder_offset_minutes']={
                    'type':'integer','minimum':0,'maximum':10080,
                    'description':'For correct/supplement: the new advance minutes quoted in the current user reply. Server retains the existing occurrence scope and requires confirmation again.'}
            if pending.get('domain') == 'memory':
                tools[-1]['function']['parameters']['properties']['content']={
                    'type':'string','maxLength':1000,
                    'description':'For supplement/correct: quote the user-provided Memory content. Do not repair an uncertain name. Existing category and consent remain Server-owned.'}
            if pending.get('domain')=='planning':
                proposal=next((t for t in tools if t['function']['name']=='plan_create_proposal'),None)
                if proposal is None and proposals and 'plan.create' in allowed_tools:
                    proposal=next((t for t in native_tool_definitions(
                        {'plan.create'},proposals=True,controls=False)
                        if t['function']['name']=='plan_create_proposal'),None)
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
    from app.personal_assistant.understanding import quoted_span, UnderstandingError
    from app.personal_assistant.confirmation import has_explicit_question_or_conditional_form
    from app.personal_assistant.semantic_roles import evidence_is_quoted
    from app.personal_assistant.confirmation import classify_confirmation, ConfirmationKind
    from app.personal_assistant.schema import Temporal
    class Arguments(BaseModel):
        model_config=ConfigDict(extra='forbid',strict=True)
        kind:Literal['confirm','confirm_conflict','reject','cancel','correct','supplement','explain','explain_conflicts','explain_availability','clarify']
        evidence:str|None=Field(default=None,min_length=1,max_length=500)
        title:str|None=Field(default=None,max_length=255)
        period_text:str|None=Field(default=None,max_length=500)
        planning_arguments:dict|None=None
        reminder_offset_minutes:int|None=Field(default=None,ge=0,le=10080)
        content:str|None=Field(default=None,min_length=1,max_length=1000)
    supplied=json.loads(call.arguments)
    if isinstance(supplied,dict) and 'target_query' in supplied:
        target=supplied['target_query']
        names=(snapshot.get('fields',{}).get('title'),snapshot.get('fields',{}).get('goal'))
        if isinstance(target,str) and any(isinstance(n,str) and target.casefold()==n.casefold() for n in names):
            supplied.pop('target_query')  # Repeated bound identity carries no new authority.
    args=Arguments.model_validate(supplied)
    detail = {'explain_conflicts':'conflicts', 'explain_availability':'availability'}.get(args.kind, 'proposal')
    if detail != 'proposal':
        if snapshot.get('domain') != 'calendar':
            raise ValueError('Calendar lookup requires a Calendar draft')
        args.kind = 'explain'
    if request.tool_choice!='required' or not any(t['function']['name']=='pending_response' for t in request.tools):
        raise ValueError('Pending tool not offered')
    if snapshot.get('domain')=='task' and snapshot.get('selection_count'):
        from app.services.calendar_voice import CalendarVoiceWorkflow
        index=CalendarVoiceWorkflow._ordinal_index(
            CalendarVoiceWorkflow._command(request.transcript),snapshot['selection_count'])
        if index is not None:
            return RecoveryTurn(kind='correct',source_text=request.transcript)
        if args.kind not in ('reject','cancel'):
            return RecoveryTurn(kind='clarify')
    if snapshot.get('domain')=='planning' and args.kind=='supplement':
        from app.personal_assistant.planning_semantic import _CLOCK,_clock
        raw=request.transcript.strip().rstrip('.!?')
        pa=args.planning_arguments or {}
        details=pa.get('planning',pa)
        if isinstance(details,dict) and _CLOCK.fullmatch(raw):
            missing=snapshot.get('missing',())
            targets=[field for field in ('wake','sleep') if field+'_time' in missing]
            if len(targets)==1:
                field=targets[0]+'_evidence'
                allowed={field,'planning_type'}
                if (('planning' not in pa or set(pa)=={'planning'})
                        and set(details)<=allowed
                        and (field not in details or (isinstance(details[field],str)
                             and _clock(details[field])==_clock(raw)))):
                    # Trusted pending supplies the field role; user supplies
                    # the clock. Do not accept the model's invented wording/name.
                    args.evidence=request.transcript
                    args.title=None
                    args.planning_arguments={'planning':{field:request.transcript}}
    # Use the shared strict native grounding boundary. Proposal metadata is
    # deliberately not a source of action evidence; invalid supplied evidence
    # is never silently replaced by the transcript or a previous model claim.
    from app.personal_assistant.semantic_roles import grounded_native_value
    try:
        evidence=(grounded_native_value(args.evidence,request.transcript)
                  if args.evidence else request.transcript)
    except UnderstandingError:
        raise UnderstandingError('ungrounded_pending_evidence') from None
    if args.kind in ('confirm','confirm_conflict') and (
            has_explicit_question_or_conditional_form(request.transcript) or evidence_is_quoted(request.transcript,
                evidence if args.evidence else None)):
        return RecoveryTurn(kind='clarify')
    if args.kind=='confirm_conflict' and snapshot.get('conflict') is not True:
        raise ValueError('No conflict proposal')
    if args.kind in ('confirm','confirm_conflict','reject','cancel'):
        from app.personal_assistant.confirmation import grounded_pending_control
        verified = grounded_pending_control(request.transcript, evidence)
        wanted = (ConfirmationKind.CONFIRM if args.kind in ('confirm','confirm_conflict')
                  else ConfirmationKind.REJECT if args.kind=='reject' else ConfirmationKind.CANCEL)
        # Reject/cancel both withdraw an unexecuted proposal, never stored data.
        withdrawal = {ConfirmationKind.REJECT, ConfirmationKind.CANCEL}
        if verified != wanted and not (verified in withdrawal and wanted in withdrawal):
            return RecoveryTurn(kind='clarify')
    if args.kind not in ('correct','supplement'):
        if args.title is not None:
            verified=snapshot.get('fields',{}).get('title')
            if not isinstance(verified,str) or args.title.casefold()!=verified.casefold():
                raise ValueError('Control cannot replace proposal target')
            # Repeated verified target is descriptive metadata, never a patch.
            args.title=None
        if args.period_text is not None:raise ValueError('Control cannot patch proposal')
    turn=RecoveryTurn(kind=args.kind,detail=detail,conflict_evidence=evidence if args.kind=='confirm_conflict' else None)
    if args.content is not None:
        if snapshot.get('domain')!='memory' or args.kind not in ('correct','supplement'):
            raise UnderstandingError('invalid_memory_pending_patch')
        from app.personal_assistant.semantic_roles import grounded_semantic_span
        turn.entities.content=grounded_semantic_span(args.content,request.transcript)
    if args.reminder_offset_minutes is not None:
        from app.services.reminder_voice import ReminderVoiceFlow
        from app.personal_assistant.confirmation import normalize_confirmation
        if (snapshot.get('domain')!='reminder' or args.kind not in ('correct','supplement')
                or ReminderVoiceFlow._offset(normalize_confirmation(request.transcript))!=args.reminder_offset_minutes):
            raise UnderstandingError('ungrounded_reminder_offset')
        turn.entities.reminder_offset_minutes=args.reminder_offset_minutes
    if args.planning_arguments is not None:
        if snapshot.get('domain')!='planning' or args.kind not in ('correct','supplement'):
            raise ValueError('Planning patch requires the current Planning draft')
        from app.models.llm import NativeToolCall
        pa = dict(args.planning_arguments)
        _plan_subkeys = ('planning_type', 'required_period', 'required_period_evidence',
                         'sleep_evidence', 'wake_evidence', 'allowed_weekdays',
                         'frequency_per_week', 'session_duration_minutes', 'preferred_start_clock')
        _plan_subkeys=(*_plan_subkeys,'clear_window_evidence')
        moved = {k: pa.pop(k) for k in _plan_subkeys if k in pa}
        if moved:
            nested = dict(pa.get('planning') or {}) if isinstance(pa.get('planning'), dict) else {}
            nested.update(moved)
            pa['planning'] = nested
        allowed={_NATIVE['plan_create_proposal'][0]}
        try:
            analysis=native_tool_analysis(NativeToolCall(call.id,'plan_create_proposal',json.dumps(pa)),
                request,allowed,proposals=True,controls=True)
            turn.operations=analysis.operations
        except (ValueError, UnderstandingError):
            turn.operations=()
            patch = {}
            for k in ('session_count', 'duration_minutes'):
                if isinstance(pa.get(k), int) and str(pa[k]) in request.transcript:
                    patch[k] = pa[k]
            if isinstance(pa.get('planning'), dict):
                p_clean = {}
                for pk, pv in pa['planning'].items():
                    if isinstance(pv, str) and pk.endswith('_evidence'):
                        try:
                            p_clean[pk] = quoted_span(pv, request.transcript)
                        except UnderstandingError:
                            pass
                    elif pk in ('planning_type', 'required_period', 'allowed_weekdays', 'frequency_per_week', 'session_duration_minutes', 'preferred_start_clock'):
                        p_clean[pk] = pv
                if p_clean:
                    patch['planning'] = p_clean
            if patch:
                turn._planning_patch = patch
            else:
                raise
    if (args.title is not None
            and args.title.casefold() in {
                str(snapshot.get('fields',{}).get('title','')).casefold(),
                str(snapshot.get('fields',{}).get('goal','')).casefold(),
            }
            and args.title.casefold() not in request.transcript.casefold()):
        args.title=None  # Unchanged verified draft fact, not a newly supplied edit.
    if (snapshot.get('domain') == 'calendar' and args.kind in ('correct', 'supplement')
            and args.period_text and args.period_text.casefold() not in request.transcript.casefold()):
        from app.personal_assistant.understanding import absolute_date
        from datetime import datetime
        # Repeated current date is metadata, never a new date instruction.
        # Only an unambiguous absolute date equal to the bound proposal is eligible.
        old_start = snapshot.get('fields', {}).get('starts_at')
        try:
            old_date = datetime.fromisoformat(old_start).date().isoformat() if old_start else None
            if old_date and absolute_date(args.period_text) == old_date:
                args.period_text = None
        except (ValueError, UnderstandingError):
            pass
    for field in ('title','period_text'):
        value=getattr(args,field)
        if value is not None:
            try:
                if field == 'title':
                    from app.personal_assistant.semantic_roles import grounded_semantic_span
                    quote=grounded_semantic_span(value,request.transcript)
                else:
                    quote=quoted_span(value,request.transcript)
                    if quote.casefold()!=value.casefold():raise ValueError('Ungrounded pending patch')
                if field=='title':turn.entities.title=quote
                else:turn.entities.start=Temporal(raw=quote)
            except (ValueError, UnderstandingError):
                if (args.kind in ('correct', 'supplement')
                        and snapshot.get('domain') == 'planning'
                        and (turn.operations or getattr(turn, '_planning_patch', None) or args.evidence)):
                    continue
                raise
    return turn


def _task_ordinal(source):
    import re
    from app.services.calendar_voice import CalendarVoiceWorkflow as Calendar
    text=Calendar._command(source)
    ordinals=[m for m in re.finditer(Calendar._LIST_ORDINAL,text)
        if text[:m.start()].endswith('buoi ')]
    if len(ordinals)!=1:return None
    index=Calendar._ordinal_index(ordinals[0][0],365)
    return index+1 if index is not None else None


def _verified_session_number(number,evidence,source):
    from app.personal_assistant.planning_semantic import _number,_NUMBERS
    from app.personal_assistant.understanding import quoted_span
    if not evidence:
        if _task_ordinal(source)!=number:raise ValueError('Missing session selector evidence')
        evidence=source
    quote=quoted_span(evidence,source)
    tokens=[t.strip('.,!?;:').lower() for t in quote.split()]
    if type(number) is not int or not 1<=number<=365 or not any(
        _number(t)==number for t in tokens if t.isdecimal() or t in _NUMBERS):
        raise ValueError('Ungrounded session number')
    return number


def _clarified_user_turns(history):
    """Stop at any completed, interrupted or unrelated turn. Never use assistant prose."""
    import json
    turns = []
    results = []
    for message in reversed(history):
        if message.role == 'tool':
            results.append(message)
        elif message.role == 'user':
            if not 1 <= len(results) <= 2:
                break
            try:
                result = json.loads(results[0].text)
                if len(results) == 2:
                    first = json.loads(results[1].text)
                    if not isinstance(first, dict) or first.get('status') not in ('needs_calendar_time','needs_business_clarification'):
                        break
            except ValueError:
                break
            if not isinstance(result, dict) or result.get('status') != 'clarification_request':
                break
            turns.append(message.text)
            results.clear()
    return '\n'.join(reversed(turns))


def native_tool_analysis(call, request, allowed_tools, *, proposals=False, controls=False):
    """Adapt grounded arguments to the existing validated semantic bridge."""
    import json
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.personal_assistant.schema import Entities, Temporal, Operation, Interpretation, MemoryUnderstanding
    from app.personal_assistant.understanding import guard, quoted_span, UnderstandingError
    from app.personal_assistant.semantic_roles import grounded_native_value, grounded_semantic_span, grounded_selector_span
    definition = next((t for t in native_tool_definitions(allowed_tools, proposals=proposals, controls=controls)
                       if t['function']['name'] == call.name), None)
    if definition is None:
        raise ValueError('Tool is not authorized for this session')
    args = json.loads(call.arguments)
    if call.name == 'event_delete_proposal':
        from app.services.calendar_voice import CalendarVoiceWorkflow
        from app.personal_assistant.semantic_roles import _CALENDAR_NEGATION,has_explicit_question_or_conditional_form
        import re
        # Reuse the existing action admission as a destructive-operation veto,
        # not as a router: a tool label cannot turn an unclear/edit utterance
        # into authorization to propose deletion.
        flow=CalendarVoiceWorkflow()
        source=flow.routing_source(request.transcript)
        removal=flow._removal_action(flow._command(source))
        if (not removal or flow._calendar_intent(request.transcript)=='update'
                or has_explicit_question_or_conditional_form(source)
                or re.search(_CALENDAR_NEGATION,source[:removal.end()],re.I)):
            raise UnderstandingError('unclear_calendar_delete_action')
    import re as _re
    permitted = definition['function']['parameters']['properties']
    if call.name=='planning_query' and args.get('period_text')=='':
        from app.services.calendar_voice import CalendarVoiceWorkflow
        calendar=CalendarVoiceWorkflow()
        actual=calendar._pa08_window(calendar._fold(request.transcript),request.transcript,default_today=False)
        if actual:args['period_text']=request.transcript
        else:args.pop('period_text')
    if call.name=='plan_create_proposal' and 'required_window_text' in args:
        from app.services.calendar_voice import CalendarVoiceWorkflow
        window=grounded_native_value(args.pop('required_window_text'),request.transcript)
        if request.transcript.count(window)==1:
            a=request.transcript.index(window)
            left=max((request.transcript.rfind(mark,0,a) for mark in (',',';','.','\n')),default=-1)+1
            right=min((p for mark in (',',';','.','\n')
                       if (p:=request.transcript.find(mark,a+len(window)))>=0),default=len(request.transcript))
            window=request.transcript[left:right].strip()
        clocks=list(_re.finditer(CalendarVoiceWorkflow._CLOCK,window,_re.I))
        if len(clocks)!=2:
            raise UnderstandingError('required_window_needs_two_clocks')
        detail=dict(args.get('planning') or {})
        candidate={'evidence':window,'start':clocks[0][0],'end':clocks[1][0]}
        if detail.get('required_window') not in (None,candidate):
            raise UnderstandingError('conflicting_required_window')
        detail['required_window']=candidate
        args['planning']=detail
    if call.name=='plan_create_proposal':
        for field in ('wake_evidence','sleep_evidence','clear_window_evidence'):
            if field not in args:continue
            details=dict(args.get('planning') or {})
            value=args.pop(field)
            if field in details and details[field]!=value:
                raise ValueError('Conflicting Planning evidence representations')
            details[field]=value
            args['planning']=details
        for alias in ('plan_type','planning_type'):
            if alias not in args:continue
            kind=args.pop(alias)
            details=args.get('planning') or {}
            kinds=permitted['planning']['properties']['planning_type']['enum']
            if (kind not in kinds or not isinstance(details,dict)
                    or ('planning_type' in details and details['planning_type']!=kind)):
                raise ValueError('Conflicting Planning type representations')
            args['planning']={**details,'planning_type':kind}
    if call.name == 'plan_update_proposal' and ('changes' in args or 'change_details' in args):
        patch = args.pop('changes', None) or args.pop('change_details')
        if isinstance(patch, dict) and args.get('session_number'):
            for alias, field in (('start_text', 'start'), ('end_text', 'end')):
                if alias in patch:
                    if field in patch and patch[field] != patch[alias]:
                        raise ValueError('Conflicting Planning time representations')
                    patch[field] = patch.pop(alias)
        mutable = set(permitted) - {'target_query', 'query', 'reference_text'}
        if (not isinstance(patch, dict) or not patch or set(patch) - mutable
                or any(key in args and args[key] != value for key, value in patch.items())):
            raise ValueError('Conflicting or unauthorized Planning patch fields')
        args.update(patch)
    if call.name in ('event_update_proposal', 'event_delete_proposal') and 'target_query' in args and 'target_query' not in permitted:
        if 'reference_text' in permitted and not args.get('reference_text'):
            args['reference_text'] = args.pop('target_query')
        else:
            args.pop('target_query')
    if set(args) - set(permitted):
        raise ValueError('Tool arguments must quote this user turn')
    if (call.name in ('event_update_proposal', 'event_delete_proposal')
            and ('target_selector' not in args or args['target_selector'] == {})
            and (args.get('reference_text') or args.get('scope_text'))):
        from app.personal_assistant.semantic_roles import extract_calendar_roles, grounded_calendar_title
        _ref_key = 'reference_text' if args.get('reference_text') else 'scope_text'
        reference = quoted_span(args[_ref_key], request.transcript)
        title = grounded_calendar_title(extract_calendar_roles(reference, 'query'), reference)
        if not title and _ref_key == 'scope_text':
            stripped = _re.sub(r'^(?:toàn\s+bộ\s+)?(?:chuỗi\s+)?(?:lịch\s+|sự\s+kiện\s+)?', '', reference, flags=_re.I).strip(' .!?,')
            if stripped:
                title = stripped
        if title and call.name == 'event_update_proposal':
            from app.services.calendar_voice import CalendarVoiceWorkflow
            split = CalendarVoiceWorkflow()._split_saved_update(request.transcript)
            if split and title.casefold() not in split[0].casefold():
                raise ValueError('Replacement value is not an existing-event selector')
        args['target_selector'] = {'title': title} if title else {}
        if title and _ref_key == 'reference_text':
            args.pop('reference_text')
    if call.name in ('plan_update_proposal', 'plan_delete_proposal', 'planning_query',
                     'task_query','task_progress_query','task_unfinished_query','task_update_proposal'):
        if isinstance(args.get('reference_text'), str) and args['reference_text'].strip().isdigit() and args['reference_text'].strip() not in request.transcript:
            args.pop('reference_text', None)
        target = args.get('target_query')
        try:
            grounded = isinstance(target, str) and quoted_span(target, request.transcript).casefold() == target.casefold()
        except UnderstandingError:
            grounded = False
        # Web sends the whole question in query. Only target_query names a plan.
        explicit_target = (call.name in ('planning_query', 'task_unfinished_query')
                           and args.get('attribute', 'summary') == 'summary'
                           and getattr(getattr(request, 'key', None), 'device_id', None) == 'web'
                           and request.tool_choice == 'required')
        if not grounded and isinstance(args.get('query'), str) and not explicit_target:
            try:
                quote = quoted_span(args['query'], request.transcript)
                if quote.casefold() == args['query'].casefold() and len(quote) <= 255:
                    args['target_query'] = quote
            except UnderstandingError:
                pass
    if call.name in ('schedule_query', 'memory_query', 'memory_update_proposal', 'memory_delete_proposal', 'reminder_update_proposal'):
        from app.services.calendar_voice import CalendarVoiceWorkflow
        target = args.get('target_query')
        try:
            grounded = isinstance(target, str) and quoted_span(target, request.transcript).casefold() == target.casefold()
        except UnderstandingError:
            grounded = False
        if call.name == 'schedule_query' and isinstance(target, str) and CalendarVoiceWorkflow._fold(target) in CalendarVoiceWorkflow._QUERY_CATEGORY_TARGETS:
            grounded = False
            args.pop('target_query', None)
        if call.name in ('memory_update_proposal', 'memory_delete_proposal') and isinstance(target, str):
            from app.services.voice_memory import _is_generic_category_target
            if _is_generic_category_target(target, args.get('category', 'all')):
                grounded = False
        if call.name == 'memory_query' and args.get('category', 'all') in ('all', 'personal_information', 'addressing'):
            from app.services.voice_memory import _profile_query_fields
            fields = _profile_query_fields(request.transcript)
            if len(fields) == 1 and len(request.transcript) <= 255:
                if args.get('category') == 'addressing' or not grounded:
                    args['target_query'] = request.transcript
                    args['category'] = 'personal_information'
                    grounded = True
        if call.name == 'memory_query' and args.get('category') in ('preference', 'habit') and not grounded:
            from app.services.voice_memory import _is_generic_category_target
            if _is_generic_category_target(request.transcript, args['category']) and len(request.transcript) <= 255:
                args['target_query'] = request.transcript
                grounded = True
        if not grounded and isinstance(args.get('query'), str) and not (
                (call.name == 'memory_query' and args.get('category', 'all') == 'all') or
                (call.name == 'schedule_query' and getattr(getattr(request, 'key', None), 'device_id', None) == 'web'
                 and request.tool_choice == 'required')):
            try:
                quote = quoted_span(args['query'], request.transcript)
                if quote.casefold() == args['query'].casefold() and len(quote) <= 255:
                    if call.name == 'schedule_query':
                        from app.personal_assistant.semantic_roles import extract_calendar_roles, grounded_calendar_title
                        quote = grounded_calendar_title(extract_calendar_roles(quote, 'query'), quote)
                    if quote and CalendarVoiceWorkflow._fold(quote) not in CalendarVoiceWorkflow._QUERY_CATEGORY_TARGETS:
                        args['target_query'] = quote
                        grounded = True
            except UnderstandingError:
                try:
                    from app.personal_assistant.semantic_roles import grounded_selector_span
                    span_src = request.transcript
                    if call.name == 'memory_update_proposal':
                        _m_split = _re.split(r'\s+thành\s+', request.transcript, maxsplit=1, flags=_re.I)
                        if len(_m_split) == 2 and _m_split[0].strip():
                            span_src = _m_split[0]
                    # A mutation target must account for all content words;
                    # a partial search overlap is not evidence for a different
                    # personal attribute or preference selected by the model.
                    quote = (grounded_semantic_span(args['query'], span_src)
                             if call.name in ('memory_update_proposal','memory_delete_proposal')
                             else grounded_selector_span(args['query'], span_src))
                    if quote and len(quote) <= 255 and CalendarVoiceWorkflow._fold(quote) not in CalendarVoiceWorkflow._QUERY_CATEGORY_TARGETS:
                        args['target_query'] = quote
                        grounded = True
                except UnderstandingError:
                    pass
        if call.name == 'memory_update_proposal' and not grounded and _re.search(r'\s+thành\s+', request.transcript, _re.I):
            from app.services.voice_memory import _profile_query_fields
            _left = _re.split(r'\s+thành\s+', request.transcript, maxsplit=1, flags=_re.I)[0].strip()
            if _left and len(_profile_query_fields(_left)) == 1 and len(_left) <= 255:
                args['target_query'] = _left
                grounded = True
    if call.name=='task_update_proposal' and not args.get('session_number'):
        ordinal=_task_ordinal(request.transcript)
        if ordinal is not None:args['session_number']=ordinal
    if call.name=='task_update_proposal' and args.get('session_number'):
        _verified_session_number(args['session_number'],args.get('session_evidence',''),request.transcript)
        names=list(_re.finditer(r'"([^"\n]+)"|“([^”\n]+)”',request.transcript))
        if len(names)==1 and names[0][0] in (args.get('target_query') or ''):
            args['target_query']=next(g for g in names[0].groups() if g is not None)
        if not args.get('target_query') and len(request.transcript)<=500:
            args['target_query']=next(g for g in names[0].groups() if g is not None) if len(names)==1 else request.transcript.strip(' .!?')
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
        previous = _clarified_user_turns(request.history)
        selectors=('title', 'period_text')
        if (previous and len(previous)+1+len(source)<=16000
                and (call.name=='plan_create_proposal' or
                     any(isinstance(args.get(k),str) and args[k].strip()
                         and args[k].casefold() not in source.casefold()
                         and args[k].casefold() in previous.casefold() for k in selectors))):
            source=previous+chr(10)+source
    planning = None
    if call.name=='task_update_proposal' and args.get('session_evidence'):
        evidence=quoted_span(args['session_evidence'],source)
        if evidence.casefold()!=args['session_evidence'].casefold():raise ValueError('Ungrounded task selector evidence')
    if call.name=='task_update_proposal' and 'session_number' in args:
        planning={'session_number':_verified_session_number(args['session_number'],args.get('session_evidence',''),source)}
    if call.name=='planning_query':
        planning={k:args[k] for k in ('attribute','status','period_text','source') if k in args}
        ordinal=_task_ordinal(request.transcript)
        if ordinal is not None:
            planning['session_number']=ordinal
            if planning.get('attribute','summary')=='summary':
                planning['attribute']='sessions'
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
            if not evidence and call.name == 'plan_update_proposal' and type(number) is int:
                from app.services.calendar_voice import CalendarVoiceWorkflow
                if _re.search(rf'\bbuoi (?:thu )?{number}\b', CalendarVoiceWorkflow._fold(source)):
                    evidence = source
            planning['session_number']=_verified_session_number(number,evidence,source)
        if 'session_number' not in planning and call.name == 'plan_update_proposal':
            ev = planning.get('session_evidence') or planning.get('scope_text') or source
            if ev:
                from app.services.calendar_voice import CalendarVoiceWorkflow
                m_sess = _re.search(r'\bbuoi (?:thu )?(\d{1,3})\b', CalendarVoiceWorkflow._fold(ev))
                if m_sess and 1 <= int(m_sess[1]) <= 365 and _re.search(rf'\bbuoi (?:thu )?{int(m_sess[1])}\b', CalendarVoiceWorkflow._fold(source)):
                    planning['session_number'] = int(m_sess[1])
        if 'cancel_scope' in args:
            if verified_cancel and verified_cancel['cancel_scope']!=args['cancel_scope']:
                raise ValueError('Planning cancellation scope contradicts user evidence')
            if not planning.get('scope_text') and len(source)<=255 and call.name=='plan_delete_proposal':
                if verified_cancel and verified_cancel['cancel_scope']==args['cancel_scope']:
                    planning['scope_text']=source
            if args['cancel_scope'] not in ('remaining','session') or not planning.get('scope_text'):
                raise ValueError('Planning cancellation scope needs quoted evidence')
            planning['cancel_scope']=args['cancel_scope']
        if call.name == 'plan_delete_proposal' and verified_cancel:
            if 'cancel_scope' not in planning and verified_cancel.get('cancel_scope') in ('remaining', 'session'):
                planning['cancel_scope'] = verified_cancel['cancel_scope']
                planning.setdefault('scope_text', source[:255])
            if 'session_number' not in planning and verified_cancel.get('session_number') is not None:
                planning['session_number'] = verified_cancel['session_number']
                planning.setdefault('session_evidence', source[:255])
        if call.name=='plan_create_proposal':
            from app.personal_assistant.planning_semantic import _PlanningDetails,_PERIOD_WORDS
            from app.personal_assistant.confirmation import normalize_confirmation
            details=dict(args.get('planning') or {'planning_type':'date_range'})
            details.setdefault('planning_type', 'date_range')
            if 'preferred_period' in details:
                pp = details.pop('preferred_period')
                if not args.get('preferred_period') and isinstance(pp, str):
                    args['preferred_period'] = pp
            period=details.get('required_period')
            if period is not None and not isinstance(period,str):
                raise ValueError('Planning required_period must be a period name')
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
            if isinstance(value, dict):
                value = {k: v for k, v in value.items() if not (isinstance(v, str) and not v.strip())}
            parsed = model.model_validate(value)
            dumped = parsed.model_dump(exclude_none=True)
            dropped = set()
            for field, text in dumped.items():
                try:
                    quote = quoted_span(text, source)
                    if quote.casefold()!=text.casefold():raise UnderstandingError('Non-contiguous calendar evidence')
                except UnderstandingError:
                    if model is UpdateSelector and field == 'title':
                        try:
                            quote = grounded_selector_span(text, source)
                            setattr(parsed, field, quote)
                            continue
                        except UnderstandingError:
                            pass
                    if model is UpdateSelector and field == 'time_text' and any(
                            k in dumped for k in ('title', 'date_text')):
                        dropped.add(field)
                        continue
                    if (model is UpdateSelector and field == 'date_text' and 'title' in dumped
                            and call.name == 'event_delete_proposal' and args.get('occurrence_scope') == 'series'):
                        dropped.add(field)
                        continue
                    if model is UpdateChanges and field == 'end_text' and 'start_text' in dumped:
                        from app.services.calendar_voice import CalendarVoiceWorkflow
                        if not CalendarVoiceWorkflow()._parse(source, partial=True).get('ends_at'):
                            dropped.add(field)
                            continue
                    if field not in ('start_text','end_text'):raise
                    from app.services.calendar_voice import CalendarVoiceWorkflow
                    import re
                    flow=CalendarVoiceWorkflow()
                    actual=flow._parse(source,partial=True)
                    match=re.fullmatch(flow._CLOCK,text,re.I)
                    expected=actual.get('starts_at' if field=='start_text' else 'ends_at')
                    clock=flow._clock_value(*match.groups(),explicit_24h=':' in text) if match else None
                    if not clock:
                        raise
                    if expected and expected[11:16]==f'{clock[0]:02d}:{clock[1]:02d}':
                        grounded_native_value(text,source,independent=True)
                        quote=text
                    elif model is UpdateChanges:
                        src_clocks = [m for m in re.finditer(flow._CLOCK, source, re.I)
                                      if flow._clock_value(*m.groups(), explicit_24h=':' in m[0]) == clock]
                        if not src_clocks:
                            raise
                        quote = src_clocks[-1][0]
                        setattr(parsed, field, quote)
                        continue
                    else:
                        raise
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
            if dropped:
                parsed = model.model_validate({k: v for k, v in parsed.model_dump(exclude_none=True).items() if k not in dropped})
            return parsed
        selector = grounded_fields(UpdateSelector, args.get('target_selector', {}))
        if call.name == 'event_delete_proposal' and not selector.title:
            from app.services.calendar_voice import CalendarVoiceWorkflow
            parsed_del = CalendarVoiceWorkflow()._parse_delete_selector(source)
            if parsed_del.target_selector.title:
                selector = UpdateSelector(
                    title=parsed_del.target_selector.title,
                    date_text=selector.date_text,
                    time_text=selector.time_text,
                )
        if call.name == 'event_delete_proposal' and selector.date_text:
            from app.services.calendar_voice import CalendarVoiceWorkflow
            flow = CalendarVoiceWorkflow()
            start, _, _ = flow._saved_range(flow._fold(selector.date_text))
            if start is None:
                parsed = flow._parse_delete_selector(source)
                title = parsed.target_selector.title or ''
                if (parsed.can_lookup and not parsed.target_selector.date_text
                        and selector.date_text.casefold() in title.casefold()
                        and (not selector.title or selector.title.casefold() in title.casefold())):
                    selector.title, selector.date_text = title, None
        reference = args.get('reference_text')
        if reference:
            reference = grounded_fields(UpdateSelector, {'title':reference}).title
        if call.name == 'event_update_proposal':
            changes = grounded_fields(UpdateChanges, args.get('changes', {}))
            if not changes.scope_text and len(source) <= 255:
                from app.services.calendar_voice import CalendarVoiceWorkflow
                _, verified_scope, _ = CalendarVoiceWorkflow._saved_occurrence_scope(source)
                if verified_scope:
                    changes.scope_text = source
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
            from app.services.calendar_voice import CalendarVoiceWorkflow
            _, verified_scope, scope_evidence = CalendarVoiceWorkflow._saved_occurrence_scope(source)
            if scope is None and verified_scope:
                scope, evidence = verified_scope, evidence or scope_evidence
            if scope and not evidence and verified_scope == scope:
                evidence = scope_evidence
            if scope == 'single' and not evidence:
                scope = None  # An unstated occurrence scope must still be clarified.
            if scope:
                if not evidence: raise ValueError('Occurrence scope needs user evidence')
                try:
                    evidence = grounded_fields(UpdateSelector, {'title':evidence}).title
                except UnderstandingError:
                    if verified_scope == scope and scope_evidence:
                        evidence = grounded_fields(UpdateSelector, {'title':scope_evidence}).title
                    else:
                        raise
                if verified_scope is not None and verified_scope != scope: raise ValueError('Unverified occurrence scope')
                if verified_scope is None: scope = None
            calendar_delete = CalendarDeleteProposal(intent='calendar.delete',scope='single',
                target_selector=selector,reference=reference,explicit_name=bool(selector.title),
                explicit_name_evidence=selector.title,action_evidence=source[:255],
                occurrence_scope=scope,occurrence_scope_evidence=evidence,evidence=[],
                ambiguities=[] if any(selector.model_dump(exclude_none=True).values()) else [
                    {'field':'target_selector','evidence':source[:255]}])
        fields = ()
    values = {k: args[k] for k in fields if k in args}
    if call.name == 'plan_create_proposal' and getattr(request, 'history', None):
        prior_parts = []
        for m in request.history:
            if getattr(m, 'role', None) == 'user':
                mt = getattr(m, 'text', None) or getattr(m, 'content', None)
                if isinstance(mt, str):
                    prior_parts.append(mt)
            elif isinstance(getattr(m, 'user', None), str):
                prior_parts.append(m.user)
        prior_user = '\n'.join(prior_parts)
        if prior_user:
            for k in ('query', 'title', 'goal', 'target_query', 'start', 'end', 'deadline', 'period_text'):
                v = args.get(k)
                if (isinstance(v, str) and v.strip()
                        and v.casefold() not in source.casefold()
                        and v.casefold() in prior_user.casefold()):
                    args.pop(k, None)
                    values.pop(k, None)
    if (call.name == 'plan_update_proposal' and not args.get('title')
            and isinstance(args.get('target_query'), str)
            and not any(args.get(k) for k in ('start', 'end', 'deadline', 'session_count'))):
        from app.services.calendar_voice import CalendarVoiceWorkflow
        if 'doi ten' in CalendarVoiceWorkflow._fold(source) and 'thanh' in CalendarVoiceWorkflow._fold(source):
            for _cand_key in ('content', 'query'):
                _cand_val = args.get(_cand_key)
                if isinstance(_cand_val, str) and _cand_val.casefold() != args['target_query'].casefold():
                    try:
                        values['title'] = quoted_span(_cand_val, source)
                        break
                    except UnderstandingError:
                        pass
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
                if not value.strip() or len(value) > 300:
                    raise ValueError('Ungrounded planning date')
                try:
                    quote = quoted_span(value, source)
                    if quote.casefold() != value.casefold():
                        if field == 'title' and call.name in ('plan_create_proposal', 'plan_update_proposal'):
                            quote = grounded_semantic_span(value, source)
                            semantic_grounded = True
                        elif (field == 'target_query' and call.name in (
                                'memory_update_proposal', 'memory_delete_proposal',
                                'event_update_proposal', 'event_delete_proposal',
                                'plan_create_proposal', 'plan_update_proposal', 'plan_delete_proposal',
                                'planning_query', 'reminder_update_proposal')):
                            target_src = source
                            if call.name == 'memory_update_proposal':
                                import re as _re_mem
                                head = _re_mem.split(r'\b(?:thành|sang)\b', source, maxsplit=1, flags=_re_mem.I)[0]
                                if head.strip():
                                    target_src = head
                            try:
                                quote = grounded_selector_span(value, target_src)
                            except UnderstandingError:
                                quote = grounded_selector_span(value, source)
                            semantic_grounded = True
                        elif (call.name in ('memory_update_proposal', 'memory_create_proposal') and field == 'content'
                                and args.get('category') == 'personal_information'):
                            quote = grounded_selector_span(value, source)
                            semantic_grounded = True
                except UnderstandingError:
                    quote = None
                if quote and quote.casefold() == value.casefold():
                    values[field] = {'raw': quote}
                elif call.name == 'plan_update_proposal' and args.get('session_number') and field in ('start', 'end'):
                    # Independent quoted date/clock facts are not an authoritative
                    # rewritten timestamp. Let the existing Calendar parser below
                    # resolve the complete, uniquely identified user session edit.
                    grounded_native_value(value, source, independent=True)
                    values.pop(field)
                else:
                    raise ValueError('Ungrounded planning date')
    if call.name == 'schedule_query' and values.get('target_query'):
        from app.services.calendar_voice import CalendarVoiceWorkflow
        from app.personal_assistant.semantic_roles import extract_calendar_roles
        flow = CalendarVoiceWorkflow()
        window = flow._pa08_window(flow._fold(source), source)
        roles = extract_calendar_roles(source, 'query', flow._calendar_temporal_spans(source, window[2]))
        kinds = {role.role for role in roles.roles}
        if {'BUSINESS_ACTION', 'OBJECT_TYPE'} <= kinds and not kinds.intersection({
                'TARGET_ENTITY', 'CONTEXT_REFERENCE', 'AMBIGUITY', 'NEGATION'}):
            # An evidenced whole-schedule request has no title selector. A
            # model's redundant category label must not become an event name.
            values.pop('target_query')
    if call.name in ('plan_create_proposal', 'plan_update_proposal') and isinstance(values.get('goal'), str):
        try:
            values['goal'] = quoted_span(values['goal'], source)
        except UnderstandingError:
            try:
                values['goal'] = grounded_semantic_span(values['goal'], source)
            except UnderstandingError:
                # Locate a unique existing user span, never write the model's
                # repaired spelling. Proposal readback retains the user's words.
                values['goal'] = grounded_native_value(values['goal'],source,approximate_title=True)
                original_goal = args.get('goal')
                if isinstance(values.get('title'),str) and isinstance(original_goal,str):
                    try:
                        if grounded_semantic_span(values['title'],original_goal) == original_goal:
                            values['title'] = values['goal']
                    except UnderstandingError:
                        pass
    for field in ('target_query', 'title', 'content'):
        if field in values:
            value = values[field]
            if not isinstance(value, str) or not value:
                raise ValueError('Ungrounded field')
            semantic_grounded = False
            if controls and field == 'title' and call.name == 'event_create_proposal':
                from app.services.calendar_voice import CalendarVoiceWorkflow
                from app.personal_assistant.confirmation import normalize_confirmation as _norm_title
                _cmd_titles = ('tao lich', 'dat lich', 'them lich', 'lap lich', 'lich', 'su kien', 'tao su kien')
                _cand = args.get('query') if isinstance(args.get('query'), str) and _norm_title(args['query']) not in _cmd_titles else None
                try:
                    quote = grounded_native_value(value, source, approximate_title=True,
                        candidate=_cand,
                        annotation_validator=CalendarVoiceWorkflow.grounded_clock_annotation)
                    if request.history and quote.casefold() not in request.transcript.casefold():
                        from app.personal_assistant.semantic_roles import calendar_named_title
                        named=calendar_named_title(source,separate_temporal_tail=True)
                        original_title=source[slice(*named[1])] if named else None
                        if original_title and quote.casefold() in original_title.casefold():
                            quote=original_title
                except UnderstandingError as error:
                    if getattr(error, 'grounded_value', None) and _norm_title(error.grounded_value) not in _cmd_titles:
                        error.grounded_entities = {'title': error.grounded_value}
                    raise
            else:
                try:
                    quote = quoted_span(value, source)
                    if quote.casefold() != value.casefold():
                        if field == 'title' and call.name in ('plan_create_proposal', 'plan_update_proposal'):
                            quote = grounded_semantic_span(value, source)
                            semantic_grounded = True
                        elif (field == 'target_query' and call.name in (
                                'memory_update_proposal', 'memory_delete_proposal',
                                'event_update_proposal', 'event_delete_proposal',
                                'plan_create_proposal', 'plan_update_proposal', 'plan_delete_proposal',
                                'planning_query', 'reminder_update_proposal')):
                            target_src = source
                            if call.name == 'memory_update_proposal':
                                import re as _re_mem
                                head = _re_mem.split(r'\b(?:thành|sang)\b', source, maxsplit=1, flags=_re_mem.I)[0]
                                if head.strip():
                                    target_src = head
                            try:
                                quote = grounded_selector_span(value, target_src)
                            except UnderstandingError:
                                quote = grounded_selector_span(value, source)
                            semantic_grounded = True
                        elif (call.name in ('memory_update_proposal', 'memory_create_proposal') and field == 'content'
                                and args.get('category') == 'personal_information'):
                            quote = grounded_selector_span(value, source)
                            semantic_grounded = True
                except UnderstandingError:
                    if (field == 'title' and call.name in ('plan_create_proposal', 'plan_update_proposal')):
                        try:
                            quote = grounded_semantic_span(value, source)
                            semantic_grounded = True
                        except UnderstandingError:
                            if call.name == 'plan_create_proposal' and (values.get('goal') or values.get('target_query')):
                                values.pop(field, None)
                                continue
                            raise
                    elif (field == 'target_query' and call.name in (
                            'memory_update_proposal', 'memory_delete_proposal',
                            'event_update_proposal', 'event_delete_proposal',
                            'plan_create_proposal', 'plan_update_proposal', 'plan_delete_proposal',
                            'planning_query', 'reminder_update_proposal')):
                        target_src = source
                        if call.name == 'memory_update_proposal':
                            import re as _re_mem
                            head = _re_mem.split(r'\b(?:thành|sang)\b', source, maxsplit=1, flags=_re_mem.I)[0]
                            if head.strip():
                                target_src = head
                        try:
                            quote = grounded_selector_span(value, target_src)
                        except UnderstandingError:
                            quote = grounded_selector_span(value, source)
                        semantic_grounded = True
                    elif (call.name in ('memory_update_proposal', 'memory_create_proposal') and field == 'content'
                            and args.get('category') == 'personal_information'):
                        quote = grounded_selector_span(value, source)
                        semantic_grounded = True
                    elif call.name == 'memory_create_proposal' and field == 'content':
                        quote = grounded_native_value(value,source,approximate_title=True)
                        semantic_grounded = True
                    elif not (call.name == 'memory_update_proposal' and field == 'content'
                              and args.get('category') == 'habit'):
                        raise
                    else:
                        import re
                        from app.services.voice_memory import voice_memory_change
                        from app.services.calendar_voice import CalendarVoiceWorkflow
                        change = voice_memory_change(source, 'Asia/Ho_Chi_Minh')
                        canonical = change.operations[0].entities.content if change else None
                        if not canonical:
                            quote = grounded_selector_span(value, source)
                            semantic_grounded = True
                        else:
                            flow = CalendarVoiceWorkflow()
                            wanted = list(re.finditer(flow._CLOCK, value, re.I))
                            actual = list(re.finditer(flow._CLOCK, canonical, re.I))
                            residue = lambda text: ' '.join(re.sub(flow._CLOCK, '', text, flags=re.I).casefold().split())
                            if (len(wanted) != 1 or len(actual) != 1 or residue(value) != residue(canonical)
                                    or flow._clock_value(*wanted[0].groups(), explicit_24h=':' in wanted[0][0])
                                    != flow._clock_value(*actual[0].groups(), explicit_24h=':' in actual[0][0])):
                                quote = grounded_selector_span(value, source)
                                if quote.casefold() not in canonical.casefold():
                                    raise UnderstandingError('ungrounded_habit')
                                semantic_grounded = True
                            else:
                                value = quote = canonical
            if quote.casefold() != value.casefold() and not semantic_grounded and not (
                    controls and field == 'title' and call.name == 'event_create_proposal'):
                raise ValueError('Non-contiguous native field')
            if call.name == 'event_create_proposal' and field == 'title':
                from app.personal_assistant.confirmation import normalize_confirmation as _norm_title
                if _norm_title(quote) in ('tao lich', 'dat lich', 'them lich', 'lap lich', 'lich', 'su kien', 'tao su kien'):
                    values.pop(field, None)
                    continue
            values[field] = quote
    if call.name == 'plan_create_proposal' and 'target_query' in values and values.get('goal'):
        # Promote only after the shared selector grounding has normalized the
        # model's descriptive alias back to original user words.
        if not values.get('title'):
            alias=values['target_query']
            prefix=source[:source.find(alias)].rstrip().casefold()
            named=prefix.endswith(('tên','tên là'))
            values['title'] = alias if named or alias.casefold()==values['goal'].casefold() else values['goal']
            candidate=args.get('query')
            if isinstance(candidate,str) and values['title'].casefold() in candidate.casefold():
                try:
                    full=quoted_span(candidate,source)
                    if full.casefold()==candidate.casefold():values['title']=full
                except UnderstandingError:
                    pass
        values.pop('target_query', None)
    period = args.get('period_text')
    temporal_equivalent = False
    if period is not None:
        if not isinstance(period, str) or not period:
            raise ValueError('Ungrounded temporal evidence')
        try:
            if call.name == 'task_create_proposal':
                from app.personal_assistant.understanding import quoted_deadline_span
                quote = quoted_deadline_span(period, source)
            else:
                quote = grounded_native_value(period, source, independent=True) if controls and call.name == 'event_create_proposal' else quoted_span(period, source)
        except UnderstandingError as error:
            if controls and call.name == 'event_create_proposal':
                from app.services.calendar_voice import CalendarVoiceWorkflow
                calendar = CalendarVoiceWorkflow()
                user_time = calendar._parse(source, partial=True) or {}
                model_time = calendar._parse(period, partial=True) or {}
                from app.personal_assistant.understanding import absolute_date
                literal_date = absolute_date(period)
                if literal_date and not model_time.get('date'):
                    model_time = calendar._parse('ngày ' + period, partial=True) or {}
                keys = ('date', 'starts_at', 'ends_at', 'repeat_frequency', 'repeat_until', 'repeat_weekdays')
                temporal_equivalent = (bool(user_time.get('date'))
                    and bool(user_time.get('starts_at') or user_time.get('ends_at'))
                    and not any(user_time.get(k) or model_time.get(k) for k in ('invalid', 'negated', 'unclear_time'))
                    and all(user_time.get(k) == model_time.get(k) for k in keys))
                if not temporal_equivalent:
                    error.grounded_entities = {k:v for k,v in values.items() if k == 'title'}
                    raise
                quote = source  # Only original user evidence reaches temporal normalization.
            elif call.name=='task_update_proposal' and (planning or {}).get('session_number'):
                # Lookup dates come from original user words, never a model's
                # inferred relative day for an independently verified ordinal.
                quote=None
                planning['lookup_from_source']=True
            else:
                error.grounded_entities = {k: v for k, v in values.items() if k == 'title'}
                raise
        if quote is None:
            period = None
        else:
            if call.name in ('planning_query','plan_create_proposal') and quote.casefold()!=period.casefold():
                from app.services.calendar_voice import CalendarVoiceWorkflow
                calendar=CalendarVoiceWorkflow()
                try:
                    wanted=calendar._pa08_window(calendar._fold('từ '+period),'từ '+period,default_today=False)
                    actual=calendar._pa08_window(calendar._fold('từ '+quote),'từ '+quote,default_today=False)
                except ValueError:
                    wanted=actual=None
                temporal_equivalent=bool(wanted and actual and wanted[:2]==actual[:2])
            if quote.casefold() != period.casefold() and call.name != 'task_create_proposal' and not temporal_equivalent:
                raise ValueError('Non-contiguous temporal evidence')
            period = quote
    if call.name == 'plan_create_proposal' and values.get('session_count') is not None and 'sessions_per_week' in values:
        from app.personal_assistant.planning_semantic import _verify_count, _RELATIVE_PERIOD, _number
        counts=Entities()
        _verify_count(counts,source.casefold())
        if counts.session_count==values['session_count'] and counts.sessions_per_week is None:
            # A grounded total does not imply a fixed weekly distribution.
            span=_RELATIVE_PERIOD.search(source.casefold())
            if (not span or span[2]!='tuần' or
                    _number(span[1])*values['sessions_per_week']!=counts.session_count):
                raise UnderstandingError('ungrounded_or_conflicting_session_count')
            values.pop('sessions_per_week')
    entities = Entities.model_validate(values)
    if call.name=='task_update_proposal' and (planning or {}).get('lookup_from_source'):
        entities.start=Temporal(raw=source)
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
            if entities.title is None:entities.title=entities.target_query
            entities.goal=entities.goal or entities.target_query
            entities=Entities.model_validate(entities.model_dump(exclude_none=True,exclude_defaults=True,exclude={'target_query'}))
        if entities.title and entities.goal:
            # Reuse the saved-plan category normalization, without changing a
            # user-supplied distinct name or substituting invented model text.
            normalized=entities.title.removeprefix('kế hoạch ').removeprefix('Kế hoạch ')
            if normalized.casefold()==entities.goal.casefold():
                entities.title=quoted_span(entities.goal,source)
        if entities.start is None or entities.end is None:
            from app.services.calendar_voice import CalendarVoiceWorkflow
            from app.personal_assistant.semantic_roles import calendar_evidence_projection
            flow=CalendarVoiceWorkflow()
            temporal_source = source
            if entities.title and source.count(entities.title)==1:
                title_start = source.index(entities.title)
                temporal_source = calendar_evidence_projection(source,
                    [(title_start,title_start+len(entities.title))])
            value=period or temporal_source
            phrases=[m[0] for m in flow._SAVED_RANGE.finditer(flow._fold(value))]
            spans=flow._calendar_temporal_spans(value,*phrases)
            if len(spans)<2 and value!=temporal_source:
                source_phrases=[m[0] for m in flow._SAVED_RANGE.finditer(flow._fold(temporal_source))]
                source_spans=flow._calendar_temporal_spans(temporal_source,*source_phrases)
                if len(source_spans)==2:
                    value,spans=temporal_source,source_spans
            window = None
            if len(spans)==2:
                range_text=value[spans[0][0]:spans[-1][1]]
                try:
                    window = flow._pa08_window(flow._fold('từ '+range_text),'từ '+range_text,default_today=False)
                except ValueError:
                    # The two date spans are still original grounded quotes.
                    # Restore only the omitted grammatical range prefix; the
                    # same resolver must verify the connector and date order.
                    normalized = 'từ ' + range_text
                    window = flow._pa08_window(flow._fold(normalized),normalized,default_today=False)
            if len(spans)==2 and window:
                entities.start=entities.start or Temporal(raw=value[slice(*spans[0])])
                entities.end=entities.end or Temporal(raw=value[slice(*spans[-1])])
            elif len(spans)==1 and entities.start is None:
                raw = value[slice(*spans[0])]
                if period and value==period:
                    entities.start=Temporal(raw=raw)
                else:
                    try:
                        verified_day=flow._pa08_window(flow._fold(raw),raw,default_today=False)
                    except ValueError:
                        verified_day=None
                    if verified_day:
                        entities.start=Temporal(raw=raw)
        if entities.end and entities.deadline and not entities.deadline.time:
            # One quoted range end is not evidence for an additional, stricter
            # deadline. Keep a separately stated third boundary untouched.
            from app.services.calendar_voice import CalendarVoiceWorkflow
            calendar=CalendarVoiceWorkflow()
            phrases=[m[0] for m in calendar._SAVED_RANGE.finditer(calendar._fold(source))]
            spans=calendar._calendar_temporal_spans(source,*phrases)
            try:
                range_text='từ '+source[spans[0][0]:spans[-1][1]] if len(spans)==2 else None
                range_window=calendar._pa08_window(calendar._fold(range_text),range_text,default_today=False) if range_text else None
            except ValueError:
                range_window=None
            if (range_window and (planning or {}).get('planning_type','date_range')!='deadline'
                    and entities.deadline.raw.casefold() in entities.end.raw.casefold()):
                entities.deadline=None
    if call.name.startswith('memory_') and call.name != 'memory_query' and entities.category is not None:
        category_schema = permitted.get('category', {})
        if entities.category not in category_schema.get('enum', ()):
            raise ValueError('Unsupported memory category')
    if call.name in ('schedule_query', 'planning_query') and period:
        from app.services.calendar_voice import CalendarVoiceWorkflow
        calendar = CalendarVoiceWorkflow()
        phrases = [match[0] for match in calendar._SAVED_RANGE.finditer(calendar._fold(period))]
        spans = calendar._calendar_temporal_spans(period, *phrases)
        normalized_period='từ '+period if temporal_equivalent else period
        if len(spans) == 2 and calendar._pa08_window(calendar._fold(normalized_period), normalized_period, default_today=False):
            entities.start = Temporal(raw=period[slice(*spans[0])])
            entities.end = Temporal(raw=period[slice(*spans[-1])])
            if call.name=='planning_query':planning['period_text']=normalized_period
    if period and entities.start is None and not (controls and call.name in ('event_create_proposal','plan_create_proposal')):
        if call.name == 'plan_update_proposal' and entities.deadline is None and entities.end is None:
            from app.services.calendar_voice import CalendarVoiceWorkflow
            if _re.search(r'\b(ket thuc|han chot|deadline)\b', CalendarVoiceWorkflow._fold(source)):
                entities.deadline = Temporal(raw=period)
            else:
                entities.start = Temporal(raw=period)
        else:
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
    if call.name=='task_update_proposal' and entities.status in ('completed','not_completed','not_started','in_progress','cancelled'):
        action='cancel' if entities.status=='cancelled' else 'set_status'
    operation = Operation(id='op1', intent=request.transcript[:300], source_text=source,
                          feature=feature, action=action, entities=entities, memory=memory,
                          calendar_update=calendar_update,calendar_delete=calendar_delete)
    operation.planning=planning
    if call.name=='plan_create_proposal':
        import re as _re
        if isinstance(planning, dict):
            planning = dict(planning)
            if 'preferred_period' in planning:
                pp = planning.pop('preferred_period')
                if not operation.entities.preferred_period and isinstance(pp, str):
                    operation.entities.preferred_period = pp
            rp = planning.get('required_period')
            rp_ev = planning.get('required_period_evidence')
            if rp and (
                (isinstance(rp_ev, str) and rp_ev in source
                 and not _re.search(r'\b(chỉ|bắt buộc|phải|không|tránh)\b', rp_ev.casefold())
                 and _re.search(r'\b(ưu tiên|thích|buổi)\b', rp_ev.casefold()))
                or (not rp_ev and 'ưu tiên' in source.casefold()
                    and not _re.search(r'\b(chỉ|bắt buộc|phải|không|tránh)\b', source.casefold()))
            ):
                if not operation.entities.preferred_period:
                    operation.entities.preferred_period = rp
                planning.pop('required_period', None)
                planning.pop('required_period_evidence', None)
            if not planning.get('planning_type'):
                planning['planning_type'] = 'date_range' if (operation.entities.start or operation.entities.end or operation.entities.deadline) else 'generic'
            operation.planning = planning
        from app.personal_assistant.planning_semantic import PlanningSemantic,_PlanningDetails
        analyzed,_=PlanningSemantic.validate_proposal(Interpretation(scope='pa',operations=[operation]),
            _PlanningDetails.model_validate(planning),source,datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')),
            'Asia/Ho_Chi_Minh',request.config.model)
        analyzed.operations[0].planning=planning
        analyzed.operations[0].entities=Entities.model_validate(analyzed.operations[0].entities.model_dump(exclude_none=True,exclude_defaults=True))
        return analyzed
    if feature=='PA-02' and action in ('create','update') and operation.entities.start:
        from app.services.calendar_voice import CalendarVoiceWorkflow
        calendar=CalendarVoiceWorkflow()
        temporal=operation.entities.start
        clocks=[m for m in _re.finditer(calendar._CLOCK,temporal.raw,_re.I)
                if any(c.isalpha() or c==':' for c in m[0])]
        if len(clocks)==1:
            match=clocks[0]
            clock=calendar._clock_value(*match.groups(),explicit_24h=':' in match[0])
            if clock:
                temporal.time=f'{clock[0]:02d}:{clock[1]:02d}'
    analysis = guard(Interpretation(scope='pa', operations=[operation]), source,
                     datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')), 'Asia/Ho_Chi_Minh', request.config.model)
    # Guard hydrates the full internal model. Restore sparse patch semantics
    # before the existing workflows inspect model_fields_set for allowed edits.
    for op in analysis.operations:
        op.entities = Entities.model_validate(op.entities.model_dump(exclude_none=True, exclude_defaults=True))
    return analysis
