"""Scoped Gemma proposals. Python retains authority over dates and allocation."""
from calendar import monthrange
from dataclasses import replace
from datetime import date, datetime, time, timedelta
import json
import re
from types import SimpleNamespace
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import Field

from app.core.llm_config import LLMSettings
from app.models.audio import AudioError
from app.models.llm import LLMError, LLMRequest
from app.personal_assistant.config import UnderstandingSettings
from app.personal_assistant.confirmation import normalize_confirmation
from app.personal_assistant.planning_engine import Activity, Interval, Period, Schedule
from app.personal_assistant.prompt import domain_guidance
from app.personal_assistant.schema import Entities, Interpretation, StrictModel, Temporal, generation_schema
from app.personal_assistant.understanding import UnderstandingError, absolute_date, guard
from app.services.voice_memory import _contains_memory_phrase, _semantic_memory_match_indices


PlanningType = Literal['daily', 'weekly', 'date_range', 'goal', 'deadline', 'free_time']
_NUMBERS = dict(zip(('một', 'hai', 'ba', 'bốn', 'năm', 'sáu', 'bảy', 'tám', 'chín', 'mười'), range(1, 11)))
_CLOCK = re.compile(r'\b([01]?\d|2[0-3])(?::([0-5]\d)|\s*(?:giờ|h|g)(?:\s*([0-5]\d)\s*(?:phút)?)?)(?:\s*(sáng|trưa|chiều|tối|đêm))?\b', re.I)


class _WindowEvidence(StrictModel):
    evidence: str = Field(min_length=1, max_length=300)
    start: str = Field(min_length=1, max_length=150)
    end: str = Field(min_length=1, max_length=150)


class _ActivityEvidence(StrictModel):
    title: str = Field(min_length=1, max_length=300)
    optional_evidence: str | None = Field(default=None, max_length=300)


class _PlanningDetails(StrictModel):
    planning_type: PlanningType
    wake_evidence: str | None = Field(default=None, max_length=100)
    sleep_evidence: str | None = Field(default=None, max_length=100)
    required_period: Period | None = None
    required_period_evidence: str | None = Field(default=None, max_length=150)
    clear_window_evidence: str | None = Field(default=None, max_length=300)
    excluded: list[_WindowEvidence] = Field(default_factory=list, max_length=20)
    required_window: _WindowEvidence | None = None
    activities: list[_ActivityEvidence] = Field(default_factory=list, max_length=20)
    conflict_evidence: str | None = Field(default=None, max_length=150)
    unresolved_constraints: bool = False


class _ActivityPatch(StrictModel):
    duration_minutes: int | None = Field(default=None, gt=0, le=525600)
    preferred_period: Period | None = None
    start: Temporal | None = None
    end: Temporal | None = None
    move_day: str | None = Field(default=None, max_length=150)


class _PlanPatch(StrictModel):
    session_count: int | None = Field(default=None, ge=1, le=100000)
    sessions_per_week: int | None = Field(default=None, ge=1, le=168)
    duration_minutes: int | None = Field(default=None, gt=0, le=525600)
    start: str | None = None
    end: str | None = None
    deadline: str | None = None
    deadline_shift: str | None = None
    earliest_time: str | None = None
    excluded_weekdays: str | None = None
    wake_evidence: str | None = None
    sleep_evidence: str | None = None
    clear_window_evidence: str | None = Field(default=None,max_length=300)
    preferred_period: Period | None = None


_WEEKDAY = r'\b(thứ\s+(hai|ba|tư|năm|sáu|bảy)|chủ nhật)\b'
_WEEKDAYS = ('hai', 'ba', 'tư', 'năm', 'sáu', 'bảy', None)

_COMPACT_REVISION_RULE = ('\nChỉ xuất các trường thực sự thay đổi; giữ đủ mọi thay đổi được nêu. '
                          'Bỏ trường không dùng, không sinh null hay chép bản nháp.')


def _revision_output_profile(transcript, context):
    # Multiple clauses or long evidence can need several populated patch fields.
    if (getattr(context, 'response_started_at', None) is not None
            and len(transcript.encode('utf-8')) <= 192
            and not re.search(r'[,;\n]|\b(?:và|hoặc|rồi|đồng thời|ngoài ra|thêm nữa)\b',
                              transcript, re.IGNORECASE)):
        return 'planning_patch_compact'
    return 'planning_patch'
_RELATIVE_PERIOD = re.compile(r'\b(?:trong|vòng)\s+(\d+|'+'|'.join(_NUMBERS)+r')\s+(ngày|tuần|tháng)(?:\s+tới)?\b', re.I)
_NAMED_PERIOD = re.compile(_RELATIVE_PERIOD.pattern+r'|\b(?:(?:\d+|'+'|'.join(_NUMBERS)+r')\s+)?(?:tuần|tháng)\s+(?:này|sau|tới)\b', re.I)
_DEADLINE = re.compile(r'\btrước\s+(?P<day>' + _WEEKDAY.removesuffix(r'\b')
                       + r'(?:\s+tuần\s+(?:này|sau|tới))?\b)', re.I)
