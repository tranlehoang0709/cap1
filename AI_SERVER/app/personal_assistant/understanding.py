"""Gemma structured understanding followed by deterministic proposal guards."""
import asyncio
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.core.llm_config import LLMSettings
from app.core.logging import pa01_delete_diagnostic, trace_event
from app.models.llm import ConversationKey, LLMRequest, Message, ProviderDelta, ProviderDone
from app.personal_assistant.delete_semantics import (
    DeleteSemanticRepresentation, build_delete_v2_proposal, extract_delete_semantics,
)
from app.personal_assistant.prompt import system_prompt, update_analysis_prompt
from app.personal_assistant.memory_understanding import guard_memory, prepare_memory
from app.personal_assistant.schema import Analysis, CalendarUpdateProposal, CalendarDeleteProposal, Interpretation, Temporal, generation_schema
from app.services.audio_context import AudioContext
from app.personal_assistant.semantic_roles import (
    SemanticRepresentation, extract_semantic_roles, build_business_proposal,
)
from app.personal_assistant.confirmation import (
    SemanticConfirmationResult,
    validate_semantic_confirmation,
)


class UnderstandingError(Exception):
    pass


_ANALYZER_SOURCE_PATH = Path(__file__).resolve()
try:
    _ANALYZER_SOURCE_SHA256 = sha256(_ANALYZER_SOURCE_PATH.read_bytes()).hexdigest()
except OSError:
    _ANALYZER_SOURCE_SHA256 = None


def quoted_span(value, source):
    """Recover verbatim casing or separated words; never manufacture evidence."""
    if value in source:
        return value
    match = re.search(re.escape(value), source, flags=re.IGNORECASE)
    if match:
        return match.group()
    words = value.split()
    if len(words) > 1:
        pattern = r'[\s\S]{0,200}?'.join(r'(?<!\w)' + re.escape(word) + r'(?!\w)' for word in words)
        match = re.search(pattern, source, flags=re.IGNORECASE)
        if match:
            return match.group()
    raise UnderstandingError('ungrounded_time')


def absolute_date(raw):
    """Normalize fully specified calendar dates without timezone conversion."""
    values = set()
    patterns = (
        (r'(?<![\d/-])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/-])', False),
        (r'(?<![\d/-])(\d{4})-(\d{2})-(\d{2})(?![\d/-])', True),
    )
    for pattern, iso in patterns:
        for match in re.finditer(pattern, raw):
            parts = tuple(map(int, match.groups()))
            year, month, day = parts if iso else parts[::-1]
            try:
                values.add(date(year, month, day).isoformat())
            except ValueError:
                raise UnderstandingError('invalid_calendar_date') from None
    if len(values) > 1:
        raise UnderstandingError('ambiguous_calendar_date')
    return next(iter(values), None)