_LIMIT = re.compile(r'\b(?:chỉ|trừ|tránh|đừng|không|bắt buộc|sau)\b|\b(?:từ|đến)\s+\d')
_EXCLUDE_DAY = re.compile(r'\b(?:đừng|tránh|trừ)\b|\bkhông\s+(?:xếp|lập|sắp xếp|lên lịch|học|tập|luyện|làm)\b')


def _quoted(quote, source):
    match = re.search(re.escape(quote), source, re.I)
    return match.group() if match else None


_PERIOD_WORDS = {'MORNING': 'sáng', 'NOON': 'trưa', 'AFTERNOON': 'chiều', 'EVENING': 'tối'}


def _clock(quote):
    matches = list(_CLOCK.finditer(quote.casefold()))
    if len(matches) != 1:
        return None
    hour, colon, minute, period = matches[0].groups()
    hour = int(hour)
    if period in ('tối','đêm') and hour==12:
        hour=0
    elif period in ('chiều', 'tối') and hour < 12:
        hour += 12
    elif period=='đêm' and hour in (10,11):
        hour+=12
    if period == 'trưa' and hour == 1:
        hour = 13
    return time(hour, int(colon or minute or 0))


def _number(value):
    return int(value) if value.isascii() and value.isdecimal() else _NUMBERS[value]


def _verify_count(entities, source):
    units = '|'.join(_NUMBERS)
    counts = {'session_count': set(), 'sessions_per_week': set()}
    for match in re.finditer(fr'\b(\d+|{units})\s*buổi\b', source):
        prefix = source[max(0, match.start() - 30):match.start()]
        suffix = source[match.end():match.end() + 24]
        weekly = (re.search(r'(?:mỗi\s+tuần|tuần\s+nào\s+cũng)[^,.;]*$', prefix)
                  or re.match(r'^\s*(?:/\s*tuần|mỗi\s+tuần|một\s+tuần|hàng\s+tuần)', suffix))
        counts['sessions_per_week' if weekly else 'session_count'].add(_number(match[1]))
    for name, values in counts.items():
        other = next(field for field in counts if field != name)
        if (len(values) == 1 and not counts[other] and getattr(entities, name) is None
                and getattr(entities, other) in values
                and (name == 'sessions_per_week' or _NAMED_PERIOD.search(source)
                     or re.search(r'\b(tăng|giảm|đổi)\b', source))):
            setattr(entities, other, None)
    for name, values in counts.items():
        proposed = getattr(entities, name)
        if len(values) > 1 or (proposed is not None and proposed not in values):
            raise UnderstandingError('ungrounded_or_conflicting_session_count')
        if values:
            setattr(entities, name, values.pop())
    durations = {_number(m[1]) * (1 if m[2] == 'phút' else 60)
                 for m in re.finditer(fr'\b(\d+|{units})\s*(phút|tiếng)\b', source)
                 if m[2] != 'phút' or not re.search(r'(?:\bgiờ|\d\s*h)\s*$', source[:m.start()])}
    hours = re.findall(fr'(?:mỗi\s+buổi|kéo\s+dài|thời\s+lượng)\s+(\d+|{units})\s*giờ\b', source)
    durations.update(_number(hour) * 60 for hour in hours)
    if entities.duration_minutes is not None and durations != {entities.duration_minutes}:
        raise UnderstandingError('ungrounded_duration')
    if entities.duration_minutes is None and len(durations) == 1:
        entities.duration_minutes = next(iter(durations))


def _dates(temporal, reference, *, is_end=False):
    raw = temporal.raw.casefold()
    result = absolute_date(raw)
    day = reference.date()
    relative=list(_RELATIVE_PERIOD.finditer(raw))
    if len(relative)>1:
        raise UnderstandingError('ambiguous_planning_period')
    if result is None and relative:
        count=_number(relative[0][1])
        if count<1:raise UnderstandingError('invalid_planning_period')
        unit=relative[0][2]
        if unit=='tháng':
            shifted=day.year*12+day.month-1+count
            year,month=divmod(shifted,12);month+=1
            boundary=date(year,month,min(day.day,monthrange(year,month)[1]))
        else:
            boundary=day+timedelta(days=count*(7 if unit=='tuần' else 1))
        result=((boundary-timedelta(days=1)) if is_end else day).isoformat()
    if result is None and 'ngày mai' in raw:
        result = (day + timedelta(days=1)).isoformat()
    if result is None and 'hôm nay' in raw:
        result = day.isoformat()
    if result is None and 'ngày kia' in raw:
        result = (day + timedelta(days=2)).isoformat()
    upcoming=re.search(r'\b(\d+|'+'|'.join(_NUMBERS)+r')\s+tuần\s+tới\b',raw)
    if result is None and upcoming:
        days=_number(upcoming[1])*7
        if days<1:raise UnderstandingError('invalid_planning_period')
        result=(day+timedelta(days=days-1 if is_end else 0)).isoformat()
    week = re.search(r'\btuần\s+(này|sau|tới)\b', raw)
    weekday = re.search(r'\b(thứ\s+(hai|ba|tư|năm|sáu|bảy)|chủ nhật)\b', raw)
    if result is None and (week or weekday):
        monday = day - timedelta(days=day.weekday())
        if week and week[1] != 'này':
            monday += timedelta(days=7)
        if weekday:
            weekdays = ('hai', 'ba', 'tư', 'năm', 'sáu', 'bảy', None)
            target = monday + timedelta(days=weekdays.index(weekday[2]))
            if not week and target < day:
                target += timedelta(days=7)
        else:
            target = monday + timedelta(days=6 if is_end else 0)
        result = target.isoformat()
    month = re.search(r'\btháng\s+(này|sau|tới)\b', raw)
    if result is None and month:
        year, number = day.year, day.month
        if month[1] != 'này':
            year, number = (year + 1, 1) if number == 12 else (year, number + 1)
        result = date(year, number, monthrange(year, number)[1] if is_end else 1).isoformat()
    if result is None:
        # Calendar already supports spoken day/month and reference-year rules.
        # Only accept a single boundary; never select one date from a range.
        from app.services.calendar_voice import CalendarVoiceWorkflow
        calendar = CalendarVoiceWorkflow(clock=lambda: reference, timezone=str(reference.tzinfo))
        folded = calendar._fold(temporal.raw)
        spans = list(calendar._SAVED_RANGE.finditer(folded))
        if len(spans) == 1:
            start, _, _ = calendar._saved_range(folded)
            if start is not None:
                result = start.date().isoformat()
    clock = _clock(raw)
    if temporal.time and (clock is None or clock.strftime('%H:%M') != temporal.time):
        raise UnderstandingError('ungrounded_planning_time')
    return Temporal(raw=temporal.raw, date=result, time=temporal.time)


def _window_withdrawal(evidence, source):
    if not isinstance(evidence,str) or source.count(evidence)!=1:
        raise UnderstandingError('ungrounded_window_withdrawal')
    at=source.index(evidence)
    left=max((source.rfind(mark,0,at) for mark in (',',';','.','\n')),default=-1)+1
    right=min((p for mark in (',',';','.','\n')
               if (p:=source.find(mark,at+len(evidence)))>=0),default=len(source))
    clause=source[left:right].strip()
    if (not re.search(r'\b(?:bỏ|hủy|không còn)\b',clause,re.I)
        or not re.search(r'\b(?:khung giờ|giới hạn|yêu cầu)\b.*\b(?:giờ|xếp)\b',clause,re.I)):
        raise UnderstandingError('ungrounded_window_withdrawal')
    return clause


def _window(item, source, now, *, exclusion):
    relation = r'\b(không|tránh|trừ)\b' if exclusion else r'\b(chỉ|bắt buộc|phải)\b'
    if (item.evidence not in source or item.start not in item.evidence or item.end not in item.evidence
            or not re.search(relation, item.evidence.casefold())):
        raise UnderstandingError('ungrounded_planning_window')
    boundaries = []
    from app.services.calendar_voice import CalendarVoiceWorkflow
    matched=[re.fullmatch(CalendarVoiceWorkflow._CLOCK, raw.strip(), re.I) for raw in (item.start,item.end)]
    resolved=None
    if all(matched):
        resolved=CalendarVoiceWorkflow()._clock_range(*matched[0].groups(),*matched[1].groups())
        if not all(resolved):
            raise UnderstandingError('window_requires_unambiguous_clock')
    for index, raw in enumerate((item.start, item.end)):
        temporal = _dates(Temporal(raw=raw), now)
        clock = time(*resolved[index]) if resolved else _clock(raw)
        if not temporal.date and clock is not None:
            # A time-only window may inherit one unambiguous date from the
            # same user request. Multiple absolute dates remain an error.
            temporal = _dates(Temporal(raw=source), now)
        if not temporal.date or clock is None:
            raise UnderstandingError('window_requires_explicit_date_and_time')
        boundaries.append(datetime.combine(date.fromisoformat(temporal.date), clock, now.tzinfo))
    return Interval(*boundaries)