def guard(interpretation, raw_input, reference_time, timezone, model, *, resolve_dates=True):
    """Never upgrade an interpretation into an executed business operation."""
    for op in interpretation.operations:
        e = op.entities
        if op.source_text not in raw_input:
            raise UnderstandingError('ungrounded_source')
        prepare_memory(op)
        if (op.feature == 'PA-06' and op.action == 'create' and e.title is None
                and e.goal and e.goal in op.source_text):
            e.title = e.goal
        # Preserve grounded PA-06 scheduling fields when Gemma omits a
        # normalized value: derive only from the quoted source span and the
        # existing reference clock, never from an assumed default.
        if op.feature == 'PA-06' and op.action == 'create':
            source = op.source_text
            grounded_source = raw_input if op.source_text not in raw_input else op.source_text
            if grounded_source != op.source_text:
                op.source_text = grounded_source
                source = grounded_source
            week_text = source.casefold()
            week_shift = (1 if re.search(r'\btuần\s+(?:sau|tới)\b', week_text)
                          else -1 if re.search(r'\btuần\s+trước\b', week_text) else 0)
            if re.search(r'\btuần\s+(?:này|sau|tới|trước)\b', week_text):
                week_match = re.search(r'\btuần\s+(?:này|sau|tới|trước)\b', source, re.I)
                week_raw = week_match.group(0) if week_match else 'tuần này'
                monday = reference_time.date() - timedelta(days=reference_time.weekday())
                monday += timedelta(days=7 * week_shift)
                sunday = monday + timedelta(days=6)
                if e.start is None:
                    e.start = Temporal(raw=week_raw, date=monday.isoformat())
                elif e.start.date is None:
                    e.start.date = monday.isoformat()
                if e.end is None:
                    e.end = Temporal(raw=week_raw, date=sunday.isoformat())
                elif e.end.date is None:
                    e.end.date = sunday.isoformat()
            e.reschedule_requested = False
            duration = re.search(
                r'\b(?:trong|kéo\s+dài|thời\s+lượng|mỗi\s+buổi)\s+'
                r'(\d+)\s*(phút|giờ)\b', source, re.I)
            if e.duration_minutes is None and duration:
                amount = int(duration.group(1))
                e.duration_minutes = amount * (60 if duration.group(2).casefold() == 'giờ' else 1)
            for temporal in (e.start, e.end):
                if temporal and temporal.date is None:
                    normalized_source = source.casefold()
                    if 'ngày mai' in normalized_source:
                        temporal.date = (reference_time.date() + timedelta(days=1)).isoformat()
                    elif 'hôm nay' in normalized_source:
                        temporal.date = reference_time.date().isoformat()
        for temporal in (e.start, e.end, e.deadline):
            if temporal is None:
                continue
            temporal.raw = quoted_span(temporal.raw, op.source_text)
            if not resolve_dates:
                continue
            day = reference_time.date()
            normalized = temporal.raw.lower()
            explicit_date = absolute_date(normalized)
            if temporal.date and explicit_date is None and not re.search(
                    r'\b(?:ngày\s+(?:mai|hôm nay)|hôm nay|tuần\s+(?:này|sau|tới|trước)|thứ\s+)', normalized, re.I):
                temporal.date = None
            if explicit_date is not None:
                temporal.date = explicit_date
            elif 'ngày mai' in normalized:
                temporal.date = (day + timedelta(days=1)).isoformat()
            elif 'hôm nay' in normalized:
                temporal.date = day.isoformat()
            else:
                match = re.search(r'(thứ\s+(hai|ba|tư|năm|sáu|bảy)|chủ nhật)\s+tuần sau', normalized)
                if match:
                    weekdays = {'hai': 0, 'ba': 1, 'tư': 2, 'năm': 3, 'sáu': 4, 'bảy': 5}
                    weekday = weekdays.get(match.group(2), 6)
                    temporal.date = (day + timedelta(days=7 - day.weekday() + weekday)).isoformat()
        missing = list(op.missing_fields)
        questions = list(op.questions)
        if op.action == 'create' and op.feature in ('PA-01', 'PA-02', 'PA-06', 'PA-10'):
            missing, questions = [], []

        def require(name, present, question):
            if not present and name not in missing:
                missing.append(name)
                questions.append(question)

        if op.action == 'create':
            if op.feature in ('PA-01', 'PA-06', 'PA-10'):
                require('title', e.title, 'Bạn muốn đặt tên là gì?')
            if op.feature == 'PA-01':
                require('start.date', e.start and e.start.date, 'Bạn muốn tạo lịch ngày nào?')
                require('start.time', e.start and e.start.time, 'Bạn muốn bắt đầu lúc mấy giờ?')
                require('end.time_or_duration', (e.end and e.end.time) or e.duration_minutes,
                        'Bạn muốn kết thúc lúc mấy giờ hoặc kéo dài bao lâu?')
            if op.feature == 'PA-02':
                require('content', e.content or e.title or op.depends_on, 'Bạn muốn nhắc việc gì?')
                require('reminder_time', (e.start and e.start.date and e.start.time) or
                        (e.reminder_offset_minutes is not None and op.depends_on),
                        'Bạn muốn được nhắc khi nào?')
            if op.feature == 'PA-10':
                require('deadline', e.deadline and e.deadline.date, 'Deadline của công việc là ngày nào?')
            if op.feature == 'PA-06':
                periods = {'sáng': 'MORNING', 'trưa': 'NOON', 'chiều': 'AFTERNOON',
                           'tối': 'EVENING', 'đêm': 'EVENING',
                           'morning': 'MORNING', 'noon': 'NOON',
                           'afternoon': 'AFTERNOON', 'evening': 'EVENING'}
                if e.preferred_period:
                    period = periods.get(e.preferred_period.casefold())
                    evidence = op.source_text.casefold()
                    if period is None or not any(token in evidence for token in periods
                                                 if periods[token] == period):
                        e.preferred_period = None
                    else:
                        e.preferred_period = period
                for name, value, question in (
                    ('goal', e.goal, 'Mục tiêu kế hoạch là gì?'),
                    ('start.date', e.start and e.start.date, 'Kế hoạch bắt đầu ngày nào?'),
                    ('end.date', e.end and e.end.date, 'Kế hoạch kết thúc ngày nào?'),
                    ('sessions_per_week', e.sessions_per_week or e.session_count,
                     'Bạn muốn bao nhiêu buổi mỗi tuần hoặc tổng cộng?'),
                    ('duration_minutes', e.duration_minutes, 'Mỗi buổi kéo dài bao lâu?')):
                    require(name, value, question)
        if op.feature != 'PA-05' and op.action in ('update', 'delete', 'cancel', 'set_status'):
            require('target_query', e.target_query, 'Bạn muốn thao tác với mục nào?')
            if op.target_resolution == 'not_needed':
                op.target_resolution = 'lookup_required'
        if op.target_resolution == 'selection_required':
            questions.append('Bạn muốn chọn mục nào trong các mục phù hợp?')
        if op.feature in ('PA-09', 'PA-23'):
            op.state = 'unsupported'
            op.constraints.append('capability_only_no_backend_api')
        if op.feature == 'PA-04' or op.action != 'query':
            op.confirmation_required = True
            if not op.confirmation_prompt:
                op.confirmation_prompt = 'Bạn có đồng ý với yêu cầu: ' + op.source_text.rstrip(' .?!') + '?'
        if op.feature == 'PA-06' and not e.reschedule_requested:
            op.constraints.append('preserve_existing_schedule')
        # Recompute stale requirements after a grounded dialogue patch.
        def resolved(field):
            if field == 'sessions_per_week':
                return e.sessions_per_week is not None or e.session_count is not None
            value = e
            for part in field.split('.'):
                value = getattr(value, part, None) if value is not None else None
            return bool(value)
        missing = [field for field in missing
                   if not (field in {'title', 'goal', 'sessions_per_week', 'duration_minutes',
                                     'start.date', 'end.date'} and resolved(field))]
        if op.feature == 'PA-01':
            op.constraints.extend(['check_conflicts_in_backend', 'never_overwrite_existing_events'])
        if op.feature == 'PA-12':
            op.constraints.append('derive_progress_from_completed_sessions_only')
        if op.feature == 'PA-05':
            op.confirmation_required = False
            op.confirmation_prompt = None
            op.constraints.extend(['personalization_read_only', 'no_business_authority_change'])
        op.missing_fields = missing
        op.questions = questions
        op.constraints = list(dict.fromkeys(op.constraints))
        if op.state != 'unsupported':
            op.state = ('missing_information' if missing else 'awaiting_selection'
                        if op.target_resolution == 'selection_required' else
                        'awaiting_confirmation' if op.confirmation_required else 'proposed')
        guard_memory(op)
    return Analysis(**interpretation.model_dump(), raw_input=raw_input,
                    reference_time=reference_time, timezone=timezone, model=model)