class PlanningSemantic:
    def __init__(self, understanding):
        self.understanding = understanding

    async def analyze(self, transcript, *, key, reference_time, timezone, context):
        if reference_time.utcoffset() is None:
            raise ValueError('Planning reference must include timezone')
        now = reference_time.astimezone(ZoneInfo(timezone))
        folded = normalize_confirmation(transcript)
        compact_output = (
            getattr(context, 'response_started_at', None) is not None
            and len(transcript.encode('utf-8')) <= 320
            and len(re.findall(r'[,;\n]', transcript)) < 2
            and len(re.findall(r'\b(?:va|roi|ngoai ra|dong thoi|tru|tranh|bat buoc|neu|khong the)\b',
                               folded)) < 2
        )
        context = context.for_inference('complex')
        model = await context.run(self.understanding.adapter.discover_model)
        schema = generation_schema({'PA-06'})
        operation_schema = schema['$defs']['Operation']
        operation_schema['properties']['action']['enum'] = ['create']
        fixed_fields = {'id': 'op1', 'intent': 'plan.create', 'feature': 'PA-06',
                        'action': 'create', 'source_text': transcript}
        if compact_output:
            for field in fixed_fields:
                operation_schema['properties'].pop(field)
                operation_schema['required'].remove(field)
        properties = schema['$defs']['Entities']['properties']
        fields = {'goal', 'title', 'start', 'end', 'deadline', 'duration_minutes',
                  'session_count', 'sessions_per_week', 'preferred_period'}
        for name in properties.keys() - fields:
            properties.pop(name)
        details_schema = _PlanningDetails.model_json_schema()
        schema['$defs'].update(details_schema.pop('$defs'))
        schema['properties']['planning'] = details_schema
        schema['required'].append('planning')
        operation_instruction = (
            'Máy chủ điền id, intent, feature, action và source_text nguyên văn; bỏ các trường này.'
            if compact_output else
            'Đặt id=op1, intent=plan.create, feature=PA-06, action=create. '
            'source_text chép nguyên văn câu người dùng.'
        )
        prompt = f'''Ngày tham chiếu {now.date().isoformat()}, múi giờ {timezone}.
Chỉ xuất JSON theo schema. Không thực thi, không suy đoán dữ liệu còn thiếu.
Chỉ phân tích yêu cầu lập kế hoạch mới trong một operation PA-06 create.
Đặt scope=pa. {operation_instruction} entities.goal là hoạt động hoặc mục tiêu nguyên văn.
Thêm planning.planning_type theo ý chính: daily, weekly, date_range, goal, deadline, free_time.
free_time chỉ tìm giờ rảnh. Goal, title và mọi bằng chứng phải trích nguyên văn.
entities.session_count = số buổi tổng cộng. Cụm “N buổi trong một khoảng ngày/tuần/tháng”
là tổng N buổi. Chỉ ghi sessions_per_week nếu câu nói rõ N buổi mỗi tuần.
Nếu người dùng chỉ nêu một loại hoạt động lặp lại, đặt nội dung vào entities.goal,
và bỏ planning.activities. activities là danh sách nhiều hoạt động riêng biệt.
Chỉ điền start/end/deadline nếu có cụm thời gian nguyên văn tương ứng. Với cả tuần hoặc tháng,
điền cả start.raw và end.raw bằng cùng cụm chỉ tuần/tháng. Không tự tính ngày.
“trước [ngày]” là entities.deadline.raw, không phải preferred_period.
preferred_period chỉ là MORNING, NOON, AFTERNOON hoặc EVENING khi nói rõ ưu tiên buổi trong ngày.
Chỉ điền wake_evidence và sleep_evidence nếu người dùng nêu giờ thức dậy hoặc đi ngủ.
Nếu người dùng bắt buộc một buổi trong ngày, ghi required_period và required_period_evidence.
Đưa khoảng thời gian bị loại trừ vào excluded, khoảng thời gian bắt buộc vào required_window
khi người dùng nêu ngày và giờ rõ cho cả hai đầu. Giữ evidence nguyên văn chứa start, end và điều kiện.
Chỉ đặt unresolved_constraints=true nếu câu có ràng buộc về giờ hoặc ngày không biểu diễn
được bằng các trường trên. Thiếu trường hoặc có tần suất/thời lượng không làm cờ này thành true.
Chỉ trích conflict_evidence nếu người dùng cho phép cân nhắc lịch bị trùng.
Nếu người dùng liệt kê hoạt động cụ thể, đưa tiêu đề trích nguyên văn vào activities,
thêm optional_evidence khi có cụm như "nếu còn thời gian" kèm hoạt động.
Không chuyển khung giờ bắt buộc sang preferred_period. Không tính giờ rảnh hoặc tạo ID Backend.
'''
        prompt += domain_guidance(('PA-06',), compact=context.is_business_inference)
        if compact_output:
            prompt += (
                '\nGiữ đủ hoạt động, thời lượng, tần suất, '
                'thói quen được nêu, khung giờ và mọi ràng buộc có bằng chứng. '
                'Không chép lại ngữ cảnh hoặc sinh lịch đã phân bổ.'
            )
        request = LLMRequest(key, uuid4().hex, transcript, prompt, (),
                             LLMSettings(_env_file=None, model=model,
                                         max_output_tokens=UnderstandingSettings.output_tokens(
                                             'planning_compact' if compact_output else 'planning',
                                             self.understanding.max_output_tokens),
                                         max_output_chars=32000))
        raw = json.loads(await self.understanding.structured(request, context, schema))
        details = _PlanningDetails.model_validate(raw.pop('planning'))
        if compact_output and isinstance(raw.get('operations'), list):
            for item in raw['operations']:
                if isinstance(item, dict):
                    for field, value in fixed_fields.items():
                        if item.setdefault(field, value) != value:
                            raise UnderstandingError('invalid_planning_operation_metadata')
        parsed = Interpretation.model_validate(raw)
        return self.validate_proposal(parsed, details, transcript, now, timezone, model)

    @staticmethod
    def validate_proposal(parsed, details, transcript, now, timezone, model):
        fields = {'goal', 'title', 'start', 'end', 'deadline', 'duration_minutes',
                  'session_count', 'sessions_per_week', 'preferred_period'}
        if parsed.scope != 'pa' or len(parsed.operations) != 1:
            raise UnderstandingError('planning_intent_requires_clarification')
        operation = parsed.operations[0]
        if operation.feature != 'PA-06' or operation.action != 'create' or operation.depends_on:
            raise UnderstandingError('invalid_planning_operation')
        entities = operation.entities
        if entities.model_fields_set - fields:
            raise UnderstandingError('unsupported_planning_entities')
        source = operation.source_text.casefold()
        if any(value and value not in operation.source_text for value in (entities.goal, entities.title)):
            raise UnderstandingError('ungrounded_goal_or_title')
        _verify_count(entities, source)
        named = list(_NAMED_PERIOD.finditer(operation.source_text))
        deadline = _DEADLINE.search(operation.source_text)
        if entities.deadline is None and deadline:
            entities.deadline = Temporal(raw=deadline.group('day'))
        if len(named) == 1 and entities.deadline is None:
            span = named[0].group()
            entities.start = entities.start or Temporal(raw=span)
            entities.end = entities.end or Temporal(raw=span)
            for field in ('start','end'):
                value=getattr(entities,field)
                if value.raw.casefold() in span.casefold():
                    setattr(entities,field,Temporal(raw=span))
        for field in ('start', 'end', 'deadline'):
            value = getattr(entities, field)
            if value:
                setattr(entities, field, _dates(value, now, is_end=field == 'end'))
        one_day=re.search(r'\btrong ngày\s+\d{1,2}/\d{1,2}/\d{4}\b',operation.source_text,re.I)
        if one_day and entities.end is None:
            boundary=_dates(Temporal(raw=one_day[0]),now)
            if boundary.date:
                entities.start=entities.start or boundary
                entities.end=boundary.model_copy()
        if one_day and deadline is None and entities.deadline is not None:
            boundary=_dates(Temporal(raw=one_day[0]),now)
            if entities.deadline.date==boundary.date and entities.deadline.time is None:
                entities.deadline=None
        # A model-only flag has no evidence. Preserve clarification for utterances
        # that actually contain a restriction not represented by the contract.
        unresolved = details.unresolved_constraints and _LIMIT.search(
            _NAMED_PERIOD.sub('', _DEADLINE.sub('', source)))
        if unresolved or (not details.required_window and
                any(value and value.time for value in (entities.start, entities.end))):
            operation.constraints.append('unresolved_user_constraints')
        clearing=details.clear_window_evidence
        if clearing:
            _window_withdrawal(clearing,operation.source_text)
        if not details.required_window and not clearing:
            # A named period cannot stand in for a mandatory exact clock range.
            from app.services.calendar_voice import CalendarVoiceWorkflow
            for clause in re.split(r'[.;\n]',operation.source_text):
                if re.search(r'\b(?:chỉ|bắt buộc|phải)\b',clause,re.I):
                    tokens=[m for m in re.finditer(CalendarVoiceWorkflow._CLOCK,clause,re.I)
                            if _clock(m[0]) is not None]
                    if len(tokens)>=2 and re.search(r'\b(?:giờ|h|g)\b|:',clause,re.I):
                        if 'unresolved_user_constraints' not in operation.constraints:
                            operation.constraints.append('unresolved_user_constraints')
        clocks = []
        # Recover explicit routine facts from user evidence when the Native
        # call omitted a field. Use the existing clock resolver; alternatives,
        # negations and questions remain unresolved.
        for field,routine in (('wake_evidence',r'thức dậy|ngủ dậy'),('sleep_evidence',r'đi ngủ')):
            if getattr(details,field):continue
            matches=list(re.finditer(rf'\b(?:{routine})\s+(?:lúc\s+)?{_CLOCK.pattern}',operation.source_text,re.I))
            if len(matches)!=1:continue
            match=matches[0]
            left=max(operation.source_text.rfind(mark,0,match.start()) for mark in ('.',',',';','\n'))+1
            right=min((p for mark in ('.',',',';','\n') if (p:=operation.source_text.find(mark,match.end()))>=0),default=len(operation.source_text))
            clause=operation.source_text[left:right]
            if re.search(r'\b(?:không|chưa|đừng|nếu|hoặc|có lẽ)\b|[?"“”]',clause,re.I):continue
            if _clock(match[0]) is not None:setattr(details,field,match[0])
        for evidence, verb in ((details.wake_evidence, r'thức|dậy'),
                               (details.sleep_evidence, r'ngủ')):
            if evidence and (evidence not in operation.source_text
                             or not re.search(verb, evidence, re.I) or _clock(evidence) is None):
                raise UnderstandingError('ungrounded_wake_sleep_time')
            clocks.append(_clock(evidence) if evidence else None)
        if details.required_period:
            evidence = details.required_period_evidence
            if (not evidence or evidence not in operation.source_text
                    or _PERIOD_WORDS[details.required_period] not in evidence.casefold()
                    or not re.search(r'\b(chỉ|bắt buộc|phải)\b', evidence.casefold())):
                raise UnderstandingError('ungrounded_required_period')
        forbidden = tuple(_window(item, operation.source_text, now, exclusion=True)
                          for item in details.excluded)
        required = (_window(details.required_window, operation.source_text, now, exclusion=False)
                    if details.required_window else None)
        activities = []
        for item in details.activities:
            item_title = item.title
            if item_title.strip().casefold() not in operation.source_text.casefold():
                from app.personal_assistant.semantic_roles import grounded_semantic_span
                item_title = grounded_semantic_span(item_title, operation.source_text)
            evidence = item.optional_evidence
            if evidence and (evidence not in operation.source_text or item_title not in evidence
                             or not re.search(r'nếu còn|tùy chọn|nếu rảnh', evidence.casefold())):
                raise UnderstandingError('ungrounded_optional_activity')
            activities.append(Activity(f'activity-{len(activities) + 1}', item_title,
                                       entities.duration_minutes, optional=bool(evidence)))
        if (len(activities) == 1 and not activities[0].optional
                and (entities.session_count or entities.sessions_per_week)
                and entities.goal in (None, activities[0].title, operation.source_text)):
            entities.goal = activities.pop().title
        if activities and (entities.session_count or entities.sessions_per_week):
            operation.constraints.append('unresolved_activity_session_mapping')
        if details.conflict_evidence and (
                details.conflict_evidence not in operation.source_text
                or not re.search(r'\b(cho phép|có thể|cân nhắc|xem xét)\b.*\btrùng\b',
                                 details.conflict_evidence.casefold())
                or re.search(r'\b(không|đừng)\b', details.conflict_evidence.casefold())):
            raise UnderstandingError('ungrounded_conflict_permission')
        analysis = guard(parsed, transcript, now, timezone, model, resolve_dates=False)
        return analysis, Schedule(details.planning_type, wake_time=clocks[0], sleep_time=clocks[1],
                                  required_period=details.required_period, activities=tuple(activities),
                                  forbidden=forbidden, required_window=required,
                                  consider_conflicts=bool(details.conflict_evidence))

    async def revise(self, transcript, activity, model, key, reference_time, timezone, context,
                     *, current_day=None):
        if reference_time.utcoffset() is None:
            raise ValueError('Planning reference must include timezone')
        zone = ZoneInfo(timezone)
        now = reference_time.astimezone(zone)
        prompt = ('Chỉ phân tích sửa hoạt động đã chọn của bản PA-06. Chỉ trích thời lượng, '
                  'buổi ưu tiên hoặc một khoảng giờ bắt buộc có cả ngày, giờ bắt đầu và giờ kết thúc. '
                  'Nếu yêu cầu chọn một ngày khác bất kỳ, ghi cụm nguyên văn vào move_day. '
                  'Trường raw phải trích nguyên văn. Nếu không rõ ý định sửa, trả object rỗng. '
                  'Không thay mục tiêu, deadline hoặc ID. '
                  f'Ngày tham chiếu {now.date().isoformat()}.')
        profile = _revision_output_profile(transcript, context)
        if profile == 'planning_patch_compact':
            prompt += _COMPACT_REVISION_RULE
        request = LLMRequest(key, uuid4().hex, transcript, prompt, (),
                             LLMSettings(_env_file=None, model=model,
                                         max_output_tokens=UnderstandingSettings.output_tokens(profile),
                                         max_output_chars=4096))
        patch = _ActivityPatch.model_validate_json(await self.understanding.structured(
            request, context, _ActivityPatch.model_json_schema()))
        changes = {}
        if patch.move_day:
            if (current_day is None or not _quoted(patch.move_day, transcript)
                    or not re.search(r'\b(chuyển|dời|đổi)\b.*\bngày\s+khác\b',
                                     transcript.casefold())):
                raise UnderstandingError('ungrounded_move_day')
            changes['excluded_dates'] = activity.excluded_dates | {current_day}
        if patch.duration_minutes:
            _verify_count(SimpleNamespace(session_count=None, sessions_per_week=None,
                                          duration_minutes=patch.duration_minutes), transcript.casefold())
            changes['duration_minutes'] = patch.duration_minutes
        if patch.preferred_period:
            if _PERIOD_WORDS[patch.preferred_period] not in transcript.casefold():
                raise UnderstandingError('ungrounded_preferred_period')
            changes['preferred_period'] = patch.preferred_period
        if patch.start or patch.end:
            boundaries = []
            for field in (patch.start, patch.end):
                if field is None or field.raw not in transcript:
                    raise UnderstandingError('ungrounded_activity_window')
                field = _dates(field, now)
                if not field.time or not field.date:
                    raise UnderstandingError('activity_window_requires_date_and_time')
                boundaries.append(datetime.combine(date.fromisoformat(field.date),
                                                   time.fromisoformat(field.time), zone))
            changes['required_window'] = Interval(*boundaries)
        if not changes:
            raise UnderstandingError('activity_revision_requires_clarification')
        return replace(activity, **changes)

    async def revise_plan(self, transcript, analysis, schedule, key, reference_time, context):
        if reference_time.utcoffset() is None or reference_time < analysis.reference_time:
            raise ValueError('Planning revision requires a current, timezone-aware clock')
        now = reference_time.astimezone(ZoneInfo(analysis.timezone))
        prompt = '''
Phân tích đúng một lượt bổ sung hoặc sửa kế hoạch đang chờ. Chỉ trích nội dung ở lượt này.
session_count là tổng số buổi, sessions_per_week là số buổi mỗi tuần.
Khi chỉ nói “tăng/giảm thành N buổi”, xuất session_count=N. Chỉ xuất sessions_per_week
khi câu nói rõ “mỗi tuần” hoặc “hàng tuần”.
start, end, deadline chứa cụm mô tả ngày nguyên văn. deadline_shift chứa cụm nguyên văn
nêu mức thay đổi tương đối của deadline. Chọn deadline hoặc deadline_shift.
earliest_time chứa nguyên văn điều kiện chỉ rảnh sau một giờ nhất định.
excluded_weekdays chứa nguyên văn cả điều kiện loại trừ và tên thứ, gồm từ như “đừng” hoặc “tránh”.
Nếu người dùng bổ sung giờ thức dậy hoặc giờ đi ngủ, đặt cụm giờ kèm hành động
vào wake_evidence hoặc sleep_evidence. Có thể bổ sung cả hai trong một lượt.
Nếu người dùng bỏ khung giờ bắt buộc cũ, trích nguyên câu vào clear_window_evidence.
Nếu đổi sang một buổi, preferred_period là MORNING/NOON/AFTERNOON/EVENING, không suy diễn giờ cụ thể.
Với câu có cả thời lượng mỗi buổi và giờ rảnh, xuất đồng thời duration_minutes và earliest_time,
trong đó earliest_time trích cả từ “sau” hoặc “từ” và giờ tương ứng.
Nếu chưa rõ, trả object rỗng. Bỏ các trường không được nhắc tới. Không tính lịch.
'''
        profile = _revision_output_profile(transcript, context)
        if profile == 'planning_patch_compact':
            prompt += _COMPACT_REVISION_RULE
        request = LLMRequest(key, uuid4().hex, transcript, prompt, (),
                             LLMSettings(_env_file=None, model=analysis.model,
                                         max_output_tokens=UnderstandingSettings.output_tokens(profile),
                                         max_output_chars=4096))
        patch = _PlanPatch.model_validate_json(await self.understanding.structured(
            request, context, _PlanPatch.model_json_schema()))
        data = patch.model_dump(exclude_none=True)
        if not data or (patch.deadline and patch.deadline_shift):
            raise UnderstandingError('planning_revision_requires_clarification')
        for name, value in data.items():
            if isinstance(value, str) and name!='preferred_period':
                spelling = _quoted(value, transcript)
                if spelling is None:
                    raise UnderstandingError('ungrounded_planning_revision')
                data[name] = spelling
        operation = analysis.operations[0]
        fields = ('session_count', 'sessions_per_week', 'duration_minutes')
        numeric = Entities(**{name: data[name] for name in fields if name in data})
        _verify_count(numeric, transcript.casefold())
        changes = numeric.model_dump(include=set(fields), exclude_none=True)
        for name in ('start', 'end', 'deadline'):
            raw = data.get(name)
            if raw:
                clock = _clock(raw)
                temporal = _dates(Temporal(raw=raw, time=clock.strftime('%H:%M') if clock else None),
                                  now, is_end=name == 'end')
                if not temporal.date:
                    raise UnderstandingError('unresolved_planning_revision_date')
                changes[name] = temporal
        if patch.deadline_shift:
            old = operation.entities.deadline
            words = '|'.join(_NUMBERS)
            length = re.search(fr'\bthêm\s+(\d+|{words})\s*(ngày|tuần)\b',
                               patch.deadline_shift.casefold())
            if not old or not old.date or not length:
                raise UnderstandingError('unresolved_deadline_shift')
            delta = _number(length[1]) * (7 if length[2] == 'tuần' else 1)
            moved = date.fromisoformat(old.date) + timedelta(days=delta)
            changes['deadline'] = Temporal(raw=patch.deadline_shift, date=moved.isoformat(), time=old.time)
        restrictions = {}
        if patch.preferred_period:
            if _PERIOD_WORDS[patch.preferred_period] not in transcript.casefold():
                raise UnderstandingError('ungrounded_preferred_period')
            changes['preferred_period']=patch.preferred_period
        if patch.clear_window_evidence:
            _window_withdrawal(patch.clear_window_evidence,transcript)
            if schedule.required_window is None:
                raise UnderstandingError('ungrounded_window_withdrawal')
            restrictions.update(required_window=None,required_period=None)
        for field, evidence, verb in (('wake_time', patch.wake_evidence, r'thức|dậy'),
                                      ('sleep_time', patch.sleep_evidence, r'ngủ')):
            if evidence:
                clock = _clock(evidence)
                if clock is None or not re.search(verb, evidence, re.I):
                    raise UnderstandingError('unresolved_wake_sleep_time')
                restrictions[field] = clock
        if patch.earliest_time:
            quote = patch.earliest_time.casefold()
            clock = _clock(quote)
            if clock is None or not re.search(r'\b(sau|từ)\b', quote):
                raise UnderstandingError('unresolved_earliest_time')
            restrictions['earliest_time'] = clock
        if patch.excluded_weekdays:
            quote = patch.excluded_weekdays.casefold()
            days = {_WEEKDAYS.index(match[2]) for match in re.finditer(_WEEKDAY, quote)}
            entire = transcript.casefold()
            if (not days or not _EXCLUDE_DAY.search(entire)
                    or days != {_WEEKDAYS.index(match[2]) for match in re.finditer(_WEEKDAY, entire)}):
                raise UnderstandingError('unresolved_excluded_weekdays')
            restrictions['excluded_weekdays'] = schedule.excluded_weekdays | days
        if schedule.activities and any(name in changes for name in ('session_count', 'sessions_per_week')):
            raise UnderstandingError('changing_named_activities_requires_clarification')
        amended = operation.model_copy(update={'entities': operation.entities.model_copy(update=changes),
            'source_text':operation.source_text+'\n'+transcript})
        if patch.clear_window_evidence:
            amended.constraints=[c for c in amended.constraints if c!='unresolved_user_constraints']
        return analysis.model_copy(update={
            'raw_input': analysis.raw_input + '\n' + transcript, 'operations': [amended],
            'reference_time': now,
        }), replace(schedule, **restrictions)

    async def habit(self, goal, habits, model, key, context):
        eligible = tuple(item for item in habits if item.period or item.time)
        if not eligible:
            return None
        direct = next((item for item in eligible if _contains_memory_phrase(goal, item.content)), None)
        if direct or len(eligible) > 32:
            return direct
        if not context.can_run_followup_inference():
            return None
        rows = [{'value': item.content} for item in eligible]
        try:
            matches = await _semantic_memory_match_indices(
                self.understanding, SimpleNamespace(key=key), SimpleNamespace(source_text=goal),
                context, rows, model)
        except (AudioError, LLMError, UnderstandingError, ValueError):
            context.check()
            # Habit matching is optional. Allocation still checks all explicit
            # constraints and verified calendar blockers before making a draft.
            return None
        return eligible[min(matches)] if matches else None