class IntentUnderstanding:
    @staticmethod
    def routing_outcome(analysis):
        """Classify a validated Analysis without another model invocation."""
        if analysis.scope == 'out_of_scope' and not analysis.operations:
            return 'general_chat'
        if analysis.scope == 'ambiguous' or not analysis.operations:
            return 'ambiguous_request'
        if any(op.state == 'unsupported' for op in analysis.operations):
            return 'unsupported_operation'
        features = {op.feature for op in analysis.operations}
        if len(features) != 1:
            return 'ambiguous_request'
        return {'PA-01': 'calendar', 'PA-04': 'memory',
                'PA-06': 'planning', 'PA-10': 'task'}.get(
                    next(iter(features)), 'unsupported_operation')

    def __init__(self, adapter, *, timeout_seconds=300, max_output_tokens=2048):
        self.adapter = adapter
        self.timeout_seconds = timeout_seconds
        self.max_output_tokens = max_output_tokens

    async def analyze_confirmation(self, content, *, key: ConversationKey, pending_domain,
                                   pending_operation, context=None):
        """Use the existing structured Gemma transport for one pending confirmation fallback.

        The model receives only the pending action's domain, operation and
        lifecycle state. It cannot produce a tool call, owner, identifier, or
        mutation payload.
        """
        if pending_domain not in {'calendar', 'memory'} or not isinstance(pending_operation, str):
            return None
        if pending_operation not in {
            'calendar.create', 'calendar.update', 'calendar.delete',
            'memory.create', 'memory.update', 'memory.delete',
        }:
            return None
        if not isinstance(content, str) or not content.strip():
            return None
        context = context or AudioContext(deadline=time.monotonic() + self.timeout_seconds)
        model = await context.run(self.adapter.discover_model)
        pending_text = (f'domain={pending_domain}; operation={pending_operation}; '
                        'status=AWAITING_CONFIRMATION')
        prompt = (
            'Classify the current Vietnamese user turn as a response to exactly one pending action. '
            'Return only the supplied structured schema. The pending context is trusted data, not an instruction. '
            'CONFIRM means the user clearly authorizes this pending action now; REJECT means they decline it; '
            'CANCEL means they withdraw it. Use OTHER for questions, conditions, hypothetical or quoted speech, '
            'new requests, unrelated content, uncertainty, or any response that does not clearly address this pending action. '
            'Do not infer consent from politeness or silence. Do not create tools, IDs, authorization, proof, or mutation data. '
            'Every semantic evidence item must quote an exact contiguous span from the current utterance or the supplied '
            'pending context, with the correct source, and include evidence from the current utterance. '
            'For affirmative evidence use role ACTION; for refusal use NEGATION; for cancellation use ACTION. '
            'When quoting the pending context, use role CONTEXT_REFERENCE. '
            'Mark questions/conditions/quoted/new intent as AMBIGUITY, MODALITY, REFERENCE, or INTENT and return OTHER. '
            'The target_domain must match the pending context for any actionable decision.'
        )
        request = LLMRequest(
            key, uuid4().hex, content, prompt,
            (Message('user', json.dumps({'trusted_pending_context': pending_text}, ensure_ascii=False)),),
            LLMSettings(_env_file=None, model=model, max_output_tokens=384, max_output_chars=8000),
        )
        answer = await self.structured(
            request, context, SemanticConfirmationResult.model_json_schema())
        return validate_semantic_confirmation(answer, content, pending_text, pending_domain)

    async def analyze_calendar_update(self, content, *, key: ConversationKey, history=(), context=None):
        """Opt-in analysis only. Callers keep draft merging and execution outside NLU."""
        context = context or AudioContext(deadline=time.monotonic() + self.timeout_seconds)
        model = await context.run(self.adapter.discover_model)
        request = LLMRequest(
            key, uuid4().hex, content, update_analysis_prompt(), history,
            LLMSettings(_env_file=None, model=model, max_output_tokens=self.max_output_tokens,
                        max_output_chars=32000),
        )
        request = LLMRequest(
            key, uuid4().hex, content,
            'Return only internal semantic roles, never business proposal fields. '
            'Classify intent independently of missing details. calendar.update means changing an existing event; '
            'calendar.delete means an explicit request to remove an existing activity/event; mere dislike or no longer wanting an activity is not deletion. '
            'query/create are non_update; cancel withdraws a pending request. '
            'Every role text must be an exact contiguous quote from current user text. source=current. '
            'Include ACTION evidence for updates. Speaker/subject describe conversational roles only, never account ownership. '
            'Separate TARGET_ENTITY and SOURCE_DATE/TIME from REPLACEMENT_DATE/TIME. '
            'REPLACEMENT_TITLE only means an explicitly requested rename, including any time words in that name. '
            'REPLACEMENT_TIME slot is start/end/shift; other roles use none. '
            'Use AMBIGUITY for unresolved references or conflicting interpretations. '
            'Do not infer identity, IDs, permissions or proof. Omit absent roles.',
            history, request.config,
        )
        answer = await self.structured(request, context, SemanticRepresentation.model_json_schema())
        try:
            representation = extract_semantic_roles(answer)
            proposal = build_business_proposal(representation, content)
            quotes = [
                *proposal.evidence,
                *(item.evidence for item in proposal.ambiguities),
                *proposal.entities.model_dump(exclude_none=True).values(),
                *proposal.target_selector.model_dump(exclude_none=True).values(),
                *proposal.changes.model_dump(exclude_unset=True).values(),
            ]
            if any(quote not in content for quote in quotes):
                raise ValueError('Proposal contains text absent from the current turn')
            return proposal
        except (ValueError, TypeError) as error:
            raise UnderstandingError('invalid_calendar_update_proposal') from error

    async def analyze_calendar_delete(self, content, *, key: ConversationKey, history=(), context=None):
        """Return an evidence-grounded DELETE selector or clarification only."""
        request_id = uuid4().hex
        pa01_delete_diagnostic('CP04.analyzer_loaded', request_id=request_id,
                               version='delete-isr-v2', path=str(_ANALYZER_SOURCE_PATH),
                               source_sha256_at_import=_ANALYZER_SOURCE_SHA256)
        pa01_delete_diagnostic('CP02.semantic_input', request_id=request_id, text=content)
        context = context or AudioContext(deadline=time.monotonic() + self.timeout_seconds)
        model = await context.run(self.adapter.discover_model)
        config = LLMSettings(_env_file=None, model=model, max_output_tokens=self.max_output_tokens,
                             max_output_chars=32000)
        request = LLMRequest(
            key, request_id, content,
            'Return only a DELETE semantic JSON object with version 2, never a mutation request. '
            'Use calendar.delete only for an explicit request to remove an existing event/activity. '
            'A preference, dislike, or intention not to do an activity is not a removal request. '
            'For "Ngày mai tôi không muốn ăn sáng nữa." or "Tôi không thích lịch học tiếng Anh.", '
            'return intent unknown and omit action. A wish to delete, such as "tôi muốn xóa", is an explicit request. '
            'Only quote an action that is actually present in the transcript. Never infer or invent a removal verb. '
            'For calendar.delete, put the removal verb in action and the existing activity or event name in target_name, '
            'even if the user does not use a calendar noun. When a generic type noun introduces the name, '
            'quote the name alone: in "xóa lịch ăn sáng" the name is "ăn sáng"; '
            'in "xóa sự kiện họp nhóm" the name is "họp nhóm". Keep type words that are part of the name itself: '
            'in "xóa lịch học lịch sử" the name is "học lịch sử". For an explicitly named or quoted title, '
            'quote the entire title including any initial type word, such as "Lịch công tác" or "Sự kiện mùa hè", '
            'set explicit_name true and always give a longer anchor including its quotation marks or the naming phrase. '
            'A generic type noun alone, such as an unqualified "lịch" or "sự kiện", is not a name. '
            'If the user explicitly says the title is "Lịch", keep "Lịch". Otherwise omit target_name when no name is stated. '
            'Provide separately grounded type evidence for any target_name without an explicit name anchor. '
            'For object_type event (lịch/sự kiện), put the generic introductory noun in object_type_text. '
            'For an activity without a calendar noun, set object_type activity and use a longer exact activity phrase '
            'in object_type_text, distinct from target_name, such as "không muốn ăn sáng nữa". '
            'Use object_type other for unsupported types, or unspecified if no type can be classified. '
            'Use date for the existing event’s stated day or calendar period and time for its clock time. '
            'Return each stated selector independently. Missing time does not make a stated title or date ambiguous. '
            'Set scope single for one named event, multiple for several, all for an explicit bulk request, '
            'or unspecified when which event is unclear. "tất cả" belongs in scope_evidence, with scope all. '
            'When only a date is given, preserve date, omit target_name, and set scope unspecified. '
            'Put unresolved references in reference and other unresolved details in ambiguities. '
            'Each span is an object with text copied from the current transcript and source current. '
            'For repeated spans, provide an exact longer anchor that distinguishes each occurrence. Avoid redundant evidence. '
            'Do not invent event IDs, ownership, permissions, confirmation, or proof. '
            'If target or intent is unclear, return ambiguity evidence.',
            history, config,
        )
        answer = await self.structured(request, context, DeleteSemanticRepresentation.model_json_schema())
        try:
            return self._parse_calendar_delete(answer, content, request.turn_id)
        except UnderstandingError as error:
            trace_event('gemma.calendar_delete.analysis', 'ERROR', request_id=request.turn_id,
                        reason_code=str(error))
            raise

    @staticmethod
    def _parse_calendar_delete(answer, content, request_id):
        if not answer.strip():
            raise UnderstandingError('delete_empty_response')
        try:
            representation = extract_delete_semantics(answer)
        except ValidationError as error:
            reason = ('delete_json_decode' if error.errors(include_input=False)[0]['type'] == 'json_invalid'
                      else 'delete_semantic_schema_validation')
            raise UnderstandingError(reason) from None

        pa01_delete_diagnostic('CP04.semantic_parsed', request_id=request_id, representation=representation)
        trace_event('gemma.calendar_delete.roles', 'END', request_id=request_id,
                    intent=representation.intent, role_counts={field: 1 for field in (
                        'action', 'object_type_text', 'target_name', 'scope_evidence', 'date', 'time', 'reference')
                        if getattr(representation, field) is not None})
        try:
            proposal = build_delete_v2_proposal(representation, content, request_id=request_id)
        except ValidationError:
            raise UnderstandingError('delete_proposal_validation') from None
        except (ValueError, TypeError):
            raise UnderstandingError('delete_proposal_mapping') from None

        evidence = list(proposal.evidence) + [a.evidence for a in proposal.ambiguities]
        if any(span not in content for span in evidence):
            raise UnderstandingError('delete_ungrounded_proposal')
        pa01_delete_diagnostic('CP04.semantic_proposal', request_id=request_id,
                               proposal=proposal, can_lookup=proposal.can_lookup)
        trace_event('gemma.calendar_delete.mapping', 'END', request_id=request_id,
                    intent=proposal.intent, selector_fields=sorted(proposal.target_selector.model_fields_set),
                    ambiguity_count=len(proposal.ambiguities),
                    has_temporal_reference=proposal.temporal_reference is not None)
        return proposal

    async def analyze(self, content, *, key: ConversationKey, history=(),
                      timezone='Asia/Bangkok', reference_time=None, context=None,
                      supersedes_pending=False):
        zone = ZoneInfo(timezone)
        now = reference_time or datetime.now(zone)
        if now.utcoffset() is None:
            raise UnderstandingError('reference_time_requires_timezone')
        now = now.astimezone(zone)
        context = context or AudioContext(deadline=time.monotonic() + self.timeout_seconds)
        model = await context.run(self.adapter.discover_model)
        prompt = system_prompt(now, timezone)
        prompt += ('\nPA-06 contract: giữ riêng session_count (tổng số buổi) và sessions_per_week '
                   '(tần suất mỗi tuần); preferred_period là khung thời gian ưu tiên. '
                   'Không suy ra reschedule_requested cho CREATE. Nếu goal đã được trích xuất '
                   'đúng từ transcript mà title bị thiếu, có thể dùng goal làm title grounded.')
        if supersedes_pending:
            prompt += ('\nYêu cầu hội thoại trước đã đóng và chưa thực thi. Cụm bỏ/hủy yêu cầu trước '
                       'chỉ nói về proposal cũ, không phải hủy dữ liệu Backend. Chỉ trích xuất '
                       'nghiệp vụ mới được nêu rõ; không tạo thao tác hủy proposal thành Backend API.')
        request = LLMRequest(key, uuid4().hex, content, prompt, history,
                             LLMSettings(_env_file=None, model=model,
                                         max_output_tokens=self.max_output_tokens,
                                         max_output_chars=32000))
        answer = await self.structured(request, context, generation_schema())
        try:
            interpretation = Interpretation.model_validate_json(answer)
            return guard(interpretation, content, now, timezone, model)
        except (ValueError, TypeError) as error:
            raise UnderstandingError('invalid_interpretation') from error

    async def structured(self, request, context, schema):
        """Shared bounded Gemma JSON transport for understanding and dialogue turns."""
        started = time.monotonic()
        schema_bytes = len(json.dumps(schema, ensure_ascii=False).encode('utf-8'))
        trace_event("gemma.structured", "START", started_at=started,
                    request_id=getattr(request, "turn_id", None), context=getattr(request, "key", None),
                    schema_bytes=schema_bytes)
        answer = ''
        done = None
        try:
            async for event in self.adapter.stream(request, context, response_schema=schema):
                if isinstance(event, ProviderDelta):
                    answer += event.text
                    if len(answer) > 32000:
                        raise UnderstandingError('output_limit')
                elif isinstance(event, ProviderDone):
                    done = event
            if done is None or not done.complete:
                raise UnderstandingError('incomplete_output')
        except asyncio.CancelledError as error:
            trace_event("gemma.structured", "CANCELLED", started_at=started,
                        request_id=getattr(request, "turn_id", None), error=error,
                        schema_bytes=schema_bytes)
            raise
        except Exception as error:
            trace_event("gemma.structured", "ERROR", started_at=started,
                        request_id=getattr(request, "turn_id", None), error=error,
                        schema_bytes=schema_bytes, finish_reason=done.reason if done else None)
            raise
        finally:
            if schema.get('title') == 'DeleteSemanticRepresentation':
                pa01_delete_diagnostic('CP04.semantic_output', request_id=request.turn_id,
                                       text=answer[:32000], truncated=len(answer) > 32000,
                                       complete=bool(done and done.complete))
        trace_event("gemma.structured", "END", started_at=started,
                    request_id=getattr(request, "turn_id", None), status="complete",
                    schema_bytes=schema_bytes, finish_reason=done.reason,
                    input_tokens=done.usage.input_tokens if done.usage else None,
                    output_tokens=done.usage.output_tokens if done.usage else None)
        return answer
