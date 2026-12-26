"""Session-bound, non-persistent PA-01 voice draft workflow.

Calendar writes remain protected by the Backend gate; this state only holds a
short-lived proposal and never substitutes for Backend authorization.
"""
from datetime import datetime, timedelta
import asyncio
from hashlib import sha256
from pathlib import Path
import re
import time
import unicodedata
import json
import os
import logging
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo
from httpx import HTTPError
from app.clients.backend import BackendError
from app.core.logging import get_logger, log_event, pa01_delete_diagnostic, trace_event
from app.personal_assistant.tool_boundary import BackendToolReply
from app.personal_assistant.tool_contracts import Deadline, TaskCreateArgs, TaskQueryArgs, TaskUpdateArgs, DeadlineConfigureArgs
from app.personal_assistant.semantic_algorithms import (
    SimilarityWeights, normalized_levenshtein_similarity, hybrid_entity_similarity,
)
from app.personal_assistant.semantic_roles import (
    calendar_activity_question, calendar_evidence_projection, calendar_named_title, calendar_query_tail, extract_calendar_roles,
    grounded_calendar_title, normalize_utterance,
)
from app.personal_assistant.confirmation import (
    ConfirmationKind, classify_confirmation, confirmation_scope,
    has_explicit_question_or_conditional_form, normalize_confirmation, pending_stop_control,
)
from app.personal_assistant.schema import CalendarDeleteProposal, UpdateChanges
from app.models.audio import AudioError
from app.models.llm import LLMError
from app.services.reminder_voice import ReminderVoiceFlow
from app.personal_assistant.research_telemetry import record_research_event, research_enabled
from app.personal_assistant.shadow_evaluation import ShadowEvaluationInput, evaluate_shadow
from app.models.llm import ConversationKey
from app.personal_assistant.understanding import UnderstandingError, absolute_date

_trace_logger = get_logger('pa01_trace')
_CALENDAR_SOURCE_PATH = Path(__file__).resolve()
try:
    _CALENDAR_SOURCE_SHA256 = sha256(_CALENDAR_SOURCE_PATH.read_bytes()).hexdigest()
except OSError:
    _CALENDAR_SOURCE_SHA256 = None

def _trace(stage, context=None, **data):
    if os.getenv('PA01_TRACE_DEBUG', '').lower() != 'true':
        return
    allowed = {'path', 'operation', 'intent', 'status', 'error_type', 'outcome',
               'evidence_count', 'ambiguity_count', 'has_title', 'has_date', 'has_time',
               'candidate_count', 'exact_count', 'count', 'initial', 'remaining',
               'selection', 'weights_status', 'verified', 'before', 'after', 'present',
               'missing', 'state', 'reason', 'phase', 'matched', 'pending', 'tool',
               'scores', 'error_category'}
    safe = {key: value for key, value in data.items() if key in allowed}
    if isinstance(safe.get('scores'), list):
        safe['scores'] = [
            {key: item[key] for key in ('rank', 'levenshtein', 'hybrid') if key in item}
            for item in safe['scores'] if isinstance(item, dict)
        ]
    log_event(_trace_logger, logging.INFO, f'pa01.trace.{stage}',
              json.dumps(safe, ensure_ascii=False, default=str),
              session_id=getattr(context, 'session_id', 'unknown'))


def _delete_voice_reply(reply: str, context) -> str:
    trace_event('calendar.delete.voice_reply', 'END', context=context, reply_type='text',
                reply_chars=len(reply), replacement_char_count=reply.count('\ufffd'))
    return reply


class CalendarVoiceWorkflow:
    _QUERY_CATEGORY_TARGETS = frozenset(('lich', 'lich trinh', 'lich cua toi', 'su kien'))
    _PRIORITY_LABELS = {'LOW': 'thấp', 'MEDIUM': 'trung bình', 'HIGH': 'cao', 'URGENT': 'khẩn cấp'}
    _PRIORITY_ORDER = {'URGENT': 0, 'HIGH': 1, 'MEDIUM': 2, 'LOW': 3}
    _RECENT_ORDINALS = ('mot', 'hai', 'ba', 'bon', 'nam', 'sau', 'bay', 'tam', 'chin', 'muoi')
    _ORDINAL_VALUE = r'(?:[0-9]+|nhat|tu|' + '|'.join(_RECENT_ORDINALS) + ')'
    _LIST_ORDINAL = (rf'(?:(?:so|thu) {_ORDINAL_VALUE}(?: trong danh sach)?'
                     r'|(?:dau tien|cuoi cung)(?: trong danh sach)?)')
    # For Calendar, unqualified “thứ hai” through “thứ bảy” can name a weekday.
    _CALENDAR_ORDINAL = (rf'(?:so {_ORDINAL_VALUE}(?: trong danh sach)?|thu {_ORDINAL_VALUE} trong danh sach'
                         r'|(?:thu nhat|dau tien|cuoi cung)(?: trong danh sach)?)')
    _RECENT_REFERENCE = rf'do|nay|vua roi|{_CALENDAR_ORDINAL}'

    @staticmethod
    def _parse_priority(raw):
        if not raw:
            return None
        folded = CalendarVoiceWorkflow._fold(raw).strip(' "“”.!?')
        folded = re.sub(r'^(?:muc\s+)?(?:uu tien\s+)?', '', folded).strip()
        return {'low': 'low', 'thap': 'low', 'medium': 'medium', 'trung binh': 'medium',
                'binh thuong': 'medium', 'high': 'high', 'cao': 'high', 'urgent': 'urgent',
                'khan cap': 'urgent', 'gap': 'urgent', 'rat cao': 'urgent'}.get(folded)

    @classmethod
    def _ordinal_index(cls, reference, size):
        """Return a zero-based index, or None for a missing/out-of-range ordinal."""
        if not re.fullmatch(cls._LIST_ORDINAL, reference):
            return None
        value = reference.removesuffix(' trong danh sach')
        if value == 'dau tien':
            number = 1
        elif value == 'cuoi cung':
            number = size
        else:
            value = value.split(' ', 1)[1]
            if value.isascii() and value.isdigit():
                number = int(value) if len(value) <= 2 else 0
            else:
                value = {'nhat': 'mot', 'tu': 'bon'}.get(value, value)
                number = cls._RECENT_ORDINALS.index(value) + 1
        return number - 1 if 1 <= number <= size else None

    @classmethod
    def _pending_ordinal(cls, text):
        return re.fullmatch(rf'(?:chon )?(?:lich )?({cls._CALENDAR_ORDINAL})(?: nhe| nha)?', text)

    def __init__(self, ttl_seconds=300, now=None, clock=None, timezone='Asia/Ho_Chi_Minh',
                 *, schedule_query_only=False, delete_understanding=None):
        self.ttl = ttl_seconds
        self._drafts = {}
        self._task_drafts = {}
        self._multi_intent = {}
        self._recent_queries = {}
        self._now = now or time.monotonic
        self._clock = clock or (lambda: datetime.now(ZoneInfo(timezone)))
        self.timezone = timezone
        self.schedule_query_only = schedule_query_only
        self.delete_understanding = delete_understanding
        self.reminders = ReminderVoiceFlow(self)

    def _local_now(self):
        now = self._clock()
        zone = ZoneInfo(self.timezone)
        return now.astimezone(zone) if now.tzinfo else now.replace(tzinfo=zone)

    @staticmethod
    def _spoken_time(value):
        parts = [f'{value.hour} giờ']
        if value.minute:
            parts.append(f'{value.minute} phút')
        if value.second:
            parts.append(f'{value.second} giây')
        return ' '.join(parts)

    def _spoken_day(self, value):
        today = self._local_now().date()
        offset = (value.date() - today).days
        fallback = f'ngày {value.day} tháng {value.month}'
        if value.year != today.year:
            fallback += f' năm {value.year}'
        return {0: 'hôm nay', 1: 'ngày mai', 2: 'ngày kia'}.get(offset, fallback)

    def _spoken_slot(self, start, end, *, include_day=True):
        prefix = f'{self._spoken_day(start)}, ' if include_day else ''
        end_day = f' {self._spoken_day(end)}' if end.date() != start.date() else ''
        return f'{prefix}từ {self._spoken_time(start)} đến {self._spoken_time(end)}{end_day}'

    def _create_confirmation(self, title, start, end):
        return f'Lịch {title}, {self._spoken_slot(start, end)}. Bạn xác nhận lưu chứ?'

    @classmethod
    def _relative_day_offset(cls, text):
        """Resolve relative calendar days from the current request, not session history."""
        folded = cls._fold(text)
        if re.search(r'\bngay\s+kia\b', folded):
            return 2
        return 1 if re.search(r'\b(?:ngay\s+mai|mai)\b', folded) else 0

    @staticmethod
    def _operation_id():
        return 'op' + str(uuid4().int)

    @staticmethod
    def _fold(text):
        """Normalize Vietnamese for intent routing without relying on one phrase."""
        normalized = unicodedata.normalize('NFD', str(text).casefold())
        return ' '.join(''.join(
            character for character in normalized
            if unicodedata.category(character) != 'Mn').replace('đ', 'd').split())

    @staticmethod
    def routing_source(transcript):
        """Explicitly named entities are evidence, never commands for another handler."""
        source = normalize_utterance(transcript)
        named = calendar_named_title(source)
        return calendar_evidence_projection(source, (named[2],)) if named else source

    @classmethod
    def _removal_action(cls, command):
        for match in re.finditer(r'\b(?:xoa|huy|bo)\b', command):
            if match[0] != 'bo' or re.fullmatch(
                    r'(?:(?:hay|vui long|toi muon|cho toi|ban|khong|dung|chua|muon|can|nen|duoc)\s+)*',
                    command[:match.start()]):
                return match
        return None

    @classmethod
    def _calendar_intent(cls, transcript):
        """Separate lookup questions from explicit calendar mutations."""
        source = cls.routing_source(transcript)
        source = re.sub(r'\blịch\s+(?:sự(?!\s+kiện)|sử)\b', ' ', source, flags=re.I)
        text = cls._fold(source)
        command = cls._command(source)
        if re.search(r'\b(?:nhap|du thao|dang cho)\b', command) and re.match(
                r'^(?:(?:hay|vui long) )?(?:huy|bo|xoa)\b', command):
            return None
        question_utterance = has_explicit_question_or_conditional_form(source)
        if re.match(r'^(?:khong|dung|chua)\b', command):
            return None
        if (re.match(
                r'^(?:(?:hay|cho (?:toi|minh)|toi muon|vui long|ban) )*'
                r'(?:cap nhat(?: lai)?|sua|doi|chuyen|lui)(?: (?:gio(?: bat dau| ket thuc)?|ngay|ten|mo ta|dia diem|thoi luong))?'
                r'(?: (?:ca chuoi|toan bo chuoi|tat ca (?:cac )?buoi|mot buoi|buoi nay))?'
                r'\s+(?:lich|su kien|buoi(?=\s+[^,;!?]+\s+(?:sang|thanh)\s+(?:\d|ngay\b)))\b', command)
                and not re.search(r'\bke hoach\b', command)):
            return None if question_utterance else 'update'
        removal = cls._removal_action(command)
        explicit_delete = bool(removal and re.search(r'\b(?:lich|su kien)\b', command))
        # A deletion verb with a temporal/activity target is only a candidate
        # intent; _begin_saved still performs authorized lookup and confirmation.
        activity_delete = bool(removal and re.search(r'\b(?:di|nua|thoi)\b', command[removal.end():]))
        activity_delete = activity_delete and bool(re.search(r'\b(?:hom nay|ngay mai|ngay kia|sang|trua|chieu|toi)\b', command))
        activity_delete = activity_delete or bool(re.match(
            r'^(?:hay )?(?:xoa|huy|bo) buoi (?:hoc|hop|tap)\b', command)
            and re.search(r'\b(?:hom nay|ngay mai|ngay kia|ngay \d)', command)
            and not re.search(r'\bke hoach\b', command))
        if ((explicit_delete or activity_delete) and not calendar_query_tail(source)
                and command not in ('huy lich nhap', 'xoa lich nhap', 'bo lich nhap')):
            return None if question_utterance else 'delete'
        schedule_noun = bool(re.search(r'\b(lich|lich trinh|su kien)\b', text))
        query = schedule_noun and any((
            calendar_query_tail(source),
            re.search(r'\b(cho (toi|minh) xem|xem|kiem tra|liet ke|tim|doc)\b.{0,50}\b(lich|su kien)\b', text),
            re.search(r'\b(toi|minh)?\s*co\s+lich\b.{0,50}\b(gi|nao|khong)\b', text),
            re.search(r'\b(lich|lich trinh|su kien)\b.{0,50}\b(gi|nao|bao gio|luc nao|may gio)\b', text),
            re.search(r'\b(hom nay|mai|ngay mai|sang mai|trua mai|chieu mai|toi mai)\b.{0,40}\bco\s+lich\b', text),
        ))
        if query or calendar_activity_question(source):
            return 'query'
        question_utterance = question_utterance or bool(calendar_query_tail(source))
        temporal_frame = re.search(
            r'^mai(?=\W|$)|\b(?:hom nay|ngay mai|ngay kia|ngay\s+\d{1,2}(?:/|\s+thang\s+)\d{1,2}|'
            r'(?:luc|vao|tu)\s+\d{1,2}\s*(?:gio\b|h(?=\d|\b)|:))', text)
        personal_intent = re.search(
            r'\b(?:toi|minh|tao)\s+(?:muon|se|can)\s+(?!(?:khong|chua|dung)\b)\w', text)
        create = any((
            re.search(r'\b(tao|them|dat|sap xep)\b.{0,30}\b(lich|su kien)\b', text),
            re.search(r'\b(len lich)\b', text),
            re.search(r'\b(muon|se|can)\s+(hoc|hop|tap|lam|di)\b', text),
            temporal_frame and personal_intent,
        ))
        if not create and not question_utterance and re.search(r'\b(?:lich|su kien)\b', command):
            create = bool(re.search(r'\b(?:tao|them|dat|sap xep|len|muon|se|can)\b', command))
        return 'create' if create and not question_utterance else None

    @classmethod
    def _command(cls, transcript):
        text = cls._fold(transcript).strip(' ,.!?:;')
        return re.sub(r'^(?:(?:hello|xin chao|alo)[\s,.!?:;]+)+', '', text)

    _SAVED_DAY = r'(?:ngay )?\d{1,2}(?:[/.-]| thang )\d{1,2}(?:(?:[/.-]| nam )\d{4})?'
    _SAVED_RANGE = re.compile(
        rf'\b(?:{_SAVED_DAY}|hom nay|ngay mai|ngay kia|tuan (?:nay|sau|toi|truoc)|'
        r'thang (?:nay|sau|truoc)|\d+ ngay toi)\b')

    @classmethod
    def is_explicit_report(cls, text):
        """Recognize one complete report request for inference budgeting."""
        match = re.fullmatch(
            r'(?:(?:hay|giup toi|cho toi|vui long) )?(?:bao cao|tong ket)'
            r'(?: (?:tong hop|cong viec|lich(?: trinh)?|ke hoach|tien do))* (.+?)'
            r'(?: (?:nhe|nha|a))?', cls._command(text))
        if not match:
            return False
        period = cls._SAVED_RANGE.pattern
        return bool(re.fullmatch(rf'(?:{period}|tu {period} den {period})', match[1]))

    def _saved_range(self, text):
        today = self._local_now().replace(hour=0, minute=0, second=0, microsecond=0)
        match = self._SAVED_RANGE.search(text)
        if not match:
            return None, None, ''
        phrase = match[0]
        if phrase.startswith(('tuan ', 'thang ')):
            delta = {'nay': 0, 'sau': 1, 'truoc': -1}[phrase.split()[1]]
            if phrase.startswith('tuan '):
                start = today + timedelta(days=7 * delta - today.weekday())
                return start, start + timedelta(days=7), phrase
            months = today.year * 12 + today.month - 1 + delta
            year, month = divmod(months, 12)
            next_year, next_month = divmod(months + 1, 12)
            return (today.replace(year=year, month=month+1, day=1),
                    today.replace(year=next_year, month=next_month+1, day=1), phrase)
        if phrase.endswith(' ngay toi') and phrase[0].isdigit():
            now = self._local_now()
            return now, now + timedelta(days=int(phrase.split()[0])), phrase
        numbers = [int(n) for n in re.findall(r'\d+', phrase)]
        start = (today.replace(day=numbers[0], month=numbers[1], year=numbers[2] if len(numbers) == 3 else today.year)
                 if numbers else today + timedelta(days={'hom nay': 0, 'ngay mai': 1, 'ngay kia': 2}[phrase]))
        return start, start + timedelta(days=1), phrase

    def _upcoming_day(self, day, month=None):
        """The next date with this day (and month), today included; None if it never comes."""
        today = self._local_now().date()
        for step in range(13):
            year, number = ((today.year + (today.month - 1 + step) // 12, (today.month - 1 + step) % 12 + 1)
                            if month is None else (today.year + step, month))
            try:
                found = datetime(year, number, day).date()
            except ValueError:
                continue
            if found >= today:
                return found
        return None

    def _pa08_window(self, folded, temporal_source, *, default_today=True, upcoming=False):
        """Compose PA-08 bounds from the shared date resolver.

        upcoming: a calendar read takes a day said without its year (or month) as the next one;
        planning keeps asking for the year (user decision 17/12/2026)."""
        if re.search(r'\b\d{1,2}(?::\d{2}|\s*(?:gio|h)\b)', folded):
            raise ValueError('Bạn muốn xem lịch ngày nào và vào buổi nào?')
        # "năm nay" states the year, so it is matched together with its day.
        periods = list(re.finditer(rf'\b{self._SAVED_DAY} nam nay\b|{self._SAVED_RANGE.pattern}|(?<!ngay )\bmai\b|\b(?:sang|trua|chieu|toi) nay\b'
                                   + (r'|\bngay \d{1,2}\b(?!(?:[/.-]| thang )\d)' if upcoming else ''), folded))
        if not periods:
            if re.search(r'\b(?:ngay \d+|thu (?:\d|hai|ba|tu|nam|sau|bay)|chu nhat|cuoi tuan|'
                         r'tuan (?:toi|nao)|thang (?:\d|toi|nao)|hom qua|tu ngay|den ngay)\b', folded):
                raise ValueError('Bạn muốn xem lịch ngày nào? Hãy nói rõ ngày, tháng và năm.')
            if not default_today:
                if re.search(r'\b(?:ngay|tuan|thang|nam|hom|ky|gan day|vua roi|luc)\b', folded):
                    raise ValueError('Bạn hãy nói rõ kỳ hoặc ngày bắt đầu và kết thúc cần xem.')
                return None
            start, end, _ = self._saved_range('hom nay')
            return start, end, '', 'Hôm nay'
        if not default_today and re.search(
                r'\b(?:(?:dau|cuoi) (?:ngay|tuan|thang)|thu (?:\d+|hai|ba|tu|nam|sau|bay)|chu nhat)\b',
                folded):
            raise ValueError('Bạn hãy nói rõ cả ngày bắt đầu và ngày kết thúc khoảng cần xem.')

        def resolve(phrase):
            if (re.fullmatch(self._SAVED_DAY, phrase) and not re.search(r'(?:[/.-]| nam )\d{4}$', phrase)
                    and not upcoming):
                raise ValueError('Ngày bạn hỏi là năm nào?')
            if re.fullmatch(r'ngay \d{1,2}', phrase) or (
                    re.fullmatch(self._SAVED_DAY, phrase) and not re.search(r'(?:[/.-]| nam )\d{4}$', phrase)):
                # A day said without its year (or month) is the next time it comes, today included.
                numbers = [int(n) for n in re.findall(r'\d+', phrase)]
                found = self._upcoming_day(numbers[0], numbers[1] if len(numbers) > 1 else None)
                if found is None:
                    raise ValueError('Ngày hoặc khoảng thời gian bạn hỏi không hợp lệ.')
                phrase = f'{found.day}/{found.month}/{found.year}'
            try:
                mapped = ('ngay mai' if phrase == 'mai'
                          else 'hom nay' if phrase in ('sang nay', 'trua nay', 'chieu nay', 'toi nay')
                          else phrase)
                return self._saved_range(mapped)[:2]
            except (ValueError, OverflowError):
                raise ValueError('Ngày hoặc khoảng thời gian bạn hỏi không hợp lệ.') from None

        first = periods[0]
        prefix = folded[:first.start()]
        range_start = re.search(r'\btu\s*$', prefix)
        if len(periods) == 2 and range_start and re.fullmatch(
                r'\s+(?:den|toi)\s+', folded[first.end():periods[1].start()]):
            last = periods[1]
            start, _ = resolve(first[0])
            last_start, end = resolve(last[0])
            if last_start < start or end <= start:
                raise ValueError('Ngày kết thúc phải cùng ngày hoặc sau ngày bắt đầu.')
            return start, end, folded[range_start.start():last.end()], (
                f'Từ {start:%d/%m/%Y} đến {(end - timedelta(microseconds=1)):%d/%m/%Y}')
        if len(periods) != 1 or re.search(r'\b(?:tu|den|toi)\s*$', prefix) and not (
                re.search(r'\btoi\s*$', prefix) and first[0] in ('mai', 'ngay mai', 'hom nay', 'ngay kia')):
            raise ValueError('Bạn hãy nói rõ cả ngày bắt đầu và ngày kết thúc khoảng cần xem.')

        start, end = resolve(first[0])
        if end <= start:
            raise ValueError('Khoảng thời gian bạn hỏi không hợp lệ.')
        label = {'hom nay': 'Hôm nay', 'sang nay': 'Hôm nay', 'trua nay': 'Hôm nay',
                 'chieu nay': 'Hôm nay', 'toi nay': 'Hôm nay', 'mai': 'Ngày mai', 'ngay mai': 'Ngày mai',
                 'ngay kia': 'Ngày kia', 'tuan nay': 'Tuần này',
                 'tuan sau': 'Tuần sau', 'tuan toi': 'Tuần sau', 'tuan truoc': 'Tuần trước',
                 'thang nay': 'Tháng này', 'thang sau': 'Tháng sau',
                 'thang truoc': 'Tháng trước'}.get(first[0])
        part = (re.match(r'^(sang|trua|chieu|toi) nay$', first[0])
                or re.search(r'\b(sang|trua|chieu|toi)\s*$', prefix))
        if part and end == start + timedelta(days=1):
            phrase = first[0] if first[0].endswith(' nay') else folded[part.start():first.end()]
            spans = self._calendar_temporal_spans(temporal_source, phrase)
            if part[1] == 'toi' and spans and re.search(
                    r'\btới\b', temporal_source[slice(*spans[0])], re.I):
                raise ValueError('Bạn hãy nói rõ cả ngày bắt đầu và ngày kết thúc khoảng cần xem.')
            lower, upper, name = {'sang': (6, 12, 'Sáng'), 'trua': (11, 14, 'Trưa'),
                                  'chieu': (12, 18, 'Chiều'), 'toi': (18, 24, 'Tối')}[part[1]]
            start, end = start.replace(hour=lower), start + timedelta(hours=upper)
            return start, end, phrase, (
                f'{name} {label.lower() if label else start.strftime("%d/%m/%Y")}')
        return start, end, first[0], label or f'Ngày {start:%d/%m/%Y}'

    def _saved_clock(self, text):
        match = self._saved_clock_match(text)
        if not match:
            return None
        return self._clock_value(*match.groups(), explicit_24h=':' in match[0])

    def _saved_clock_match(self, text):
        return next((item for item in re.finditer(rf'\b(?:luc\s+)?{self._CLOCK}', text)
                     if re.search(r'h|gio|:|sang|trua|chieu|toi|dem', item[0])), None)

    def _event_time(self, item, name):
        value = datetime.fromisoformat(str(item[name]).replace('Z', '+00:00'))
        if value.tzinfo is None:
            raise ValueError('Calendar timestamp has no offset')
        return value.astimezone(ZoneInfo(self.timezone))

    async def _saved_tool(self, adapter, tool, args, context, request_context):
        started = time.monotonic()
        stage = 'backend.' + tool.replace('.', '_')
        trace_event(stage, 'START', started_at=started, context=context)
        try:
            reply = await adapter.execute(tool, args, context, operation_id=self._operation_id(),
                                          request_context=request_context)
        except asyncio.CancelledError as error:
            trace_event(stage, 'CANCELLED', started_at=started, context=context, error=error)
            raise
        except Exception as error:
            trace_event(stage, 'ERROR', started_at=started, context=context, error=error)
            raise
        trace_event(stage, 'END', started_at=started, context=context, status=reply.status)
        _trace('saved_backend', context, tool=tool, status=reply.status)
        return reply

    def _rank_saved_candidates(self, name, rows):
        """Rank authorized candidates for clarification; never select a mutation target.

        Titles containing what was heard come first. With none, only titles that sound
        nearly the same are offered; a name that is merely similar never is.
        """
        weights = SimilarityWeights(lexical=0.5, edit=0.5, context=0.0, temporal=0.0)
        contained, close = [], []
        heard = set(re.findall(r'\w+', name))
        name_phrase = ' '.join(re.findall(r'\w+', name))
        for row in rows:
            title = self._fold(row.get('title') or '')
            title_phrase = ' '.join(re.findall(r'\w+', title))
            if not name_phrase:
                continue
            edit_score = normalized_levenshtein_similarity(name, title)
            hybrid_score = hybrid_entity_similarity(
                {'lexical': edit_score, 'edit': edit_score,
                 'context': None, 'temporal': None}, weights)
            entry = (hybrid_score or 0.0, edit_score, row)
            shared = len(heard & set(title_phrase.split()))
            if f' {name_phrase} ' in f' {title_phrase} ':
                contained.append(entry)
            elif (row.get('status') not in ('cancelled', 'completed')
                    and (edit_score >= 0.7 or (shared >= 2 and shared * 3 >= len(heard) * 2))):
                close.append(entry)
        ranked = contained or close
        ranked.sort(key=lambda item: (-item[0], str(item[2].get('id', ''))))
        return ranked

    async def _prepare_confirmation(self, operation, payload, context, adapter, request_context):
        started = time.monotonic()
        trace_event('confirmation.prepare', 'START', started_at=started, context=context)
        try:
            result = await adapter.prepare_confirmation(operation, payload, context, request_context)
        except asyncio.CancelledError as error:
            trace_event('confirmation.prepare', 'CANCELLED', started_at=started,
                        context=context, error=error)
            raise
        except Exception as error:
            trace_event('confirmation.prepare', 'ERROR', started_at=started,
                        context=context, error=error)
            raise
        trace_event('confirmation.prepare', 'END', started_at=started, context=context,
                    status='prepared' if result and result.get('pending_id') else 'unavailable')
        return result

    async def _confirm_confirmation(self, pending_id, payload, context, adapter, request_context):
        started = time.monotonic()
        trace_event('confirmation.receive', 'START', started_at=started, context=context)
        try:
            result = await adapter.confirm_confirmation(pending_id, payload, context, request_context)
        except asyncio.CancelledError as error:
            trace_event('confirmation.receive', 'CANCELLED', started_at=started,
                        context=context, error=error)
            raise
        except Exception as error:
            trace_event('confirmation.receive', 'ERROR', started_at=started,
                        context=context, error=error)
            raise
        trace_event('confirmation.receive', 'END', started_at=started, context=context,
                    status='proof_received' if result and result.get('confirmation_proof') else 'rejected')
        return result

    @classmethod
    def _saved_occurrence_scope(cls, transcript):
        named = calendar_named_title(transcript)
        source = calendar_evidence_projection(transcript,(named[2],)) if named and transcript[named[2][0]:][:1] in ('"','“','«') else transcript
        matches = list(re.finditer(r'\b(?:toàn bộ chuỗi|cả chuỗi|tất cả (?:các )?buổi|một buổi|buổi này)\b',source,re.I))
        if len(matches)!=1: return transcript,None,None
        match=matches[0]
        scope='series' if cls._fold(match[0]) in ('toan bo chuoi','ca chuoi','tat ca cac buoi','tat ca buoi') else 'single'
        return transcript[:match.start()] + transcript[match.end():],scope,match[0]

    def _split_saved_update(self, transcript):
        """Keep accents until the old selector and the new fields are separated."""
        raw = unicodedata.normalize('NFC', transcript)
        normalized = self._command(raw)
        rename = bool(re.match(r'^(?:hay |cho (?:toi|minh) |ban )?doi ten (?:(?:toan bo |ca |tat ca )?(?:chuoi )?)?(?:lich|su kien)\b',
                               normalized))
        field_prefix = re.match(r'^((?:đổi|sửa|cập nhật)\s+)(địa điểm|mô tả|thời lượng|giờ bắt đầu|giờ kết thúc)\s+',raw,re.I)
        boundaries = []
        named = calendar_named_title(raw)
        search_text = (calendar_evidence_projection(raw, (named[2],))
                       if named and raw[named[2][0]:][:1] in ('"', '“', '«') else raw)
        for marker in re.finditer(r'\b(?:đổi tên thành|doi ten thanh|tên mới là|ten moi la|thành|thanh|sang)\s+',
                                  search_text, re.I):
            suffix = raw[marker.end():].strip(' ,.!?')
            if not suffix:
                continue
            marker_text = self._fold(marker[0])
            is_rename = marker_text in ('doi ten thanh', 'ten moi la') or (
                rename and marker_text == 'thanh')
            if is_rename or field_prefix or re.match(r'^(?:(?:tu|luc)\s+)?(?:\d|ngay\b|hom\b|tuan\b|thang\b|dia diem\b|mo ta\b)',
                                    self._fold(suffix)):
                boundaries.append((marker, suffix, is_rename))
        if len(boundaries) > 1:
            return None
        if not boundaries:
            # A single trailing clock range is replacement data in an explicit
            # update. Keep the preceding date in the saved-event selector.
            clocks = list(re.finditer(rf'{self._CLOCK}\s+(?:đến|den|tới|toi)\s+{self._CLOCK}', search_text, re.I))
            if len(clocks) == 1 and not raw[clocks[0].end():].strip(' ,.?!'):
                clock = clocks[0]
                start = clock.start()
                prefix = re.search(r'\b(?:sáng|trưa|chiều|tối|đêm|sang|trua|chieu|toi|dem|lúc|luc|từ|tu)\s+$', raw[:start], re.I)
                if prefix:
                    start = prefix.start()
                old = raw[:start].rstrip(' ,')
                # A second clock/date would make old/new roles ambiguous.
                _, _, period = self._saved_range(self._command(old))
                selector = self._command(old).replace(period, '', 1) if period else self._command(old)
                if self._saved_clock_match(selector):
                    return None
                change = clock[0]
                if prefix and self._fold(prefix[0]) in ('sang', 'trua', 'chieu', 'toi', 'dem'):
                    first = re.match(self._CLOCK, change, re.I)
                    if first[3] and self._fold(first[3]) != self._fold(prefix[0]):
                        return None
                    if not first[3]:
                        change = change[:first.end()] + ' ' + prefix[0].strip() + change[first.end():]
                return old, self._fold(change), ''
            return raw, '', ''
        marker, suffix, is_rename = boundaries[0]
        old = raw[:marker.start()]
        if field_prefix:
            old = field_prefix[1] + old[field_prefix.end():]
            return old, field_prefix[2] + ' ' + suffix, ''
        if marker[0].strip().casefold() == 'sang' and ' '.join(raw.casefold().split()) == self._fold(raw) and (
                re.match(r'^(?:ngay|hom|tuan|thang)\b', self._fold(suffix))
                and not self._saved_range(self._command(old))[2]):
            return None
        metadata = re.match(r'^(?:dia diem|mo ta)\b', self._fold(suffix))
        return old, '' if is_rename else suffix if metadata else self._fold(suffix), suffix if is_rename else ''

    async def start_recovered_saved(self, operation, context, adapter, request_context):
        self.cleanup()
        request_context.check()
        if self._key(context) in self._drafts:
            return 'Phiên đang có bản nháp lịch. Hãy giữ hoặc hủy bản nháp trước khi bắt đầu yêu cầu mới.'
        if (self.schedule_query_only or not context.dialogue_ready
                or not context.user_id or not context.session_id or not context.device_id):
            return 'Phiên này chưa được phép chuẩn bị thay đổi lịch.'
        if operation.feature != 'PA-01' or operation.action not in ('update', 'delete'):
            return 'Thao tác này chưa được hỗ trợ trong luồng lịch đã lưu.'
        source = operation.source_text
        if operation.action == 'update' and (blocked := self.update_contract_limit(source)):
            return blocked
        if operation.calendar_update is not None:
            proposal = operation.calendar_update
            reference=proposal.entities.reference_text
            if reference and self._recent_event(context,reference) is not None:
                return await self._begin_recent(source,context,adapter,request_context,
                    reference=reference,update_patch=proposal.changes)
            selector = proposal.target_selector
            return await self._start_update_patch(selector.title or reference,selector.date_text,selector.time_text,
                proposal.changes,context,adapter,request_context)
        if operation.calendar_delete is not None:
            proposal = operation.calendar_delete
            if proposal.reference:
                # Resolve only through the existing verified recent-event context.
                row = self._recent_event(context,proposal.reference)
                if row is None:
                    return 'Bạn muốn xóa lịch nào trong danh sách vừa xem?'
                return await self._resolve_saved_candidates('delete',self._fold(row['title']),
                    None,None,None,context,adapter,request_context,require_empty=True,
                    edit_scope=proposal.occurrence_scope)
            return await self._begin_delete(proposal,context,adapter,request_context,require_empty=True)
        target = operation.entities.target_query
        if not target or target not in source:
            return 'Bạn muốn thao tác với lịch tên gì hoặc vào ngày nào?'
        try:
            if operation.action == 'update':
                entities = operation.entities
                changes = {}
                for value, name in ((entities.start, 'start_text'), (entities.end, 'end_text')):
                    if value and value.raw in source and value.raw not in target:
                        if value.time or self._saved_clock(self._fold(value.raw)) is not None:
                            changes[name] = value.raw
                        if value.date and name == 'start_text':
                            changes['date_text'] = value.raw
                if (entities.title and entities.title in source and entities.title not in target
                        and re.search(r'\b(?:doi ten|ten moi)\b', self._fold(source))):
                    changes['title'] = entities.title
                if changes:
                    return await self._start_update_patch(
                        target, None, None, UpdateChanges.model_validate(changes),
                        context, adapter, request_context)
                return await self._begin_saved(
                    source, 'update', context, adapter, request_context, recovered_target=target)
            proposal = self._parse_delete_selector(source)
            selector = proposal.target_selector
            if not any(value and value in target for value in (
                    selector.title, selector.date_text, selector.time_text)):
                return 'Chưa đủ bằng chứng để xác định lịch cần xóa.'
            return await self._begin_delete(proposal, context, adapter, request_context, require_empty=True)
        except (BackendError, HTTPError, TimeoutError):
            return 'Chưa xác minh được lịch qua Backend. Lịch chưa thay đổi.'
        except (KeyError, ValueError, TypeError, OverflowError):
            return 'Thông tin lịch chưa đủ rõ để chuẩn bị thay đổi.'

    async def _start_update_patch(self, title, day, clock_text, patch, context, adapter, request_context):
        start, end, _ = self._saved_range(self._fold(day)) if day else (None, None, '')
        clock = self._saved_clock(self._fold(clock_text)) if clock_text else None
        if (day and start is None) or (clock_text and clock is None):
            return 'Ngày hoặc giờ của lịch cũ chưa rõ. Bạn hãy nói lại.'
        if not (title or start or clock):
            return 'Bạn muốn sửa lịch nào? Hãy nêu tên hoặc thời gian của lịch cũ.' + self.calendar_change_syntax()
        return await self._resolve_saved_candidates(
            'update', self._fold(title or ''), start, end, clock, context, adapter, request_context,
            require_empty=True, update_patch=patch)

    async def recover_update(self, text, context, adapter, request_context, analyzer, *, pending=None):
        blocked = self.update_contract_limit(text)
        if blocked:
            return blocked
        if (analyzer is None or self.schedule_query_only or not context.dialogue_ready
                or not context.user_id or not context.session_id or not context.device_id
                or not request_context.claim_semantic_recovery()):
            return None
        key = self._key(context)
        before = self.stop_snapshot(context, 'calendar')
        if pending is not None and self._drafts.get(key) is not pending:
            return None
        if pending is None and before is not None:
            return None
        try:
            proposal = await analyzer.analyze_calendar_update(
                text, key=ConversationKey(str(context.user_id), str(context.session_id), str(context.device_id)),
                context=request_context)
        except (UnderstandingError, AudioError, LLMError, TimeoutError, ValueError):
            request_context.check()
            return None
        request_context.check()
        if self.stop_snapshot(context, 'calendar') != before:
            return 'Lịch nháp đã thay đổi. Bạn hãy nói lại yêu cầu.'
        if (proposal.intent != 'calendar.update' or proposal.ambiguities
                or not proposal.changes.model_fields_set):
            return None
        selector = proposal.target_selector
        if pending is not None:
            if selector.model_fields_set or proposal.entities.reference_text:
                return 'Bạn hãy xác định rõ muốn sửa bản nháp đang chờ hay một lịch khác.'
            return await self._revise_update_patch(pending, proposal.changes, context, adapter, request_context)
        if proposal.entities.reference_text and not selector.model_fields_set:
            return await self._begin_recent(
                text, context, adapter, request_context, reference=proposal.entities.reference_text,
                update_patch=proposal.changes)
        return await self._start_update_patch(
            selector.title, selector.date_text, selector.time_text, proposal.changes,
            context, adapter, request_context)

    @classmethod
    def update_contract_limit(cls, text):
        command = cls._command(cls.routing_source(text))
        if re.search(r'\bcac buoi (?:tiep theo|sau)\b', command):
            return 'Phiên này chưa hỗ trợ sửa riêng phần còn lại của chuỗi. Lịch chưa thay đổi.'
        return None

    def _direct_update_correction(self, text):
        raw = text.strip(' .!?')
        rename = re.fullmatch(r'(?:đổi tên thành|tên mới là)\s+(.+)', raw, re.I)
        if rename:
            return UpdateChanges(title=rename[1]) if len(rename[1]) <= 255 else None
        metadata = re.fullmatch(r'(?:đổi|sửa) (địa điểm|mô tả)(?: thành| sang| là)?\s+(.+)', raw, re.I)
        if metadata:
            return UpdateChanges.model_validate({'location' if metadata[1].casefold() == 'địa điểm' else 'description':metadata[2]})
        match = re.fullmatch(
            rf'(?:doi|sua) (?:gio )?(bat dau|ket thuc) (?:sang |thanh )?({self._CLOCK})',
            self._command(raw))
        if match and self._clock_value(*match.groups()[2:]):
            field = 'start_text' if match[1] == 'bat dau' else 'end_text'
            return UpdateChanges.model_validate({field: match[2]})
        return None

    async def _revise_update_patch(self, pending, patch, context, adapter, request_context):
        key = self._key(context)
        if self._drafts.get(key) is not pending:
            return 'Lịch nháp đã thay đổi. Bạn hãy nói lại yêu cầu.'
        revised = dict(pending, update_patch=patch, state='COLLECTING_UPDATE',
                       patch_base=pending.get('payload') or pending.get('patch_base'))
        revised.pop('pending_id', None)
        revised.pop('payload', None)
        self._drafts[key] = revised
        return await self._advance_saved(revised, context, adapter, request_context)

    async def _begin_saved(self, transcript, operation, context, adapter, request_context, *, recovered_target=None,
                           update_analyzer=None):
        key = self._key(context)
        async def clarify(message):
            if operation == 'update' and recovered_target is None:
                reply = await self.recover_update(transcript, context, adapter, request_context, update_analyzer)
                if reply is not None:
                    return reply
            return message

        if recovered_target is None:
            self._drafts.pop(key, None)
        normalized = self._command(transcript)
        if operation == 'update':
            pa01_delete_diagnostic('UPDATE.parser_input', transcript=transcript, normalized=normalized,
                                   state='IDLE')
        selector_source,scope,_ = self._saved_occurrence_scope(transcript) if operation=='update' else (transcript,None,None)
        split = self._split_saved_update(selector_source) if operation == 'update' else (normalized, '', '')
        if split is None:
            return await clarify('Tôi chưa phân biệt được lịch cũ và nội dung mới. Bạn hãy nói rõ tên, ngày cũ rồi nói phần muốn đổi.')
        old, change, new_title = split
        metadata = re.fullmatch(r'(địa điểm|mô tả|thời lượng|giờ bắt đầu|giờ kết thúc)(?: là)?\s+(.+)',change,re.I) if operation == 'update' else None
        patch = UpdateChanges.model_validate({{'địa điểm':'location','mô tả':'description','thời lượng':'duration_text','giờ bắt đầu':'start_text','giờ kết thúc':'end_text'}[metadata[1].casefold()]:metadata[2]}) if metadata else None
        if metadata: change = ''
        if recovered_target is not None and self._fold(recovered_target) not in self._fold(old):
            return 'Bạn hãy tách rõ lịch cũ và phần muốn đổi.'
        named = calendar_named_title(old)
        temporal_source = calendar_evidence_projection(old, (named[2],)) if named else old
        old_folded = self._command(temporal_source)
        start, end, period = self._saved_range(old_folded)
        remainder = old_folded.replace(period, '', 1) if period else old_folded
        clock = self._saved_clock(remainder)
        clock_phrase = re.search(rf'\b(?:luc\s+)?{self._CLOCK}', remainder) if clock else None
        if clock_phrase:
            remainder = remainder[:clock_phrase.start()] + remainder[clock_phrase.end():]
        temporal = self._calendar_temporal_spans(temporal_source, period, clock_phrase[0] if clock_phrase else '')
        representation = extract_calendar_roles(old, operation, temporal, named)
        title = grounded_calendar_title(representation, old)
        if operation == 'update':
            pa01_delete_diagnostic('UPDATE.parser_output', title=title, old_text=old,
                                   change=change, new_title=new_title,
                                   has_date=bool(start), has_time=bool(clock),
                                   role_count=len(representation.roles))
        if any(role.role in ('AMBIGUITY', 'CONTEXT_REFERENCE', 'NEGATION') for role in representation.roles):
            return await clarify('Bạn muốn thao tác với lịch tên gì hoặc vào ngày nào?')
        name = self._fold(title or '')
        if re.search(r'\b(?:luc\s+\d|\d{1,2}(?::\d{2}|\s*(?:h|gio)\b))', remainder) and not clock:
            return 'Giờ của lịch cũ chưa rõ. Bạn hãy nói rõ buổi hoặc dùng giờ 24 tiếng.'
        if not name and not period and not clock:
            return await clarify('Bạn muốn thao tác với lịch tên gì hoặc vào ngày nào?')
        return await self._resolve_saved_candidates(
            operation, name, start, end, clock, context, adapter, request_context,
            normalized=normalized, change=change, new_title=new_title,
            shift_start=bool(re.match(r'\s*(?:hãy\s+)?dời\s+', transcript, re.I)),
            require_empty=recovered_target is not None, update_patch=patch, edit_scope=scope)

    @staticmethod
    def _title_core(folded):
        """A folded event name without a lead pronoun or "đi": "toi di hoc toan" -> "hoc toan"."""
        return re.sub(r'^(?:(?:toi|minh|tao|to)\s+)?(?:di\s+)?', '', folded).strip() or folded

    async def _resolve_saved_candidates(self, operation, name, start, end, clock, context, adapter,
                                        request_context, *, normalized='', change='', new_title='', shift_start=False,
                                        require_empty=False, update_patch=None, edit_scope=None):
        """Filter authorized candidates before title matching or confirmation preparation."""
        key = self._key(context)
        args = SimpleNamespace(from_iso=start.isoformat() if start else None,
                               to_iso=end.isoformat() if end else None)
        reply = await self._saved_tool(adapter, 'event.query', args, context, request_context)
        if require_empty and key in self._drafts:
            return 'Đã có bản nháp lịch khác trong phiên. Bản nháp đó vẫn đang chờ.'
        if reply.status != 'SUCCESS':
            return 'Hiện không thể tìm lịch đã lưu của bạn.'
        authorized = (reply.data or {}).get('items', [])
        if not isinstance(authorized, list):
            return 'Danh sách lịch trả về chưa hợp lệ. Lịch của bạn chưa thay đổi.'
        initial = len(authorized)
        queried_candidates = [row for row in authorized
                              if start <= self._event_time(row, 'starts_at') < end] if start and end else authorized
        if clock:
            queried_candidates = [row for row in queried_candidates
                                  if self._event_time(row, 'starts_at').strftime('%H:%M') == f'{clock[0]:02d}:{clock[1]:02d}']
        candidates = queried_candidates
        request_id = getattr(context, 'correlation_id', None) or uuid4().hex
        fuzzy_ranked = False
        if name:
            clean_name = re.sub(r'^(?:(?:toan bo )?chuoi )?(?:lich|su kien|buoi)\s+', '', name).strip() or name
            name_variants = {name, clean_name, self._title_core(clean_name)}
            exact_candidates = [row for row in candidates
                                if self._fold(str(row.get('title') or '')) in name_variants
                                # "học toán" names a saved "tôi đi học toán": only a lead pronoun or "đi" differs.
                                or self._title_core(self._fold(str(row.get('title') or ''))) in name_variants
                                or (row.get('original_start_at') and isinstance(row.get('master'),dict)
                                    and self._fold(str(row['master'].get('title') or '')) in name_variants)]
            candidates = exact_candidates
            if not exact_candidates and queried_candidates:
                ranking_started = time.monotonic()
                trace_event('candidate.ranking', 'START', started_at=ranking_started,
                            context=context, candidate_count=len(queried_candidates), status='authorized_scope')
                # Backend response is already ownership-scoped. Scores are
                # advisory and never authorize a mutation or choose a target.
                # Existing experimental weights are recorded as uncalibrated
                # shadow ranking inputs; they never determine target selection.
                try:
                    ranked = self._rank_saved_candidates(name, queried_candidates)
                except Exception as error:
                    trace_event('candidate.ranking', 'ERROR', started_at=ranking_started,
                                context=context, error=error)
                    raise
                candidates = [row for _, _, row in ranked]
                fuzzy_ranked = bool(candidates)
                ranking_fields = dict(request_id=request_id, candidate_count=len(ranked),
                       exact_count=len(exact_candidates),
                       count=len(ranked), scores=[{'candidate_ref': str(row.get('id')),
                       'levenshtein': round(edit, 4), 'hybrid': round(score, 4)}
                       for score, edit, row in ranked[:10]], selection='clarification_only',
                       weights_status='uncalibrated_shadow_only')
                _trace('candidate_ranking', context, **ranking_fields)
                trace_event('candidate.ranking', 'END', started_at=ranking_started,
                            context=context, candidate_count=len(ranked), status='clarification_only')
                if operation == 'update' and research_enabled():
                    telemetry_started = time.monotonic()
                    trace_event('research_telemetry.append', 'START', started_at=telemetry_started,
                                context=context)
                    try:
                        telemetry_written = record_research_event('candidate_ranking', request_id=request_id,
                            fields={"backend_authorized_count": initial,
                                "exact_count": len(exact_candidates),
                                "ranked_count": len(ranked),
                                "scores": [{"rank": i, "levenshtein": round(edit, 6),
                                            "hybrid": round(score, 6)}
                                           for i, (score, edit, _) in enumerate(ranked[:10], 1)],
                                "actual_decision": "clarification_only",
                                "weights_status": "uncalibrated_shadow_only"})
                        trace_event('research_telemetry.append', 'END', started_at=telemetry_started,
                                    context=context, status='written' if telemetry_written else 'skipped')
                    except Exception as error:
                        trace_event('research_telemetry.append', 'ERROR', started_at=telemetry_started,
                                    context=context, error=error)
                if operation == 'update':
                    evaluate_shadow(ShadowEvaluationInput(
                        request_id=request_id, actual_decision="clarification_only",
                        probabilities=None, probability_source=None, calibration_status=None,
                        allowed_actions=(), loss_matrix=None, hard_constraints_pass=True))
        _trace('saved_search', context, normalized=normalized, operation=operation, name=name,
               from_iso=args.from_iso, to_iso=args.to_iso, initial=initial, remaining=len(candidates),
               candidate_ids=[str(row.get('id')) for row in candidates])
        # Keep the original time scope while a caller repeats an unmatched title.
        clarification_candidates = queried_candidates if not candidates and operation == 'update' and name else []
        awaiting_title = not candidates and bool(clarification_candidates)
        if not candidates and not awaiting_title:
            return 'Không tìm thấy lịch phù hợp. Bạn hãy kiểm tra lại tên lịch hoặc thời gian.'
        if fuzzy_ranked:
            draft = {'created': self._now(), 'operation': operation,
                     'state': 'SELECTING_EVENT', 'selection': 'fuzzy_candidate',
                     'candidates': candidates[:5], 'change': change, 'shift_start': shift_start,
                     'new_title': new_title, 'edit_scope':edit_scope}
            if update_patch is not None: draft['update_patch'] = update_patch
            self._drafts[key] = draft
            choices = '; '.join(
                f"{index}. {row.get('title', '')}, {self._event_time(row, 'starts_at'):%d/%m %H:%M}"
                for index, row in enumerate(draft['candidates'], 1))
            _trace('candidate_clarification', context,
                   request_id=getattr(context, 'correlation_id', None),
                   candidate_count=len(draft['candidates']),
                   reason='fuzzy_match_requires_user_selection')
            return f'Tên lịch chưa khớp chính xác. Bạn muốn chọn mục nào? {choices}. Ví dụ nói “số 1”.'
        draft = {'created': self._now(), 'operation': operation,
                 'state': 'CLARIFYING_UPDATE_TITLE' if awaiting_title else 'SELECTING_EVENT',
                 'candidates': clarification_candidates if awaiting_title else
                               candidates[:5] if operation == 'delete' else candidates,
                 'change': change, 'new_title': new_title, 'shift_start': shift_start, 'edit_scope':edit_scope}
        if update_patch is not None:
            draft['update_patch'] = update_patch
        self._drafts[key] = draft
        if awaiting_title:
            _trace('saved_title_clarification', context, phase='requested',
                   candidate_ids=[str(row.get('id')) for row in clarification_candidates])
            return 'Tên lịch chưa khớp. Bạn hãy nói lại đúng tên lịch đã lưu cần sửa.' + self.calendar_change_syntax()
        return await self._advance_saved(draft, context, adapter, request_context)

    def _parse_delete_selector(self, text):
        utterance,occurrence_scope,scope_evidence = self._saved_occurrence_scope(normalize_utterance(text))
        if occurrence_scope == 'single' and not re.search(r'\b(?:buoi|lich|su kien)\b', self._fold(utterance)):
            utterance = re.sub(r'\brieng\s+(?=buoi\b)', '', normalize_utterance(text), flags=re.I)
            utterance = re.sub(r'\s+', ' ', utterance).strip()
        named = calendar_named_title(utterance, separate_temporal_tail=True)
        projection = calendar_evidence_projection(utterance, (named[2],)) if named else utterance
        _, _, period = self._saved_range(self._fold(projection))
        date_spans = self._calendar_temporal_spans(projection, period)
        clock_source = calendar_evidence_projection(projection, date_spans)
        folded_clock_source = self._fold(clock_source)
        clock = self._saved_clock_match(folded_clock_source)
        clock_spans = self._calendar_temporal_spans(clock_source, clock[0] if clock else '')
        roles = extract_calendar_roles(utterance, 'delete', [*date_spans, *clock_spans], named)
        pa01_delete_diagnostic('CP04.semantic_parsed', engine='shared_calendar_roles', representation=roles)
        title = grounded_calendar_title(roles, utterance)
        if not title:
            raw_norm = normalize_utterance(text)
            alt = re.sub(r'\b(?:riêng\s+)?buổi\b', 'lịch', raw_norm, count=1, flags=re.I)
            if alt != raw_norm:
                _, _, alt_period = self._saved_range(self._fold(alt))
                alt_dates = self._calendar_temporal_spans(alt, alt_period)
                alt_roles = extract_calendar_roles(alt, 'delete', alt_dates, None)
                alt_title = grounded_calendar_title(alt_roles, alt)
                if alt_title and alt_title in utterance:
                    roles, title = alt_roles, alt_title
        by_role = {role.role: role.text.strip() for role in roles.roles}
        action = by_role.get('BUSINESS_ACTION')
        kind = by_role.get('OBJECT_TYPE') or by_role.get('OBJECT')
        scope = 'single' if title else 'unspecified'
        modifier = by_role.get('MODIFIER') if not named else None
        if modifier:
            scope = 'all' if self._fold(modifier) in ('tat ca', 'toan bo') else 'multiple'
        issues = [role.text for role in roles.roles if role.role in ('AMBIGUITY', 'NEGATION', 'CONTEXT_REFERENCE')]
        if (not action or not kind or not title or scope != 'single'
                or (clock and self._clock_value(*clock.groups()) is None)):
            issues.append(modifier or utterance.strip()[:255])
        selector = {'title': title}
        if date_spans:
            selector['date_text'] = utterance[slice(*date_spans[0])]
        if clock_spans:
            selector['time_text'] = utterance[slice(*clock_spans[0])]
        return CalendarDeleteProposal.model_validate(dict(
            intent='calendar.delete' if action and 'NEGATION' not in by_role else 'unknown',
            scope=scope, target_selector={key: value for key, value in selector.items() if value},
            occurrence_scope=occurrence_scope,occurrence_scope_evidence=scope_evidence,
            object_type='event' if 'OBJECT_TYPE' in by_role else 'activity' if kind else 'unspecified',
            object_type_evidence=kind, action_evidence=action, explicit_name=bool(named and title),
            explicit_name_evidence=utterance[slice(*named[2])].strip() if named and title else None,
            temporal_reference=selector.get('date_text') or selector.get('time_text'),
            reference=by_role.get('CONTEXT_REFERENCE'),
            evidence=list(dict.fromkeys(role.text for role in roles.roles))[:8],
            ambiguities=[{'field': 'target_selector', 'evidence': value}
                         for value in list(dict.fromkeys(issues))[:4]]))

    async def _begin_delete(self, proposal, context, adapter, request_context, *, require_empty=False):
        """Resolve an evidence-grounded DELETE selector; never parse it as an UPDATE/legacy command."""
        if not getattr(proposal, 'can_lookup', False):
            return 'Chưa đủ thông tin để xác định lịch cần xóa. Bạn hãy nêu tên hoặc thời gian của lịch.'
        selector = proposal.target_selector
        name = self._fold(selector.title or '').strip()
        date_text = selector.date_text
        if not date_text and proposal.temporal_reference:
            # The convenience temporal reference may be a time-only mention.
            # Treat it as a date only when the deterministic date resolver accepts it.
            possible_start, possible_end, _ = self._saved_range(
                self._fold(proposal.temporal_reference))
            if possible_start is not None and possible_end is not None:
                date_text = proposal.temporal_reference
        time_text = selector.time_text
        if not name and not date_text and not time_text:
            return 'Bạn muốn xóa lịch nào? Hãy nêu tên hoặc thời gian.' + self.calendar_change_syntax('xóa')

        start = end = None
        if date_text:
            start, end, _ = self._saved_range(self._fold(date_text))
            if start is None or end is None:
                return 'Ngày của lịch cần xóa chưa rõ. Bạn hãy nói lại ngày.'
        clock = self._saved_clock(self._fold(time_text)) if time_text else None
        if time_text and clock is None:
            return 'Giờ của lịch cần xóa chưa rõ. Bạn hãy nói lại giờ.'

        return await self._resolve_saved_candidates(
            'delete', name, start, end, clock, context, adapter, request_context, require_empty=require_empty,edit_scope=proposal.occurrence_scope)

    def _verified_update_patch(self, patch, row, base, start, end):
        if end is None:
            raise ValueError('Lịch cũ thiếu giờ kết thúc.')
        zone = ZoneInfo(row.get('timezone') or self.timezone)
        original_start, original_end = start.astimezone(zone), end.astimezone(zone)
        if base:
            start = datetime.fromisoformat(base['starts_at']).astimezone(zone)
            end = datetime.fromisoformat(base['ends_at']).astimezone(zone)
        else:
            start, end = original_start, original_end
        duration = end - start
        if patch.shift_text and patch.date_text:
            raise ValueError('Bạn muốn dời tương đối hay chuyển sang một ngày cụ thể?')
        if patch.date_text:
            day, until, _ = self._saved_range(self._fold(patch.date_text))
            if not day or until - day != timedelta(days=1):
                raise ValueError('Bạn muốn chuyển lịch sang ngày cụ thể nào?')
            start = start.replace(year=day.year, month=day.month, day=day.day)
            end = start + duration
        paired = None
        if patch.start_text and patch.end_text:
            left=re.fullmatch(self._CLOCK,self._fold(patch.start_text))
            right=re.fullmatch(self._CLOCK,self._fold(patch.end_text))
            if left and right:
                shared=self._clock_range(*left.groups(),*right.groups())
                paired=(self._saved_clock(self._fold(patch.start_text)) or shared[0],
                        self._saved_clock(self._fold(patch.end_text)) or shared[1])
                if not all(paired):
                    raise ValueError('Giờ mới chưa rõ. Bạn hãy nói lại giờ bắt đầu và kết thúc.')
        for index,(value, is_start) in enumerate(((patch.start_text, True), (patch.end_text, False))):
            if not value:
                continue
            match = paired[index] if paired else self._saved_clock(self._fold(value))
            if not match:
                raise ValueError('Giờ mới chưa rõ. Bạn hãy nói rõ buổi hoặc dùng giờ 24 tiếng.')
            bound = (start if is_start else end).replace(
                hour=match[0], minute=match[1], second=0, microsecond=0)
            if is_start:
                start, end = bound, bound + duration
            else:
                end = bound
        amount = patch.shift_text or patch.duration_text
        if amount:
            match = re.fullmatch(
                r'(?:(som hon|muon hon|them|bot|lui|keo dai|trong) )?(\d{1,6}) (phut|gio|tieng|ngay)'
                r'(?: (som hon|muon hon))?', self._fold(amount).strip())
            if not match or not int(match[2]):
                raise ValueError('Bạn hãy nói rõ số phút, giờ hoặc ngày cần thay đổi.')
            direction = match[1] or match[4]
            delta = timedelta(minutes=int(match[2]) * {'phut': 1, 'gio': 60, 'tieng': 60, 'ngay': 1440}[match[3]])
            if delta > timedelta(days=365):
                raise ValueError('Độ dịch hoặc thời lượng vượt quá một năm.')
            if patch.shift_text:
                if direction not in ('som hon', 'muon hon', 'them', 'bot', 'lui'):
                    raise ValueError('Bạn muốn dời lịch sớm hơn hay muộn hơn?')
                if direction in ('som hon', 'bot'):
                    delta = -delta
                start, end = start + delta, end + delta
            else:
                if direction not in (None, 'trong', 'keo dai'):
                    raise ValueError('Bạn hãy nói rõ tổng thời lượng mới của lịch.')
                end = start + delta
        return patch.title or (base or row)['title'], start, end

    async def _advance_saved(self, draft, context, adapter, request_context):
        candidates = draft['candidates']
        if draft.get('operation') == 'update':
            pa01_delete_diagnostic('UPDATE.draft_before',
                                   state=draft.get('state'), event_id=draft.get('payload', {}).get('event_id'),
                                   candidate_count=len(candidates), has_change=bool(draft.get('change')),
                                   has_new_title=bool(draft.get('new_title')))
        if len(candidates) > 1:
            dates = {self._event_time(row, 'starts_at').date() for row in candidates}
            draft['selection'] = 'date' if len(dates) > 1 else 'time'
            choices = '; '.join(
                f"{index}. {row['title']}, {self._event_time(row, 'starts_at'):%d/%m %H:%M}"
                for index, row in enumerate(candidates[:10], 1))
            question = 'Bạn chọn ngày nào?' if len(dates) > 1 else 'Bạn chọn giờ hoặc số thứ tự nào?'
            return f'Có nhiều lịch phù hợp. {choices}. {question}'
        row = candidates[0]
        operation = draft['operation']
        patch = draft.get('update_patch')
        if operation == 'update' and patch and patch.scope_text:
            _, scope, _ = self._saved_occurrence_scope(patch.scope_text)
            if scope:
                draft['edit_scope'] = scope
        if operation in ('update','delete') and draft.get('edit_scope') == 'series' and row.get('master'):
            row = {**row,**row['master']}
            row.pop('original_start_at',None)
            draft['candidates'] = [row]
        event_id = str(row['id'])
        if not row.get('version'):
            return 'Backend chưa cung cấp phiên bản của lịch. Lịch chưa thay đổi.'
        start = self._event_time(row, 'starts_at')
        end = self._event_time(row, 'ends_at') if row.get('ends_at') else None
        payload = {'operation': operation, 'event_id': event_id, 'expected_version': row['version'],
                   'idempotency_key': 'voice-' + uuid4().hex}
        label = 'xóa' if operation == 'delete' else 'cập nhật'
        original = self._spoken_slot(start, end) if end else f'{start:%d/%m}, {self._spoken_time(start)}'
        summary = f"Bạn muốn {label} lịch {row['title']}, {original}"
        if operation=='delete' and row.get('recurrence_rule'):
            if not draft.get('edit_scope'):
                draft['state']='COLLECTING_SCOPE'
                return 'Bạn muốn xóa một buổi hay toàn bộ chuỗi lịch lặp?'
            if draft['edit_scope']=='single':
                if not row.get('original_start_at'):
                    draft['state']='COLLECTING_OCCURRENCE'
                    return 'Bạn muốn xóa buổi ngày nào trong chuỗi?'
                payload['occurrence_start']=row['original_start_at']
                summary += ', chỉ xóa buổi này, giữ nguyên các buổi khác'
            else: summary += ', xóa toàn bộ chuỗi gồm cả các buổi đã chỉnh riêng'
            payload.update(edit_scope=draft['edit_scope'],title=row['title'],starts_at=start.isoformat(),
                           ends_at=end.isoformat() if end else None,timezone=row.get('timezone') or self.timezone)
        if operation == 'update':
            patch = draft.get('update_patch')
            if row.get('recurrence_rule'):
                if not draft.get('edit_scope'):
                    draft['state'] = 'COLLECTING_SCOPE'
                    return 'Bạn muốn sửa một buổi hay toàn bộ chuỗi lịch lặp?'
                if draft['edit_scope'] == 'single':
                    if not row.get('original_start_at'):
                        draft['state'] = 'COLLECTING_OCCURRENCE'
                        return 'Bạn muốn sửa buổi ngày nào trong chuỗi?'
                    payload['occurrence_start'] = row['original_start_at']
                    summary += ', chỉ sửa buổi này, giữ nguyên các buổi khác'
                else:
                    summary += ', toàn bộ chuỗi, giữ nguyên quy tắc lặp'
                payload['edit_scope'] = draft['edit_scope']
                draft['recurrence_rule'] = row['recurrence_rule']
                payload['recurrence_rule'] = row['recurrence_rule']
            draft['state'] = 'COLLECTING_UPDATE'
            patch = draft.get('update_patch')
            if patch is not None:
                if not patch.model_fields_set:
                    return 'Bạn muốn đổi tên, ngày hay khung giờ của lịch này?'
                try:
                    title, start, end = self._verified_update_patch(patch, row, draft.get('patch_base'), start, end)
                except ValueError as error:
                    return str(error)
            else:
                change = draft['change']
                title = draft['new_title'] or row['title']
                if not change and not draft['new_title']:
                    return 'Bạn muốn đổi tên, ngày hay khung giờ của lịch này?'
                if draft.get('shift_start'):
                    change = re.sub(r'(?<!ngay )\bmai$', 'ngay mai', change)
                new_date, _, period = self._saved_range(change)
                if period and not re.match(r'^(?:ngay|hom)', period):
                    return 'Bạn muốn chuyển lịch sang ngày cụ thể nào?'
                if new_date:
                    start = start.replace(year=new_date.year, month=new_date.month, day=new_date.day)
                    if end:
                        end = start + (end - self._event_time(row, 'starts_at'))
                clock_text = change.replace(period, '', 1).strip(' ,.?!') if period else change
                if clock_text:
                    clock_text = re.sub(r'^(?:doi |chuyen )?(?:gio )?(?:sang |thanh )?', '', clock_text)
                    clock_text = re.sub(r'^(?:tu |luc )', '', clock_text)
                    match = re.fullmatch(rf'{self._CLOCK}\s+(?:den|toi)\s+{self._CLOCK}', clock_text.strip())
                    if match:
                        h1, m1, p1, h2, m2, p2 = match.groups()
                        first, last = self._clock_range(h1, m1, p1, h2, m2, p2)
                        if not first or not last:
                            return 'Giờ mới chưa rõ. Bạn hãy nói lại giờ bắt đầu và kết thúc.'
                        start = start.replace(hour=first[0], minute=first[1], second=0, microsecond=0)
                        end = start.replace(hour=last[0], minute=last[1])
                    else:
                        single = re.fullmatch(rf'(?:(bat dau|ket thuc)(?: luc)?\s+)?{self._CLOCK}', clock_text.strip())
                        if not single or (not single[1] and not draft.get('shift_start')):
                            return 'Bạn hãy nói rõ khung giờ mới hoặc nói giờ bắt đầu hay giờ kết thúc cần đổi.'
                        clock = self._clock_value(*single.groups()[1:])
                        if not clock:
                            return 'Giờ mới chưa rõ. Bạn hãy nói rõ buổi.'
                        if single[1] == 'bat dau' or not single[1]:
                            duration = end - start if end else None
                            start = start.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
                            if not single[1] and duration:
                                end = start + duration
                        else:
                            end = start.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
            if not end or end <= start:
                return 'Giờ kết thúc phải sau giờ bắt đầu. Bạn hãy nói lại khung giờ.'
            payload.update(title=title, starts_at=start.isoformat(), ends_at=end.isoformat(),
                           timezone=row.get('timezone') or self.timezone)
            if payload.get('edit_scope') == 'series' and draft.get('exceptions_policy'):
                payload['exceptions_policy'] = draft['exceptions_policy']
                summary += (', giữ nguyên các buổi đã chỉnh riêng' if draft['exceptions_policy']=='keep'
                            else ', áp dụng thay đổi mới cho cả các buổi đã chỉnh riêng')
            if patch:
                for field in ('location','description'):
                    value = getattr(patch,field) if getattr(patch,field) is not None else (draft.get('patch_base') or {}).get(field)
                    if value is not None:
                        payload[field] = value
                        summary += f", {'địa điểm' if field == 'location' else 'mô tả'} {payload[field]}"
            conflict = await self._saved_tool(adapter, 'event.check_conflict', payload, context, request_context)
            data = self._checked_update_conflict(conflict)
            if data is None:
                blocker = (conflict.data or {}).get('blocker')
                if blocker == 'RECURRENCE_POLICY_REQUIRED':
                    draft['state'] = 'COLLECTING_EXCEPTION_POLICY'
                    draft.pop('pending_id',None)
                    return 'Chuỗi có các buổi đã chỉnh riêng. Bạn muốn giữ nguyên chúng hay áp dụng thay đổi mới cho chúng?'
                if blocker == 'REMINDER_TIME_INVALID':
                    return 'Giờ nhắc sẽ không còn hợp lệ. Bạn muốn đổi giờ hoặc tắt nhắc trước khi dời lịch?'
                if blocker == 'REMINDER_DELIVERY_UNCERTAIN':
                    return 'Nhắc nhở đã có lượt giao hoặc kết quả chưa rõ. Tôi chưa dời lịch để tránh phát lại nhắc nhở.'
                if blocker == 'REMINDER_OCCURRENCE_UNBOUND':
                    return 'Reminder hiện chưa có định danh riêng theo buổi để đồng bộ an toàn. Tôi chưa dời buổi này hoặc thay đổi nhắc nhở của buổi khác.'
                return 'Chưa kiểm tra được lịch trùng. Lịch chưa thay đổi.'
            draft['has_conflict'] = data.get('has_conflict') is True
            payload['conflict_version'] = data['conflict_version']
            payload['allow_conflict'] = draft['has_conflict']
            draft['conflict_summary'] = data
            if payload.get('edit_scope') == 'series':
                summary += f", phạm vi {data['total_occurrences']} buổi"
            summary += f', thành lịch {title}, {self._spoken_slot(start, end)}'
        _trace('saved_target', context, operation=operation, event_id=event_id, old_slot=original,
               new_start=payload.get('starts_at'), new_end=payload.get('ends_at'),
               conflict=bool(draft.get('has_conflict')))
        if operation == 'update':
            pa01_delete_diagnostic('UPDATE.target',
                                   event_id=event_id, old_slot=original,
                                   new_start=payload.get('starts_at'), new_end=payload.get('ends_at'),
                                   conflict=bool(draft.get('has_conflict')))
        return await self._prepare_saved_draft(draft, payload, summary, context, adapter, request_context)

    async def _prepare_saved_draft(self, draft, payload, summary, context, adapter, request_context):
        operation = draft['operation']
        if self.schedule_query_only:
            return self._fail(draft, 'Phiên này chỉ có quyền đọc lịch. Lịch chưa thay đổi.')
        prepare = await self._prepare_confirmation(operation, payload, context, adapter, request_context)
        _trace('saved_prepare', context, operation=operation, status=getattr(adapter, 'last_http_status', None),
               prepared=bool(prepare and prepare.get('pending_id')))
        if operation == 'update':
            pa01_delete_diagnostic('UPDATE.prepare',
                                   status=getattr(adapter, 'last_http_status', None),
                                   prepared=bool(prepare and prepare.get('pending_id')))
        if not prepare or not prepare.get('pending_id'):
            if prepare and prepare.get('blocker')=='REMINDER_OCCURRENCE_UNBOUND':
                draft['state']='COLLECTING_SCOPE'
                return 'Có nhắc nhở cũ chưa xác định được buổi. Tôi chưa xóa lịch hay nhắc nhở; bạn có thể hủy yêu cầu hoặc chọn rõ toàn bộ chuỗi.'
            return self._fail(draft, 'Backend chưa chuẩn bị được xác nhận. Lịch chưa thay đổi.')
        draft.update(state='WAITING_CONFIRMATION', payload=payload, pending_id=prepare['pending_id'])
        if draft.get('has_conflict'):
            data = draft.get('conflict_summary',{})
            warning = (f". Có {data['conflicting_occurrences']}/{data['total_occurrences']} buổi trùng lịch" if 'total_occurrences' in data else '. Khung giờ mới trùng lịch')
            if data.get('suggest_alternative'): warning += ', vượt 30%; bạn nên chọn khung giờ khác'
            if payload.get('edit_scope')!='series':
                details=dict(payload)
                await self._read_conflict_items(details,context,adapter,request_context)
                warning+='. '+self._conflict_description(details).rstrip('.')
            return summary + warning + '. Bạn có xác nhận cập nhật dù trùng lịch không?'
        queued=(prepare.get('delete_preview') or {}).get('queued_deliveries',0)
        return summary + ', đúng không?' + (' Thông báo đã xếp hàng có thể vẫn phát; chưa xác minh được thu hồi.' if queued else '')

    async def _continue_saved(self, draft, transcript, low, context, adapter, request_context, *,
                             semantic_confirmation=None, classified_confirmation=None,
                             resolved_confirmation_scope=None, conflict_consent=False):
        state = draft['state']
        confirmation = (classified_confirmation if classified_confirmation is not None
                        else classify_confirmation(
                            transcript, allow_bare_no=False,
                            pending_operation=f"calendar.{draft.get('operation')}"
                            if draft.get('operation') in {'update', 'delete', 'create'} else None))
        confirmation_target = (resolved_confirmation_scope if resolved_confirmation_scope is not None
                               else confirmation_scope(transcript, classified=confirmation))
        if (confirmation == ConfirmationKind.OTHER and semantic_confirmation is not None
                and semantic_confirmation.target_domain == 'calendar'
                and semantic_confirmation.decision in {'CONFIRM', 'REJECT', 'CANCEL'}):
            confirmation = ConfirmationKind(semantic_confirmation.decision)
            confirmation_target = 'calendar'
        if draft.get('operation') == 'update':
            pa01_delete_diagnostic('UPDATE.confirm_input',
                                   state=state, transcript=transcript, normalized=low,
                                   has_payload=bool(draft.get('payload')), pending_id_present=bool(draft.get('pending_id')))
        if state == 'FAILED':
            return draft['failure_message']
        if state == 'EXECUTING':
            return 'Yêu cầu đang được xử lý.'
        if confirmation_target != 'memory' and confirmation in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL):
            self._drafts.pop(self._key(context), None)
            return '\u0110\u00e3 h\u1ee7y y\u00eau c\u1ea7u l\u1ecbch \u0111ang ch\u1edd. L\u1ecbch \u0111\u00e3 l\u01b0u v\u1eabn gi\u1eef nguy\u00ean.'
        if state == 'COLLECTING_EXCEPTION_POLICY':
            if re.fullmatch(r'giu(?: nguyen)? (?:cac )?buoi (?:da )?(?:chinh|sua)(?: rieng)?',low):
                draft['exceptions_policy'] = 'keep'
            elif re.fullmatch(r'ap dung(?: thay doi)?(?: moi)?(?: cho (?:tat ca(?: cac)? buoi|cac buoi (?:da )?(?:chinh|sua)(?: rieng)?))?',low):
                draft['exceptions_policy'] = 'apply'
            else:
                return 'Bạn muốn giữ các buổi đã chỉnh riêng hay áp dụng thay đổi mới cho chúng?'
            return await self._advance_saved(draft,context,adapter,request_context)
        if state in ('COLLECTING_SCOPE','COLLECTING_OCCURRENCE'):
            if re.fullmatch(r'(?:(?:sua|xoa) )?(?:toan bo chuoi|ca chuoi|tat ca (?:cac )?buoi)',low):
                draft['edit_scope'] = 'series'
                return await self._advance_saved(draft,context,adapter,request_context)
            if re.fullmatch(r'(?:(?:sua|xoa) )?(?:mot buoi|buoi nay)',low):
                draft['edit_scope'] = 'single'
                return await self._advance_saved(draft,context,adapter,request_context)
            if state == 'COLLECTING_OCCURRENCE':
                start,end,_ = self._saved_range(low)
                if not start or end-start != timedelta(days=1): return f"Bạn muốn {'xóa' if draft['operation']=='delete' else 'sửa'} buổi ngày nào?"
                result = await self._saved_tool(adapter,'event.query',SimpleNamespace(from_iso=start.isoformat(),to_iso=end.isoformat()),context,request_context)
                if self._drafts.get(self._key(context)) is not draft: return 'Bản nháp đã thay đổi. Bạn hãy chọn lại buổi cần sửa.'
                if result.status != 'SUCCESS': return 'Chưa xác minh được buổi cần sửa.'
                matches = [r for r in (result.data or {}).get('items',[]) if str(r.get('id')) == str(draft['candidates'][0]['id']) and r.get('original_start_at')]
                if not matches: return 'Không tìm thấy buổi của chuỗi vào ngày đó. Chuỗi chưa thay đổi.'
                draft.update(state='SELECTING_EVENT',candidates=matches)
                return await self._advance_saved(draft,context,adapter,request_context)
            return f"Bạn muốn {'xóa' if draft['operation']=='delete' else 'sửa'} một buổi hay toàn bộ chuỗi?"
        if (confirmation_target != 'memory' and confirmation == ConfirmationKind.CONFIRM
                and state != 'WAITING_CONFIRMATION'):
            return ('B\u1ea1n h\u00e3y ch\u1ecdn r\u00f5 m\u1ed9t l\u1ecbch tr\u01b0\u1edbc khi x\u00e1c nh\u1eadn.'
                    if state == 'SELECTING_EVENT'
                    else 'L\u1ecbch ch\u01b0a s\u1eb5n s\u00e0ng \u0111\u1ec3 x\u00e1c nh\u1eadn.')
        if draft['operation'] == 'update' and state == 'CLARIFYING_UPDATE_TITLE':
            title = re.sub(r'^(?:ten lich (?:cu )?la|lich (?:cu )?la)\s+', '', self._command(transcript))
            selected = [row for row in draft['candidates'] if title
                        and self._fold(row.get('title', '')) == title]
            _trace('saved_title_clarification', context, phase='answered', title=title,
                   candidate_ids=[str(row.get('id')) for row in selected])
            if not selected:
                return 'Tên lịch chưa khớp. Bạn hãy nói lại đúng tên lịch đã lưu cần sửa.' + self.calendar_change_syntax()
            draft.update(state='SELECTING_EVENT', candidates=selected)
            return await self._advance_saved(draft, context, adapter, request_context)
        if state == 'SELECTING_EVENT':
            candidates = draft['candidates']
            fuzzy = draft.get('selection') == 'fuzzy_candidate'
            choose_message = 'Bạn hãy chọn rõ một lịch theo số thứ tự, tên hoặc thời gian trước khi xác nhận.'
            if low == 'xoa di':
                return choose_message
            if fuzzy and re.match(r'^(?:dong y|xac nhan|dung(?: roi)?|ok|xoa di)\b', low):
                return choose_message
            # "Lịch ngày 28 có gì" asks for the schedule; it does not pick from the list.
            if re.search(r'\bco (?:lich )?gi\b', low) and self._calendar_intent(transcript) == 'query':
                return await self.query(transcript, context, adapter, request_context, preserve_pending=True)
            ordinal = self._pending_ordinal(low)
            if ordinal:
                if draft['selection'] == 'date':
                    return 'Bạn hãy chọn ngày trước.'
                index = self._ordinal_index(ordinal[1], min(len(candidates), 10))
                selected = [candidates[index]] if index is not None else []
            else:
                if re.match(r'^(?:chon )?(?:lich )?(?:so|thu|dau tien|cuoi cung)\b', low):
                    return choose_message
                start, end, phrase = self._saved_range(low)
                clock = self._saved_clock(low.replace(phrase, '', 1) if phrase else low)
                selected = candidates
                if start:
                    selected = [row for row in selected if start <= self._event_time(row, 'starts_at') < end]
                if clock:
                    selected = [row for row in selected
                                if self._event_time(row, 'starts_at').strftime('%H:%M') == f'{clock[0]:02d}:{clock[1]:02d}']
                if not start and not clock:
                    if not fuzzy:
                        return await self._advance_saved(draft, context, adapter, request_context)
                    names = {low, re.sub(r'^(?:chon(?: lich)?|ten(?: lich)?(?: la)?|lich)\s+', '', low)}
                    selected = [row for row in candidates if self._fold(str(row.get('title') or '')) in names]
                    if len(selected) != 1:
                        return choose_message
            _trace('saved_filter', context, before=len(candidates), after=len(selected))
            if not selected:
                return 'Không có lịch phù hợp trong các lựa chọn. Bạn hãy chọn lại.'
            draft['candidates'] = selected
            return await self._advance_saved(draft, context, adapter, request_context)
        if state == 'COLLECTING_UPDATE':
            if draft.get('update_patch') is not None and not draft['update_patch'].model_fields_set:
                draft.pop('update_patch')
            new_title = re.search(r'\b(?:đổi tên thành|tên mới là)\s+(.+)', transcript, re.I)
            if new_title:
                draft['new_title'] = new_title[1].strip(' ,.!?')
            else:
                draft['change'] = low
            return await self._advance_saved(draft, context, adapter, request_context)
        if state != 'WAITING_CONFIRMATION':
            return 'Lịch chưa sẵn sàng để xác nhận.'
        operation = draft['operation']
        confirmed = confirmation == ConfirmationKind.CONFIRM
        override = operation == 'update' and (
            conflict_consent or low == 'xac nhan cap nhat du trung lich')
        if not confirmed and not override:
            return 'Chưa thay đổi lịch. Hãy xác nhận đúng thao tác đang chờ hoặc nói “Hủy lịch nháp”.'
        if draft.get('has_conflict') and not override:
            return 'Giờ mới trùng lịch. Nếu vẫn muốn cập nhật, hãy nói “Xác nhận cập nhật dù trùng lịch”.'
        if draft.get('has_conflict'):
            payload = draft['payload']
            result = await self._saved_tool(adapter, 'event.check_conflict', payload, context, request_context)
            snapshot = self.pending_confirmation_context(context)
            if self._drafts.get(self._key(context)) is not draft or not snapshot or draft.get('payload') is not payload:
                return 'Lịch nháp đã thay đổi. Bạn hãy nói lại quyết định.'
            data = self._checked_update_conflict(result)
            if data is None:
                return 'Chưa xác minh được lịch trùng. Lịch chưa thay đổi.'
            if not data['has_conflict'] or data['conflict_version'] != payload['conflict_version']:
                return await self._refresh_update_confirmation(
                    draft, dict(payload), context, adapter, request_context, checked=data)
        draft['state'] = 'EXECUTING'
        payload = draft['payload']
        proof = await self._confirm_confirmation(draft['pending_id'], payload, context, adapter, request_context)
        if self._drafts.get(self._key(context)) is not draft or draft.get('state') != 'EXECUTING':
            return 'Lịch nháp đã thay đổi. Bạn hãy nói lại quyết định.'
        _trace('saved_confirm', context, operation=operation, status=getattr(adapter, 'last_http_status', None),
               confirmed=bool(proof and proof.get('confirmation_proof')))
        if operation == 'update':
            pa01_delete_diagnostic('UPDATE.confirm_result',
                                   status=getattr(adapter, 'last_http_status', None),
                                   confirmed=bool(proof and proof.get('confirmation_proof')))
        if not proof or not proof.get('confirmation_proof'):
            return self._fail(draft, 'Backend không xác nhận được yêu cầu. Lịch chưa thay đổi.')
        result = await self.mutate_saved('event.' + operation, payload['event_id'], payload, context,
                                         adapter, request_context, proof['confirmation_proof'])
        if self._drafts.get(self._key(context)) is draft:
            if getattr(request_context,'business_result',{}).get('status')=='UNKNOWN':
                draft['state']='RECONCILING'
            else:
                self._drafts.pop(self._key(context), None)
        return result

    @staticmethod
    def _checked_update_conflict(result):
        data = result.data or {}
        if (result.status == 'SUCCESS' and isinstance(data, dict) and type(data.get('has_conflict')) is bool
                and re.fullmatch(r'[a-f0-9]{64}', str(data.get('conflict_version', '')))):
            return data
        return None

    async def _refresh_update_confirmation(self, draft, payload, context, adapter, request_context, *, checked=None):
        key = self._key(context)
        previous = self.pending_confirmation_context(context)
        if checked is None:
            checked = self._checked_update_conflict(await self._saved_tool(
                adapter, 'event.check_conflict', payload, context, request_context))
        if self._drafts.get(key) is not draft or self.pending_confirmation_context(context) != previous:
            return 'Lịch nháp đã thay đổi. Bạn hãy nói lại quyết định.'
        if checked is None:
            return 'Chưa xác minh được lịch trùng. Lịch chưa thay đổi.'
        revised = dict(draft, state='EXECUTING', has_conflict=checked['has_conflict'])
        revised.pop('pending_id', None)
        payload['conflict_version'] = checked['conflict_version']
        payload['allow_conflict'] = checked['has_conflict']
        revised['conflict_summary'] = checked
        self._drafts[key] = revised
        start = datetime.fromisoformat(payload['starts_at'])
        end = datetime.fromisoformat(payload['ends_at'])
        summary = f'Bạn muốn cập nhật thành lịch {payload["title"]}, {self._spoken_slot(start, end)}'
        if payload.get('edit_scope') == 'series':
            summary += f", toàn bộ {checked.get('total_occurrences','các')} buổi, giữ nguyên quy tắc lặp"
            if payload.get('exceptions_policy'): summary += (', giữ các buổi đã chỉnh riêng' if payload['exceptions_policy']=='keep' else ', áp dụng thay đổi mới cho các buổi đã chỉnh riêng')
        elif payload.get('occurrence_start'):
            summary += ', chỉ sửa buổi đã chọn, giữ nguyên các buổi khác'
        for field,label in (('location','địa điểm'),('description','mô tả')):
            if field in payload: summary += f", {label} {payload[field]}"
        return await self._prepare_saved_draft(revised, payload, summary, context, adapter, request_context)

    def is_plan_list_query(self, transcript):
        return bool(re.fullmatch(r'(?:xem|liet ke) (?:cac |danh sach )?ke hoach(?: cua toi)?',
                                 self._command(transcript)))

    async def query_plans(self, transcript, context, adapter, request_context, *, lists_plans=False, target=None):
        """Shared saved-plan reader for direct admission and validated native operations."""
        folded = self._fold(target if target is not None else transcript)
        self.forget_recent_query(context)
        if not context.delegation_token:
            return 'Phiên xác thực kế hoạch chưa sẵn sàng.'
        result = await adapter.execute('plan.query', SimpleNamespace(), context,
            operation_id=self._operation_id(), request_context=request_context)
        if result.status != 'SUCCESS': return 'Hiện không thể truy vấn tiến độ kế hoạch của bạn.'
        plans = (result.data or {}).get('plans', [])
        plans = [p for p in plans if isinstance(p, dict) and p.get('title')]
        if not plans:
            return 'Không tìm thấy kế hoạch đã lưu.'
        named = [p for p in plans if re.search(
            rf'(?<!\w){re.escape(self._fold(p["title"]))}(?!\w)', folded)]
        if target and not named:
            return 'Không tìm thấy kế hoạch phù hợp.'
        if lists_plans or len(named) != 1:
            visible = named or plans
            self.remember_recent_query(context, 'plan', visible)
            return 'Kế hoạch đã lưu: ' + '; '.join(
                f"{index}. {p['title']}" for index, p in enumerate(visible[:10], 1)) + (
                '. Tôi chỉ đọc 10 mục đầu.' if len(visible) > 10 else '.')
        plan = named[0]
        self.remember_recent_query(context, 'plan', [plan])
        title=str(plan.get('title') or 'Học tiếng Anh'); total=int(plan.get('total_sessions',0))
        completed=int(plan.get('completed_sessions',0)); remaining=int(plan.get('remaining_sessions',0))
        progress=int(plan.get('progress_percent',0))
        plan_label = title if title.casefold().startswith('kế hoạch ') else 'Kế hoạch ' + title
        if re.search(r'da hoan thanh bao nhieu buoi', folded):
            return f"Bạn đã hoàn thành {completed} trên {total} buổi của {plan_label}."
        if re.search(r'con bao nhieu buoi', folded):
            return f"Bạn còn {remaining} trên {total} buổi chưa hoàn thành trong {plan_label}."
        return (f"{plan_label}: {completed}/{total} buổi đã hoàn thành, "
                f"còn {remaining} buổi, tiến độ {progress}%.")

    async def query(self, transcript, context, adapter, request_context, *, preserve_pending=False, grounded_target=None):
        reference = re.fullmatch(rf'(?:xem|doc|cho xem) lich ({self._RECENT_REFERENCE})',
                                 self._command(transcript))
        if reference:
            row = self._recent_event(context, reference[1])
            if row is None:
                return 'Bạn muốn xem lịch số mấy? Nếu danh sách đã hết hạn, hãy xem lại lịch.'
            return f"{row['title']}, {self._local_event_slot(row)}."
        command = self._command(transcript)
        self.cleanup()
        recent = self._recent_queries.get(self._key(context))
        followup = re.fullmatch(r'con (hom nay|ngay mai|ngay kia|tuan nay|tuan sau)(?: thi sao)?', command)
        if (followup and recent and recent[1] == 'calendar' and recent[3] == 'schedule.query'
                and context.delegation_token):
            start, end, _ = self._saved_range(followup[1])
            label = {'hom nay': 'Hôm nay', 'ngay mai': 'Ngày mai', 'ngay kia': 'Ngày kia',
                     'tuan nay': 'Tuần này', 'tuan sau': 'Tuần sau'}[followup[1]]
            return await self._read_schedule(start, end, label, recent[4].get('title_filter'),
                                             context, adapter, request_context)
        named_followup = re.fullmatch(r'(?:thế|the|vậy|vay)\s+(?:còn|con)\s+(.+?)\s*[?!.]*',
                                      re.sub(rf'^(?:hello|xin chào|alo)[\s,.!?:-]+', '', transcript.strip(),
                                             flags=re.I), re.I)
        if (named_followup and recent and recent[1] == 'calendar'
                and recent[3] == 'schedule.query' and recent[4].get('title_filter')
                and recent[4].get('window') and context.delegation_token
                and self._calendar_intent(transcript) in (None, 'query')):
            start, end, label = recent[4]['window']
            return await self._read_schedule(start, end, label, named_followup[1],
                                             context, adapter, request_context,
                                             attribute=recent[4].get('attribute'))
        if re.match(r'(?:(?:hay|toi muon|toi can|giup toi|vui long) )*'
                    r'(?:xoa|huy|sua|doi|cap nhat|tao|them|lap|danh dau)\b', command):
            return None
        _trace('workflow', context, path='query', transcript=transcript)
        original = self._date_for_weekday(self._weekend_range(normalize_utterance(transcript)))
        named = calendar_named_title(original)
        temporal_source = calendar_evidence_projection(original, (named[2],)) if named else original
        folded = self._fold(temporal_source)
        # Date tokens are matched on accent-folded UTF-8 text below; this also
        # covers STT output when the legacy source literals are mojibake.
        transcript = folded
        period = re.search(r'\b(hom nay|ngay mai|tuan nay)\b', transcript, re.I)
        asks_plan = bool(re.search(r'\b(ke hoach|bao nhieu buoi|con bao nhieu buoi)\b', folded))
        lists_plans = self.is_plan_list_query(original)
        if lists_plans or asks_plan and re.search(r'\b(tien do|hoan thanh|con)\b', folded):
            return await self.query_plans(temporal_source, context, adapter, request_context, lists_plans=lists_plans)
        asks_report = bool(re.search(r'\b(bao cao|tong ket|da hoan thanh bao nhieu)\b', folded))
        asks_week_incomplete = asks_report and bool(re.search(r'chua hoan thanh.*tuan nay', folded))
        if asks_report or asks_week_incomplete:
            self.forget_recent_query(context)
            # The fast formatter supports these three windows. Other periods
            # are analyzed by the scoped PA-18 fallback without defaulting to today.
            if not asks_week_incomplete and (
                    not self._task_report_scope(original)
                    or
                    not re.search(r'\b(?:hom nay|tuan nay|thang nay)\b', folded)
                    or re.search(r'\b(?:tu|den|tuan truoc|thang truoc|tuan sau|thang sau)\b', folded)):
                return None
            if not context.delegation_token:
                return 'Phiên xác thực báo cáo chưa sẵn sàng.'
            start = self._local_now().replace(hour=0, minute=0, second=0, microsecond=0)
            label = 'hôm nay'
            if re.search(r'\btuan nay\b', folded):
                start -= timedelta(days=start.weekday()); end = start + timedelta(days=7); label = 'tuần này'
            elif re.search(r'\bthang nay\b', folded):
                start = start.replace(day=1)
                end = (start.replace(year=start.year + 1, month=1) if start.month == 12
                       else start.replace(month=start.month + 1)); label = 'tháng này'
            else:
                end = start + timedelta(days=1)
            result = await adapter.execute('report.query', SimpleNamespace(
                from_iso=start.isoformat(), to_iso=end.isoformat()), context,
                operation_id=self._operation_id(), request_context=request_context)
            if result.status != 'SUCCESS':
                return 'Hiện không thể tạo báo cáo công việc của bạn.'
            data = result.data or {}; items = data.get('items', [])
            if asks_week_incomplete:
                pending = [item for item in items if item.get('status') != 'completed']
                if not pending: return 'Bạn không có công việc chưa hoàn thành trong tuần này.'
                self.remember_recent_query(context, 'task', pending,
                                           read_args={'from_iso': start.isoformat(), 'to_iso': end.isoformat()},
                                           read_tool='report.query')
                return 'Các công việc chưa hoàn thành trong tuần này: ' + ', '.join(
                    f"{index}. {item.get('title') or 'không tên'}"
                    for index, item in enumerate(pending[:10], 1)) + (
                    '. Tôi chỉ đọc 10 mục đầu.' if len(pending) > 10 else '.')
            if re.search(r'da hoan thanh bao nhieu', folded):
                completed = data.get('completed_tasks')
                if type(completed) is not int:
                    return 'Backend chưa cung cấp số công việc đã hoàn thành.'
                return f"Bạn đã hoàn thành {completed} công việc trong {label}."
            return self._report_totals(data, label)
        asks_tasks = bool(re.search(r'\b(cong viec|viec nao|nhung gi can lam)\b', folded))
        asks_overdue = bool(re.search(r'\bqua han\b', folded))
        asks_incomplete = bool(re.search(r'\b(chua hoan thanh|con cong viec)\b', folded))
        combined = bool(re.search(r'\bnhung gi can lam\b', folded))
        if asks_tasks or asks_overdue or asks_incomplete:
            if not (asks_overdue or asks_incomplete or self._task_list_request(original)
                    or has_explicit_question_or_conditional_form(original)):
                return None  # A task noun alone does not establish the requested read.
            self.forget_recent_query(context)
            if not context.delegation_token:
                return 'Phiên xác thực công việc chưa sẵn sàng.'
            start = self._local_now().replace(hour=0, minute=0, second=0, microsecond=0)
            if period and period.group().casefold() == 'ngay mai':
                start += timedelta(days=1)
            end = start + timedelta(days=1)
            mode = 'overdue' if asks_overdue else 'incomplete' if asks_incomplete else 'date'
            incomplete_window = None
            if mode == 'incomplete':
                try:
                    incomplete_window = self._pa08_window(folded, temporal_source, default_today=False, upcoming=True)
                except ValueError:
                    return 'Bạn muốn xem việc chưa hoàn thành trong kỳ nào? Hãy nói rõ mốc thời gian và năm nếu nêu ngày cụ thể.'
                if incomplete_window:
                    start, end, _, _ = incomplete_window
                    # Backend's date mode applies both due_at bounds and
                    # the same completed/cancelled exclusions as incomplete.
                    mode = 'date'
            arguments = SimpleNamespace(mode=mode,
                from_iso=start.isoformat() if mode == 'date' else None,
                to_iso=end.isoformat() if mode == 'date' else None)
            result = await adapter.execute('assistant.query', arguments, context,
                operation_id=self._operation_id(), request_context=request_context)
            if result.status != 'SUCCESS':
                return 'Hiện không thể truy vấn lịch trình và công việc của bạn.'
            data = result.data or {}; tasks = data.get('tasks', []); events = data.get('events', [])
            if not tasks and (not combined or not events):
                if asks_overdue: return 'Bạn không có công việc quá hạn.'
                if incomplete_window:
                    return f'Không có công việc chưa hoàn thành trong kỳ bạn hỏi ({incomplete_window[3]}).'
                if asks_incomplete: return 'Bạn không còn công việc chưa hoàn thành.'
                if combined: return 'Ngày mai bạn không có lịch hoặc công việc cần làm.'
                return ('Ngày mai bạn không có công việc cần làm.' if period and
                        period.group().casefold() == 'ngay mai' else 'Hôm nay bạn không có công việc cần làm.')
            zone = ZoneInfo(self.timezone); parts = []
            if combined:
                for item in events:
                    try:
                        begins = datetime.fromisoformat(str(item['starts_at']).replace('Z', '+00:00')).astimezone(zone)
                        ends = datetime.fromisoformat(str(item['ends_at']).replace('Z', '+00:00')).astimezone(zone)
                        parts.append(f"Lịch {item.get('title') or 'không tên'}, {begins.strftime('%H:%M')}–{ends.strftime('%H:%M')}")
                    except (KeyError, TypeError, ValueError):
                        parts.append(f"Lịch {item.get('title') or 'không tên'}")
            if tasks and not (combined and events):
                self.remember_recent_query(context, 'task', tasks, read_args=vars(arguments),
                                           read_tool='assistant.query')
            for index, item in enumerate(tasks[:10], 1):
                due = item.get('due_at'); suffix = ''
                try:
                    when = datetime.fromisoformat(str(due).replace('Z', '+00:00')).astimezone(zone)
                    suffix = f", hạn {when.strftime('%d/%m/%Y %H:%M')}"
                except (TypeError, ValueError): pass
                parts.append(f"{index}. Công việc {item.get('title') or 'không tên'}{suffix}")
            return '. '.join(parts) + ('. Tôi chỉ đọc 10 công việc đầu.' if len(tasks) > 10 else '.')
        if self._calendar_intent(original) != 'query':
            return None
        self.forget_recent_query(context)
        # A clear lookup supersedes an unfinished create only for this exact
        # authenticated user/device/session. Saved Backend events are untouched.
        if not preserve_pending:
            self._drafts.pop(self._key(context), None)
        if not context.delegation_token:
            return 'Phiên xác thực lịch chưa sẵn sàng.'
        try:
            start, end, query_period, label = self._pa08_window(folded, temporal_source, upcoming=True)
        except ValueError as error:
            return str(error)
        temporal = self._calendar_temporal_spans(temporal_source, query_period)
        question = self._command(calendar_evidence_projection(original, temporal))
        question = ' '.join(re.findall(r'\w+', question))
        # Lead-ins and closing particles of speech are not part of an event name.
        question = re.sub(r'^(?:(?:(?:met|chan|buon) qua|khong biet|cho (?:toi|minh) hoi) )+', '', question)
        question = re.sub(r' (?:nua|nhi|the|vay|ha)(?=(?: khong)?(?: (?:nhi|the|vay|ha))*$)', '', question)
        question = re.sub(r'\s+cua (?:toi|minh)$', '', question)
        question = re.sub(r'(?:(?<=lich)|(?<= gi)|(?<= nao))(?: (?:di|nhe|nha|voi))+$', '', question)
        if not named and self._only_asks_for_schedule(question):
            return await self._read_schedule(start, end, label, None, context, adapter, request_context)
        if not named and re.fullmatch(
                r'(?:(?:kiem tra|xem|liet ke|cho (?:toi|minh) xem)(?: (?:cac|danh sach|toan bo|tat ca))? |'
                r'(?:(?:kiem tra|xem) )?(?:(?:toi|minh) )?(?:(?:da |dang |con |se |dau )?co |con )(?:nhung |cac )?)'
                r'(?:lich(?: trinh)?|su kien)(?: (?:gi|nao))?(?: khong)?', question):
            return await self._read_schedule(start, end, label, None, context, adapter, request_context)
        representation = extract_calendar_roles(original, 'query', temporal, named)
        title_filter = grounded_target or grounded_calendar_title(representation, original)
        if title_filter:
            # "… đúng không", "… phải không" ask for a yes or no; they are not part of the name.
            title_filter = re.sub(r'(?:\s+(?:vậy|thế|nhỉ|ta|hả|ạ|ơi|không|là|đúng|phải|chứ|chưa|của\s+(?:mình|tôi)))+$',
                                  '', title_filter) or None
        if any(role.role in ('AMBIGUITY', 'CONTEXT_REFERENCE', 'NEGATION') for role in representation.roles):
            if query_period and not named and any(role.role == 'AMBIGUITY' for role in representation.roles):
                return None  # Let the existing semantic tool path resolve the requested scope.
            return 'Bạn muốn xem lịch tên gì?'
        timing = calendar_query_tail(original)
        attribute = timing.lastgroup if timing else None
        if title_filter and not query_period:
            start = self._local_now()
            end = start + timedelta(days=365)
            label = 'Trong 365 ngày tới'
        return await self._read_schedule(start, end, label, title_filter, context, adapter, request_context,
                                         attribute=attribute)

    # "thứ sáu (này|tuần sau)" means one date; "buổi thứ hai" and "mỗi thứ hai" do not.
    _WEEKDAY_DATE = re.compile(
        r'(?<!buổi )(?<!số )(?<!mục )(?<!lần )(?<!cái )\b(?:(?:vào|ngày)\s+)?'
        r'(?:thứ\s+(hai|ba|tư|năm|sáu|bảy|[2-7])|(chủ\s+nhật))'
        r'(?:\s+(tuần\s+(?:sau|tới)|tuần\s+này|này|tới))?\b', re.I)

    def _weekend_range(self, text):
        """"Cuối tuần (này|sau)" means Saturday and Sunday."""
        def write(found):
            today = self._local_now().date()
            saturday = today + timedelta(days=5 - today.weekday())
            if (found[1] or '').split()[-1:] in (['sau'], ['tới']):
                saturday += timedelta(days=7)
            first, last = max(saturday, today), saturday + timedelta(days=1)
            return (f'từ ngày {first.day} tháng {first.month} năm {first.year} '
                    f'đến ngày {last.day} tháng {last.month} năm {last.year}')
        return re.sub(r'\bcuối tuần(\s+(?:này|(?:tuần )?(?:sau|tới)))?\b', write, text, flags=re.I)

    def _date_for_weekday(self, text):
        if re.search(r'\b(?:mỗi|hằng|hàng)\b', text, re.I):
            return text
        numbers = {'hai': 0, '2': 0, 'ba': 1, '3': 1, 'tư': 2, '4': 2, 'năm': 3, '5': 3,
                   'sáu': 4, '6': 4, 'bảy': 5, '7': 5}

        def write(found):
            wanted = numbers[found[1].lower()] if found[1] else 6
            today = self._local_now().date()
            which = ' '.join((found[3] or '').lower().split())
            if which in ('tuần sau', 'tuần tới'):
                day = today + timedelta(days=7 - today.weekday() + wanted)
            else:
                ahead = (wanted - today.weekday()) % 7
                day = today + timedelta(days=ahead or (7 if which == 'tới' else 0))
            return f'ngày {day.day} tháng {day.month} năm {day.year}'
        return self._WEEKDAY_DATE.sub(write, text)

    # Words that ask or address, never part of an event name.
    _ASKING = re.compile(
        r'\b(?:the nao|ra sao|sao roi|roi|danh sach|toan bo|tat ca|kiem tra|liet ke|cua toi|cua minh|'
        r'toi|minh|ban|oi|co|con|gi|nao|khong|ko|nhi|vay|the|ta|ha|nua|di|nhe|nha|voi|xem|cho|doc|nghe|hoi|alo|u|ua|'
        r'e|giup|gium|da|dang|se|dau|met|qua|chan|buon|biet|nhung|cac|lich trinh|lich|su kien)\b')

    @classmethod
    def _only_asks_for_schedule(cls, question):
        return bool(re.search(r'\b(?:lich|su kien)\b', question)) and not cls._ASKING.sub('', question).strip()

    # Chit-chat said before a command or question ends at one of these.
    _LEAD_END = re.compile(
        r'(?:[,.;!?]|\b(?:quá|lắm|ghê|à|ơi|thật|đấy|nhỉ|vậy|thế|nè|rồi|luôn|lè|đi|quên mất|nhớ ra)\b)[\s,.;!?]*', re.I)
    _SPOKEN_WHEN = (r'\b(?:(?:sáng|trưa|chiều|tối) (?:nay|mai)|ngày mai|ngày kia|hôm nay|mai|ngày \d{1,2}|'
                    r'thứ (?:hai|ba|tư|năm|sáu|bảy|[2-7])|chủ nhật|cuối tuần|tuần (?:này|sau|tới))\b')

    @classmethod
    def after_chat_lead(cls, text):
        """What follows each place where leading chit-chat may end, longest first."""
        for end in cls._LEAD_END.finditer(text):
            if end.end() < len(text):
                yield text[end.end():]

    def question_without_chat_lead(self, transcript):
        """A question about one's schedule asked after some chit-chat, from where it starts."""
        said = ' '.join(unicodedata.normalize('NFC', transcript).split())
        if (not re.search(r'\b(?:gì|không|nào|chưa)\b', said, re.I)
                or self._calendar_intent(said) not in (None, 'query')):
            return transcript
        for tail in self.after_chat_lead(said):
            if (re.match(rf'(?:{self._SPOKEN_WHEN}|(?:mình|tôi)\b)', tail, re.I)
                    and re.search(self._SPOKEN_WHEN, tail, re.I)
                    and re.search(r'\b(?:lịch|bận|rảnh)\b', tail, re.I)):
                return tail
        return transcript

    async def day_schedule_for_talk(self, transcript, context, adapter, request_context):
        """The verified schedule of the day named in free talk ("mai mình bận nhưng muốn tập"), or None."""
        said = ' '.join(unicodedata.normalize('NFC', transcript).lower().split())
        said = self._date_for_weekday(self._weekend_range(said))
        if not context.delegation_token:
            return None
        # "Ngày 22 tháng 12" in talk means the next such day; the year is not asked.
        dated = re.search(r'\bngày (\d{1,2}) tháng (\d{1,2})\b(?! năm)', said)
        if dated:
            today = self._local_now().date()
            try:
                year = today.year + (datetime(today.year, int(dated[2]), int(dated[1])).date() < today)
            except ValueError:
                return None
            said = f'{said[:dated.end()]} năm {year}{said[dated.end():]}'
        try:
            start, end, _, label = self._pa08_window(self._fold(said), said, upcoming=True)
        except ValueError:
            return None
        return await self._read_schedule(start, end, label, None, context, adapter, request_context)

    async def day_overview(self, transcript, context, adapter, request_context):
        """"Mai mình bận không?" asks for everything on that day; None for any other sentence."""
        said = ' '.join(unicodedata.normalize('NFC', transcript).lower().split())
        said = self._date_for_weekday(self._weekend_range(said))
        if not (re.search(r'\b(?:ngày \d{1,2} tháng \d{1,2} năm \d{4}|hôm nay|ngày mai|ngày kia|(?:sáng|trưa|chiều|tối) (?:nay|mai)|mai|(?:cuối )?tuần (?:này|sau|tới)|cuối tuần)\b', said)
                and re.search(r'\b(?:bận|rảnh)(?: (?:gì|không|chưa))+(?: (?:ta|nhỉ|vậy|thế))*\s*[?.!]*$', said)
                and not re.search(r'\b(?:bạn|việc|kế hoạch)\b', said)) or not context.delegation_token:
            return None
        try:
            start, end, _, label = self._pa08_window(self._fold(said), said, upcoming=True)
        except ValueError:
            return None
        return await self._read_schedule(start, end, label, None, context, adapter, request_context)

    # "Khi nào mình rảnh", "có thể đi uống cà phê vào giờ nào": a search for free time, not a list.
    _FREE_TIME = re.compile(
        r'\b(?:ranh|trong|co the|nen)\b.*\b(?:luc nao|khi nao|gio nao|may gio|khung gio nao)\b'
        r'|\b(?:luc nao|khi nao|gio nao|may gio)\b.*\b(?:ranh|trong)\b')

    async def free_time(self, transcript, context, adapter, request_context, *, day_start=6, day_end=23):
        """Free hours of the asked days from one verified calendar read, or None for another question."""
        said = self._date_for_weekday(self._weekend_range(normalize_utterance(transcript)))
        folded = self._fold(said)
        if not self._FREE_TIME.search(folded) or self._calendar_intent(said) not in (None, 'query'):
            return None
        if not context.delegation_token:
            return 'Phiên xác thực lịch chưa sẵn sàng.'
        try:
            window = self._pa08_window(folded, said, default_today=False, upcoming=True)
        except ValueError as error:
            return str(error)
        if not window:
            return 'Bạn muốn tìm giờ rảnh vào ngày nào?'
        start, end, _, label = window
        if end - start > timedelta(days=7):
            return 'Mình tìm giờ rảnh tối đa 7 ngày. Bạn muốn xem ngày nào?'
        try:
            reply = await self._saved_tool(adapter, 'schedule.query', SimpleNamespace(
                from_iso=start.isoformat(), to_iso=end.isoformat()), context, request_context)
        except (BackendError, HTTPError, TimeoutError):
            return 'Hiện không thể truy vấn lịch của bạn.'
        items = (reply.data or {}).get('items') if reply.status == 'SUCCESS' else None
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            return 'Hiện không thể truy vấn lịch của bạn.'
        zone = ZoneInfo(self.timezone)
        busy = []
        for item in items:
            if item.get('status') == 'cancelled':
                continue
            try:
                begins = datetime.fromisoformat(str(item['starts_at']).replace('Z', '+00:00')).astimezone(zone)
                ends = datetime.fromisoformat(str(item['ends_at']).replace('Z', '+00:00')).astimezone(zone)
            except (KeyError, TypeError, ValueError):
                return 'Có lịch chưa rõ giờ kết thúc nên mình chưa tính được giờ rảnh.'
            busy.append((begins, ends))
        busy.sort()
        now = self._local_now()
        days = []
        day = start
        while day < end:
            low = max(day.replace(hour=day_start, minute=0, second=0, microsecond=0), now)
            high = day.replace(hour=day_end, minute=0, second=0, microsecond=0)
            gaps = []
            for begins, ends in busy + [(high, high)]:
                if begins > low and min(begins, high) - low >= timedelta(minutes=30):
                    gaps.append((low, min(begins, high)))
                low = max(low, ends)
                if low >= high:
                    break
            if gaps:
                days.append((day, gaps))
            day += timedelta(days=1)
        hours = lambda value: value.strftime('%H:%M')
        if not days:
            return f'{label} bạn không còn khoảng trống từ 30 phút trở lên trong khung {day_start} giờ đến {day_end} giờ.'
        lines = [(f'{self._spoken_day(day)}: ' if len(days) > 1 or end - start > timedelta(days=1) else '')
                 + ', '.join(f'{hours(a)}–{hours(b)}' for a, b in gaps) for day, gaps in days]
        taken = [(b, e) for b, e in busy if b < end and e > start]
        note = (' Đã có lịch: ' + '; '.join(f'{hours(b)}–{hours(e)}' for b, e in taken[:5]) + '.') if taken and len(days) == 1 else ''
        return (f'{label} bạn rảnh: ' + '; '.join(lines) + f' (tính từ {day_start} giờ đến {day_end} giờ).' + note)

    async def _read_schedule(self, start, end, label, title_filter, context, adapter, request_context,
                             *, attribute=None):
        try:
            reply = await self._saved_tool(adapter, 'schedule.query',
                SimpleNamespace(from_iso=start.isoformat(), to_iso=end.isoformat()), context, request_context)
        except (BackendError, HTTPError, TimeoutError):
            return 'Hiện không thể truy vấn lịch của bạn.'
        items = (reply.data or {}).get('items') if reply.status == 'SUCCESS' else None
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            return 'Hiện không thể truy vấn lịch của bạn.'
        all_items = items
        items = [item for item in items if item.get('status') != 'cancelled']
        if title_filter and re.fullmatch(r'(?:(?:thi|vay|the|nhi|sao|ra|nao|co|gi|khong|con|nua|ha|a)\s*)+',
                                         self._fold(title_filter)):
            title_filter = None  # "Ngày mai thì sao": a follow-up question, not an event name.
        if title_filter:
            target = self._fold(title_filter)
            exact = [item for item in items if self._fold(item.get('title') or '') == target]
            items = exact or [item for item in items if re.search(
                rf'(?<!\w){re.escape(target)}(?!\w)', self._fold(item.get('title') or ''))]
            if not items and attribute is None and end - start <= timedelta(days=7):
                # A name that matches nothing (often an STT slip: "lịch" heard as "luật") still
                # answers the day the user asked about instead of a bare not-found.
                day = [item for item in all_items if item.get('status') != 'cancelled']
                self.remember_recent_query(context, 'calendar', day, read_tool='schedule.query',
                                           read_args={'title_filter': None, 'window': (start, end, label), 'attribute': None})
                if not day:
                    return f'{label} bạn chưa có lịch nào.' if label else 'Bạn chưa có lịch nào.'
                return f'Mình không thấy lịch nào tên {title_filter}. ' + self.format_schedule(day, start, end, label)
        self.remember_recent_query(context, 'calendar', items, read_tool='schedule.query',
                                   read_args={'title_filter': title_filter, 'window': (start, end, label),
                                              'attribute': attribute})
        return self.format_schedule(items, start, end, label, title_filter=title_filter, attribute=attribute)

    def format_schedule(self, items, start, end, label, *, title_filter=None, attribute=None):
        """Shared presentation of verified calendar readback for voice and text."""
        if not items and title_filter:
            return f'{label} mình chưa thấy lịch nào tên {title_filter}. Bạn muốn tìm vào khoảng thời gian khác không?'
        if not items:
            return f'{label} bạn chưa có lịch.' if label else 'Bạn chưa có lịch hôm nay.'
        zone = ZoneInfo(self.timezone)
        rendered = []
        visible = items[:10]
        for item in visible:
            title = str(item.get('title') or 'Lịch')
            try:
                begins = datetime.fromisoformat(str(item['starts_at']).replace('Z', '+00:00')).astimezone(zone)
                ends = datetime.fromisoformat(str(item['ends_at']).replace('Z', '+00:00')).astimezone(zone)
                if attribute in ('start', 'end'):
                    instant = begins if attribute == 'start' else ends
                    verb = 'bắt đầu' if attribute == 'start' else 'kết thúc'
                    value = f'{verb} {self._spoken_day(instant)} lúc {self._spoken_time(instant)}'
                elif attribute == 'duration' and ends > begins:
                    minutes, seconds = divmod(int((ends - begins).total_seconds()), 60)
                    value = (f'{minutes} phút' if minutes else '') + (
                        f' {seconds} giây' if seconds else '')
                    value = f'kéo dài {value.strip()}'
                else:
                    value = self._spoken_slot(begins, ends, include_day=(
                        begins.date() != start.date() or end.date() > start.date() + timedelta(days=1)))
                rendered.append(f'{title}, {value}')
            except (KeyError, TypeError, ValueError):
                rendered.append(title)
        choices = [f'{i}. {line}' for i, line in enumerate(rendered, 1)]
        return f'{label or "Hôm nay"} bạn có lịch ' + '; '.join(choices) + '.'

    def forget_recent_query(self, context):
        self._recent_queries.pop(self._key(context), None)

    def recent_query_context(self, context):
        """Expose routing metadata only, without row values or Backend IDs."""
        self.cleanup()
        snapshot = self._recent_queries.get(self._key(context))
        return {'domain': snapshot[1], 'count': len(snapshot[2])} if snapshot else None

    @staticmethod
    def _report_totals(data, label):
        fields = ('total_tasks', 'completed_tasks', 'incomplete_tasks', 'completion_percent')
        if not isinstance(data, dict) or any(type(data.get(field)) not in (int, float) for field in fields):
            return 'Backend chưa cung cấp đủ số liệu báo cáo công việc.'
        return (f"Báo cáo {label}: {data['total_tasks']} công việc, "
                f"{data['completed_tasks']} đã hoàn thành, "
                f"{data['incomplete_tasks']} chưa hoàn thành, tiến độ {data['completion_percent']}%.")

    @classmethod
    def _task_report_scope(cls, text):
        return not re.search(r'\b(?:lich(?: trinh)?|ke hoach)\b', cls._command(text))

    @staticmethod
    def _deadline_mode(text):
        overdue = bool(re.search(r'\bqua han\b', text))
        upcoming = bool(re.search(r'\b(?:sap (?:den|toi|het) han|deadline sap (?:den|toi))\b', text))
        return 'both' if overdue and upcoming else 'overdue' if overdue else 'upcoming' if upcoming else None

    async def query_deadlines(self, transcript, context, adapter, request_context, *, validated=False):
        source = re.sub(r'\b(tuần|tháng) tới\b', r'\1 sau', transcript, flags=re.I)
        folded = self._command(source)
        mode = self._deadline_mode(folded)
        if not validated:
            question = re.match(
                r'^(?:(?:hay|cho toi|cho minh) )*(?:xem|liet ke|kiem tra)\b'
                r'|^(?:(?:toi|minh) )?(?:co |con )?(?:cong viec|viec) (?:nao|gi)\b'
                r'|^(?:sap (?:den|toi|het) han|qua han)\s+(?:co|con) (?:cong viec|viec)\b', folded)
            if (not mode or not question or re.search(
                    r'\b(?:nhac|canh bao|doi|sua|cai dat|bat|tat|danh dau)\b', folded)):
                return None
        self.forget_recent_query(context)
        if not context.dialogue_ready or not context.user_id or not context.device_id or context.device_id == 'web':
            return 'Phiên thiết bị chưa được xác thực để xem thời hạn công việc.'
        if not adapter.supports('deadline.query'):
            return 'Phiên này chưa có đường truy vấn thời hạn công việc.'
        try:
            window = self._pa08_window(folded, source, default_today=False, upcoming=True)
        except ValueError as error:
            return str(error)
        arguments = SimpleNamespace(
            deadline_mode=mode or 'both', timezone=self.timezone,
            from_iso=window[0].isoformat() if window else None,
            to_iso=window[1].isoformat() if window else None)
        try:
            reply = await self._saved_tool(adapter, 'deadline.query', arguments, context, request_context)
        except (BackendError, HTTPError, TimeoutError):
            return 'Hiện chưa thể truy vấn thời hạn công việc.'
        if reply.status != 'SUCCESS':
            return 'Hiện chưa thể truy vấn thời hạn công việc.'
        rows = (reply.data or {}).get('items')
        if not isinstance(rows, list):
            return 'Backend chưa trả dữ liệu thời hạn hợp lệ.'
        label = {'overdue': 'quá hạn', 'upcoming': 'sắp đến hạn', 'both': 'quá hạn hoặc sắp đến hạn'}[
            arguments.deadline_mode]
        if not rows:
            return f'Không có công việc {label} trong phạm vi được hỏi.'
        self.remember_recent_query(context, 'task', rows, read_tool='deadline.query', read_args=vars(arguments))
        zone = ZoneInfo(self.timezone)
        parts = []
        for index, row in enumerate(rows[:10], 1):
            try:
                due = datetime.fromisoformat(row['due_at'].replace('Z', '+00:00'))
                if due.tzinfo is None:
                    due = due.replace(tzinfo=ZoneInfo('UTC'))
                due = due.astimezone(zone)
            except (AttributeError, KeyError, TypeError, ValueError):
                return 'Backend chưa trả dữ liệu thời hạn hợp lệ.'
            state = 'quá hạn' if row['deadline_state'] == 'overdue' else 'sắp đến hạn'
            parts.append(f"{index}. {row['title'] or 'Công việc không tên'}, {state}, hạn {due:%d/%m/%Y %H:%M}")
        return '. '.join(parts) + ('. Tôi chỉ đọc 10 công việc đầu.' if len(rows) > 10 else '.')

    async def check_spoken_conflict(self, text, context, adapter, request_context, *, entities=None):
        parsed = self._parse(text, partial=True) or {}
        if parsed.get('negated') or not all(parsed.get(field) for field in ('date', 'starts_at', 'ends_at')):
            return None
        if entities is not None:
            folded = self._fold(text)
            explicit_days = re.findall(self._SAVED_DAY, folded)
            if any(not re.search(r'(?:/| nam )\d{4}$', day) for day in explicit_days):
                return 'Bạn muốn kiểm tra ngày đó vào năm nào?'
            if len(set(explicit_days)) > 1:
                return 'Bạn hãy nói riêng ngày và giờ bắt đầu, rồi ngày và giờ kết thúc cần kiểm tra.'
            for value, field in ((entities.start, 'starts_at'), (entities.end, 'ends_at')):
                if value is None:
                    continue
                stamp = datetime.fromisoformat(parsed[field])
                if ((value.date and value.date != stamp.date().isoformat())
                        or (value.time and value.time != stamp.strftime('%H:%M'))):
                    return 'Bạn hãy nói lại ngày và khung giờ bắt đầu, kết thúc cần kiểm tra.'
        return await self._read_conflict(
            {field: parsed[field] for field in ('starts_at', 'ends_at')},
            context, adapter, request_context)

    async def _read_conflict(self, bounds, context, adapter, request_context):
        if not adapter.supports('event.check_conflict'):
            return 'Chức năng kiểm tra trùng lịch hiện không khả dụng trong phiên này.'
        try:
            result = await self._saved_tool(adapter, 'event.check_conflict', bounds, context, request_context)
        except (BackendError, HTTPError, TimeoutError):
            return 'Tôi chưa xác minh được khung giờ có bị trùng lịch hay không.'
        value = (result.data or {}).get('has_conflict') if result.status == 'SUCCESS' else None
        if type(value) is not bool:
            return 'Tôi chưa xác minh được khung giờ có bị trùng lịch hay không.'
        if not value:return 'Không thấy lịch trùng trong khung giờ này.'
        details=dict(bounds)
        await self._read_conflict_items(details,context,adapter,request_context)
        return 'Khung giờ này trùng lịch đã lưu. '+self._conflict_description(details)

    def conflict_clarification(self, text):
        """Ask directly for missing bounds in an unambiguous conflict query."""
        command = self._command(text)
        match = (re.fullmatch(r'co (?:bi )?(?:trung|xung dot) lich(?: (.+))? khong', command)
                 or re.fullmatch(r'kiem tra (?:trung|xung dot) lich(?: (.+))?', command))
        if not match:
            return None
        period = match[1]
        if not period:
            return 'Bạn muốn kiểm tra trùng lịch vào ngày nào, từ mấy giờ đến mấy giờ?'
        if not self._SAVED_RANGE.fullmatch(period):
            return None
        try:
            start, end, _ = self._saved_range(period)
        except (ValueError, OverflowError):
            return 'Ngày bạn muốn kiểm tra chưa hợp lệ. Bạn hãy nói lại ngày, tháng và năm.'
        if end - start != timedelta(days=1):
            return 'Bạn muốn kiểm tra ngày nào trong khoảng đó, từ mấy giờ đến mấy giờ?'
        if re.fullmatch(self._SAVED_DAY, period) and not re.search(r'(?:/| nam )[0-9]{4}$', period):
            return 'Ngày đó thuộc năm nào, và bạn muốn kiểm tra từ mấy giờ đến mấy giờ?'
        return 'Bạn muốn kiểm tra từ mấy giờ đến mấy giờ trong ngày đó?'

    # A trailing request for unfinished tasks is a separate read, not part of the calendar scope.
    _UNFINISHED_TASK_CLAUSE = re.compile(
        r'\s+(?:và|cùng)\s+(?:(?:những|các)\s+)?công việc(?:\s+(?:còn|đang))*'
        r'\s+(?:dang dở|dở dang|chưa hoàn thành|chưa xong)(?=[\s.!?]*$)', re.IGNORECASE)

    async def scoped_read(self, operation, transcript, context, adapter, request_context):
        if operation.feature in ('PA-08', 'PA-14') and (
                not context.dialogue_ready or not context.user_id or not context.session_id
                or not context.device_id or context.device_id == 'web'):
            return 'Phiên thiết bị chưa được xác thực để đọc lịch.'
        if operation.feature == 'PA-08':
            temporal_values = [value for value in (operation.entities.start, operation.entities.end) if value]
            if any(value.raw not in operation.source_text for value in temporal_values):
                return 'Bạn muốn xem lịch trong khoảng thời gian nào?'
            target = operation.entities.target_query
            if target and self._fold(target) in self._QUERY_CATEGORY_TARGETS:
                target = None
            if target and target.casefold() not in operation.source_text.casefold():
                return 'Bạn muốn lọc theo tên lịch nào?'
            reply = await self.query(transcript, context, adapter, request_context,
                                     preserve_pending=True, grounded_target=target)
            if reply is not None:
                return reply
            self.forget_recent_query(context)
            # Native fields are grounded evidence, not a second query parser.
            # Resolve the complete user clause through the same date/name roles
            # below, including a date fragment whose introducer was omitted.
            original = self._UNFINISHED_TASK_CLAUSE.sub('', normalize_utterance(transcript))
            named = calendar_named_title(original)
            temporal_source = calendar_evidence_projection(original, (named[2],)) if named else original
            folded = self._fold(temporal_source)
            try:
                window = self._pa08_window(folded, temporal_source, default_today=False, upcoming=True)
                if not window and (operation.entities.start or operation.entities.end):
                    return 'Bạn muốn xem lịch trong ngày hoặc khoảng thời gian nào?'
                start, end, period, label = window or self._pa08_window(folded, temporal_source, upcoming=True)
            except ValueError as error:
                return str(error)
            roles = extract_calendar_roles(original, 'query',
                                           self._calendar_temporal_spans(temporal_source, period), named)
            if any(role.role in ('NEGATION', 'CONTEXT_REFERENCE', 'AMBIGUITY') for role in roles.roles):
                return 'Bạn muốn xem lịch nào hoặc trong khoảng nào?'
            title = target or grounded_calendar_title(roles, original)
            if title and re.fullmatch(r'biet (?:lich(?: trinh)?|su kien)', self._fold(title)):
                title = None  # "cho toi biet lich" asks for the schedule; it names no event.
            if not title and operation.entities.target_query:
                candidate = self._fold(operation.entities.target_query)
                if candidate not in self._QUERY_CATEGORY_TARGETS:
                    if not candidate or not re.search(rf'(?<!\w){re.escape(candidate)}(?!\w)', self._fold(original)):
                        return 'Bạn muốn lọc theo tên lịch nào?'
                    title = operation.entities.target_query
            return await self._read_schedule(start, end, label, title, context, adapter, request_context)
        if operation.feature == 'PA-14':
            if re.search(r'\b(?:trung|xung dot|dung) voi (?:lich|su kien)\s+\S', self._fold(transcript)):
                return 'Tôi có thể kiểm tra khung giờ có trùng lịch, nhưng chưa xác minh được có trùng với một lịch cụ thể hay không.'
            return (await self.check_spoken_conflict(transcript, context, adapter, request_context,
                                                     entities=operation.entities)
                    or 'Bạn muốn kiểm tra trùng lịch vào ngày nào, từ mấy giờ đến mấy giờ?')
        if not self._task_report_scope(transcript):
            return 'Phiên giọng nói hiện chỉ lấy được báo cáo công việc. Chưa có báo cáo tổng hợp lịch hoặc kế hoạch.'
        window = []
        for value in (operation.entities.start, operation.entities.end):
            if value is None:
                continue
            raw = self._command(value.raw)
            try:
                start, end, phrase = self._saved_range(raw)
            except ValueError:
                break
            if not start or phrase != raw:
                break
            window.append((start, end, value.raw))
        expected = int(operation.entities.start is not None) + int(operation.entities.end is not None)
        if re.search(r'\btu\b.+\bden\b', self._command(transcript)) and expected != 2:
            return 'Bạn hãy nói rõ cả ngày bắt đầu và ngày kết thúc kỳ báo cáo.'
        if not window or len(window) != expected or operation.entities.start is None:
            return 'Bạn muốn báo cáo công việc ngày nào, tuần nào hay khoảng từ ngày nào đến ngày nào?'
        start, end = window[0][0], window[-1][1]
        if end <= start:
            return 'Khoảng thời gian báo cáo chưa hợp lệ. Bạn hãy nói lại ngày bắt đầu và kết thúc.'
        if not adapter.supports('report.query'):
            return 'Chức năng báo cáo công việc hiện không khả dụng trong phiên này.'
        result = await self._saved_tool(adapter, 'report.query', SimpleNamespace(
            from_iso=start.isoformat(), to_iso=end.isoformat()), context, request_context)
        if result.status != 'SUCCESS':
            return 'Hiện chưa lấy được số liệu báo cáo công việc.'
        label = window[0][2] if len(window) == 1 else f'{window[0][2]} đến {window[-1][2]}'
        return self._report_totals(result.data, label)

    def remember_recent_query(self, context, domain, rows, *, read_tool=None, read_args=None):
        """Keep one ordered, bounded read snapshot for the authenticated dialogue."""
        self.cleanup()
        key = self._key(context)
        if key not in self._recent_queries and len(self._recent_queries) >= 64:
            oldest = min(self._recent_queries, key=lambda key: self._recent_queries[key][0])
            self._recent_queries.pop(oldest)
        fields = ('id', 'title', 'starts_at', 'ends_at', 'version') if domain == 'calendar' else ('id',)
        if domain == 'memory':
            fields = ('key',)
        identity = fields[0]
        self._recent_queries[key] = (self._now(), domain, tuple(
            {name: item.get(name) for name in fields}
            if isinstance(item, dict) and item.get(identity) is not None
            and str(item[identity]).strip() else None for item in rows[:10]),
            read_tool, dict(read_args or {}))

    @staticmethod
    def _task_list_request(original):
        return re.fullmatch(
            r'(?:(?:hãy|hay|cho tôi|cho toi|cho mình|cho minh)\s+)*'
            r'(?:xem|đọc|doc|liệt kê|liet ke)\s+'
            r'(?:(?:danh sách|danh sach)\s+)?(?:(?:các|cac)\s+)?'
            r'(?:công việc|cong viec)(?:\s+(.+))?', original, re.I)

    async def query_tasks(self, transcript, context, adapter, request_context, *, operation=None):
        original = normalize_utterance(transcript).strip(' ,.!?:;')
        attribute, target_id, priority = None, None, None
        if operation is None:
            ranked = re.fullmatch(r'(?:cong viec|nhiem vu) nao co (?:muc )?uu tien '
                                  r'(thap|trung binh|cao|khan cap)', self._command(original))
            if ranked:
                if ranked[1] == 'khan cap':
                    return 'Backend hi\u1ec7n ch\u1ec9 h\u1ed7 tr\u1ee3 \u01b0u ti\u00ean th\u1ea5p, trung b\u00ecnh v\u00e0 cao.'
                priority = {'thap':'LOW','trung binh':'MEDIUM','cao':'HIGH'}[ranked[1]]
                attribute, reference = 'priority', None
            progress = re.fullmatch(
                r'ti[e\u1ebf]n\s+[d\u0111][o\u1ed9]\s+(?:c[u\u1ee7]a\s+)?c[o\u00f4]ng\s+vi[e\u1ec7]c\s+(.+?)\s+(?:l[a\u00e0]\s+)?bao\s+nhi[e\u00ea]u',
                original, re.I)
            if progress:
                attribute, reference = 'progress', progress[1]
            else:
                context_query = re.fullmatch(
                    r'(?:(?:deadline|han) cua cong viec (do|nay) (?:la )?khi nao|'
                    r'cong viec (do|nay) con (?:nhung )?phan nao chua hoan thanh)', self._command(original))
                if context_query:
                    attribute = 'deadline' if context_query[1] else 'remaining'
                    _, row = self._recent_item(context, context_query[1] or context_query[2], 'task')
                    if row is None:
                        return 'B\u1ea1n mu\u1ed1n h\u1ecfi c\u00f4ng vi\u1ec7c n\u00e0o?'
                    target_id, reference = row['id'], None
        if operation is None and attribute is None:
            match = self._task_list_request(original)
            if not match:
                return None
            reference = match[1]
        elif operation is not None:
            if operation.entities.start or operation.entities.end or operation.entities.status:
                return 'Bạn muốn xem danh sách công việc hay xem một công việc theo tên?'
            reference = operation.entities.target_query or operation.entities.title
            if reference and reference.casefold() not in operation.source_text.casefold():
                return 'Bạn muốn xem công việc nào? Hãy nói rõ tên.'
        if reference and self._command(reference) in {'cua toi', 'cua minh', 'cong viec', 'cac cong viec'}:
            reference = None
        if operation is None and reference and re.search(
                r'\b(?:hom nay|ngay mai|tuan nay|thang nay|chua hoan thanh|qua han|uu tien|tien do)\b',
                self._fold(reference)):
            return None  # Existing time/status/priority routes own these requests.
        try:
            reply = await self._read_task_tool(TaskQueryArgs(reference=reference, task_id=target_id, priority=priority), context, adapter, request_context)
        except ValueError:
            return 'Bạn hãy nói lại tên công việc ngắn gọn hơn.'
        if reply.status == 'NOT_FOUND':
            return 'Không tìm thấy công việc phù hợp.'
        if reply.status not in ('SUCCESS', 'CONFLICT'):
            return 'Hiện chưa thể truy vấn công việc của bạn.'
        data = reply.data or {}
        rows = data.get('items', [])
        if not rows:
            if priority:
                return 'Kh\u00f4ng t\u00ecm th\u1ea5y c\u00f4ng vi\u1ec7c c\u00f3 m\u1ee9c \u01b0u ti\u00ean n\u00e0y.'
            return 'B\u1ea1n ch\u01b0a c\u00f3 c\u00f4ng vi\u1ec7c trong danh s\u00e1ch.'
        self.remember_recent_query(context, 'task', rows, read_tool='task.query')
        if (reference or target_id) and reply.status == 'SUCCESS' and len(rows) == 1:
            row = rows[0]
            if attribute == 'progress' and row.get('effective_progress_percent') is not None:
                return f"{row['title']} đạt {row['effective_progress_percent']}%."
            if attribute == 'deadline':
                due = row.get('due_at')
                return (f"{row['title']} đến hạn {self._spoken_day(self._event_time({'due_at':due}, 'due_at'))}, "
                        f"lúc {self._spoken_time(self._event_time({'due_at':due}, 'due_at'))}.") if due else 'Công việc này chưa có hạn.'
            if attribute == 'remaining':
                children = [child['title'] for child in row.get('subtasks', [])
                            if child.get('status') not in ('cancelled','completed')]
                return (f"{row['title']} còn: " + '; '.join(children) + '.' if children else
                        f"{row['title']} không còn công việc con chưa hoàn thành.")
            return self._task_details(row)
        choices = '; '.join(f"{index}. {self._task_details(row, brief=True)}"
                            for index, row in enumerate(rows, 1))
        if reply.status == 'CONFLICT':
            return f'Có nhiều công việc phù hợp. {choices} Bạn muốn xem công việc số mấy?'
        suffix = ' Tôi chỉ đọc 10 mục đầu.' if data.get('total', len(rows)) > len(rows) else ''
        return f'Công việc của bạn: {choices}.{suffix}'

    def has_task_draft(self, context):
        self.cleanup()
        return self._key(context) in self._task_drafts

    @staticmethod
    def _session_number(word):
        # STT keeps "buổi một" as a word so it is not read as "một buổi".
        from app.personal_assistant.planning_semantic import _NUMBERS
        if word.isdigit():
            return int(word)
        return {CalendarVoiceWorkflow._fold(k): v for k, v in _NUMBERS.items()}[CalendarVoiceWorkflow._fold(word)]

    @staticmethod
    def saved_plan_cancellation_fields(transcript):
        if has_explicit_question_or_conditional_form(transcript):
            return None
        text = normalize_utterance(transcript).strip(' .!?')
        session = re.fullmatch(
            r'(?:hãy |hay )?(?:hủy|huy|huỷ|xóa|xoá|xoa) (?:buổi|buoi) (?:thứ |thu |số |so )?((?:\d{1,3}|một|mot|hai|ba|bốn|bon|năm|nam|sáu|sau|bảy|bay|tám|tam|chín|chin|mười|muoi)) (?:của |cua )?(?:kế hoạch|ke hoach) (.+)', text, re.I)
        remaining = re.fullmatch(
            r'(?:hãy |hay )?(?:hủy|huy|huỷ|xóa|xoá|xoa) (?:toàn bộ |toan bo )?(?:phần còn lại|phan con lai) (?:của |cua )?(?:kế hoạch|ke hoach) (.+)', text, re.I)
        if not session and not remaining:
            return None
        payload = dict(reference=(session[2] if session else remaining[1]).strip(' "“”'),
                       cancel_scope='session' if session else 'remaining')
        if session:
            payload['session_number'] = CalendarVoiceWorkflow._session_number(session[1])
        return payload

    async def start_saved_plan_cancellation(self, transcript, context, adapter, request_context):
        payload = self.saved_plan_cancellation_fields(transcript)
        if payload is None:
            return None
        if not adapter.supports('planning.commit') or not context.dialogue_ready:
            return 'Phiên này chưa có quyền hủy kế hoạch đã lưu.'
        key = self._key(context)
        current = self._task_drafts.get(key) if self.has_task_draft(context) else None
        if current and (not current.get('saved_plan',{}).get('cancel_scope')
                        or current.get('state') in {'EXECUTING','RECONCILING'}):
            return 'Bạn hãy xử lý yêu cầu đang chờ trước.'
        draft = {'created':self._now(),'saved_plan':payload}
        self._task_drafts[key] = draft
        return await self._prepare_saved_plan(draft,context,adapter,request_context)

    async def start_saved_plan_update(self, transcript, context, adapter, request_context, *, operation=None, planning_engine=None, verified_target=None):
        if has_explicit_question_or_conditional_form(transcript):
            return None
        text = normalize_utterance(transcript).strip(' .!?')
        match = re.fullmatch(self._SAVED_CHANGE, text, re.I)
        slot = re.fullmatch(
            r'(?:(?:hãy|hay) )?(?:dời|doi|đổi|chuyển|chuyen|sửa|sua) '
            r'(?:buổi|buoi) (?:thứ |thu |số |so )?(?P<number>(?:\d{1,3}|một|mot|hai|ba|bốn|bon|năm|nam|sáu|sau|bảy|bay|tám|tam|chín|chin|mười|muoi)) (?:của |cua )?'
            r'(?:kế hoạch|ke hoach) (?P<target>.+?) (?:sang|thành|thanh) (?P<time>.+)', text, re.I)
        period_tail = re.search(r' (vào|vao|ưu tiên|uu tien) (?:buổi |buoi )?(sáng|sang|trưa|trua|chiều|chieu|tối|toi)$', text, re.I)
        reschedule_text = text[:period_tail.start()] if period_tail else text
        rearrange = re.fullmatch(
            r'(?:(?:hãy|hay) )?(?:xếp lại|xep lai|sắp xếp lại|sap xep lai|tái lập lịch|tai lap lich) '
            r'(?:lịch |lich )?(?:kế hoạch|ke hoach) (?P<target>.+?)(?: (?:từ|tu) (?P<day>.+))?', reschedule_text, re.I)
        intelligent = bool(rearrange or (operation and operation.entities.reschedule_requested and not match and not slot))
        options = {}
        if not match and not slot and not intelligent and operation is None:
            return None
        reference = None
        changes = {}
        if intelligent:
            if rearrange and period_tail:
                option = 'required_period' if self._fold(period_tail[1]) == 'vao' else 'preferred'
                options[option] = {'sang':'MORNING','trua':'NOON','chieu':'AFTERNOON','toi':'EVENING'}[self._fold(period_tail[2])]
            reference = rearrange['target'] if rearrange else operation.entities.target_query
            if operation and not rearrange:
                entities = operation.entities
                if (entities.end or entities.deadline or entities.duration_minutes or entities.session_count
                        or (entities.start and (not entities.start.date or entities.start.time))
                        or entities.recurrence or entities.sessions_per_week):
                    return 'Bạn hãy tách thay đổi deadline hoặc thời lượng khỏi yêu cầu xếp lại lịch.'
                options['from_day'] = entities.start.date if entities.start else None
                options['preferred'] = entities.preferred_period
            if rearrange and rearrange['day']:
                day = self._command(rearrange['day'])
                if not re.fullmatch(self._SAVED_RANGE,day):
                    return 'Bạn muốn xếp lại các buổi từ ngày nào?'
                try:
                    start,end,_ = self._saved_range(day)
                except (ValueError,OverflowError):
                    return 'Bạn muốn xếp lại các buổi từ ngày nào?'
                if end-start != timedelta(days=1):
                    return 'Bạn hãy nêu một ngày bắt đầu cụ thể.'
                options['from_day'] = start.date().isoformat()
            if not planning_engine:
                return 'Phiên này chưa có dữ liệu lịch bận để xếp lại kế hoạch.'
        elif slot:
            reference = slot['target']
            parsed = self._parse(slot['time'], partial=True, operation='update') or {}
            if not all(parsed.get(key) for key in ('date','starts_at','ends_at')):
                return 'Bạn hãy nêu ngày, giờ bắt đầu và giờ kết thúc của buổi cần dời.'
            changes = {'session_number':self._session_number(slot['number']), 'starts_at':parsed['starts_at'], 'ends_at':parsed['ends_at']}
        elif match:
            reference = match['target']
            field = {'ten':'title','mo ta':'description','ngay bat dau':'start_date','ngay ket thuc':'end_date',
                     'han':'end_date','han chot':'end_date','deadline':'end_date'}[self._fold(match['field'])]
            value = match['value']
            if field.endswith('_date'):
                day = self._command(value)
                if not re.fullmatch(self._SAVED_RANGE, day):
                    return 'Bạn muốn đổi sang ngày nào?'
                try:
                    start, end, _ = self._saved_range(day)
                except (ValueError, OverflowError):
                    return 'Bạn muốn đổi sang ngày nào?'
                if end-start != timedelta(days=1):
                    return 'Bạn hãy nêu một ngày cụ thể.'
                value = start.date().isoformat()
            changes[field] = value
        else:
            entities = operation.entities
            reference = entities.target_query
            if reference and reference.casefold() not in text.casefold():
                return 'Bạn hãy nêu rõ tên kế hoạch cần sửa.' + self.plan_change_syntax()
            if (entities.reschedule_requested or entities.duration_minutes is not None
                    or any(value and value.time for value in (entities.start, entities.end))):
                return 'Bạn hãy chọn buổi và cung cấp giờ bắt đầu, giờ kết thúc của lịch mới qua cập nhật kế hoạch.'
            changes = {key: value for key,value in (('title',entities.title),('description',entities.content))
                       if value and value.casefold() in text.casefold()}
            for field, value in (('start_date', entities.start), ('end_date', entities.end or entities.deadline)):
                if value is None:
                    continue
                day = self._command(value.raw)
                if value.raw not in operation.source_text:
                    return 'Bạn muốn thay đổi ngày nào của kế hoạch?'
                try:
                    absolute = absolute_date(day)
                except ValueError:
                    return 'Ngày của kế hoạch chưa hợp lệ.'
                if absolute:
                    changes[field] = absolute
                    continue
                if not re.fullmatch(self._SAVED_RANGE, day):
                    return 'Bạn muốn thay đổi ngày nào của kế hoạch?'
                start, end, _ = self._saved_range(day)
                if not start or end-start != timedelta(days=1):
                    return 'Bạn hãy nêu một ngày cụ thể cho kế hoạch.'
                changes[field] = start.date().isoformat()
        if verified_target is not None:
            reference=verified_target['title']
        if reference and verified_target is None and reference.casefold() not in text.casefold():
            return 'Bạn hãy nêu rõ tên kế hoạch cần sửa.' + self.plan_change_syntax()
        if not reference or (not changes and not intelligent):
            return 'Bạn muốn sửa kế hoạch nào và thay đổi nội dung gì?' + self.plan_change_syntax(reference)
        current = self._task_drafts.get(self._key(context)) if self.has_task_draft(context) else None
        if current and not (intelligent and current.get('reschedule') is not None
                            and current.get('state') not in {'EXECUTING','RECONCILING'}):
            return 'Bạn hãy hoàn tất hoặc hủy yêu cầu công việc đang chờ trước.'
        if not adapter.supports('planning.commit') or not context.dialogue_ready:
            return 'Phiên này chưa có quyền cập nhật kế hoạch.'
        raw_ref = reference.strip(' "“”')
        clean_ref = re.sub(r'^(?:kế\s+hoạch|ke\s+hoach)\s+', '', raw_ref, flags=re.I).strip() or raw_ref
        draft = {'created':self._now(), 'saved_plan':{'reference':clean_ref, **changes}}
        if raw_ref != clean_ref:
            draft['raw_reference'] = raw_ref
        if verified_target is not None:draft['saved_plan']['plan_id']=verified_target['id']
        if intelligent:
            draft['reschedule'] = options
        self._task_drafts[self._key(context)] = draft
        return await self._prepare_saved_plan(draft,context,adapter,request_context,planning_engine=planning_engine)

    # A whole spoken change of a saved plan: verb, field, plan name and new value.
    _SAVED_CHANGE = (
        r'(?:(?:hãy|hay) )?(?:thay đổi|thay doi|thay|điều chỉnh|dieu chinh|chỉnh sửa|chinh sua|chỉnh|chinh|'
        r'đổi|doi|sửa|sua|dời|cập nhật|cap nhat) '
        r'(?P<field>tên|ten|mô tả|mo ta|ngày bắt đầu|ngay bat dau|ngày kết thúc|ngay ket thuc|'
        r'hạn chót|han chot|hạn|han|deadline) '
        r'(?:của |cua )?(?:kế hoạch|ke hoach) (?P<target>.+?) (?:thành|thanh|sang|đến|den) (?P<value>.+)')

    def saved_plan_change_command(self, transcript):
        """True when the sentence itself names the plan, the field and the new value."""
        text = normalize_utterance(transcript).strip(' .!?')
        return bool(re.fullmatch(self._SAVED_CHANGE, text, re.I)) and not has_explicit_question_or_conditional_form(transcript)

    def _example_day(self):
        day = self._local_now() + timedelta(days=30)
        return f'ngày {day.day} tháng {day.month} năm {day.year}'

    def plan_change_syntax(self, name=None, said=''):
        """One sentence that works as spoken, matching what the user tried to do."""
        name, heard = name or 'A', self._fold(said)
        if re.search(r'\b(?:xoa|huy)\b', heard):
            example = f'Xóa buổi số 1 của kế hoạch {name}'
        elif re.search(r'\bten\b', heard):
            example = f'Đổi tên kế hoạch {name} thành tên mới'
        else:
            example = f'Thay đổi hạn kế hoạch {name} đến {self._example_day()}'
        return f' Chưa thay đổi gì. Hãy nói cả câu, ví dụ: “{example}”.'

    def calendar_change_syntax(self, said=''):
        day, heard = self._example_day(), self._fold(said)
        if re.search(r'\b(?:xoa|huy)\b', heard):
            example = f'Xóa lịch họp {day}'
        elif re.search(r'\bgio\b', heard):
            example = f'Đổi lịch họp {day} sang 2 giờ chiều'
        else:
            example = f'Dời lịch họp sang {day}'
        return f' Chưa thay đổi gì. Hãy nói cả câu, ví dụ: “{example}”.'

    async def _offer_saved_plans(self, draft, context, adapter, request_context):
        """No saved plan has the heard name: the user picks one by number, never a guess."""
        if not adapter.supports('plan.query'):
            return None
        result = await adapter.execute('plan.query', SimpleNamespace(), context,
                                       operation_id=self._operation_id(), request_context=request_context)
        rows = [row for row in ((result.data or {}).get('plans') or [])
                if result.status == 'SUCCESS' and row.get('id') and row.get('title')
                and row.get('status') not in ('completed', 'cancelled')]
        if self._task_drafts.get(self._key(context)) is not draft:
            return 'Yêu cầu đã thay đổi.'
        if not rows or len(rows) > 10:
            return None
        draft['plan_matches'] = [{'id': str(row['id']), 'title': row['title']} for row in rows]
        heard = re.sub(r'^(?:kế\s+hoạch|ke\s+hoach)\s+', '', draft['saved_plan']['reference'], flags=re.I)
        choices = '; '.join(f"{number}. {row['title']}" for number, row in enumerate(rows, 1))
        return (f'Không thấy kế hoạch tên “{heard}”. Bạn đang có: {choices}. '
                'Bạn chọn số mấy? Ví dụ nói “số 1”.')

    async def _prepare_saved_plan(self,draft,context,adapter,request_context,plan_id=None, *, planning_engine=None):
        key = self._key(context)
        try:
            payload = dict(draft['saved_plan'])
            if plan_id:
                payload['plan_id'] = plan_id
            if 'reschedule' in draft:
                snapshot = await adapter.saved_plan_update('prepare',{**payload,'snapshot_only':True},context,request_context)
                if snapshot and snapshot.get('version') and snapshot.get('id'):
                    if not planning_engine:
                        raise ValueError('Planning Engine unavailable')
                    slots, reason = await planning_engine.reschedule_saved(
                        snapshot,reference=self._local_now(),zone=ZoneInfo(self.timezone),
                        **draft['reschedule'],request_context=request_context)
                    request_context.check()
                    if self._task_drafts.get(key) is not draft:
                        return 'Yêu cầu đã thay đổi.'
                    if reason:
                        self._task_drafts.pop(key,None)
                        return reason
                    draft['planned_slots'] = slots
                    payload.update(plan_id=snapshot['id'],source_version=snapshot['version'],slots=list(slots))
                    result = await adapter.saved_plan_update('prepare',payload,context,request_context)
                else:
                    result = snapshot
            else:
                result = await adapter.saved_plan_update('prepare',payload,context,request_context)
                if result and result.get('matches') == []:
                    alt_ref = draft.get('raw_reference') or (
                        'kế hoạch ' + payload['reference']
                        if not payload['reference'].lower().startswith('kế hoạch ') else None)
                    if alt_ref:
                        payload['reference'] = alt_ref
                        draft['saved_plan']['reference'] = alt_ref
                        result = await adapter.saved_plan_update('prepare',payload,context,request_context)
            request_context.check()
            if self._task_drafts.get(key) is not draft:
                return 'Yêu cầu đã thay đổi.'
            if result and result.get('matches') == [] and not payload.get('plan_id'):
                offered = await self._offer_saved_plans(draft, context, adapter, request_context)
                if offered:
                    return offered
            if result and result.get('end_before_sessions'):
                self._task_drafts.pop(key,None)
                return 'Có buổi hoặc công việc nằm sau ngày kết thúc mới. Bạn muốn chọn ngày khác hay dời các buổi đó?'
            if result and result.get('unchanged'):
                self._task_drafts.pop(key,None)
                state = result['unchanged']['status']
                return 'Mục này đã hoàn thành.' if state == 'completed' else 'Mục này đã được hủy.'
            if result and result.get('matches'):
                rows = result['matches']
                if len(rows) <= 10:
                    draft['plan_matches'] = rows
                    choices = '; '.join(f"{i}. {r['title']}, bắt đầu {r.get('start_date') or 'chưa đặt'}"
                                        for i,r in enumerate(rows,1))
                    return f'Nhiều kế hoạch phù hợp. {choices}. Bạn chọn số mấy?'
            if result and result.get('pending_id'):
                preview = result['preview']
                draft['pending_id'] = result['pending_id']
                draft['preview'] = preview
                if payload.get('cancel_scope'):
                    scope = f"buổi {payload['session_number']}" if payload['cancel_scope']=='session' else 'phần còn lại'
                    notice = ' Thông báo đang phát có thể vẫn đến.' if preview['queued_deliveries'] else ''
                    return (f"Hủy {scope} của kế hoạch {preview['title']}? Giữ {preview['completed_sessions']} buổi đã xong. "
                            f"Hủy {preview['cancelling_sessions']} buổi, {preview['tasks']} việc, "
                            f"{preview['events']} lịch và {preview['reminders']} nhắc nhở liên quan.{notice}")
                fields = {'title':'tên', 'description':'mô tả', 'start_date':'ngày bắt đầu', 'end_date':'ngày kết thúc'}
                details = ', '.join(f'{fields[name]} thành {value}' for name,value in draft['saved_plan'].items() if name in fields)
                if draft['saved_plan'].get('total_sessions') is not None:
                    data=draft['saved_plan']
                    details += f" tổng số buổi thành {data['total_sessions']}; thêm {preview.get('added_sessions',0)}, bỏ {preview.get('removed_sessions',0)} buổi chưa có tiến độ. Giữ nguyên các buổi đã làm."
                    if data.get('additional_sessions'):
                        details += ' Buổi bổ sung: '+'; '.join(self._spoken_slot(
                            datetime.fromisoformat(s['starts_at']).astimezone(ZoneInfo(self.timezone)),
                            datetime.fromisoformat(s['ends_at']).astimezone(ZoneInfo(self.timezone)))
                            for s in data['additional_sessions'][:10])
                if 'planned_slots' in draft:
                    slots = draft['planned_slots']
                    first = datetime.fromisoformat(slots[0]['starts_at']).astimezone(ZoneInfo(self.timezone))
                    last = datetime.fromisoformat(slots[-1]['ends_at']).astimezone(ZoneInfo(self.timezone))
                    details = f"xếp lại {len(slots)} buổi từ {first:%d/%m/%Y} đến {last:%d/%m/%Y}"
                if 'session_number' in draft['saved_plan']:
                    slot = draft['saved_plan']
                    start, end = (datetime.fromisoformat(slot[field]).astimezone(ZoneInfo(self.timezone)) for field in ('starts_at','ends_at'))
                    details = f"buổi {slot['session_number']} ngày {start:%d/%m/%Y}, từ {start:%H:%M} đến {end:%H:%M}"
                scope = f" Ảnh hưởng {preview['moved_sessions']} buổi và {preview['moved_tasks']} công việc."
                if preview['conflicting_sessions']:
                    scope += f" Có {len(preview['conflicting_sessions'])} buổi trùng lịch."
                    if preview['suggest_alternative']:
                        scope += ' Hơn 30 phần trăm bị trùng. Bạn có thể chọn thời gian khác.'
                return f"Cập nhật kế hoạch {draft['saved_plan']['reference']}: {details}.{scope} Bạn có đồng ý lưu không?"
        except (BackendError, HTTPError, TimeoutError, ValueError, KeyError, TypeError, PermissionError, AttributeError):
            pass
        if self._task_drafts.get(key) is draft:
            self._task_drafts.pop(key,None)
        heard = re.sub(r'^(?:kế\s+hoạch|ke\s+hoach)\s+', '',
                       str((draft.get('saved_plan') or {}).get('reference') or ''), flags=re.I)
        return ('Chưa chuẩn bị được cập nhật. Hãy kiểm tra tên kế hoạch, phạm vi ngày và các buổi hiện có.'
                + self.plan_change_syntax(heard, 'xóa' if (draft.get('saved_plan') or {}).get('cancel_scope') else
                                          'tên' if (draft.get('saved_plan') or {}).get('title') else ''))

    async def configure_deadline_warning(self, transcript, context, adapter, request_context, *, operation=None):
        text = normalize_utterance(transcript).strip(' .!?')
        folded = self._command(text)
        match = re.fullmatch(
            r'(?:(?:hãy|hay) )?(?P<verb>xem|kiểm tra|kiem tra|bật|bat|tắt|tat|đổi|doi|sửa|sua|cấu hình|cau hinh) '
            r'(?:cảnh báo|canh bao) (?:deadline|hạn chót|han chot|hạn|han) '
            r'(?:cho |của |cua )?(?:công việc|cong viec) (?P<target>.+?)(?: (?P<offset>trước .+))?', text, re.I)
        if operation is None and not match:
            return None
        if not context.dialogue_ready or not adapter.supports('deadline.configure'):
            return 'Phiên chưa có quyền cấu hình cảnh báo deadline.'
        querying = bool(match and self._fold(match['verb']) in ('xem', 'kiem tra'))
        reference = (operation.entities.target_query if operation else None) or (match['target'] if match else None)
        minutes = self.reminders._offsets(self._command(match['offset'])) if match and match['offset'] else None
        enabled = (self._fold(match['verb']) == 'bat') if match and self._fold(match['verb']) in ('bat','tat') else None
        if operation is not None:
            querying = operation.action == 'query'
            entities = operation.entities
            if entities.deadline_warning_minutes is not None:
                grounded = self.reminders._offsets(self._command(operation.source_text))
                if sorted(entities.deadline_warning_minutes) != sorted(grounded or []):
                    return 'Bạn muốn cảnh báo trước deadline bao lâu?'
                minutes = entities.deadline_warning_minutes
            if entities.deadline_warning_enabled is not None:
                enabled = entities.deadline_warning_enabled
        if not reference or (not querying and enabled is None and not minutes):
            return 'Bạn muốn cấu hình cảnh báo cho công việc nào, trước bao lâu hay bật hoặc tắt?'
        if self.has_task_draft(context):
            return 'Bạn hãy hoàn tất hoặc hủy bản nháp công việc đang chờ trước.'
        draft = {'created': self._now(), 'deadline_warning': {'minutes': minutes, 'enabled': enabled},
                 'warning_query': querying}
        relation = self._command(reference)
        if relation in ('do','nay','vua roi') or re.fullmatch(self._LIST_ORDINAL, relation):
            _, item = self._recent_item(context, relation, 'task')
            if not item:
                return 'Bạn hãy nêu tên hoặc chọn lại công việc trong danh sách còn hiệu lực.'
            task_id = item['id']
        else:
            result = await self._read_task_tool(TaskQueryArgs(reference=reference.strip(' "“”')),context,adapter,request_context)
            rows = (result.data or {}).get('items', [])
            if result.status == 'CONFLICT' and rows:
                self.remember_recent_query(context,'task',rows,read_tool='task.query')
                draft['selection'] = self._recent_queries[self._key(context)]
                self._task_drafts[self._key(context)] = draft
                labels = '; '.join(f"{i}. {self._task_details(row, brief=True)}" for i,row in enumerate(rows,1))
                return f'Nhiều công việc phù hợp. {labels}. Bạn chọn số mấy?'
            if result.status != 'SUCCESS' or len(rows) != 1:
                return 'Chưa xác định được công việc. Bạn hãy nêu rõ tên hoặc deadline.'
            task_id = rows[0]['id']
        self._task_drafts[self._key(context)] = draft
        return await self._prepare_deadline_warning(draft,task_id,context,adapter,request_context)

    async def _prepare_deadline_warning(self, draft, task_id, context, adapter, request_context):
        key = self._key(context)
        try:
            row = await adapter.deadline_configuration(task_id,context,request_context)
            if not row or row.get('id') != task_id or row.get('user_id') != context.user_id:
                raise ValueError('Unverified task')
            if self._task_drafts.get(key) is not draft:
                return 'Bản nháp đã thay đổi.'
            changes = draft['deadline_warning']
            minutes = changes['minutes'] or row['minutes']
            enabled = changes['enabled'] if changes['enabled'] is not None else row['enabled']
            times = ', '.join(f'{n // 1440} ngày' if n % 1440 == 0 else f'{n // 60} giờ' if n % 60 == 0 else f'{n} phút' for n in minutes)
            action = f'bật cảnh báo trước deadline {times}' if enabled else 'tắt cảnh báo deadline'
            if draft['warning_query']:
                self._task_drafts.pop(key,None)
                return f"Công việc {row['title']}: {action}."
            args = DeadlineConfigureArgs(target_id=task_id,timezone=self.timezone,expected_revision=row['revision'],
                                          minutes=changes['minutes'],enabled=changes['enabled'])
            prepared = await adapter.prepare_deadline_configuration(args,context,request_context)
            request_context.check()
            if self._task_drafts.get(key) is not draft:
                return 'Bản nháp đã thay đổi.'
            if prepared and prepared.get('pending_id'):
                draft['args'] = args.model_copy(update={'pending_id':prepared['pending_id']})
                draft['title'] = row['title']
                return f"Công việc {row['title']}: {action}. Bạn đồng ý không?"
        except (BackendError,HTTPError,TimeoutError,ValueError,KeyError,TypeError):
            pass
        if self._task_drafts.get(key) is draft:
            self._task_drafts.pop(key,None)
        return 'Chưa xác minh được cấu hình cảnh báo deadline. Chưa lưu thay đổi.'

    async def prepare_requested_deadline_warning(self,draft,task_id,context,adapter,request_context):
        if draft.get('requested_deadline_warning') is None:
            return None
        following={'created':self._now(),'deadline_warning':draft['requested_deadline_warning'],'warning_query':False}
        self._task_drafts[self._key(context)]=following
        return await self._prepare_deadline_warning(following,task_id,context,adapter,request_context)

    async def start_task_update(self, transcript, context, adapter, request_context, *, operation=None):
        text = normalize_utterance(transcript).strip(' .!?')
        field_pattern = r'tên|ten|mô tả|mo ta|nội dung|noi dung|deadline|hạn|han|(?:mức )?ưu tiên|(?:muc )?uu tien'
        transition = re.fullmatch(
            r'(?:(?:hãy|hay)\s+)?(?P<verb>đánh dấu hoàn thành|danh dau hoan thanh|hoàn thành|hoan thanh|'
            r'mở lại|mo lai|hủy|huỷ|huy|xóa|xoá|xoa)\s+(?:công việc|cong viec|việc|viec)\s+(?P<target>.+)',
            text, re.I)
        match = re.fullmatch(
            rf'(?:(?:hãy|hay)\s+)?(?:đổi|doi|sửa|sua|cập nhật|cap nhat)\s+'
            rf'(?P<field>{field_pattern})\s+(?:(?:của|cua)\s+)?(?:công việc|cong viec|việc|viec)\s+'
            r'(?P<target>.+?)\s+(?:thành|thanh|sang)\s+(?P<value>.+)', text, re.I)
        changes = {}
        reference = None
        require_exact_title = False
        folded = self._fold(text)
        semantic_transition = None
        if operation is not None:
            if operation.action == 'delete':
                semantic_transition = 'delete'
            elif operation.action == 'cancel':
                semantic_transition = 'cancel'
            elif operation.action == 'set_status':
                status = operation.entities.status
                if status == 'completed':
                    semantic_transition = 'complete'
                elif status == 'not_completed':
                    semantic_transition = 'not_completed'
                elif status in ('not_started', 'in_progress'):
                    semantic_transition = 'reopen'
            if operation.action in ('cancel', 'set_status') and semantic_transition is None:
                return 'Bạn muốn đánh dấu hoàn thành, mở lại hay hủy công việc nào?'
        if transition or semantic_transition:
            if ((semantic_transition != 'not_completed' and re.search(r'\b(?:chua|chua xong|mot phan|khong|dung)\b|%', folded))
                    or has_explicit_question_or_conditional_form(transcript)):
                return None
            if not transition:
                reference = operation.entities.target_query
                if not reference and (operation.planning or {}).get('session_number') and len(operation.source_text)<=500:
                    reference=operation.source_text
                if not reference or reference.casefold() not in operation.source_text.casefold():
                    return 'Bạn muốn thao tác với công việc nào?'
                changes['transition'] = semantic_transition
            else:
                reference = transition['target'].strip(' "\u201c\u201d')
                if re.search(r'\b(?:va|hoac|sau do|dong thoi|neu)\b|[,;]', self._fold(reference)):
                    return None
                changes['transition'] = {'mo lai': 'reopen', 'huy': 'cancel', 'xoa': 'delete'}.get(
                    self._fold(transition['verb']), 'complete')
        elif operation is None:
            if not match or re.search(r'[,;\n]|\b(?:va|roi|dong thoi|neu)\b', self._fold(match['value'])):
                return None
            reference = match['target'].strip(' "\u201c\u201d')
            field = {'ten': 'title', 'mo ta': 'content', 'noi dung': 'content', 'uu tien': 'priority', 'muc uu tien': 'priority'}.get(
                self._fold(match['field']), 'deadline')
            changes[field] = match['value'].strip(' "\u201c\u201d')
            if field in ('priority', 'title'):
                tail = text[match.start('target'):]
                # Ignore separators inside explicitly quoted names.
                separators = list(re.finditer(
                    r'"[^"]*"|“[^”]*”|(?P<separator>\s+(?:sang|th[a\u00e0]nh)\s+)', tail, re.I))
                boundaries = [entry for entry in separators if entry['separator']]
                if not boundaries:
                    return 'Bạn hãy tách rõ tên công việc cũ và giá trị mới.'
                require_exact_title = field == 'title' and len(boundaries) > 1
                boundary = boundaries[-1]
                reference = tail[:boundary.start()].strip(' "\u201c\u201d')
                changes[field] = tail[boundary.end():].strip(' "\u201c\u201d')
            if field == 'deadline' and self._task_deadline(changes[field]) is None:
                # The title may contain a rename delimiter (for example, a verb).
                target_tail = text[match.start('target'):]
                for boundary in re.finditer(r'\s+(?:sang|th[a\u00e0]nh)\s+', target_tail, re.I):
                    value = target_tail[boundary.end():]
                    if self._task_deadline(value) is not None:
                        reference = target_tail[:boundary.start()].strip(' "\u201c\u201d')
                        changes[field] = value
                        break
        else:
            entities = operation.entities
            reference = entities.target_query or (match['target'] if match else None)
            new_due, start = entities.deadline, entities.start
            if (new_due is None and start and not entities.end
                    and re.search(r'\b(?:doi|sua|cap nhat) (?:han|deadline)\b', self._fold(text))):
                new_due, start = start, None
            if any((entities.status, start, entities.end, entities.recurrence,
                    entities.duration_minutes, entities.category, entities.session_count,
                    entities.sessions_per_week, entities.reschedule_requested)):
                return 'Phiên này hỗ trợ sửa tên, mô tả và hạn công việc. Bạn muốn sửa trường nào?'
            changes = {key: value for key, value in (
                ('title', entities.title), ('content', entities.content), ('priority', entities.priority),
                ('deadline', new_due.raw if new_due else None),
            ) if value is not None}
            folded = self._fold(text)
            requested = {key for key, label in (
                ('title', r'ten'), ('content', r'mo ta|noi dung'), ('deadline', r'han|deadline'), ('priority', r'(?:muc )?uu tien'),
            ) if re.search(rf'\b(?:doi|sua|cap nhat) (?:{label})\b', folded)}
            if not requested or set(changes) != requested:
                return 'Bạn hãy nói rõ từng trường cần sửa và giá trị mới tương ứng.'
            if any(value and value.casefold() not in operation.source_text.casefold()
                   for value in [reference, *(value for key, value in changes.items() if key != 'priority')]):
                return 'Bạn hãy nói rõ công việc cần sửa và giá trị mới.'
        if re.search(r'\b(?:doi cong viec cha|chuyen sang cong viec cha|doi ke hoach|doi trang thai)\b',
                     self._fold(text)):
            return 'Phiên này hỗ trợ sửa tên, mô tả và hạn công việc. Bạn muốn sửa trường nào?'
        if 'priority' in changes:
            value = self._fold(changes['priority'])
            levels = {'thap': 'low', 'trung binh': 'medium', 'cao': 'high', 'khan cap': 'urgent'}
            if operation is not None and not any(
                    mapped == value and re.search(rf'\b{label}\b', self._fold(text))
                    for label, mapped in levels.items()) and not re.search(rf'\b{value}\b', self._fold(text)):
                return 'Bạn muốn đặt mức ưu tiên nào?'
            level = levels.get(value, value)
            if level not in ('low', 'medium', 'high'):
                return 'Hệ thống hỗ trợ mức ưu tiên thấp, trung bình và cao. Bạn muốn chọn mức nào?'
            if len(changes) != 1:
                return 'Bạn hãy xác nhận đổi mức ưu tiên riêng.'
            changes['priority'] = level
        if not reference or not changes or any(value == '' for key, value in changes.items() if key != 'content'):
            return 'Bạn muốn sửa công việc nào và đổi tên, mô tả hoặc hạn thành gì?'
        if 'deadline' in changes:
            deadline = self._task_deadline(changes['deadline'])
            if deadline is None:
                return 'Bạn muốn đổi hạn sang ngày nào, lúc mấy giờ?'
            changes['deadline'] = deadline
        if self.has_task_draft(context):
            return 'Bạn hãy hoàn tất hoặc hủy bản nháp công việc đang chờ trước.'
        if not adapter.supports('task.update'):
            return 'Phiên thiết bị chưa có quyền cập nhật công việc.'
        if operation is not None:
            reference = re.sub(r'^(?:công việc|cong viec)\s+', '', reference, flags=re.I)
        relation = self._command(reference)
        if relation in ('do', 'nay', 'vua roi') or re.fullmatch(self._LIST_ORDINAL, relation):
            _, item = self._recent_item(context, relation, 'task')
            if item is None:
                return 'Bạn muốn sửa công việc số mấy? Nếu danh sách đã hết hạn, hãy xem lại công việc.'
            task_id = item['id']
        else:
            try:
                temporal = {}
                if operation is not None and (operation.planning or {}).get('session_number'):
                    temporal['session_number']=operation.planning['session_number']
                if operation is not None and operation.entities.start is not None:
                    evidence = operation.entities.start.raw
                    clock_match = self._saved_clock_match(self._fold(evidence))
                    clock = self._saved_clock(self._fold(evidence))
                    if not clock_match:
                        original=operation.source_text
                        quoted_target=operation.entities.target_query
                        if quoted_target and quoted_target in original:
                            original=original.replace(quoted_target,' ',1)
                        clock_match=self._saved_clock_match(self._fold(original))
                        clock=self._saved_clock(self._fold(original))
                    if clock_match and clock is None:
                        return 'Bạn muốn chọn buổi lúc mấy giờ, sáng hay chiều/tối?'
                    if clock_match or (operation.planning or {}).get('lookup_from_source'):
                        start,end,_ = self._saved_range(self._fold(evidence))
                        window = (start,end) if start is not None else None
                    else:
                        window = self._pa08_window(self._fold(evidence),evidence,default_today=False)
                    if window:
                        temporal.update(start_at=window[0].isoformat(),end_at=window[1].isoformat())
                    if clock:
                        temporal['start_time']=f'{clock[0]:02d}:{clock[1]:02d}'
                    if not window and not clock and not temporal.get('session_number'):
                        return 'Bạn muốn chọn công việc trong ngày hoặc khung giờ nào?'
                selector = TaskQueryArgs(reference=reference,**temporal)
            except ValueError:
                return 'Bạn hãy nói lại tên công việc.'
            result = await self._read_task_tool(selector, context, adapter, request_context)
            rows = (result.data or {}).get('items', [])
            if require_exact_title and not (
                    result.status == 'SUCCESS' and len(rows) == 1
                    and self._fold(rows[0].get('title', '')) == self._fold(reference)):
                return 'Bạn hãy đặt tên công việc cũ và tên mới trong dấu ngoặc kép.'
            if result.status == 'CONFLICT' and rows:
                self.remember_recent_query(context, 'task', rows, read_tool='task.query')
                self._task_drafts[self._key(context)] = {
                    'created': self._now(), 'update': changes, 'selection': self._recent_queries[self._key(context)],
                }
                labels = '; '.join(f"{i}. {self._task_details(row, brief=True)}"
                                   for i, row in enumerate(rows, 1))
                return f'Nhiều công việc phù hợp. {labels}. Bạn chọn số mấy?'
            if result.status != 'SUCCESS' or len(rows) != 1:
                return 'Chưa xác minh được công việc cần sửa. Bạn hãy nêu rõ tên.'
            task_id = rows[0]['id']
        draft = {'created': self._now(), 'update': changes}
        self._task_drafts[self._key(context)] = draft
        return await self._prepare_task_update(draft, task_id, context, adapter, request_context)

    async def _prepare_task_update(self, draft, task_id, context, adapter, request_context):
        try:
            result = await self._read_task_tool(TaskQueryArgs(task_id=task_id), context, adapter, request_context)
            rows = (result.data or {}).get('items', [])
            if result.status == 'SUCCESS' and len(rows) == 1 and rows[0].get('version'):
                row = rows[0]
                if draft['update'].get('transition') == 'cancel' and row.get('status') == 'completed':
                    self._task_drafts.pop(self._key(context), None)
                    return f"Công việc {row['title']} đã hoàn thành nên không hủy được."
                args = TaskUpdateArgs(target_id=row['id'], timezone=self.timezone,
                                      expected_version=row['version'], changes=draft['update'])
                prepared = await adapter.prepare_task_update(args, context, request_context)
                if prepared and prepared.get('pending_id'):
                    draft['args'] = TaskUpdateArgs.model_validate({
                        **args.model_dump(), 'pending_id': prepared['pending_id'],
                    })
                    draft['title'] = row['title']
                    changes = draft['update']
                    spoken = []
                    if 'transition' in changes:
                        action = {'complete': 'đánh dấu hoàn thành', 'not_completed':'xác nhận không hoàn thành', 'reopen': 'mở lại', 'cancel': 'hủy', 'delete': 'xóa'}
                        return f"Bạn có đồng ý {action[changes['transition']]} công việc {self._task_details(row,brief=True)} không?"
                    if 'priority' in changes:
                        level = {'low': 'thấp', 'medium': 'trung bình', 'high': 'cao'}
                        spoken.append(f"đổi mức ưu tiên thành {level[changes['priority']]}")
                    if 'title' in changes:
                        spoken.append(f"đổi tên thành {changes['title']}")
                    if 'content' in changes:
                        spoken.append(f"đổi mô tả thành {changes['content']}" if changes['content'] else 'xóa mô tả')
                    if 'deadline' in changes:
                        due = changes['deadline']
                        spoken.append(f'đổi hạn sang {due.date} lúc {due.time}')
                    return f"Cập nhật công việc {row['title']}: {', '.join(spoken)}. Bạn có đồng ý không?"
        except (BackendError, HTTPError, TimeoutError, ValueError):
            pass
        self._task_drafts.pop(self._key(context), None)
        return 'Chưa chuẩn bị được cập nhật. Bạn hãy xem lại công việc rồi nêu thay đổi.'

    def _task_deadline(self, text, *, allow_past=False):
        if not text or len(text) > 300:
            return None
        folded = re.sub(r'\bnam nay\b', f'nam {self._local_now().year}', self._fold(text))
        day = self._SAVED_RANGE.search(folded)
        if not day:
            return None
        remainder = (folded[:day.start()] + ' ' + folded[day.end():]).strip(' ,.')
        match = re.fullmatch(rf'(?:(?:vao|luc)\s+)?{self._CLOCK}(?:\s+(?:nhe|nha|a))?', remainder)
        clock = self._clock_value(*match.groups()) if match else None
        if clock is None:
            return None
        try:
            start, end, _ = self._saved_range(day[0])
        except (ValueError, OverflowError):
            return None
        if end - start != timedelta(days=1):
            return None
        # A day without a year means this year, as for calendar; never save a moment already past.
        year_omitted = (re.fullmatch(self._SAVED_DAY, day[0])
                        and not re.search(r'(?:/| nam )\d{4}$', day[0]))
        if (year_omitted and not allow_past
                and start.replace(hour=clock[0], minute=clock[1]) <= self._local_now()):
            return None
        return Deadline(raw=text, date=start.date().isoformat(), time=f'{clock[0]:02d}:{clock[1]:02d}')

    async def start_task_creation(self, transcript, context, adapter, request_context, *, operation=None):
        original = normalize_utterance(transcript).strip(' .!?')
        match = re.fullmatch(
            r'(?:(?:hãy|hay|cho tôi|cho toi|tôi muốn|toi muon)\s+)*'
            r'(?:tạo|tao|thêm|them)\s+(?:công việc|cong viec)(?P<child>\s+con\b)?\s*(?P<details>.*)',
            original, re.I)
        if not match and operation is None:
            return None
        priority = None
        if operation is None:
            priority_suffix = re.search(
                r'\s+(?:[u\u01b0]u\s+ti[e\u00ea]n)\s+(th[a\u1ea5]p|trung\s+b[i\u00ec]nh|cao|kh[a\u1ea9]n\s+c[a\u1ea5]p)$',
                original, re.I)
            if priority_suffix:
                priority = {'thap':'low','trung binh':'medium','cao':'high','khan cap':'urgent'}[
                    self._fold(priority_suffix[1])]
                if priority == 'urgent':
                    return 'Backend hi\u1ec7n ch\u1ec9 h\u1ed7 tr\u1ee3 \u01b0u ti\u00ean th\u1ea5p, trung b\u00ecnh v\u00e0 cao.'
            command_text = original[:priority_suffix.start()] if priority_suffix else original
            if re.search(r'[,;\n]|\b(?:noi dung|uu tien|mo ta|dong thoi|neu)\b', self._fold(command_text)):
                return None
        if self.has_task_draft(context):
            return 'Bạn muốn tiếp tục bản nháp công việc đang chờ hay hủy bản nháp đó?'
        if not adapter.supports('task.create'):
            return 'Phiên thiết bị chưa có quyền tạo công việc.'
        title, deadline_text, parent, content = None, None, None, None
        deadline_mark = r'(?:^|\s+)(?:đến hạn|den han|hạn chót|han chot|deadline|hạn|han)\s+'
        is_child = bool(re.search(
            r'\b(?:(?:cong viec|nhiem vu) con|thuoc cong viec|cho cong viec cha)\b',
            self._fold(original)))
        if match:
            details = (original[match.start('details'):priority_suffix.start()]
                       if operation is None and priority_suffix else match['details'])
            if is_child:
                parent_match = re.search(
                    r'\s+(?:cho|thuộc|thuoc|của|cua)\s+(?:công việc|cong viec)(?:\s+cha)?\s+'
                    r'(.+?)(?=\s+(?:đến hạn|den han|hạn chót|han chot|deadline|hạn|han)\s+|$)',
                    details, re.I)
                if parent_match:
                    parent = parent_match[1].strip(' ,:"“”') or None
                    details = details[:parent_match.start()] + details[parent_match.end():]
            split = re.split(deadline_mark, details, maxsplit=1, flags=re.I)
            title = split[0].strip(' ,:"“”') or None
            deadline_text = split[1] if len(split) == 2 else None
        if operation is not None:
            # Names and evidence must belong to the current utterance; parent
            # identifiers are obtained exclusively through task.query.
            entities = operation.entities
            if entities.priority == 'urgent':
                return 'Backend công việc hiện hỗ trợ ưu tiên thấp, trung bình và cao. Bạn muốn chọn mức nào?'
            if entities.title and entities.title in original:
                title = entities.title
                # Drop a trailing deadline only when it really names a day ("gia hạn hợp đồng" stays).
                head, *tail = re.split(deadline_mark, title, maxsplit=1, flags=re.I)
                if tail and self._SAVED_RANGE.search(self._fold(tail[0])):
                    title = head.strip(' ,:"“”') or None
            if not deadline_text and entities.deadline and entities.deadline.raw in original:
                deadline_text = entities.deadline.raw
            if entities.content:
                if entities.content not in original:
                    return 'Bạn hãy nói rõ nội dung muốn lưu cho công việc.'
                content = entities.content
        key = self._key(context)
        draft = {'created': self._now(), 'title': title, 'deadline': self._task_deadline(deadline_text),
                 'parent': parent, 'child': is_child, 'content': content,
                 'priority':operation.entities.priority if operation is not None else priority,
                 'source_text':transcript,'source_operation':operation}
        if draft['deadline'] is None and self._task_deadline(deadline_text, allow_past=True):
            draft['passed_deadline'] = True
        if draft['deadline'] is None and deadline_text and self._task_deadline(f'12 giờ trưa {deadline_text}', allow_past=True):
            draft['deadline_day'] = self._clean_answer(deadline_text)  # 'ngày 30 tháng 12 nhà' keeps only the day.
        self._task_drafts[key] = draft
        return await self._prepare_task_draft(draft, context, adapter, request_context)

    async def _prepare_task_draft(self, draft, context, adapter, request_context):
        if not draft['title']:
            return 'Bạn muốn đặt tên công việc là gì? Hãy nói “tên là” rồi nêu tên.'
        if not draft['deadline']:
            if draft.get('passed_deadline'):
                return 'Thời điểm đó trong năm nay đã qua. Bạn hãy nói lại ngày giờ kèm năm.'
            return 'Công việc này đến hạn ngày nào, lúc mấy giờ?'
        if draft['child'] and not draft.get('parent_id'):
            if not draft['parent']:
                return 'Công việc con thuộc công việc cha nào? Hãy nói “công việc cha là” rồi nêu tên.'
            try:
                selector = TaskQueryArgs(reference=draft['parent'])
            except ValueError:
                return 'Bạn hãy nói lại tên công việc cha ngắn gọn hơn.'
            result = await self._read_task_tool(selector, context, adapter, request_context)
            rows = (result.data or {}).get('items', [])
            if result.status == 'CONFLICT' and rows:
                self.remember_recent_query(context, 'task', rows, read_tool='task.query')
                draft['selection'] = self._recent_queries[self._key(context)]
                labels = '; '.join(f"{i}. {self._task_details(row, brief=True)}"
                                   for i, row in enumerate(rows, 1))
                return f'Nhiều công việc cha phù hợp. {labels}. Bạn chọn số mấy?'
            if result.status != 'SUCCESS' or len(rows) != 1:
                return 'Chưa xác minh được công việc cha. Bạn hãy nói rõ tên công việc cha.'
            draft['parent_id'], draft['parent'] = rows[0]['id'], rows[0]['title']
        try:
            args = TaskCreateArgs(title=draft['title'], deadline=draft['deadline'], priority=draft.get('priority'),
                                  timezone=self.timezone, parent_task_id=draft.get('parent_id'),
                                  content=draft['content'])
            prepared = await adapter.prepare_task_creation(args, context, request_context)
            if not prepared or not prepared.get('pending_id'):
                return 'Chưa chuẩn bị được bản nháp công việc. Chưa có công việc nào được ghi.'
            draft['args'] = TaskCreateArgs.model_validate({
                **args.model_dump(), 'pending_id': prepared['pending_id'],
            })
        except (BackendError, HTTPError, TimeoutError, ValueError):
            return 'Chưa chuẩn bị được bản nháp công việc. Chưa có công việc nào được ghi.'
        parent = f", thuộc công việc {draft['parent']}" if draft['child'] else ''
        details = f", nội dung {args.content}" if args.content else ''
        if args.priority:
            details += ', ưu tiên ' + {'low':'thấp','medium':'trung bình','high':'cao','urgent':'khẩn cấp'}[args.priority]
        return (f'Tạo công việc {args.title}{parent}{details}, hạn {args.deadline.date} lúc {args.deadline.time}. '
                'Bạn có đồng ý tạo công việc này không?')

    async def continue_task_creation(self, transcript, context, adapter, request_context, *, other_pending, planning_engine=None):
        if not self.has_task_draft(context):
            return None
        key = self._key(context)
        draft = self._task_drafts[key]
        if draft.get('state') in {'EXECUTING', 'RECONCILING'}:
            return None
        folded = self._command(transcript)
        if 'saved_plan' in draft:
            from app.personal_assistant.confirmation import native_confirmation_for
            control = native_confirmation_for(request_context,'task') or classify_confirmation(transcript)
            if draft.get('preview',{}).get('conflicting_sessions') and self._is_conflict_specific_consent(folded):
                control=ConfirmationKind.CONFIRM
            if has_explicit_question_or_conditional_form(transcript):
                return None
            if other_pending and (control != ConfirmationKind.OTHER or re.fullmatch(self._LIST_ORDINAL, folded)):
                return 'Bạn muốn xử lý bản nháp kế hoạch hay yêu cầu đang chờ khác?'
            if control in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL):
                self._task_drafts.pop(key,None)
                if draft.get('pending_id'):
                    try:
                        await adapter.saved_plan_update('confirm', {
                            'pending_id':draft['pending_id'], 'rejected':True,
                        },context,request_context)
                    except (BackendError, HTTPError, TimeoutError):
                        pass
                return 'Đã hủy đề xuất sửa kế hoạch.'
            if draft.get('planned_slots') and re.fullmatch(
                    r'(?:xem|doc|nghe)(?: chi tiet)? (?:phuong an|lich moi|lich de xuat)', folded):
                zone = ZoneInfo(self.timezone)
                dates = [datetime.fromisoformat(s['starts_at']).astimezone(zone) for s in draft['planned_slots']]
                return '; '.join(f'{i}. {stamp:%d/%m lúc %H:%M}' for i,stamp in enumerate(dates,1)) + '.'
            if control == ConfirmationKind.CONFIRM and draft.get('pending_id'):
                if draft['preview'].get('conflicting_sessions') and not self._is_conflict_specific_consent(folded):
                    return 'Phương án có lịch trùng. Bạn có xác nhận lưu dù trùng lịch không?'
                draft['state'] = 'EXECUTING'
                request_context.business_result={'reference':draft,'status':'UNKNOWN','backend':None}
                try:
                    result = await adapter.saved_plan_update('confirm', {
                        'pending_id':draft['pending_id'],
                        'allow_conflict':bool(draft['preview'].get('conflicting_sessions')),
                    },context,request_context)
                except (BackendError, HTTPError, TimeoutError):
                    result = None
                if result and result.get('id') == draft['preview']['id'] and result.get('user_id') == context.user_id:
                    request_context.business_result.update(status='SUCCESS',backend=result)
                    if self._task_drafts.get(key) is draft:
                        self._task_drafts.pop(key,None)
                    if draft['saved_plan'].get('cancel_scope'):
                        notice = ' Thông báo đã gửi đi có thể vẫn đến.' if result.get('queued_deliveries') else ''
                        return 'Đã hủy phạm vi đã xác nhận.' + notice
                    return 'Đã cập nhật kế hoạch.'
                if result and result.get('conflict'):
                    request_context.business_result.update(status='FAILED')
                    if self._task_drafts.get(key) is draft:
                        self._task_drafts.pop(key,None)
                    return 'Lịch hoặc kế hoạch đã đổi. Hãy yêu cầu xếp lại để xem phương án mới trước khi xác nhận.'
                draft['state'] = 'RECONCILING'
                return 'Chưa xác minh được cập nhật kế hoạch.'
            if draft.get('plan_matches') and re.fullmatch(self._LIST_ORDINAL,folded):
                index = self._ordinal_index(folded,len(draft['plan_matches']))
                if index is None:
                    return 'Bạn hãy chọn số trong danh sách kế hoạch.'
                # The list is answered: what follows is a yes or no, not another number.
                chosen = draft.pop('plan_matches')[index]
                draft['saved_plan']['reference'] = chosen.get('title') or draft['saved_plan']['reference']
                return await self._prepare_saved_plan(draft,context,adapter,request_context,chosen['id'], planning_engine=planning_engine)
            return None
        warning = 'deadline_warning' in draft
        updating = 'update' in draft
        from app.personal_assistant.confirmation import native_confirmation_for
        control = native_confirmation_for(request_context,'task') or classify_confirmation(transcript)
        scope = confirmation_scope(transcript, classified=control)
        verb = 'cap nhat' if updating else 'tao'
        task_confirm = re.fullmatch(rf'(?:dong y|xac nhan) {verb} cong viec(?: nay)?', folded)
        task_cancel = re.fullmatch(rf'(?:huy|khong {verb}) (?:ban nhap )?cong viec(?: nay)?', folded)
        if has_explicit_question_or_conditional_form(transcript):
            return None
        if scope in ('calendar', 'memory') and not (task_confirm or task_cancel):
            return None
        neutral = (control == ConfirmationKind.CONFIRM or re.fullmatch(
            r'(?:khong|khong dong y|huy|huy di|thoi|thoi bo di)', folded))
        if neutral and other_pending and not (task_confirm or task_cancel):
            return 'Bạn muốn xác nhận hoặc hủy bản nháp nào? Hãy nêu rõ công việc, lịch hoặc ghi nhớ.'
        if task_cancel or (neutral and control != ConfirmationKind.CONFIRM):
            if warning and draft.get('args') and hasattr(adapter,'reject_deadline_configuration'):
                try:
                    await adapter.reject_deadline_configuration(draft['args'].pending_id,context,request_context)
                except (BackendError,HTTPError,TimeoutError):
                    pass
            if not self.stop_draft(context, self.stop_snapshot(context, 'task')):
                return None
            if request_context is not None:
                request_context.business_result = {'reference': draft, 'status': 'REJECTED', 'backend': None}
            return 'Đã hủy đề xuất cảnh báo deadline.' if warning else 'Đã hủy bản nháp công việc.'
        if task_confirm or control == ConfirmationKind.CONFIRM:
            if not draft.get('args'):
                return 'Bản nháp công việc chưa đủ thông tin hoặc chưa được Backend chuẩn bị.'
            draft['state'] = 'EXECUTING'
            if request_context is not None:
                request_context.business_result = {'reference': draft, 'status': 'UNKNOWN', 'backend': None}
            try:
                tool = 'deadline.configure' if warning else 'task.update' if updating else 'task.create'
                result = await self._saved_tool(adapter, tool, draft['args'], context, request_context)
            except (BackendError, HTTPError, TimeoutError):
                result = None
            if self._task_drafts.get(key) is not draft:
                if result and result.status=='SUCCESS' and result.backend_confirmed and result.receipt:
                    if request_context is not None:
                        request_context.business_result.update(status='SUCCESS',backend=result.data)
                return 'Bản nháp đã thay đổi trong lúc xử lý. Giữ yêu cầu mới; hãy kiểm tra kết quả thao tác trước.'
            if (updating or warning) and result and result.status == 'CONFLICT':
                if request_context is not None:
                    request_context.business_result.update(status='FAILED')
                self._task_drafts.pop(key, None)
                return 'Bản nháp hết hiệu lực hoặc công việc đã thay đổi. Bạn hãy xem lại trước khi cập nhật.'
            if not result or result.status != 'SUCCESS' or not result.backend_confirmed or not result.receipt:
                draft['state'] = 'RECONCILING'
                if result and result.status in ('VALIDATION_ERROR','FORBIDDEN','NOT_FOUND','CONFLICT'):
                    if request_context is not None:
                        request_context.business_result.update(status='FAILED')
                    self._task_drafts.pop(key,None)
                action = 'cập nhật cảnh báo deadline cho' if warning else 'cập nhật' if updating else 'tạo'
                return f'Chưa xác minh được kết quả {action} công việc. Tôi sẽ không tự gửi lại yêu cầu.'
            action = 'cập nhật' if updating else 'tạo'
            if updating:
                action = {'complete': 'đánh dấu hoàn thành', 'not_completed':'xác nhận không hoàn thành', 'reopen': 'mở lại', 'cancel': 'hủy', 'delete': 'xóa'}.get(
                    draft['update'].get('transition'), action)
                if draft['update'].get('transition') in ('cancel', 'delete'):
                    self._recent_queries.pop(key, None)
                else:
                    self.remember_recent_query(context, 'task', [result.data], read_tool='task.query')
            if request_context is not None:
                request_context.business_result.update(status='SUCCESS', backend=result.data)
            self._task_drafts.pop(key, None)
            if not updating and not warning and draft.get('requested_deadline_warning') is not None:
                reply = await self.prepare_requested_deadline_warning(draft,result.data['id'],context,adapter,request_context)
                return f"Đã tạo công việc {result.data['title']}. {reply}"
            return 'Đã cập nhật cảnh báo deadline.' if warning else f"Đã {action} công việc {result.data.get('title') or draft.get('title')}."
        if draft.get('args'):
            return None
        if draft.get('selection') and re.fullmatch(self._LIST_ORDINAL, folded):
            if other_pending:
                return 'Bạn muốn chọn mục cho bản nháp công việc hay yêu cầu đang chờ khác?'
            snapshot = draft['selection']
            index = self._ordinal_index(folded, len(snapshot[2]))
            item = snapshot[2][index] if index is not None else None
            if self._now() - snapshot[0] > self.ttl or item is None:
                return 'Danh sách đã thay đổi hoặc số chưa hợp lệ. Bạn hãy xem lại các lựa chọn.'
            if warning:
                draft.pop('selection', None)
                return await self._prepare_deadline_warning(draft,item['id'],context,adapter,request_context)
            if updating:
                draft.pop('selection', None)
                return await self._prepare_task_update(draft, item['id'], context, adapter, request_context)
            reply = await self._read_task_tool(TaskQueryArgs(task_id=item['id']), context, adapter, request_context)
            if reply.status != 'SUCCESS':
                return 'Chưa xác minh lại được công việc cha đã chọn.'
            row = reply.data['items'][0]
            draft['parent_id'], draft['parent'] = row['id'], row['title']
            draft.pop('selection', None)
        elif updating:
            return None
        elif not other_pending and not draft['deadline'] and (deadline := self._task_deadline(transcript) or (
                draft.get('deadline_day')
                and self._task_deadline(f"{self._clean_answer(transcript)} {draft['deadline_day']}"))):
            draft['deadline'] = deadline
        else:
            original = normalize_utterance(transcript).strip(' .!?')
            title = re.fullmatch(r'(?:tên là|ten la)\s+(.+)', original, re.I)
            parent = re.fullmatch(r'(?:công việc cha là|cong viec cha la)\s+(.+)', original, re.I)
            if title and not draft['title']:
                draft['title'] = title[1]
            elif parent and draft['child']:
                draft['parent'] = parent[1]
                draft.pop('parent_id', None)
                draft.pop('selection', None)
            else:
                return None
        return await self._prepare_task_draft(draft, context, adapter, request_context)

    async def _read_task_tool(self, args, context, adapter, request_context):
        if not adapter.supports('task.query'):
            return BackendToolReply('UNAVAILABLE')
        try:
            return await self._saved_tool(adapter, 'task.query', args, context, request_context)
        except (BackendError, HTTPError, TimeoutError):
            return BackendToolReply('UNAVAILABLE')

    def _task_details(self,row, *, brief=False):
        details = [row.get('title') or 'Công việc không tên']
        if row.get('parent_task_title'):
            details.append(f"thuộc công việc {row['parent_task_title']}")
        if row.get('due_at'):
            try:
                due=datetime.fromisoformat(row['due_at'].replace('Z','+00:00'))
                if due.tzinfo is not None:due=due.astimezone(ZoneInfo(self.timezone))
                details.append('hạn ' + due.strftime('%d/%m/%Y %H:%M'))
            except ValueError:
                pass
        if not brief and row.get('subtasks'):
            details.append('công việc con: ' + ', '.join(
                item.get('title') or 'không tên' for item in row['subtasks'][:10]))
        return ', '.join(details)

    def _recent_item(self, context, reference, domain=None):
        self.cleanup()
        snapshot = self._recent_queries.get(self._key(context))
        if snapshot is None or domain is not None and snapshot[1] != domain:
            return None, None
        rows = snapshot[2]
        if (reference is None and domain=='plan') or reference in ('do', 'nay', 'vua roi', 'cai do', 'cai nay', 'muc do', 'muc nay'):
            index = 0 if len(rows) == 1 else None
        else:
            index = self._ordinal_index(reference, len(rows))
        return snapshot, rows[index] if index is not None else None

    def _recent_event(self, context, reference):
        return self._recent_item(context, reference, 'calendar')[1]

    _LIST_REF_COMMAND = re.compile(
        r'^(?:(?:hãy|giúp (?:tôi|mình)|làm ơn) )*(?P<verb>xóa|xoá|hủy|huỷ|dời|đổi|sửa|chuyển) '
        r'(?:(?:cái|lịch|buổi|mục|việc) )*(?P<ref>đầu tiên|cuối cùng|thứ (?:nhất|hai|ba|tư|năm)|số \d{1,2}|đó|này|vừa rồi)'
        r'(?: trong danh sách)?(?P<rest>(?: .*)?)$')
    _LIST_REF_INDEX = {'đầu tiên': 0, 'thứ nhất': 0, 'thứ hai': 1, 'thứ ba': 2, 'thứ tư': 3, 'thứ năm': 4, 'cuối cùng': -1}

    def list_reference_command(self, transcript, context):
        """"Xóa cái đầu tiên đi" after reading the calendar: the same command with that event's own title and date.

        Only the verified rows of the last calendar read are used; anything unclear returns None.
        """
        said = ' '.join(unicodedata.normalize('NFC', transcript).lower().split()).strip(' .!?')
        found = self._LIST_REF_COMMAND.match(said)
        self.cleanup()
        snapshot = self._recent_queries.get(self._key(context))
        if not found or snapshot is None or snapshot[1] != 'calendar':
            return None
        rows = [row for row in snapshot[2] if row]
        ref = found['ref']
        if ref.startswith('số '):
            index = int(ref[3:]) - 1
        elif ref in self._LIST_REF_INDEX:
            index = self._LIST_REF_INDEX[ref]
        else:
            index = 0 if len(rows) == 1 else None
        if index is None or not rows or not -len(rows) <= index < len(rows):
            return None
        row = rows[index]
        try:
            begins = datetime.fromisoformat(str(row['starts_at']).replace('Z', '+00:00')).astimezone(ZoneInfo(self.timezone))
        except (KeyError, TypeError, ValueError):
            return None
        title = str(row.get('title') or '').strip()
        if not title:
            return None
        rest = re.sub(r'(?: (?:đi|nhé|nha|nhá|giúp tôi|giúp mình))+$', '', found['rest']).rstrip()
        verb = found['verb'].capitalize()
        if verb == 'Đổi' and re.search(r'\b(?:sang|đến|tới|qua)\b', rest):
            verb = 'Dời'
        return f'{verb} lịch {title} ngày {begins.day} tháng {begins.month} năm {begins.year}{rest}'

    async def related_reference(self, transcript, context, adapter, request_context, *,
                                read_memory, has_other_pending):
        """Resolve only explicit references to the last spoken read result."""
        text = self._command(transcript)
        ordinal = self._LIST_ORDINAL
        target = (rf'(?:(cong viec|ke hoach|thoi quen|so thich) (do|nay|vua roi|{ordinal})'
                  r'|(cai do|cai nay|muc do|muc nay))')
        mutation = re.fullmatch(rf'(?:hay )?(?:xoa|sua|doi(?: ten)?|cap nhat) {target}(?: .+)?', text)
        match = mutation or re.fullmatch(rf'(?:(?:xem|doc|cho xem) )?{target}', text)
        self.cleanup()
        key = self._key(context)
        last = self._recent_queries.get(key)
        task_ordinal = (not match and last and last[1] == 'task' and last[3] == 'task.query'
                        and re.fullmatch(ordinal, text))
        if not match and not task_ordinal:
            return None
        explicit_read = not mutation and bool(re.match(r'^(?:xem|doc|cho xem)\s', text))
        if not explicit_read and (has_other_pending() or key in self._drafts):
            return 'Bạn đang nói đến mục vừa xem hay yêu cầu đang chờ? Hãy nói rõ đối tượng.'
        domain = {'cong viec': 'task', 'ke hoach': 'plan',
                  'thoi quen': 'habit', 'so thich': 'preference'}.get(match[1]) if match else 'task'
        reference = (match[2] or match[3]) if match else text
        snapshot, item = self._recent_item(context, reference, domain)
        if snapshot is None:
            return 'Tôi chưa có danh sách phù hợp hoặc danh sách đã hết hạn. Bạn hãy truy xuất lại.'
        if item is None:
            return 'Bạn muốn mục số mấy trong danh sách vừa xem? Nếu chưa rõ, hãy truy xuất lại.'
        domain = snapshot[1]
        if mutation:
            if domain in ('habit', 'preference'):
                return 'Danh sách trí nhớ chưa có mã bản ghi để xác minh mục sửa hoặc xóa. Chưa có thay đổi.'
            if domain in ('task', 'plan'):
                return 'Phiên giọng nói chưa hỗ trợ sửa hoặc xóa mục này từ danh sách vừa xem. Chưa có thay đổi.'
            return 'Bạn hãy nói rõ “lịch số” và số thứ tự của lịch muốn sửa hoặc xóa.'
        if domain in ('habit', 'preference'):
            reply = await read_memory(item['key'])
            self.cleanup()
            if self._recent_queries.get(key) is not snapshot:
                return 'Ngữ cảnh đã thay đổi. Bạn hãy truy xuất lại danh sách.'
            return reply
        if domain == 'calendar':
            if not item.get('title'):
                return 'Bạn hãy xem lại danh sách để xác định lịch.'
            return f"{item['title']}, {self._local_event_slot(item)}."
        tool = snapshot[3] or ('plan.query' if domain == 'plan' else None)
        if domain == 'task' and tool == 'task.query':
            reply = await self._read_task_tool(TaskQueryArgs(task_id=str(item['id'])),
                                              context, adapter, request_context)
            self.cleanup()
            if self._recent_queries.get(key) is not snapshot:
                return 'Ngữ cảnh đã thay đổi. Bạn hãy truy xuất lại danh sách.'
            if reply.status == 'NOT_FOUND':
                self.forget_recent_query(context)
                return 'Công việc này không còn trong danh sách. Bạn hãy truy xuất lại.'
            if reply.status != 'SUCCESS' or not (reply.data or {}).get('items'):
                return 'Hiện chưa thể xác minh lại công việc.'
            return self._task_details(reply.data['items'][0])
        if tool is None:
            return 'Phiên này chưa có cách đọc lại mục đã chọn.'
        try:
            reply = await self._saved_tool(adapter, tool, SimpleNamespace(**snapshot[4]),
                                           context, request_context)
        except (BackendError, HTTPError, TimeoutError):
            return 'Hiện chưa thể xác minh lại mục này.'
        self.cleanup()
        if self._recent_queries.get(key) is not snapshot:
            return 'Ngữ cảnh đã thay đổi. Bạn hãy truy xuất lại danh sách.'
        field = 'plans' if domain == 'plan' else 'items' if tool in ('report.query', 'deadline.query') else 'tasks'
        rows = (reply.data or {}).get(field, []) if reply.status == 'SUCCESS' else []
        matches = ([row for row in rows if isinstance(row, dict)
                    and str(row.get('id')) == str(item['id'])] if isinstance(rows, list) else [])
        if len(matches) != 1 or not matches[0].get('title'):
            self.forget_recent_query(context)
            return 'Mục này không còn trong kết quả đã xác thực. Bạn hãy truy xuất lại.'
        row = matches[0]
        if domain == 'plan':
            return (f"Kế hoạch {row['title']}: đã hoàn thành {row['completed_sessions']} "
                    f"trên {row['total_sessions']} buổi."
                    if all(isinstance(row.get(name), (int, float)) for name in
                           ('completed_sessions', 'total_sessions')) else f"Kế hoạch {row['title']}.")
        return f"Công việc {row['title']}."

    def _local_event_slot(self, row):
        try:
            return self._spoken_slot(self._event_time(row, 'starts_at'),
                                     self._event_time(row, 'ends_at'), include_day=True)
        except (KeyError, TypeError, ValueError):
            return 'chưa rõ thời gian'

    async def _begin_recent(self, transcript, context, adapter, request_context, *, reference=None, update_patch=None):
        if reference is None:
            split = self._split_saved_update(transcript)
            if split is None:
                return None
            old, change, new_title = split
            match = re.fullmatch(
                r'(?:hay )?(xoa|sua|doi(?: ten| gio| ngay)?|chuyen|cap nhat) '
                rf'lich ({self._RECENT_REFERENCE})(?: di)?', self._command(old))
            if not match:
                return None
            operation = 'delete' if match[1] == 'xoa' else 'update'
            reference = match[2]
            if operation == 'update' and not (change or new_title):
                return None
        else:
            reference = re.sub(r'^lich ', '', self._command(reference))
            if not re.fullmatch(self._RECENT_REFERENCE, reference):
                return 'Bạn muốn sửa lịch nào trong danh sách vừa xem?'
            operation, change, new_title = 'update', '', ''
        if operation == 'delete' and (change or new_title):
            return 'Bạn muốn xóa lịch hay cập nhật lịch?'
        row = self._recent_event(context, reference)
        if row is None:
            return 'Bạn muốn thao tác với lịch số mấy? Nếu danh sách đã hết hạn, hãy xem lại lịch.'
        if self.schedule_query_only:
            return 'Phiên này chỉ có quyền đọc lịch. Lịch chưa thay đổi.'
        event_id = str(row['id'])
        key = self._key(context)
        snapshot = self._recent_queries.get(key)
        reply = await self._saved_tool(adapter, 'event.query', SimpleNamespace(event_id=event_id),
                                       context, request_context)
        self.cleanup()
        if self._recent_queries.get(key) is not snapshot or key in self._drafts:
            return 'Ngữ cảnh lịch đã thay đổi. Bạn hãy nêu lại lịch cần thao tác.'
        items = (reply.data or {}).get('items', []) if reply.status == 'SUCCESS' else []
        selected = ([item for item in items if isinstance(item, dict) and str(item.get('id')) == event_id]
                    if isinstance(items, list) else [])
        if len(selected) != 1 or any(
                row.get(field) != selected[0].get(field)
                for field in ('title', 'starts_at', 'ends_at', 'version') if row.get(field) is not None):
            self.forget_recent_query(context)
            return 'Danh sách lịch đã thay đổi hoặc chưa xác minh được. Bạn hãy xem lại lịch.'
        draft = {'created': self._now(), 'operation': operation, 'state': 'SELECTING_EVENT',
                 'candidates': selected, 'change': change, 'new_title': new_title,
                 'shift_start': transcript.lstrip().casefold().startswith('dời ')}
        if update_patch is not None:
            draft['update_patch'] = update_patch
        self.forget_recent_query(context)
        self._drafts[key] = draft
        try:
            return await self._advance_saved(draft, context, adapter, request_context)
        except (BackendError, HTTPError, TimeoutError, KeyError, ValueError, TypeError):
            if self._drafts.get(key) is draft:
                self._drafts.pop(key)
            raise

    def _key(self, context): return (context.user_id, context.device_id or 'web', context.session_id)

    _CREATE_REVISION = re.compile(r'^(?:doi|chuyen|sua)(?: gio)?(?: sang| thanh)?\b')

    def is_pending_supplement(self, transcript, draft):
        if not draft:
            return False
        text = self._fold(transcript)
        if draft['state'] == 'SELECTING_EVENT':
            return self._pending_ordinal(text) is not None
        if draft['operation'] != 'calendar.create' or draft['state'] != 'WAITING_CONFIRMATION':
            return False
        revision = self._CREATE_REVISION.match(text)
        return bool(revision and re.fullmatch(
            rf'\s*{self._CLOCK}(?:\s+di)?', text[revision.end():]))

    def active_draft_context(self, context):
        """Return safe routing metadata for an in-progress Calendar draft."""
        self.cleanup()
        draft = self._drafts.get(self._key(context))
        if not draft or draft.get('state') not in {
            'COLLECTING_INFO', 'CLARIFYING_UPDATE_TITLE', 'SELECTING_EVENT',
            'COLLECTING_UPDATE', 'COLLECTING_SCOPE', 'COLLECTING_OCCURRENCE', 'COLLECTING_EXCEPTION_POLICY', 'PREPARED', 'WAITING_CONFIRMATION',
            'WAITING_CONFLICT_CONFIRMATION', 'CONFIRMED', 'EXECUTING',
        }:
            return None
        operation = draft.get('operation')
        if operation not in {'create', 'update', 'delete'}:
            return None
        fingerprint = json.dumps(
            {name: draft.get(name) for name in (
                'operation', 'state', 'pending_id', 'created', 'title', 'date',
                'starts_at', 'ends_at', 'timezone', 'edit_scope', 'update_patch', 'exceptions_policy',
            )}, ensure_ascii=False, sort_keys=True, default=str)
        return {
            'domain': 'calendar',
            'operation': f'calendar.{operation}',
            'state': draft['state'],
            'revision': sha256(fingerprint.encode('utf-8')).hexdigest(),
        }

    def collection_recovery_context(self, context):
        active = self.active_draft_context(context)
        if not active or active['state'] != 'COLLECTING_INFO':
            return None
        draft = self._drafts[self._key(context)]
        if draft.get('operation') != 'create' or not self._missing(draft):
            return None
        return {
            **active, 'confirmation': 'UNCONFIRMED',
            'pending_id': draft.get('pending_id'),
            'missing': tuple(self._missing(draft)),
            'question': self._ask_missing(draft),
            'fields': {name: draft[name] for name in ('title', 'date', 'starts_at', 'ends_at')
                       if draft.get(name)},
        }

    def has_collection_recovery_evidence(self, transcript):
        """Recognize explicit corrections and time evidence in a stalled reply."""
        text = self._fold(self._spoken_clock(transcript))
        if self._CREATE_REVISION.match(text):
            return True
        return bool(re.search(r'\b\d{1,2}(?::\d{2}|\s*(?:gio|h)\b)', text))

    async def apply_collection_recovery(self, turn, snapshot, transcript, context, adapter, request_context):
        request_context.check()
        if self.schedule_query_only or self.collection_recovery_context(context) != snapshot:
            return None
        return await self._apply_calendar_patch(turn, snapshot, transcript, context, adapter, request_context)

    async def apply_conflict_correction(self, turn, snapshot, transcript, context, adapter, request_context):
        request_context.check()
        if (self.schedule_query_only or not snapshot['conflict'] or turn.kind != 'correct'
                or self.pending_confirmation_context(context) != snapshot):
            return None
        return await self._apply_calendar_patch(turn, snapshot, transcript, context, adapter, request_context)

    async def recover_unconfirmed_create(self, transcript, context, adapter, request_context, *, grounded_entities=None):
        """Retain user evidence; only the existing prepare path can make pending."""
        self.cleanup()
        key = self._key(context)
        if (self.schedule_query_only or not context.dialogue_ready or not context.device_id
                or key in self._drafts or key in self._task_drafts or self.reminders.pending(context)):
            return None
        parsed = self._parse(transcript, partial=True)
        if parsed.get('negated') or (parsed.get('invalid') and not parsed.get('verified_fields')):
            return None
        verified = parsed.get('verified_fields', parsed)
        draft = {field: verified[field] for field in ('title', 'date', 'starts_at', 'ends_at',
                 'repeat_frequency', 'repeat_until', 'repeat_weekdays') if verified.get(field)}
        # Bare follow-up text is not an event name. Only an independently
        # grounded tool field or the existing CREATE admission may supply it.
        if self._calendar_intent(transcript) != 'create':
            draft.pop('title', None)
        if parsed.get('unresolved_fields'):
            draft['unresolved_fields'] = parsed['unresolved_fields']
        title = (grounded_entities or {}).get('title')
        if (isinstance(title, str) and title and title in transcript and not self._command_as_title(title)
                and normalize_confirmation(title) not in ('tao lich', 'dat lich', 'them lich', 'lap lich', 'lich', 'su kien', 'tao su kien')):
            draft['title'] = title
        if not draft:
            return None
        draft.update(operation='create', state='COLLECTING_INFO', timezone=self.timezone,
                     source_text=transcript, created=self._now())
        return await self._advance_create_draft(draft, key, context, adapter, request_context)

    @classmethod
    def _command_as_title(cls, title):
        """The model sometimes sends the whole "Tạo lịch lúc 2 giờ chiều ngày 28 tháng 12." as the name."""
        return bool(re.match(r'(?:\w+ ){0,3}?(?:tao|dat|them|lap) (?:cho (?:toi|minh) )?(?:mot )?lich\b', cls._fold(title).strip())
                    and re.search(r'\d+ ?(?:giờ|h|:)|\bngày \d', title, re.I))

    async def start_recovered_create(self, operation, context, adapter, request_context):
        request_context.check()
        self.cleanup()
        if (self.schedule_query_only or not context.dialogue_ready or not context.device_id
                or self._key(context) in self._drafts
                or operation.feature != 'PA-01' or operation.action != 'create'):
            return None
        draft = {'operation': 'create', 'state': 'COLLECTING_INFO', 'source_text': operation.source_text,
                 'timezone': self.timezone, 'created': self._now()}
        return await self._apply_calendar_patch(
            SimpleNamespace(kind='supplement', entities=operation.entities),
            {'missing': self._missing(draft)}, operation.source_text,
            context, adapter, request_context, draft=draft)

    async def _apply_calendar_patch(self, turn, snapshot, transcript, context, adapter, request_context, *, draft=None):
        if turn.kind not in ('supplement', 'correct'):
            return None
        entities = turn.entities
        if entities.model_fields_set - {'title', 'start', 'end'}:
            return None
        key = self._key(context)
        initial = draft is not None
        if draft is None:
            draft = self._drafts[key]
        updating = draft['operation'] == 'update'
        candidate = dict(draft['payload'] if updating else draft)
        if updating:
            candidate['date'] = candidate['starts_at'][:10]
        changes = {}
        if initial or turn.kind == 'correct':
            # A grounded semantic edit may omit period_text. Parse only this
            # user's reply with the same temporal validator as initial input.
            parsed = self._parse(transcript, partial=True)
            if (parsed.get('invalid') and not parsed.get('verified_fields')) or parsed.get('unclear_time'):
                return 'Ngày giờ mới chưa rõ. Bạn hãy nói rõ giờ bắt đầu, kết thúc và buổi; bản nháp được giữ nguyên.'
            verified = parsed.get('verified_fields', parsed)
            if (not parsed.get('invalid') or parsed.get('verified_fields')) and not parsed.get('negated'):
                changes.update({field: verified[field] for field in (
                                    'date', 'starts_at', 'ends_at', 'repeat_frequency',
                                    'repeat_until', 'repeat_weekdays')
                                if verified.get(field)})
                if parsed.get('unresolved_fields'):
                    changes['unresolved_fields'] = parsed['unresolved_fields']
                # Same rule as recover_unconfirmed_create: when the model left
                # the name out of a new draft, the parser's name from this
                # user's own CREATE command is used instead of asking again.
                if (initial and (entities.title is None or self._command_as_title(entities.title)) and verified.get('title')
                        and self._calendar_intent(transcript) == 'create'):
                    changes['title'] = verified['title']
                if not verified.get('date') and candidate.get('date'):
                    # A time-only correction keeps the selected draft day.
                    # Parser timestamps use today's date merely as an anchor.
                    anchor = verified.get('starts_at') or verified.get('ends_at')
                    if anchor:
                        anchor_day = datetime.fromisoformat(anchor).date()
                        for field in ('starts_at', 'ends_at'):
                            if changes.get(field):
                                stamp = datetime.fromisoformat(changes[field])
                                selected = datetime.fromisoformat(candidate['date']).date()
                                selected += stamp.date() - anchor_day
                                changes[field] = stamp.replace(year=selected.year, month=selected.month, day=selected.day).isoformat()
        if entities.title is not None:
            if not entities.title.strip() or entities.title not in transcript:
                return None
            # A quoted name that runs on into the time ('tưới tới lúc 6 giờ sáng ngày 13 tháng 1') keeps only the name.
            title = re.sub(r'\s+(?:(?:tới|đến|từ|vào)\s+)?(?:vào lúc|lúc|ngày \d{1,2}|hôm nay|ngày mai|\d{1,2} giờ)\b.*$', '',
                           entities.title, flags=re.I).strip()
            if title and not self._command_as_title(entities.title) and not self._command_as_title(title):
                changes['title'] = title
        for value, field in ((entities.start, 'starts_at'), (entities.end, 'ends_at')):
            if value is None:
                continue
            if value.raw not in transcript:
                return None
            evidence = self._parse(value.raw, partial=True)
            if evidence.get('invalid') or evidence.get('negated'):
                return None
            if value.date:
                if value.date != evidence.get('date') or changes.get('date', value.date) != value.date:
                    return None
                if field == 'ends_at' and value.date != changes.get('date', candidate.get('date')):
                    return None
                changes['date'] = value.date
            if value.time:
                stamp = evidence.get(field)
                clock = re.fullmatch(self._CLOCK, value.raw.strip(), re.I)
                resolved = self._clock_value(*clock.groups()) if clock else None
                expected = (datetime.fromisoformat(stamp).strftime('%H:%M') if stamp else
                            f'{resolved[0]:02d}:{resolved[1]:02d}' if resolved else None)
                if value.time != expected:
                    return None
                if field in changes and datetime.fromisoformat(changes[field]).strftime('%H:%M') != value.time:
                    return None
                # The shared transition rebases the clock onto the selected day.
                # Keep the two clock anchors aligned while collecting fields.
                existing = candidate.get(field) or candidate.get(
                    'ends_at' if field == 'starts_at' else 'starts_at')
                day = existing[:10] if existing else (
                    candidate.get('date') or changes.get('date') or self._local_now().date().isoformat())
                changes[field] = datetime.fromisoformat(f'{day}T{value.time}').replace(
                    tzinfo=ZoneInfo(self.timezone)).isoformat()
            if not value.date and not value.time:
                return None
        if not initial and turn.kind == 'supplement' and any(
                field not in snapshot['missing'] and candidate.get(field) != value
                for field, value in changes.items()):
            return None
        if not any(candidate.get(field) != value for field, value in changes.items()):
            return None
        candidate.update(changes)
        if updating:
            day = candidate.pop('date')
            for field in ('starts_at', 'ends_at'):
                candidate[field] = day + candidate[field][10:]
            start = datetime.fromisoformat(candidate['starts_at'])
            end = datetime.fromisoformat(candidate['ends_at'])
            if end <= start:
                return 'Giờ kết thúc phải sau giờ bắt đầu.'
            candidate['idempotency_key'] = 'voice-' + uuid4().hex
            return await self._refresh_update_confirmation(
                draft, candidate, context, adapter, request_context)
        candidate.pop('pending_id', None)
        candidate['confirmed'] = False
        return await self._advance_create_draft(candidate, key, context, adapter, request_context)

    def pending_confirmation_context(self, context):
        """Return minimal app-owned metadata for semantic confirmation of one draft."""
        self.cleanup()
        draft = self._drafts.get(self._key(context))
        if not draft or draft.get('state') not in {'WAITING_CONFIRMATION', 'WAITING_CONFLICT_CONFIRMATION'}:
            return None
        operation = draft.get('operation')
        if operation not in {'create', 'update', 'delete'}:
            return None
        fingerprint = json.dumps(
            {name: draft.get(name) for name in (
                'operation', 'state', 'pending_id', 'created', 'title', 'date',
                'starts_at', 'ends_at', 'timezone', 'payload', 'has_conflict', 'conflict_version',
            )}, ensure_ascii=False, sort_keys=True, default=str)
        payload = draft.get('payload') or draft
        return {
            'domain': 'calendar',
            'operation': f'calendar.{operation}',
            'status': 'AWAITING_CONFIRMATION',
            'revision': sha256(fingerprint.encode('utf-8')).hexdigest(),
            'state': draft['state'],
            'confirmation': 'UNCONFIRMED',
            'conflict': draft.get('has_conflict') is True,
            'conflict_version': payload.get('conflict_version'),
            'pending_id': draft.get('pending_id'),
            'fields': {field: payload[field] for field in ('title', 'starts_at', 'ends_at', 'timezone')
                       if field in payload},
        }

    def has_pending_confirmation(self, context):
        """Expose only whether this authenticated session has a confirmable calendar draft."""
        return self.pending_confirmation_context(context) is not None

    async def recover_pending_create(self, turn, snapshot, transcript, context, adapter, request_context):
        if (self.pending_confirmation_context(context) != snapshot or snapshot.get('operation') != 'calendar.create'
                or turn is None or turn.uncertain):
            return None
        draft = self._drafts[self._key(context)]
        if turn.kind == 'explain' and turn.detail == 'conflicts':
            draft = dict(draft)  # A read must not revise the pending/proof.
            if draft.get('recurrence_rule'):
                checked = await self._conflict(draft, context, adapter, request_context)
                if checked is False:
                    return 'Lần kiểm tra hiện tại không còn lịch trùng. Bản nháp chưa lưu; bạn có thể yêu cầu đọc lại đề xuất.'
                if checked is not True:
                    return 'Chưa kiểm tra lại được lịch trùng. Bản nháp được giữ nguyên, chưa lưu.'
            else:
                items = await self._read_conflict_items(draft, context, adapter, request_context)
                if items is None:
                    return 'Chưa đọc được danh sách lịch trùng hiện tại. Bản nháp được giữ nguyên, chưa lưu.'
                if not items:
                    return 'Không thấy lịch trùng với khung giờ của bản nháp hiện tại. Bản nháp chưa lưu.'
            return self._conflict_description(draft) + ' Bản nháp chưa lưu.'
        if turn.kind == 'explain' and turn.detail == 'availability':
            from app.personal_assistant.planning_engine import Interval, subtract
            day = datetime.fromisoformat(draft['starts_at']).replace(hour=0, minute=0, second=0, microsecond=0)
            limit = day + timedelta(days=1)
            try:
                reply = await self._saved_tool(adapter, 'event.query', SimpleNamespace(
                    from_iso=day.isoformat(), to_iso=limit.isoformat()), context, request_context)
            except (PermissionError, HTTPError, TimeoutError, BackendError):
                return 'Chưa xác minh được giờ trống. Bản nháp được giữ nguyên.'
            if reply.status != 'SUCCESS' or not isinstance(reply.data, dict) or not isinstance(reply.data.get('items'), list):
                return 'Chưa xác minh được giờ trống. Bản nháp được giữ nguyên.'
            try:
                busy = [Interval(self._event_time(row, 'starts_at'), self._event_time(row, 'ends_at'))
                        for row in reply.data['items'] if row.get('status', 'scheduled') == 'scheduled']
                free = subtract((Interval(day, limit),), busy)
            except (KeyError, TypeError, ValueError):
                return 'Dữ liệu lịch bận chưa hợp lệ. Bản nháp được giữ nguyên.'
            return ('Các khoảng không có lịch trong ngày, chưa áp dụng giờ sinh hoạt: ' + '; '.join(
                self._spoken_slot(slot.start.astimezone(ZoneInfo(self.timezone)), slot.end.astimezone(ZoneInfo(self.timezone)))
                for slot in free) + '. Bạn muốn đổi sang khung giờ nào?' if free else
                'Ngày này đã kín lịch. Bạn muốn đổi sang ngày nào?')
        if turn.kind in ('continue', 'explain'):
            start = datetime.fromisoformat(draft['starts_at'])
            end = datetime.fromisoformat(draft['ends_at'])
            return f"Giữ bản nháp {draft['title']}, {self._spoken_slot(start, end)}. Chưa lưu lịch."
        if turn.kind == 'correct':
            return await self._apply_calendar_patch(turn, {'missing': self._missing(draft)},
                transcript, context, adapter, request_context)
        return None

    def retire_pending(self, context):
        """Retire an unexecuted draft during a validated topic switch."""
        snapshot = self.stop_snapshot(context, 'calendar')
        return bool(snapshot and self.stop_draft(context, snapshot))

    def stop_snapshot(self, context, domain):
        self.cleanup()
        drafts = self._task_drafts if domain == 'task' else self._drafts
        draft = drafts.get(self._key(context))
        if not draft or draft.get('state') in {'FAILED', 'SUCCESS', 'CANCELLED'}:
            return None
        operation = ('update' if 'update' in draft or 'deadline_warning' in draft else 'create') if domain == 'task' else draft['operation']
        selection=draft.get('selection') if domain=='task' else None
        count=len(selection[2]) if isinstance(selection,tuple) else len(draft.get('plan_matches',())) if domain=='task' else 0
        pending_id=draft.get('pending_id') or getattr(draft.get('args'),'pending_id',None)
        return {
            'domain': domain, 'operation': f'{domain}.{operation}',
            'state': draft.get('state', 'SELECTING_TASK' if count else 'WAITING_CONFIRMATION' if pending_id else 'COLLECTING_INFO'),
            **({'selection_count':count} if count else {}),
            'pending_id': pending_id,
            'revision': sha256(json.dumps(draft, sort_keys=True, default=str).encode()).hexdigest(),
        }

    def stop_draft(self, context, snapshot):
        domain = snapshot['domain']
        if self.stop_snapshot(context, domain) != snapshot:
            return False
        if snapshot['state'] in {'EXECUTING', 'CONFIRMED', 'RECONCILING'}:
            return False
        key = self._key(context)
        drafts = self._task_drafts if domain == 'task' else self._drafts
        draft = drafts.pop(key)
        draft['state'] = 'CANCELLED'
        chain = self._multi_intent.get(key)
        if chain and chain.get('status') == 'RUNNING':
            remaining = chain['steps'][chain['index']:]
            if remaining and remaining[0].get('pending') is draft:
                for step in remaining:
                    step['status'] = 'CANCELLED'
                chain['status'] = 'CANCELLED'
        recent = self._recent_queries.get(key)
        if recent is not None and (recent is draft.get('selection') or recent[1] == 'create_clarification'):
            self._recent_queries.pop(key, None)
        return True

    def cleanup(self):
        now = self._now()
        for key, value in list(self._multi_intent.items()):
            if now - value['created'] > self.ttl:
                self._multi_intent.pop(key, None)
        for key, value in list(self._task_drafts.items()):
            if now - value['created'] > self.ttl:
                self._task_drafts.pop(key, None)
        for key, value in list(self._drafts.items()):
            if now - value['created'] > self.ttl: self._drafts.pop(key, None)
        for key, snapshot in list(self._recent_queries.items()):
            if now - snapshot[0] > self.ttl:
                self._recent_queries.pop(key, None)

    def disconnect(self, context):
        self._multi_intent.pop(self._key(context), None)
        self.reminders.disconnect(context)
        self._drafts.pop(self._key(context), None)
        self._task_drafts.pop(self._key(context), None)
        self.forget_recent_query(context)

    async def mutate_saved(self, operation, event_id, arguments, context, adapter, request_context, confirmation_proof):
        """Execute an already-confirmed saved-event mutation through Backend only."""
        if operation not in ('event.update', 'event.delete') or not confirmation_proof:
            return 'Chưa thể lưu lịch vì thiếu confirmation proof hợp lệ.'
        payload = dict(arguments); payload.update(event_id=event_id, confirmed=True,
                                                   confirmation_proof=confirmation_proof)
        if request_context is not None:
            request_context.business_result = {'reference': self._drafts.get(self._key(context)),
                                               'status': 'UNKNOWN', 'backend': None}
        mutation_started = time.monotonic()
        trace_event('backend.mutation', 'START', started_at=mutation_started, context=context)
        try:
            result = await adapter.execute(operation, payload, context,
                                           operation_id=self._operation_id(),
                                           request_context=request_context)
        except asyncio.CancelledError as error:
            trace_event('backend.mutation', 'CANCELLED', started_at=mutation_started,
                        context=context, error=error)
            raise
        except Exception as error:
            trace_event('backend.mutation', 'ERROR', started_at=mutation_started,
                        context=context, error=error)
            raise
        trace_event('backend.mutation', 'END', started_at=mutation_started,
                    context=context, status=result.status)
        _trace('saved_mutation', context, operation=operation, event_id=event_id, status=result.status)
        if operation == 'event.update':
            pa01_delete_diagnostic('UPDATE.mutation',
                                   event_id=event_id, status=getattr(adapter, 'last_http_status', None),
                                   result_status=result.status)
        if result.status == 'CONFLICT':
            if request_context is not None:
                request_context.business_result.update(status='FAILED')
            return 'Lịch hoặc tình trạng trùng đã thay đổi. Hãy yêu cầu lại để kiểm tra và xác nhận lại.'
        if result.status != 'SUCCESS':
            return 'Backend chưa xác nhận thay đổi lịch. Hãy kiểm tra lịch trước khi thử lại.'
        if not result.backend_confirmed or str((result.data or {}).get('id')) != event_id:
            return 'Chưa xác minh được kết quả ghi lịch. Hệ thống sẽ không tự gửi lại thao tác.'
        if operation == 'event.update':
            lookup = (SimpleNamespace(event_id=event_id) if payload.get('edit_scope')=='series' else
                      SimpleNamespace(from_iso=payload['starts_at'], to_iso=payload['ends_at']))
            read = await self._read_after_write(adapter, lookup, context, request_context)
            row = ((read.data or {}).get('target') if payload.get('edit_scope')=='series' else None) or next((item for item in (read.data or {}).get('items', [])
                        if str(item.get('id')) == event_id and (not payload.get('occurrence_start') or item.get('original_start_at') == payload['occurrence_start'])), None)
            verified = False
            if read.status == 'SUCCESS' and row:
                try:
                    verified = (row.get('title') == payload['title'] and row.get('timezone') == payload['timezone']
                                and all(row.get(field) == payload[field] for field in ('location','description','recurrence_rule') if field in payload)
                                and all(self._event_time(row, field) == datetime.fromisoformat(payload[field])
                                        for field in ('starts_at', 'ends_at')))
                except (KeyError, ValueError, TypeError):
                    pass
        else:
            read = await self._read_after_write(adapter, SimpleNamespace(event_id=event_id),
                                                context, request_context)
            target = (read.data or {}).get('target') or {}
            if payload.get('occurrence_start'):
                state=target.get('recurrence_exceptions') or {}
                if isinstance(state,str):
                    try: state=json.loads(state)
                    except (ValueError,TypeError): state={}
                verified = (read.status=='SUCCESS' and str(target.get('id'))==event_id and not target.get('deleted_at')
                            and isinstance(state,dict) and (state.get('overrides',{}).get(payload['occurrence_start']) or {}).get('cancelled') is True)
            else:
                verified = (read.status == 'SUCCESS' and str(target.get('id')) == event_id
                            and bool(target.get('deleted_at')) and (read.data or {}).get('items') == [])
        _trace('saved_verification', context, operation=operation, event_id=event_id, verified=verified)
        if operation == 'event.update':
            pa01_delete_diagnostic('UPDATE.read_after_write',
                                   event_id=event_id, status=getattr(read, 'status', None), verified=verified,
                                   query_from=getattr(lookup,'from_iso',None), query_to=getattr(lookup,'to_iso',None))
        if not verified:
            return 'Backend đã phản hồi thao tác ghi, nhưng chưa xác minh được kết quả. Hệ thống sẽ không tự gửi lại.'
        if request_context is not None:
            request_context.business_result.update(status='SUCCESS', backend=result.data)
        if operation=='event.update': return 'Đã cập nhật lịch.'
        reply=('Đã xóa buổi đã chọn, giữ nguyên các buổi khác.' if payload.get('occurrence_start') else
               'Đã xóa toàn bộ chuỗi.' if payload.get('edit_scope')=='series' else 'Đã xóa lịch.')
        if (result.data or {}).get('queued_deliveries',0): reply += ' Thông báo đã xếp hàng có thể vẫn phát; chưa xác minh được thu hồi.'
        return reply
    # STT writes short answers with number words ("mười giờ", often heard as
    # "mươi giờ"), while _CLOCK reads digits.
    _HOUR_WORDS = {'một': 1, 'mốt': 1, 'hai': 2, 'ba': 3, 'bốn': 4, 'tư': 4, 'năm': 5,
                   'lăm': 5, 'sáu': 6, 'bảy': 7, 'tám': 8, 'chín': 9}
    _SPOKEN_HOUR = re.compile(
        r'\b(?:(?P<twenty>hai\s+mươi)(?:\s+(?P<over>mốt|hai|ba))?'
        r'|(?P<ten>mười|mươi)(?:\s+(?P<teen>một|hai|ba|bốn|lăm|năm|sáu|bảy|tám|chín))?'
        r'|(?P<unit>một|hai|ba|bốn|tư|năm|sáu|bảy|tám|chín))(?=\s+giờ\b)', re.I)

    @classmethod
    def _spoken_clock(cls, text):
        """Write a spoken hour as digits only where the words around it mark a clock."""
        def digits(match):
            before, after = match.string[:match.start()], match.string[match.end():]
            if (re.match(r'\s+giờ\s+(?:rưỡi|kém)\b', after, re.I)
                    or re.search(r'\b(?:thứ|tháng|ngày|mùng)\s+$', before, re.I)):
                return match[0]
            clock = (re.match(r'\s+giờ(?:\s+(?:(?:buổi\s+)?(?:sáng|trưa|chiều|tối|đêm)'
                              r'|đến|tới|ngày|hôm|mai)\b)', after, re.I)
                     or re.search(r'\b(?:lúc|từ|đến|tới|đầu|thúc)\s+$', before, re.I)
                     or (not before.strip() and re.fullmatch(r'\s+giờ[\s.!?,]*', after, re.I)))
            if not clock:
                return match[0]
            word = lambda name: cls._HOUR_WORDS.get((match[name] or '').lower(), 0)
            if match['twenty']:
                return str(20 + word('over'))
            if match['ten']:
                return str(10 + word('teen'))
            return str(word('unit'))
        return cls._SPOKEN_HOUR.sub(digits, unicodedata.normalize('NFC', text))

    _PLAIN_CLOCK = r'\d{1,2}(?:\s*giờ(?:\s*\d{1,2}(?:\s*phút)?)?|:\d{2})'
    _PART_WITH_DAY = re.compile(
        rf'\b(sáng|trưa|chiều|tối)\s+(mai|nay)(\s+(?:(?:từ|lúc|vào)\s+)?)({_PLAIN_CLOCK})'
        rf'(?:(\s+(?:đến|tới)\s+)({_PLAIN_CLOCK}))?(?!\s*(?:sáng|trưa|chiều|tối|đêm|rưỡi|kém|phút|đến|tới|\d))', re.I)

    @classmethod
    def _share_day_part(cls, text):
        def share(found):
            part, day, lead, first, joiner, last = found.groups()
            # "ăn tối mai" keeps the meal in the name.
            keep = f'{part} ' if re.search(r'(?:ăn|cơm|bữa)\s+$', found.string[:found.start()], re.I) else ''
            spoken = 'ngày mai' if day.lower() == 'mai' else 'hôm nay'
            return f'{keep}{spoken}{lead}{first} {part}' + (f'{joiner}{last} {part}' if last else '')
        shared = cls._PART_WITH_DAY.sub(share, text)
        # "… 7 giờ đến 8 giờ tối nay": the part of day closes the clock, like "tối mai".
        return re.sub(r'(\d(?:\s*(?:giờ|h|phút)(?:\s*\d{1,2})?)?)\s+(sáng|trưa|chiều|tối)\s+nay\b',
                      r'\1 \2 hôm nay', shared, flags=re.I)

    _CLOCK = (
        r'(?<!\d)(\d+)(?:(?:[ \t]*:[ \t]*|[ \t,]*(?:giờ|gio|h)[ \t,]*)(\d+)'
        r'(?:[ \t,]*(?:phút|phut|p)\b)?|[ \t,]*(?:giờ|gio|h)\b)?'
        r'(?:[ \t,]*(?:(?:buổi|buoi)[ \t,]+)?'
        r'(sáng|sang|trưa|trua|chiều|chieu|tối|toi|đêm|dem)\b)?\b'
    )

    @classmethod
    def grounded_clock_annotation(cls, annotation, source):
        """Compare clock components with existing parser; never assign AM/PM."""
        matches = list(re.finditer(cls._CLOCK, annotation, re.I))
        if not matches:
            return False
        residue = list(annotation)
        wanted = []
        for match in matches:
            if not any(c.isalpha() or c == ':' for c in match.group()):
                return False
            hour, minute, part = match.groups()
            if int(hour) > 23 or int(minute or 0) > 59:
                return False
            wanted.append((int(hour), int(minute or 0), cls._fold(part or '')))
            residue[match.start():match.end()] = ' ' * (match.end()-match.start())
        if any(not unicodedata.category(c).startswith(('P', 'Z')) for c in residue):
            return False
        available = [(int(m[1]), int(m[2] or 0), cls._fold(m[3] or ''))
                     for m in re.finditer(cls._CLOCK, source, re.I)
                     if any(c.isalpha() or c == ':' for c in m.group())]
        # An omitted period remains unresolved. A supplied period must be quoted.
        return any(all(a[:2] == b[:2] and (not a[2] or a[2] == b[2])
                       for a, b in zip(wanted, available[i:i+len(wanted)]))
                   for i in range(len(available)-len(wanted)+1))

    async def _read_after_write(self, adapter, lookup, context, request_context):
        started = time.monotonic()
        trace_event('read_after_write', 'START', started_at=started, context=context)
        try:
            result = await self._saved_tool(adapter, 'event.query', lookup, context, request_context)
        except asyncio.CancelledError as error:
            trace_event('read_after_write', 'CANCELLED', started_at=started,
                        context=context, error=error)
            raise
        except Exception as error:
            trace_event('read_after_write', 'ERROR', started_at=started,
                        context=context, error=error)
            raise
        trace_event('read_after_write', 'END', started_at=started, context=context,
                    status=result.status)
        return result

    @classmethod
    def _clock_value(cls, hour, minute, part, *, explicit_24h=False):
        if len(hour) > 2 or len(minute or '') > 2:
            return None
        hour, minute = int(hour), int(minute or 0)
        part = cls._fold(part or '')
        if hour > 23 or minute > 59 or (part and not 1 <= hour <= 12):
            return None
        if not part and not explicit_24h and 1 <= hour <= 12:
            return None
        if part in ('sang', 'dem') and hour == 12:
            hour = 0
        elif part in ('chieu', 'toi') and hour < 12:
            hour += 12
        elif part == 'trua':
            if hour not in (11, 12, 1):
                return None
            hour = 13 if hour == 1 else hour
        elif part == 'dem' and hour not in (0, 1, 2, 3, 4, 5, 10, 11):
            return None
        elif part == 'dem' and hour in (10, 11):
            hour += 12
        return hour, minute

    @staticmethod
    def _calendar_temporal_spans(text, *phrases):
        # Keep indices in the NFC source rather than the whitespace-folded
        # string used by temporal resolvers and candidate comparison.
        folded = ''.join(
            char for char in unicodedata.normalize('NFD', text.lower())
            if not unicodedata.combining(char)).replace('đ', 'd')
        spans = []
        for phrase in filter(None, phrases):
            words = [re.escape(word) for word in phrase.strip().split()]
            match = re.search(r'(?<!\w)(?:vao\s+)?' + r'\s+'.join(words) + r'(?!\w)', folded)
            if match:
                spans.append(match.span())
        return spans

    def _clock_range(self, h1, m1, p1, h2, m2, p2):
        first = self._clock_value(h1, m1, p1)
        last = self._clock_value(h2, m2, p2)
        # A trailing period can qualify a whole ascending range.
        if not p1 and p2 and self._fold(p2) in ('sang', 'chieu', 'toi') and last:
            shared_start = self._clock_value(h1, m1, p2)
            if shared_start and shared_start < last:
                first = shared_start
        return first, last

    _CREATE_REPEAT = re.compile(r'\b(?:h[a\u00e0\u1eb1]ng|m[o\u1ed7]i)\s+(ng[a\u00e0]y|tu[a\u1ea7]n|s[a\u00e1]ng|tr[u\u01b0]a|chi[e\u1ec1]u|t[o\u1ed1]i)\b', re.I)

    def _parse(self, text, *, partial=False, operation='create'):
        utterance = self._share_day_part(self._spoken_clock(normalize_utterance(text)))
        # STT writes 'mười lăm' as '10 5': 'ngày 10 5 tháng 1' is the 15th.
        utterance = re.sub(r'\b(ngày) ([123])0 ([1-9]) (tháng)\b', lambda m: f'{m[1]} {m[2]}{m[3]} {m[4]}', utterance, flags=re.I)
        # STT filler: 'sáng ở hôm nay' means 'sáng hôm nay'; the stray 'ở' must not block the title.
        utterance = re.sub(r'\s+ở\s+(?=(?:hôm nay|ngày mai|ngày kia)\b)', ' ', utterance, flags=re.I)
        # A closing particle after the time ("... ngày 26 tháng 12 á") is not part of the title either.
        utterance = re.sub(r'(\b(?:tháng \d{1,2}|hôm nay|ngày mai|ngày kia|(?:giờ|phút|rưỡi) (?:sáng|trưa|chiều|tối|đêm)))'
                           r'(?:\s+(?:á|à|ạ|nha|nhé|nhá|nhà|nga|na|đa|nhạc|ấy|đó|đi|thôi|thơi|thời|mà))+(?=\s*[.!?]*\s*$)', r'\1', utterance, flags=re.I)
        # "... lúc 8 giờ 5 phút ngày hôm nay cho tôi buổi tối": a part of the day said at the end
        # belongs to the one clock that has none, not to the title.
        tail_part = re.search(r'\s+(?:(?:cho\s+(?:tôi|mình|tao|em)|vào|lúc)\s+)*buổi\s+(sáng|trưa|chiều|tối)'
                              r'(?:\s+(?:nhé|nha|nhá|đi|nhá|ạ))*\s*[.!?]*\s*$', utterance, re.I)
        if tail_part:
            bare = list(re.finditer(r'\b\d{1,2}\s+giờ(?:\s+(?:rưỡi|kém\s+\d{1,2}|\d{1,2}(?:\s+phút)?))?'
                                    r'(?!\s+(?:sáng|trưa|chiều|tối|đêm)\b)', utterance[:tail_part.start()], re.I))
            parted = re.search(r'\b\d{1,2}\s+giờ(?:\s+(?:rưỡi|\d{1,2}(?:\s+phút)?))?\s+(?:sáng|trưa|chiều|tối|đêm)\b',
                               utterance[:tail_part.start()], re.I)
            head = utterance[:tail_part.start()]
            span = len(bare) == 2 and re.fullmatch(r'\s+(?:đến|tới)\s+', head[bare[0].end():bare[1].start()], re.I)
            if parted and not bare:
                utterance = head + '.'  # "8 giờ tối ... buổi tối" says the same part twice
            elif not parted and (len(bare) == 1 or span):
                for clock in reversed(bare):
                    head = head[:clock.end()] + f' {tail_part[1]}' + head[clock.end():]
                utterance = head + '.'
        recurrence = {}
        recurrence_spans = []
        recurrence_period = None
        if operation in ('create', 'followup'):
            quoted = calendar_named_title(utterance, separate_temporal_tail=True)
            recurrence_source = calendar_evidence_projection(
                utterance, (quoted[2],)) if quoted and utterance[quoted[2][0]] in '"\u201c' else utterance
            repeat = self._CREATE_REPEAT.search(recurrence_source)
            if repeat:
                recurrence['repeat_frequency'] = 'WEEKLY' if self._fold(repeat[1]) == 'tuan' else 'DAILY'
                if self._fold(repeat[1]) not in ('ngay', 'tuan'):
                    recurrence_period = repeat[1]
                recurrence_spans.append(repeat.span())
            weekdays = re.search(
                r'\b(?:v[a\u00e0]o\s+)?th[u\u1ee9]\s+(?:hai|ba|t[u\u01b0]|n[a\u0103]m|s[a\u00e1]u|b[a\u1ea3]y|[2-7])'
                r'(?:(?:\s*[,;]\s*|\s+v[a\u00e0]\s+)(?:th[u\u1ee9]\s+)?(?:hai|ba|t[u\u01b0]|n[a\u0103]m|s[a\u00e1]u|b[a\u1ea3]y|[2-7]))*',
                recurrence_source, re.I)
            if weekdays and (repeat or not re.search(r'\b(?:lich|su kien)\b', self._fold(utterance))):
                modes = {'hai':'MO','2':'MO','ba':'TU','3':'TU','tu':'WE','4':'WE','nam':'TH','5':'TH','sau':'FR','6':'FR','bay':'SA','7':'SA'}
                recurrence['repeat_weekdays'] = tuple(dict.fromkeys(
                    modes[word] for word in re.findall(r'\b(?:hai|ba|tu|nam|sau|bay|[2-7])\b', self._fold(weekdays[0]))
                ))
                recurrence_spans.append(weekdays.span())
            session_count = re.search(
                r'\b(?:t[o\u1ed5]ng(?:\s+c[o\u1ed9]ng)?\s+)?(\d{1,3})\s+bu[o\u1ed5]i\b',
                recurrence_source, re.I)
            if session_count and repeat:
                cnt = int(session_count[1])
                if 1 <= cnt <= 100:
                    recurrence['repeat_count'] = cnt
                    recurrence_spans.append(session_count.span())
            until = re.search(
                r'\b(?:[d\u0111][e\u1ebf]n|t[o\u1edb]i)\s+ng[a\u00e0]y\s+(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b',
                recurrence_source, re.I)
            if until and (repeat or until.start() == 0):
                try:
                    recurrence['repeat_until'] = datetime(int(until[3]),int(until[2]),int(until[1])).date().isoformat()
                except ValueError:
                    return {'invalid': True}
                recurrence_spans.append(until.span())
            if repeat:
                offset = re.search(r'\bnh[a\u1eaf]c(?:\s+nh[o\u1edf])?\s+tr[u\u01b0][o\u1edb]c\s+\d+\s*(?:ph[u\u00fa]t|gi[o\u1edd])\b',
                                   recurrence_source, re.I)
                if offset:
                    recurrence['requested_reminder_offset'] = self.reminders._offset(self._fold(offset[0]))
                    recurrence_spans.append(offset.span())
        # "lịch đá bóng chủ nhật" names one date; lists and repeats are handled above.
        if (operation in ('create', 'followup') and not recurrence
                and re.search(r'\b(?:lịch|sự kiện)\b', utterance, re.I)
                and not re.search(r'\b(?:hôm nay|mai|ngày kia|ngày \d{1,2}|lặp)\b', utterance, re.I)
                and len(self._WEEKDAY_DATE.findall(utterance)) == 1):
            utterance = self._date_for_weekday(utterance)
        projected = calendar_evidence_projection(utterance, recurrence_spans)
        named = calendar_named_title(projected, separate_temporal_tail=operation == 'create')
        text = calendar_evidence_projection(projected, (named[2],)) if named else projected
        pa01_delete_diagnostic('CREATE.parse_input', operation=operation, partial=partial,
                               text=utterance, temporal_projection=text, naming_spans=named)

        def parsed(value, reason):
            pa01_delete_diagnostic('CREATE.parse_result', operation=operation, reason_code=reason,
                                   fields=value)
            return value

        day_connector = r'vào|vao|cho' if operation == 'create' else r'vào|vao'
        day_pattern = (rf'\b(?:(?:{day_connector})\s+)?(?:ngày|ngay)\s+(\d{{1,2}})(?:\s+(?:tháng|thang)\s+|[/.-])'
                       r'(\d{1,2})(?:(?:\s+(?:năm|nam)\s+|[/.-])(\d{4}))?\b')
        explicit = re.search(day_pattern, text, re.I)
        relative_matches = list(re.finditer(
            rf'\b(?:(?:{day_connector})\s+(?:(?:sáng|sang|trưa|trua|chiều|chieu|tối|toi)\s+)?'
            r'|^\s*(?:sáng|sang|trưa|trua|chiều|chieu|tối|toi)\s+)?'
            r'(?:(?:(?:ngày|ngay)\s+)?(?:hôm nay|hom nay)|ngày kia|ngay kia|(?:(?:ngày|ngay)\s+)?mai)\b',
            text, re.I))
        base = self._local_now()
        if explicit:
            try:
                base = base.replace(year=int(explicit[3] or base.year),
                                    month=int(explicit[2]), day=int(explicit[1]))
                if not explicit[3] and base.date() < self._local_now().date():
                    # 'Ngày 3 tháng 1' said in December is next January, as in day_schedule_for_talk.
                    base = base.replace(year=base.year + 1)
            except ValueError:
                return parsed({'invalid': True}, 'invalid_date')
        else:
            offset_days = self._relative_day_offset(text)
            if offset_days:
                base += timedelta(days=offset_days)
            elif recurrence.get('repeat_weekdays') and recurrence.get('repeat_frequency') == 'WEEKLY':
                wmap = {'MO': 0, 'TU': 1, 'WE': 2, 'TH': 3, 'FR': 4, 'SA': 5, 'SU': 6}
                target_days = [wmap[d] for d in recurrence['repeat_weekdays'] if d in wmap]
                if target_days:
                    delta = min((d - base.weekday()) % 7 or 7 for d in target_days)
                    base += timedelta(days=delta)
        has_date = bool(explicit or relative_matches or (recurrence.get('repeat_weekdays') and recurrence.get('repeat_frequency') == 'WEEKLY'))
        if recurrence.get('repeat_count') and not recurrence.get('repeat_until') and has_date:
            per_week = max(1, len(recurrence.get('repeat_weekdays') or ())) if recurrence.get('repeat_frequency') == 'WEEKLY' else 1
            if recurrence.get('repeat_frequency') == 'WEEKLY':
                weeks_needed = (recurrence['repeat_count'] - 1) // per_week
                recurrence['repeat_until'] = (base + timedelta(days=weeks_needed * 7 + 6)).date().isoformat()
            else:
                recurrence['repeat_until'] = (base + timedelta(days=recurrence['repeat_count'] - 1)).date().isoformat()

        clock_prefix = r'(?:vào|vao)\s+(?:lúc|luc)|từ|tu|lúc|luc|vào|vao'
        clocks = list(re.finditer(rf'\b{self._CLOCK}', text, re.I))
        # Scan whole clock tokens once. An invalid endpoint remains one token,
        # so the range search cannot restart at its minute or period.
        endpoints = next(((left, right) for left, right in zip(clocks, clocks[1:])
                          if re.fullmatch(r'[ \t,]*(?:đến|den|tới|toi)[ \t,]+',
                                          text[left.end():right.start()], re.I)), None)
        # '26 phút' inside the clock '2 giờ 26 phút' is the start minute, not a duration.
        duration = next((match for match in re.finditer(r'\b(?:(?:k[e\u00e9]o\s+d[a\u00e0]i|trong)\s+)?(\d+|m[o\u1ed9]t|hai|ba)\s*(tiếng|tieng|ph[u\u00fa]t|ngày|ngay)\b', text, re.I)
                         if not any(clock.start() < match.start() < clock.end() for clock in clocks)), None)
        if duration and self._fold(duration[2]) == 'ngay':
            if recurrence.get('repeat_frequency') != 'DAILY' or not has_date or not 1 <= int(duration[1]) <= 366:
                if not recurrence.get('repeat_frequency') and has_date and 1 <= int(duration[1]) <= 366:
                    # Reject the recurrence as a whole, retaining independently
                    # parsed fields from the existing evidence projection/parser.
                    verified = self._parse(calendar_evidence_projection(text, (duration.span(),)), partial=True)
                    return parsed({'invalid': True, 'verified_fields': {
                        field: verified[field] for field in ('date', 'starts_at', 'ends_at')
                        if verified.get(field) and not verified.get('invalid')},
                        'unresolved_fields': ('repeat_frequency',)}, 'unclear_recurrence_count')
                return parsed({'invalid': True}, 'unclear_recurrence_count')
            counted_until = (base + timedelta(days=int(duration[1])-1)).date().isoformat()
            if recurrence.get('repeat_until') and recurrence['repeat_until'] != counted_until:
                return parsed({'invalid': True}, 'conflicting_recurrence_count')
            recurrence['repeat_until'] = counted_until
            recurrence_spans.append(duration.span())
            duration = None
        if endpoints:
            left, right = endpoints
            prefix = re.search(rf'\b(?:{clock_prefix})\s+$', text[:left.start()], re.I)
            temporal_clock = (prefix.start() if prefix else left.start(), right.end())
            h1, m1, p1 = left.groups()
            h2, m2, p2 = right.groups()
            if recurrence_period and not p1 and not p2:
                p1 = p2 = recurrence_period
            start_clock, end_clock = self._clock_range(h1, m1, p1, h2, m2, p2)
            if ':' in left[0] and not p1:
                start_clock = self._clock_value(h1, m1, p1, explicit_24h=True)
            if ':' in right[0] and not p2:
                end_clock = self._clock_value(h2, m2, p2, explicit_24h=True)
            if not partial and (start_clock is None or end_clock is None):
                return parsed({'unclear_time': True}, 'unclear_time')
        else:
            end_only = re.search(
                rf'\b(?:kết thúc(?: vào)?(?: lúc)?|ket thuc(?: vao)?(?: luc)?|đến|den|tới|toi)\s+{self._CLOCK}', text, re.I)
            # "lúc 7 giờ sáng và kết thúc lúc 8 giờ sáng": the start said before the end is still the start.
            interval = re.search(rf'\b(?:{clock_prefix})\s+{self._CLOCK}',
                                 text[:end_only.start()] if end_only else text, re.I)
            if not interval and not end_only and not partial:
                return parsed(None, 'clock_not_found')
            start_clock = self._clock_value(*interval.groups()) if interval else None
            end_clock = self._clock_value(*end_only.groups()) if end_only else None
            temporal_clock = ((interval or end_only).start(), (end_only or interval).end()) \
                if interval or end_only else None

        start_date = end_date = base.date()
        if endpoints and not explicit:
            day_offsets = {'hôm nay': 0, 'ngày mai': 1, 'ngày kia': 2}
            relative_days = re.findall(r'\b(hôm nay|ngày mai|ngày kia)\b', text, re.I)
            if len(relative_days) > 1:
                today = self._local_now().date()
                start_date = today + timedelta(days=day_offsets[relative_days[0].casefold()])
                end_date = today + timedelta(days=day_offsets[relative_days[-1].casefold()])
                if end_date < start_date:
                    return parsed({'invalid': True}, 'invalid_interval')

        start = (base.replace(year=start_date.year, month=start_date.month, day=start_date.day,
                              hour=start_clock[0], minute=start_clock[1], second=0, microsecond=0)
                 if start_clock else None)
        end = (base.replace(year=end_date.year, month=end_date.month, day=end_date.day,
                            hour=end_clock[0], minute=end_clock[1], second=0, microsecond=0)
               if end_clock else None)
        if duration and not end_clock:
            word_num = {'mot': 1, 'hai': 2, 'ba': 3}
            raw_num = self._fold(duration[1])
            amount = word_num[raw_num] if raw_num in word_num else int(raw_num)
            unit = self._fold(duration[2])
            if unit == 'phut':
                if not 1 <= amount <= 60 * 24 * 30:
                    return parsed({'invalid': True}, 'invalid_duration')
                end = start + timedelta(minutes=amount) if start else None
            else:
                if not 1 <= amount <= 24 * 365:
                    return parsed({'invalid': True}, 'invalid_duration')
                end = start + timedelta(hours=amount) if start else None
        if (start is not None and end is not None and
                (end.date() < start.date() or (end.date() == start.date() and end <= start))):
            return parsed({'invalid': True}, 'invalid_interval')

        if recurrence and explicit:
            connector = re.search(r'\b(?:t[u\u1eeb]|b[a\u1eaf]t\s+[d\u0111][a\u1ea7]u)\s+$', text[:explicit.start()], re.I)
            if connector:
                recurrence_spans.append((connector.start(), explicit.start()))
        temporal = tuple(dict.fromkeys(
            [match.span() for match in (explicit, *relative_matches, duration) if match]
            + ([temporal_clock] if temporal_clock else []) + recurrence_spans))
        # "… bắt đầu từ 13 giờ và kết thúc lúc 14 giờ": "bắt đầu" introduces the time, not the name.
        temporal += tuple(
            (lead.start(), start_at) for start_at, _ in temporal
            for lead in [re.search(r'\bb[a\u1eaf]t\s+[d\u0111][a\u1ea7]u\s+(?:t[u\u1eeb]\s+)?(?:v[a\u00e0]o\s+)?(?:l[u\u00fa]c\s+)?$',
                                   text[:start_at], re.I)] if lead)
        representation = extract_calendar_roles(utterance, operation, temporal, named)
        title = grounded_calendar_title(representation, utterance)
        if temporal_clock and title and self._fold(title) in (
                'bat dau', 'ket thuc', 'lich bat dau', 'lich ket thuc'):
            title = None  # "bắt đầu lúc 10 giờ" names the time field, not the event.
        if title and re.fullmatch(r'\w+ (?:dat|tao|them|lap) lich', self._fold(title)):
            title = None  # A misheard filler before "đặt lịch" ("Cường đặt lịch") is still only the command.
        if title and operation == 'create' and not named:
            # "Tạo lịch ngày mai tôi đi học toán": the speaker is not part of the event's name.
            # A name given explicitly ("có tên Tôi yêu tiếng Anh") is kept as said.
            title = re.sub(r'^(?:tôi|mình|tao|tớ)\s+(?=\S)', '', title, flags=re.I) or title
        blockers = [role.role for role in representation.roles
                    if role.role in ('NEGATION', 'CONTEXT_REFERENCE', 'AMBIGUITY')]
        pa01_delete_diagnostic('CREATE.title_grounding', representation=representation, title=title,
                               reason_code=('title_grounded' if title else
                                            'title_role_blocked' if blockers else 'title_not_grounded'),
                               blockers=blockers)
        result = {'title': title, 'starts_at': start.isoformat() if start else None,
                  'ends_at': end.isoformat() if end else None, 'timezone': self.timezone, **recurrence}
        if partial and endpoints and (start_clock is None or end_clock is None):
            result['unclear_time'] = True
        if any(role.role == 'NEGATION' for role in representation.roles):
            result['negated'] = True
        if partial:
            result['date'] = start_date.isoformat() if has_date else None
        return parsed(result, 'parsed')

    async def _conflict(self, draft, context, adapter, request_context):
        if not draft.get('title') or not draft.get('starts_at') or not draft.get('ends_at'):
            return None
        if self.schedule_query_only:
            result = await adapter.execute('schedule.query',
                SimpleNamespace(from_iso=draft['starts_at'], to_iso=draft['ends_at']), context,
                operation_id=self._operation_id(), request_context=request_context)
            items = result.data.get('items') if result.status == 'SUCCESS' and isinstance(result.data, dict) else None
            return bool(items) if isinstance(items, list) else 'UNAVAILABLE'
        result = await adapter.execute('event.check_conflict', draft, context,
            operation_id=self._operation_id(), request_context=request_context)
        if result.status != 'SUCCESS': return result.status
        data = result.data
        version = data.get('conflict_version') if isinstance(data, dict) else None
        if (not isinstance(data, dict) or type(data.get('has_conflict')) is not bool
                or not isinstance(version, str) or not re.fullmatch(r'[a-f0-9]{64}', version)):
            return 'INVALID'
        draft['conflict_version'] = version
        draft['has_conflict'] = data['has_conflict']
        draft.pop('conflict_items', None)
        metadata = data.get('conflicts')
        if isinstance(metadata, list):
            try:
                for item in metadata:
                    if not isinstance(item, dict) or not isinstance(item.get('title'), str) or not item['title'].strip():
                        raise ValueError('Invalid conflict title')
                    left, right, proposed_left, proposed_right = (
                        self._event_time(item, field) for field in
                        ('starts_at', 'ends_at', 'proposed_starts_at', 'proposed_ends_at'))
                    if not (left < right and proposed_left < proposed_right and left < proposed_right and right > proposed_left):
                        raise ValueError('Invalid conflict interval')
                if bool(metadata) != data['has_conflict']:
                    raise ValueError('Inconsistent conflict metadata')
                draft['conflict_items'] = metadata
            except (KeyError, TypeError, ValueError):
                pass  # Detail is not execution authority; keep the conflict gate.
        if data['has_conflict'] and 'conflict_items' not in draft and not draft.get('recurrence_rule'):
            await self._read_conflict_items(draft, context, adapter, request_context)
        if draft.get('recurrence_rule'):
            draft['total_occurrences'] = data.get('total_occurrences')
            draft['conflicting_occurrences'] = data.get('conflicting_occurrences')
            draft['suggest_alternative'] = data.get('suggest_alternative')
        pa01_delete_diagnostic('calendar.conflict', has_conflict=data['has_conflict'],
                               conflicts=draft.get('conflict_items'), conflict_version=version,
                               total_occurrences=data.get('total_occurrences'),
                               conflicting_occurrences=data.get('conflicting_occurrences'))
        return data['has_conflict']

    async def _read_conflict_items(self, draft, context, adapter, request_context):
        """Read effective occurrences using the authoritative Calendar reader."""
        try:
            reply = await self._saved_tool(adapter, 'event.query', SimpleNamespace(
                from_iso=draft['starts_at'], to_iso=draft['ends_at']), context, request_context)
        except (PermissionError, HTTPError, TimeoutError, BackendError):
            return None
        if reply.status != 'SUCCESS' or not isinstance(reply.data, dict):
            return None
        rows = reply.data.get('items')
        if not isinstance(rows, list):
            return None
        try:
            start, end = (datetime.fromisoformat(draft[f]) for f in ('starts_at', 'ends_at'))
            hits = [row for row in rows if row.get('title')
                    and not (draft.get('event_id') and str(row.get('id'))==str(draft['event_id'])
                             and (not draft.get('occurrence_start') or
                                  self._event_time(row,'original_start_at' if row.get('original_start_at') else 'starts_at')
                                  ==self._event_time(draft,'occurrence_start')))
                    and self._event_time(row, 'starts_at') < end
                    and self._event_time(row, 'ends_at') > start
                    and row.get('status', 'scheduled') == 'scheduled']
        except (KeyError, TypeError, ValueError):
            return None
        draft['conflict_items'] = hits
        return hits

    def _conflict_description(self, draft):
        items = draft.get('conflict_items')
        if not items:
            return 'Chưa lấy được danh sách chi tiết lịch trùng.'
        return 'Trùng với: ' + '; '.join(
            f"{row['title']}, {self._spoken_slot(self._event_time(row, 'starts_at'), self._event_time(row, 'ends_at'))}"
            for row in items) + '.'

    @staticmethod
    def _create_payload(draft):
        return {key: draft.get(key) for key in ('title', 'starts_at', 'ends_at', 'timezone',
                                                 'idempotency_key', 'conflict_version',
                                                 'allow_conflict')} | (
            {'recurrence_rule': draft['recurrence_rule']} if draft.get('recurrence_rule') else {})

    @staticmethod
    def _valid_create_conflict_proof(draft):
        return (isinstance(draft.get('conflict_version'), str)
                and bool(re.fullmatch(r'[a-f0-9]{64}', draft['conflict_version']))
                and type(draft.get('allow_conflict')) is bool)

    @staticmethod
    def _is_conflict_specific_consent(low):
        return bool(re.fullmatch(
            r'(?:(?:toi\s+)?(?:van\s+)?(?:luu|tao|dat)\s+du\s+(?:bi\s+)?trung(?:\s+lich)?|'
            r'(?:toi\s+)?(?:xac nhan|dong y)\s+(?:van\s+)?(?:luu|tao|dat)\s+du\s+(?:bi\s+)?trung(?:\s+lich)?)',
            low))

    def direct_conflict_consent(self, transcript, snapshot):
        low = self._command(transcript)
        return (self._is_conflict_specific_consent(low) if snapshot['operation'] == 'calendar.create'
                else low == 'xac nhan cap nhat du trung lich')

    def direct_conflict_revision(self, transcript, snapshot):
        if snapshot['operation'] != 'calendar.create':
            return False
        low = self._command(transcript)
        revision = self._CREATE_REVISION.match(low)
        return bool(revision and re.fullmatch(rf'\s*{self._CLOCK}(?:\s+di)?', low[revision.end():]))

    async def _free_slot(self, start, end, context, adapter, request_context):
        """The free slot of the same length nearest to the asked one on that day (6–23 h), or None."""
        zone = ZoneInfo(self.timezone)
        start, end = start.astimezone(zone), end.astimezone(zone)
        length = end - start
        day = start.replace(hour=0, minute=0, second=0, microsecond=0)
        try:
            reply = await self._saved_tool(adapter, 'event.query', SimpleNamespace(
                from_iso=day.isoformat(), to_iso=(day + timedelta(days=1)).isoformat()), context, request_context)
        except (PermissionError, HTTPError, TimeoutError, BackendError):
            return None
        rows = reply.data.get('items') if reply.status == 'SUCCESS' and isinstance(reply.data, dict) else None
        if not isinstance(rows, list):
            return None
        try:
            busy = [(self._event_time(row, 'starts_at'), self._event_time(row, 'ends_at')) for row in rows
                    if row.get('status', 'scheduled') == 'scheduled']
        except (KeyError, TypeError, ValueError):
            return None
        now = self._local_now().replace(second=0, microsecond=0)
        low = max(min(start, day.replace(hour=6)), now)
        high = max(end, day.replace(hour=23))
        candidates = {low, *(right for _, right in busy), *(left - length for left, _ in busy)}
        free = [at for at in candidates if low <= at and at + length <= high
                and all(not (left < at + length and right > at) for left, right in busy)]
        if not free:
            return None
        best = min(free, key=lambda at: (abs(at - start), at < start))
        return best, best + length

    async def _offer_free_slot(self, draft, context, adapter, request_context):
        """An overlap is never saved over: move the draft to the nearest free slot and ask once."""
        start = datetime.fromisoformat(draft['starts_at'])
        end = datetime.fromisoformat(draft['ends_at'])
        clash = f"Khung giờ {self._spoken_slot(start, end)} trùng lịch. {self._conflict_description(draft)}"
        draft['allow_conflict'] = False
        draft['conflict_checked'] = True
        draft['state'] = 'WAITING_CONFLICT_CONFIRMATION'
        if draft.get('recurrence_rule'):
            return self._conflict_notice(draft) + ' Không thể lưu đè lên lịch đã có. Bạn muốn đổi sang giờ nào?'
        slot = await self._free_slot(start, end, context, adapter, request_context)
        if slot is None:
            minutes = int((end - start).total_seconds() // 60)
            return f'{clash} Ngày đó không còn khoảng trống {minutes} phút. Bạn muốn đổi sang ngày hoặc giờ nào?'
        key = self._key(context)
        draft['starts_at'], draft['ends_at'] = slot[0].isoformat(), slot[1].isoformat()
        draft['idempotency_key'] = 'voice-' + uuid4().hex
        conflict = await self._conflict(draft, context, adapter, request_context)
        if self._drafts.get(key) is not draft:
            return 'Lịch nháp đã thay đổi. Bạn hãy nói lại quyết định cho lịch hiện tại.'
        if conflict is not False:
            return f'{clash} Mình chưa kiểm tra được khung giờ khác. Bạn muốn đổi sang giờ nào?'
        draft['allow_conflict'] = False
        draft['conflict_checked'] = True
        if not self.schedule_query_only and not await self._prepare_create(draft, context, adapter, request_context):
            return self._fail(draft, 'Lịch chưa được tạo vì Backend chưa chuẩn bị được yêu cầu xác nhận.')
        draft['state'] = 'WAITING_CONFIRMATION'
        return (f"{clash} Mình đề xuất lưu lịch {draft['title']} {self._spoken_slot(*slot)}, khung này còn trống. "
                'Bạn có đồng ý lưu không?')

    def _create_conflict_question(self, draft, *, changed=False):
        start = datetime.fromisoformat(draft['starts_at'])
        end = datetime.fromisoformat(draft['ends_at'])
        notice = self._conflict_notice(draft, changed=changed)
        return f'{notice} Bạn có muốn lưu lịch {draft["title"]} {self._spoken_slot(start, end)} dù trùng không?'

    def _conflict_notice(self, draft, *, changed=False):
        notice = 'Danh sách lịch trùng đã thay đổi.' if changed else 'Khung giờ này trùng lịch.'
        notice += ' ' + self._conflict_description(draft)
        if draft.get('recurrence_rule'):
            notice += (f" Có {draft['conflicting_occurrences']}/{draft['total_occurrences']} buổi trùng."
                       f" Chuỗi kết thúc ngày {draft['repeat_until']}.")
            if draft.get('suggest_alternative'):
                notice += ' Tỷ lệ trùng vượt 30%. Bạn nên chọn khung giờ khác.'
        return notice

    async def _prepare_create(self, draft, context, adapter, request_context):
        if not self._valid_create_conflict_proof(draft):
            return False
        payload = self._create_payload(draft)
        payload['operation'] = 'create'
        try:
            prepared = await self._prepare_confirmation('create', payload, context, adapter, request_context)
        except (PermissionError, HTTPError, TimeoutError, BackendError):
            # No execute request has been sent. A failed prepare grants no
            # confirmation authority and must not become an executable draft.
            return False
        if not prepared or not prepared.get('pending_id'):
            return False
        draft['pending_id'] = prepared['pending_id']
        return True

    @staticmethod
    def _fail(draft, message):
        draft['state'] = 'FAILED'
        draft['failure_message'] = message
        draft.pop('pending_id', None)
        return message

    @staticmethod
    def _mutation_failure(status):
        if status == 'FORBIDDEN':
            return 'Lịch chưa được tạo/chưa được lưu vì Backend từ chối quyền ghi; Calendar write gate hiện đang đóng.'
        if status == 'CONFLICT':
            return 'Lịch chưa được tạo vì bị trùng với lịch hiện có.'
        if status == 'INVALID':
            return 'Lịch chưa được tạo vì dữ liệu ngày giờ không hợp lệ.'
        if status == 'TIMEOUT':
            return 'Lịch chưa được tạo vì Backend phản hồi quá thời gian.'
        return 'Lịch chưa được tạo vì Backend không xác nhận ghi thành công.'

    @staticmethod
    def _missing(draft):
        required = list(dict.fromkeys(['title', 'date', *draft.get('unresolved_fields', ()), 'starts_at', 'ends_at']))
        if draft.get('repeat_frequency'):
            required.append('repeat_until')
            if draft['repeat_frequency'] == 'WEEKLY':
                required.append('repeat_weekdays')
        return [field for field in required if not draft.get(field)]

    def _ask_missing(self, draft):
        prompts = {
            'title': 'Bạn muốn đặt tên lịch là gì?',
            'date': 'Bạn muốn tạo lịch vào ngày nào?',
            'starts_at': 'Lịch bắt đầu lúc mấy giờ, buổi nào?',
            'ends_at': 'Lịch kết thúc lúc mấy giờ?',
        }
        prompts.update(repeat_until='Bạn muốn lặp đến ngày nào?',
                       repeat_frequency='Bạn muốn lịch lặp theo quy luật nào?',
                       repeat_weekdays='Bạn muốn lặp vào những thứ nào?')
        return prompts[self._missing(draft)[0]]

    async def handle(self, transcript, context, adapter, request_context, *,
                     semantic_confirmation=None, classified_confirmation=None,
                     resolved_confirmation_scope=None, conflict_revision=None, update_analyzer=None):
        self.cleanup()
        key = self._key(context)
        initial_draft = self._drafts.get(key, {})
        before = initial_draft.get('state', 'IDLE')
        diagnostic_fields = ('operation', 'state', 'title', 'date', 'starts_at', 'ends_at', 'timezone')
        pa01_delete_diagnostic('CREATE.analyzer_loaded', version='calendar-role-parser-1',
                               path=str(_CALENDAR_SOURCE_PATH), source_sha256_at_import=_CALENDAR_SOURCE_SHA256)
        pa01_delete_diagnostic('CREATE.draft_before', state=before,
                               fields={key: initial_draft.get(key) for key in diagnostic_fields},
                               missing=self._missing(initial_draft) if initial_draft else [])
        pending_started = time.monotonic()
        trace_event('calendar.workflow', 'START', started_at=pending_started, context=context,
                    state_before=before)
        outcome = 'END'
        trace_error = None
        try:
            return await self._handle(transcript, context, adapter, request_context,
                                      semantic_confirmation=semantic_confirmation,
                                      classified_confirmation=classified_confirmation,
                                      resolved_confirmation_scope=resolved_confirmation_scope,
                                      conflict_revision=conflict_revision, update_analyzer=update_analyzer)
        except asyncio.CancelledError as error:
            outcome = 'CANCELLED'
            trace_error = error
            raise
        except Exception as error:
            outcome = 'ERROR'
            trace_error = error
            raise
        finally:
            draft = self._drafts.get(key, {})
            after = draft.get('state', 'IDLE')
            pa01_delete_diagnostic('CREATE.draft_after', state=after,
                                   fields={key: draft.get(key) for key in diagnostic_fields},
                                   missing=self._missing(draft) if draft else [], outcome=outcome)
            _trace('state', context, before=before, after=draft.get('state', 'IDLE'),
                   present=[field for field in ('title', 'date', 'starts_at', 'ends_at', 'timezone')
                            if draft.get(field)], missing=self._missing(draft) if draft else [])
            if before != after:
                trace_event('pending.transition', 'END', started_at=pending_started, context=context,
                            state_before=before, state_after=after, pending_state=after)
            trace_event('calendar.workflow', outcome, started_at=pending_started, context=context,
                        state_before=before, state_after=after, pending_state=after,
                        error=trace_error)




    _SPOKEN_COUNT = {'một': 1, 'hai': 2, 'ba': 3, 'bốn': 4, 'năm': 5, 'sáu': 6, 'nửa': .5, 'rưỡi': 1.5}
    _DURATION_ANSWER = re.compile(
        # "Chắc tầm một tiếng thôi" (STT often hears "chắc" as "chất"): hedges around the same amount.
        r'^(?:(?:kéo dài|trong|khoảng|tầm|đầm|chừng|mất|hết|chắc là|chắc|chất|có lẽ|cỡ|độ|cũng) )*'
        r'(?P<n>\d{1,3}|một|hai|ba|bốn|năm|sáu|nửa) '
        r'(?P<unit>tiếng|giờ|phút)(?: (?P<more>rưỡi|\d{1,2} phút))?(?: (?:nhé|nha|đi|thôi|là được|là đủ|à|á))*$')
    _UNTIL_ANSWER = re.compile(
        r'^(?:(?:chắc là|chắc|chất|tầm|khoảng|cỡ|có lẽ) )*'
        r'(?:(?:lịch )?(?:kết thúc|xong|hết)(?: lúc| vào| đến| tới)?|tới|đến|lúc|vào)(?: lúc)?(?: (?:tầm|khoảng))? (?P<h>\d{1,2})(?: giờ)?'
        r'(?: (?P<m>rưỡi|\d{1,2})(?: phút)?)?(?: (?P<part>sáng|trưa|chiều|tối|đêm))?(?: (?:nhé|nha|đi|thôi))*$')

    # Fillers a spoken answer opens or closes with; STT hears "ờ" as "cờ/cơ/gương" and "nha" as "nga/nhà/na".
    _ANSWER_LEAD = re.compile(r'^(?:(?:ờ|ơ|ở|cờ|cơ|gương|cương|cường|cưng|càng|hưng|ta|à|à mà|ừ|ừm|ừ thì|ừa|kiểu như|kiểu|thì|dạ|vâng) )+')
    _ANSWER_TAIL = re.compile(
        r'(?: (?:nha|nhé|nhá|nga|nhà|na|đa|nè|nào|đi|thôi|thơi|thời|á|à|ạ|ấy|đó|nhạc|luôn|nhen|nhỉ|vậy|nhá|bạn))+$')

    @classmethod
    def _clean_answer(cls, transcript):
        """One spoken answer without its fillers, with STT slips of time words read back ("dưới" → "rưỡi")."""
        said = ' '.join(unicodedata.normalize('NFC', transcript).lower().split()).strip(' .!?,;')
        said = re.sub(r'\b(giờ|tiếng) (?:dưới|giữ)\b', r'\1 rưỡi', said)
        said = re.sub(r'\bsau (giờ|tiếng)\b', r'sáu \1', said)
        for _ in range(3):
            said = cls._ANSWER_TAIL.sub('', cls._ANSWER_LEAD.sub('', said)).strip()
        # One misheard lead word before the number ('Cơm 1 tiếng thôi' for 'Ừm …'); never a negation or time word.
        said = re.sub(r'^(?!(?:không|chưa|đừng|chẳng|ngày|tháng|lúc|từ|đến|tới|vào|sau|trước|hôm|lịch|là|tên|gọi)\b)[^\W\d_]+ (?=\d)', '', said)
        return said

    _TITLE_ANSWER = re.compile(r'^(?:tên lịch là|đặt tên là|tên là|cứ gọi là|gọi là|là lịch|lịch|là) (?P<t>.+)$')
    # STT hears 'ngày' as 'mấy/này/ngài' (sim 17/12: 'Mấy 5 tháng 1 đó').
    _DATE_ANSWER = re.compile(r'^(?:vào )?(?:(?:ngày|mấy|này|ngài) )?(?P<n>\d{1,2}) tháng (?P<m>\d{1,2})(?P<y> năm \d{4})?$'
                              r'|^(?:vào )?(?P<d>hôm nay|ngày mai|ngày kia)$')
    _START_ANSWER = re.compile(
        r'^(?:(?:lịch )?bắt đầu|vào|từ|tầm|khoảng|chắc là|chắc|buổi (?P<lead>sáng|trưa|chiều|tối))? ?(?:vào lúc|lúc|vào)? ?'
        r'(?P<h>\d{1,2}) giờ(?: (?P<m>rưỡi|\d{1,2})(?: phút)?)?(?: (?P<part>sáng|trưa|chiều|tối|đêm))?$')

    _SPAN_CLOCK = r'\d{1,2} giờ(?: (?:rưỡi|\d{1,2})(?: phút)?)?(?: (?:sáng|trưa|chiều|tối|đêm))?'
    _SPAN_ANSWER = re.compile(
        rf'^(?:lịch )?bắt đầu(?: vào lúc| lúc| vào)? (?P<a>{_SPAN_CLOCK}),?(?: và)? '
        rf'(?:kết thúc|xong|đến|tới)(?: vào lúc| lúc| vào)? (?P<b>{_SPAN_CLOCK})$')

    _FIX_CLOCK = r'\d{1,2} giờ(?: (?:rưỡi|\d{1,2})(?: phút)?)? (?:sáng|trưa|chiều|tối|đêm)'
    # 'À không, đổi sang 8 giờ sáng đi' / 'Không, 10 giờ sáng mới đúng' while the end is asked: a new start.
    _START_FIX = re.compile(
        rf'^(?:[^\W\d_]+ )?(?:không,? )?(?:(?:(?:đổi|chuyển|sửa|dời)(?: lại)?(?: giờ bắt đầu| giờ)?(?: sang| thành| qua)?'
        rf'|bắt đầu(?: vào)?(?: lúc)?) (?P<a>{_FIX_CLOCK})|không,? (?P<b>{_FIX_CLOCK}) (?:mới đúng|mới phải))$')

    def _name_without_time(self, answer):
        """A name answer with the time in it ("học toán bắt đầu từ 13 giờ … hôm nay"): only the name."""
        answer = re.sub(r'^\s*lịch\s+', '', answer, flags=re.I)
        if not re.search(r'\d|\b(?:giờ|ngày|tháng|hôm nay|mai)\b', answer, re.I):
            return None
        title = self._parse('Tạo lịch ' + answer, partial=True).get('title')
        return title if title and not re.search(r'\d|\b(?:giờ|ngày|tháng)\b', title, re.I) else None

    def collecting_answer(self, draft, transcript):
        """A short answer to a collecting create draft, as the command for its missing field; else None.

        "Là lịch đi ngủ", "Ngày 23 tháng 12 nha", "Vào lúc 7 giờ tối đi", "Kéo dài 1 tiếng nga": the
        same field values the draft asks for, said with fillers. Anything else stays with the model.
        """
        if not (draft and draft.get('operation') == 'create' and draft.get('state') == 'COLLECTING_INFO'):
            return None
        missing = self._missing(draft)
        said = self._clean_answer(transcript)
        if not missing or not said:
            return None
        named = self._TITLE_ANSWER.match(said)
        if 'title' in missing and named and not re.search(r'\d|\b(?:giờ|ngày|tháng|hủy|huỷ|khỏi|không)\b', named['t']):
            return f"đặt tên là {named['t']}"
        if ('title' in missing and named and re.match(r'(?:tên lịch là|đặt tên là|tên là|cứ gọi là|gọi là) ', said)
                and not re.search(r'\b(?:hủy|huỷ|khỏi|không)\b', named['t'])):
            title = self._name_without_time(named['t'])
            if title:
                return f"đặt tên là {title}"
        dated = self._DATE_ANSWER.match(said)
        if 'date' in missing and dated:
            return dated['d'] or f"ngày {dated['n']} tháng {dated['m']}{dated['y'] or ''}"
        span = self._SPAN_ANSWER.match(said)
        if 'starts_at' in missing and span:
            # "Bắt đầu lúc 10 giờ sáng và kết thúc lúc 11 giờ sáng": the wording that already works.
            start, end = span['a'], span['b']
            part = re.search(r'(sáng|trưa|chiều|tối|đêm)$', start)
            if part and not re.search(r'(sáng|trưa|chiều|tối|đêm)$', end) and int(end.split()[0]) > int(start.split()[0]):
                end += ' ' + part[1]  # "10 giờ sáng, kết thúc lúc 11 giờ": the same part of the day.
            return f"từ {start} đến {end}"
        started = self._START_ANSWER.match(said)
        if 'starts_at' in missing and started:
            part = started['part'] or started['lead']
            if not part:
                return None  # A bare hour stays unfilled; the draft asks again.
            minute = '' if not started['m'] else ' 30 phút' if started['m'] == 'rưỡi' else f" {started['m']} phút"  # The parser misses a bare 'rưỡi'.
            return f"lúc {started['h']} giờ{minute} {part}"
        fixed = self._START_FIX.match(said) if draft.get('starts_at') else None
        if fixed:
            return 'bắt đầu lúc ' + (fixed['a'] or fixed['b']).replace(' rưỡi', ' 30 phút')
        return self.end_time_answer(draft, said)

    def end_time_answer(self, draft, transcript):
        """"Kéo dài một tiếng" / "Tới 10 giờ" for a draft that only lacks its end: "đến HH:MM", else None."""
        if not (draft and draft.get('operation') == 'create' and draft.get('state') == 'COLLECTING_INFO'
                and draft.get('starts_at') and not draft.get('ends_at')):
            return None
        said = self._clean_answer(transcript)
        try:
            begins = datetime.fromisoformat(str(draft['starts_at']))
        except ValueError:
            return None
        spoken = self._DURATION_ANSWER.match(said)
        if spoken:
            amount = int(spoken['n']) if spoken['n'].isdigit() else self._SPOKEN_COUNT[spoken['n']]
            minutes = amount * (1 if spoken['unit'] == 'phút' else 60)
            more = spoken['more']
            if more:
                minutes += 30 if more == 'rưỡi' else int(more.split()[0])
            if not 0 < minutes <= 12 * 60:
                return None
            finish = begins + timedelta(minutes=minutes)
        else:
            until = self._UNTIL_ANSWER.match(said)
            if not until:
                return None
            hour = int(until['h'])
            night = begins.hour >= 18 and (until['part'] == 'đêm' and hour in (12, 1, 2)
                                            or until['part'] == 'sáng' and hour <= 6)
            if night:
                hour %= 12
            elif until['part'] in ('chiều', 'tối', 'đêm') and hour < 12:
                hour += 12
            elif not until['part'] and hour < begins.hour and hour < 12:
                hour += 12
            minute = 30 if until['m'] == 'rưỡi' else int(until['m'] or 0)
            if hour > 23 or minute > 59:
                return None
            finish = begins.replace(hour=hour, minute=minute) + timedelta(days=1 if night else 0)
        if finish <= begins:
            return None
        if finish.date() != begins.date():
            # "11 giờ tối ... một tiếng" ends after midnight: only an amount says that without a second date.
            return f'{int((finish - begins).total_seconds()) // 60} phút'
        part = ('sáng' if finish.hour < 12 else 'trưa' if finish.hour < 13 else 'chiều' if finish.hour < 18
                else 'tối' if finish.hour < 22 else 'đêm')
        hour12 = finish.hour if finish.hour < 13 else finish.hour - 12
        minutes_said = f' {finish.minute} phút' if finish.minute else ''
        return f'đến {hour12} giờ{minutes_said} {part}'

    async def _handle(self, transcript, context, adapter, request_context, *,
                      semantic_confirmation=None, classified_confirmation=None,
                      resolved_confirmation_scope=None, conflict_revision=None, update_analyzer=None):
        _trace('workflow', context, path='handle', transcript=transcript)
        self.cleanup(); key = self._key(context)
        transcript = self.end_time_answer(self._drafts.get(key), transcript) or transcript
        pending_started = time.monotonic()
        trace_event('pending.lookup', 'START', started_at=pending_started, context=context)
        draft = self._drafts.get(key)
        trace_event('pending.lookup', 'END', started_at=pending_started, context=context,
                    pending_state=draft.get('state', 'IDLE') if draft else 'IDLE')
        low = re.sub(r'[,.!?;:…]+', ' ', self._fold(transcript)).strip()
        low = re.sub(r'^(?:(?:hello|xin chao|alo)(?:\s+|$))+', '', low)
        low = ' '.join(low.split())
        intent_started = time.monotonic()
        trace_event('intent.routing', 'START', started_at=intent_started, context=context)
        operation = self._calendar_intent(transcript)
        if operation == 'update' and (blocked := self.update_contract_limit(transcript)):
            return blocked
        pa01_delete_diagnostic('CREATE.routing', text=transcript, normalized=low,
                               intent=operation or 'unknown')
        trace_event('intent.routing', 'END', started_at=intent_started, context=context,
                    intent=operation or 'unknown')
        saved_draft = draft and draft.get('operation') in ('update', 'delete')
        pending_operation = (f"calendar.{draft['operation']}"
                             if draft and draft.get('operation') in {'update', 'delete', 'create'}
                             else None)
        confirmation = (classified_confirmation if classified_confirmation is not None
                        else classify_confirmation(transcript, allow_bare_no=False,
                                                   pending_operation=pending_operation))
        confirmation_target = (resolved_confirmation_scope if resolved_confirmation_scope is not None
                               else confirmation_scope(transcript, classified=confirmation))
        if (confirmation == ConfirmationKind.OTHER and semantic_confirmation is not None
                and semantic_confirmation.target_domain == 'calendar'
                and semantic_confirmation.decision in {'CONFIRM', 'REJECT', 'CANCEL'}):
            confirmation = ConfirmationKind(semantic_confirmation.decision)
            confirmation_target = 'calendar'
        if saved_draft and draft.get('state') in ('COLLECTING_SCOPE','COLLECTING_OCCURRENCE'):
            scope_reply=re.fullmatch(r'(?:(?:sua|xoa) )?(?:toan bo chuoi|ca chuoi|tat ca (?:cac )?buoi|mot buoi|buoi nay)',low)
            occurrence_reply=(draft['state']=='COLLECTING_OCCURRENCE' and re.fullmatch(
                rf'(?:(?:chon|xoa|sua) )?(?:buoi )?(?:vao )?{self._SAVED_RANGE.pattern}',low))
            if scope_reply or occurrence_reply:
                return await self._continue_saved(draft,transcript,low,context,adapter,request_context)
        if (not draft and operation is None and confirmation==ConfirmationKind.OTHER
                and any(classify_confirmation(transcript,allow_bare_no=False,pending_operation=target)==ConfirmationKind.CONFIRM
                        for target in ('calendar.update','calendar.delete'))):
            return 'Không có yêu cầu lịch đang chờ xác nhận. Bạn hãy nêu rõ lịch cần thao tác.'
        routing_text = self._command(self.routing_source(transcript))
        removal = self._removal_action(routing_text)
        negated_removal = re.search(
            r'\b(?:khong|dung|chua)\s+(?:(?:muon|can|nen|duoc|hay)\s+)*(xoa|huy|bo)\b',
            routing_text)
        negated_delete = bool(removal and negated_removal and removal.start() == negated_removal.start(1))
        # A bare stop phrase ("Thôi hủy") names no calendar target: never a delete request.
        # With nothing pending, a consent ("Xác nhận xóa" said again) names no target either.
        delete_signal = (bool(removal) and not negated_delete
                         and pending_stop_control(transcript) == ConfirmationKind.OTHER
                         and (draft is not None or confirmation != ConfirmationKind.CONFIRM))
        stop_delete = (negated_delete and negated_removal.start() == 0
                       and operation is None and pending_operation == 'calendar.delete'
                       and not has_explicit_question_or_conditional_form(transcript)
                       and re.fullmatch(
                           r'(?:\s+(?:lich|su kien)(?:\s+(?:nay|do|ay))?)?'
                           r'(?:\s+nua)?(?:\s+(?:nhe|nha|a))?',
                           routing_text[negated_removal.end():]) is not None)
        pa01_delete_diagnostic(
            'calendar.route_evidence', normalized=low, routing_text=routing_text,
            intent=operation or 'unknown', pending_operation=pending_operation,
            pending_state=draft.get('state', 'IDLE') if draft else 'IDLE',
            confirmation=confirmation.value, confirmation_scope=confirmation_target,
            removal_match=removal.group() if removal else None,
            negated_removal_match=negated_removal.group() if negated_removal else None,
            negated_removal_selected=stop_delete)
        if stop_delete:
            snapshot = self.stop_snapshot(context, 'calendar')
            if not snapshot or snapshot['operation'] != 'calendar.delete' or not self.stop_draft(context, snapshot):
                return 'Chưa thể xác nhận đã dừng yêu cầu xóa lịch.'
            trace_event('calendar.negated_removal', 'END', started_at=intent_started,
                        context=context, intent='unknown', pending_state=snapshot['state'],
                        state_after='IDLE', operation=pending_operation, reason_code='delete_draft_removed')
            return 'Yêu cầu xóa đã dừng. Lịch đã lưu vẫn giữ nguyên.'
        if negated_delete and operation == 'delete':
            operation = None
        if negated_delete and not draft and pending_stop_control(transcript) == ConfirmationKind.REJECT:
            return 'Yêu cầu xóa đã dừng. Lịch đã lưu vẫn giữ nguyên.'
        if draft and has_explicit_question_or_conditional_form(transcript):
            if draft.get('operation') == 'create' and draft.get('state') in {
                    'COLLECTING_INFO', 'PREPARED', 'WAITING_CONFIRMATION', 'WAITING_CONFLICT_CONFIRMATION'}:
                details = draft.get('title') or 'chưa có tiêu đề'
                if draft.get('starts_at') and draft.get('ends_at'):
                    details += ', ' + self._spoken_slot(datetime.fromisoformat(draft['starts_at']), datetime.fromisoformat(draft['ends_at']))
                if draft.get('recurrence_rule'):
                    details += ', lịch lặp đến ngày ' + str(draft.get('repeat_until') or 'chưa xác định')
                return f'Bản nháp: {details}. Chưa lưu lịch. Bạn có thể sửa, xác nhận hoặc hủy bản nháp.'
            return 'Yêu cầu lịch vẫn đang chờ. Bạn hãy nói rõ muốn xác nhận hay hủy.'
        if (draft and confirmation in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL)
                and draft.get('state') in {'EXECUTING', 'CONFIRMED', 'RECONCILING'}):
            return 'Thao tác lịch đang được xử lý hoặc chờ đối soát. Chưa thể xác nhận đã hủy.'
        conflict_consent = False
        if conflict_revision is not None:
            snapshot = self.pending_confirmation_context(context)
            if not snapshot or not snapshot['conflict'] or snapshot['revision'] != conflict_revision:
                return 'Lịch nháp đã thay đổi. Bạn hãy nói lại quyết định cho lịch hiện tại.'
            conflict_consent = True
            confirmation = ConfirmationKind.CONFIRM
            confirmation_target = 'calendar'
        if not draft and self._pending_ordinal(low):
            return 'Không còn danh sách lịch đang chờ chọn. Bạn hãy nêu lại yêu cầu để xem danh sách mới.'
        if not draft and confirmation == ConfirmationKind.OTHER and not has_explicit_question_or_conditional_form(transcript):
            try:
                recent = await self._begin_recent(transcript, context, adapter, request_context)
            except (BackendError, HTTPError, TimeoutError, KeyError, ValueError, TypeError):
                return 'Chưa xác minh được lịch trong danh sách. Bạn hãy xem lại lịch.'
            if recent is not None:
                return recent
        self.forget_recent_query(context)
        # An explicit deletion cue may correct an uncertain/query pre-route,
        # but it must not hijack a routed UPDATE or CREATE utterance.
        fresh_delete = operation == 'delete' or (delete_signal and operation in (None, 'query'))
        if saved_draft and draft.get('state') == 'SELECTING_EVENT' and low == 'xoa di':
            return await self._continue_saved(
                draft, transcript, low, context, adapter, request_context,
                semantic_confirmation=semantic_confirmation,
                classified_confirmation=confirmation,
                resolved_confirmation_scope=confirmation_target)
        # Resolve replies to an existing pending operation before a fresh semantic
        # inference. This keeps "đồng ý" and numbered selection bound to its draft.
        if saved_draft and confirmation != ConfirmationKind.OTHER and confirmation_target != 'memory':
            try:
                return await self._continue_saved(
                    draft, transcript, low, context, adapter, request_context,
                    semantic_confirmation=semantic_confirmation,
                    classified_confirmation=confirmation,
                    resolved_confirmation_scope=confirmation_target, conflict_consent=conflict_consent)
            except (BackendError, HTTPError, TimeoutError) as error:
                _trace('saved_error', context, error_type=type(error).__name__)
                if self._drafts.get(key, {}).get('state') == 'EXECUTING':
                    self._drafts.pop(key, None)
                return '\u0043\u0068\u01b0\u0061 \u0078\u00e1\u0063 \u006d\u0069\u006e\u0068 \u0111\u01b0\u1ee3\u0063 \u0074\u0068\u0061\u006f \u0074\u00e1\u0063 \u006c\u1ecb\u0063\u0068 \u0071\u0075\u0061 \u0042\u0061\u0063\u006b\u0065\u006e\u0064. \u0048\u00e3\u0079 \u006b\u0069\u1ec3\u006d \u0074\u0072\u0061 \u006c\u1ecb\u0063\u0068 \u0074\u0072\u01b0\u1edb\u0063 \u006b\u0068\u0069 \u0074\u0068\u1eed \u006c\u1ea1\u0069.'
            except (KeyError, ValueError, TypeError, OverflowError):
                return '\u0054\u0068\u00f4\u006e\u0067 \u0074\u0069\u006e \u006c\u1ecb\u0063\u0068 \u0063\u0068\u01b0\u0061 \u0072\u00f5 \u0068\u006f\u1eb7\u0063 \u006b\u0068\u00f4\u006e\u0067 \u0111\u1ecdc \u0111\u01b0\u1ee3\u0063. \u0048\u00e3\u0079 \u006b\u0069\u1ec3\u006d \u0074\u0072\u0061 \u006c\u1ecb\u0063\u0068 \u0074\u0072\u01b0\u1edb\u0063 \u006b\u0068\u0069 \u0074\u0068\u1eed \u006c\u1ea1\u0069.'
        if (draft and confirmation in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL)
                and confirmation_target != 'memory' and not saved_draft):
            _trace('transition', context, state='CANCELLED', reason='user_rejected')
            self._drafts.pop(key, None)
            return '\u0110\u00e3 h\u1ee7y l\u1ecbch nh\u00e1p, ch\u01b0a l\u01b0u v\u00e0o h\u1ec7 th\u1ed1ng.'
        # Routing is only a candidate. Shared Calendar roles must ground a
        # single DELETE selector before any authorized lookup.
        if fresh_delete:
            # A new request invalidates the previous target; a later confirmation
            # must never execute stale selection state.
            self._drafts.pop(key, None)
            if (not getattr(context, 'dialogue_ready', False) or not context.user_id
                    or not context.session_id or not context.device_id):
                pa01_delete_diagnostic('CP04.workflow_gate', reason_code='delete_untrusted_context')
                _trace('delete_semantic', context, outcome='untrusted_context')
                return _delete_voice_reply('Phiên thiết bị chưa được xác thực để tìm lịch.', context)
            try:
                proposal = self._parse_delete_selector(transcript)
                if proposal.can_lookup or self.delete_understanding is None:
                    pa01_delete_diagnostic('CP02.semantic_input', text=transcript)
                    pa01_delete_diagnostic('CP04.semantic_proposal', proposal=proposal,
                                           can_lookup=proposal.can_lookup)
                elif request_context.claim_semantic_recovery():
                    semantic_key = ConversationKey(str(context.user_id), str(context.session_id),
                                                   str(context.device_id))
                    proposal = await self.delete_understanding.analyze_calendar_delete(
                        transcript, key=semantic_key, context=request_context)
            except (UnderstandingError, BackendError, HTTPError, TimeoutError,
                    ValueError, TypeError, KeyError, OverflowError) as error:
                pa01_delete_diagnostic('CP04.workflow_gate', reason_code='delete_analysis_failed',
                                       error_type=type(error).__name__)
                _trace('delete_semantic', context, outcome='analysis_failed',
                       error_type=type(error).__name__)
                return _delete_voice_reply('Chưa xác định được lịch cần xóa. Lịch của bạn chưa thay đổi.', context)
            _trace('delete_semantic', context, intent=proposal.intent,
                   evidence_count=len(proposal.evidence), ambiguity_count=len(proposal.ambiguities),
                   has_title=bool(proposal.target_selector.title),
                   has_date=bool(proposal.target_selector.date_text or proposal.temporal_reference),
                   has_time=bool(proposal.target_selector.time_text))
            if not draft:
                recent_reply = await self._begin_recent(transcript, context, adapter, request_context)
                if recent_reply is not None:
                    return _delete_voice_reply(recent_reply, context)
            if not getattr(proposal, 'can_lookup', False):
                pa01_delete_diagnostic('CP04.workflow_gate', reason_code='delete_proposal_blocked',
                                       can_lookup=False)
                return _delete_voice_reply(
                    'Chưa đủ thông tin để xác định lịch cần xóa. Bạn hãy nêu rõ tên hoạt động hoặc thời gian của lịch.',
                    context)
            pa01_delete_diagnostic('CP04.workflow_gate', reason_code='delete_proposal_accepted',
                                   can_lookup=True)
            reply = await self._begin_delete(proposal, context, adapter, request_context)
            return _delete_voice_reply(reply, context)
        saved_draft = draft and draft.get('operation') in ('update', 'delete')
        if operation in ('update', 'delete') or (saved_draft and operation != 'create'):
            _trace('saved_routing', context, normalized=low, operation=operation or draft['operation'])
            try:
                if (operation == 'update' and not draft and confirmation == ConfirmationKind.OTHER):
                    split = self._split_saved_update(transcript)
                    if split is None or not any(split[1:]):
                        recovered = await self.recover_update(
                            transcript, context, adapter, request_context, update_analyzer)
                        if recovered is not None:
                            return recovered
                        return 'Bạn hãy nêu rõ lịch cũ cần sửa và từng thông tin muốn thay đổi.'
                if operation in ('update', 'delete'):
                    if draft:
                        return 'Phiên đang có bản nháp lịch. Bạn muốn tiếp tục hay hủy bản nháp trước?'
                    return await self._begin_saved(transcript, operation, context, adapter, request_context,
                                                   update_analyzer=update_analyzer)
                if (saved_draft and draft['operation'] == 'update'
                        and draft['state'] in ('COLLECTING_UPDATE', 'COLLECTING_SCOPE', 'WAITING_CONFIRMATION')
                        and confirmation == ConfirmationKind.OTHER
                        and re.match(r'^(?:hay )?(?:doi|sua|lui|chuyen|keo dai)\b', low)):
                    if blocked := self.update_contract_limit(transcript):
                        return blocked
                    if (patch := self._direct_update_correction(transcript)) is not None:
                        return await self._revise_update_patch(draft, patch, context, adapter, request_context)
                    recovered = await self.recover_update(
                        transcript, context, adapter, request_context, update_analyzer, pending=draft)
                    if recovered is not None:
                        return recovered
                    if draft.get('update_patch') is not None:
                        return 'Bạn hãy nói rõ thông tin mới cần đổi trong bản nháp lịch.'
                return await self._continue_saved(
                    draft, transcript, low, context, adapter, request_context,
                    semantic_confirmation=semantic_confirmation,
                    classified_confirmation=confirmation,
                    resolved_confirmation_scope=confirmation_target)
            except (BackendError, HTTPError, TimeoutError) as error:
                _trace('saved_error', context, error_type=type(error).__name__)
                if self._drafts.get(key, {}).get('state') == 'EXECUTING':
                    self._drafts.pop(key, None)
                return 'Chưa xác minh được thao tác lịch qua Backend. Hãy kiểm tra lịch trước khi thử lại.'
            except (KeyError, ValueError, TypeError, OverflowError):
                return 'Thông tin lịch chưa rõ hoặc không đọc được. Hãy kiểm tra lại lịch trước khi thử lại.'
        _trace('confirm', context, matched=confirmation == ConfirmationKind.CONFIRM,
               confirmation=confirmation.value, pending=bool(draft))
        if draft and confirmation_target == 'memory':
            return 'Câu trả lời này xác nhận yêu cầu ghi nhớ; yêu cầu lịch vẫn đang chờ bạn xác nhận riêng.'
        if draft and confirmation in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL):
            _trace('transition', context, state='CANCELLED', reason='user_rejected')
            snapshot = self.stop_snapshot(context, 'calendar')
            if not snapshot or not self.stop_draft(context, snapshot):
                return 'Bản nháp đã thay đổi; chưa hủy yêu cầu.'
            if request_context is not None:
                request_context.business_result = {'reference':draft,'status':'REJECTED','backend':None}
            return 'Đã hủy lịch nháp, chưa lưu vào hệ thống.'
        if (draft and draft.get('operation') == 'create'
                and draft.get('state') == 'WAITING_CONFLICT_CONFIRMATION'
                and (conflict_consent or self._is_conflict_specific_consent(low))):
            if self.schedule_query_only:
                return 'Phiên này chỉ có quyền đọc lịch. Yêu cầu chưa được thực hiện.'
            previous_version = draft.get('conflict_version')
            conflict = await self._conflict(draft, context, adapter, request_context)
            if self._drafts.get(key) is not draft or draft.get('state') != 'WAITING_CONFLICT_CONFIRMATION':
                return 'Lịch nháp đã thay đổi. Bạn hãy nói lại quyết định cho lịch hiện tại.'
            if conflict is not True:
                if conflict is False:
                    draft['allow_conflict'] = False
                    draft['conflict_checked'] = True
                    if not await self._prepare_create(draft, context, adapter, request_context):
                        return self._fail(draft, 'Backend chưa chuẩn bị được xác nhận lịch.')
                    if self._drafts.get(key) is not draft or draft.get('state') != 'WAITING_CONFLICT_CONFIRMATION':
                        return 'Lịch nháp đã thay đổi. Bạn hãy nói lại quyết định.'
                    draft['state'] = 'WAITING_CONFIRMATION'
                    start = datetime.fromisoformat(draft['starts_at'])
                    end = datetime.fromisoformat(draft['ends_at'])
                    return f'Khung giờ không còn trùng. Bạn xác nhận lưu lịch {draft["title"]} {self._spoken_slot(start, end)} chứ?'
                return 'Chưa thể xác minh lại xung đột; lịch chưa được chuẩn bị để lưu.'
            # "Lưu dù trùng" no longer overrides: offer the nearest free slot instead.
            return 'Không thể lưu đè lên lịch đã có. ' + await self._offer_free_slot(
                draft, context, adapter, request_context)
        if (confirmation == ConfirmationKind.CONFIRM and self.schedule_query_only
                and confirmation_target != 'memory'):
            return 'Phiên này chỉ có quyền đọc lịch. Yêu cầu chưa được thực hiện.'
        if draft and confirmation == ConfirmationKind.CONFIRM:
            if draft.get('state') == 'COLLECTING_INFO':
                return self._ask_missing(draft)
            if draft.get('state') == 'FAILED':
                return draft.get('failure_message') or 'Yêu cầu tạo lịch trước đã thất bại; hệ thống sẽ không tự ghi lại.'
            if draft.get('state') == 'PREPARED':
                conflict = await self._conflict(draft, context, adapter, request_context)
                if conflict is True:
                    # User decision 18/12/2026: never save over an existing event; offer a free slot.
                    return await self._offer_free_slot(draft, context, adapter, request_context)
                if conflict is not False:
                    return self._fail(draft, 'Lịch chưa được chuẩn bị vì không xác minh được xung đột.')
                draft['allow_conflict'] = False
                draft['conflict_checked'] = True
                if not await self._prepare_create(draft, context, adapter, request_context):
                    return self._fail(draft, 'Lịch chưa được tạo vì Backend chưa chuẩn bị được yêu cầu xác nhận.')
                draft['state'] = 'WAITING_CONFIRMATION'
                start = datetime.fromisoformat(draft['starts_at']).astimezone(ZoneInfo(self.timezone))
                end = datetime.fromisoformat(draft['ends_at']).astimezone(ZoneInfo(self.timezone))
                return self._create_confirmation(draft['title'], start, end)
            if draft.get('state') == 'WAITING_CONFLICT_CONFIRMATION':
                # Nothing is saved over an existing event: only a new time or "hủy" moves on.
                return 'Không thể lưu đè lên lịch đã có. Bạn muốn đổi sang giờ nào, hay nói “hủy”?'
            if draft.get('state') != 'WAITING_CONFIRMATION':
                return 'Lịch nháp chưa sẵn sàng để xác nhận.'
            if not self._valid_create_conflict_proof(draft):
                return self._fail(draft, 'Lịch chưa được tạo vì thiếu xác nhận xung đột hợp lệ.')
            if draft.get('conflict_checked') is not True:
                conflict = await self._conflict(draft, context, adapter, request_context)
                if conflict is not False:
                    return self._fail(draft, 'Lịch chưa được tạo vì không kiểm tra được xung đột.')
            draft['state'] = 'CONFIRMED'
            if self.schedule_query_only:
                return self._fail(draft, 'Lịch chưa được tạo vì phiên này chỉ có quyền đọc lịch và Calendar write gate đang đóng.')
            payload = self._create_payload(draft)
            payload['operation'] = 'create'
            confirmation = await self._confirm_confirmation(
                draft.get('pending_id'), payload, context, adapter, request_context)
            if self._drafts.get(key) is not draft or draft.get('state') != 'CONFIRMED':
                return 'Lịch nháp đã thay đổi. Bạn hãy nói lại quyết định.'
            if not confirmation or not confirmation.get('confirmation_proof'):
                return self._fail(draft, 'Lịch chưa được tạo vì Backend không cấp confirmation proof hợp lệ.')
            args = {**payload, 'confirmed': True,
                    'confirmation_proof': confirmation['confirmation_proof']}
            draft['state'] = 'EXECUTING'
            trace_event('calendar.create.execute', 'START', context=request_context,
                        operation='event.create', status='confirmed')
            if request_context is not None:
                request_context.business_result = {'reference': draft, 'status': 'UNKNOWN', 'backend': None}
            draft['execution_status']='UNKNOWN'
            reply = await adapter.execute('event.create', args, context,
                operation_id=self._operation_id(), request_context=request_context)
            trace_event('calendar.create.execute', 'END', context=request_context,
                        operation='event.create', status=reply.status,
                        http_status=getattr(adapter, 'last_http_status', None))
            if (reply.status == 'CONFLICT' and draft.get('recurrence_rule')
                    and (reply.data or {}).get('blocker') == 'CALENDAR_CONFLICT_CHANGED'
                    and self._drafts.get(key) is draft):
                if request_context is not None:
                    request_context.business_result = None
                draft.pop('pending_id', None)
                return await self._advance_create_draft(draft, key, context, adapter, request_context)
            if reply.status != 'SUCCESS':
                return self._fail(draft, self._mutation_failure(reply.status))
            event_id = str((reply.data or {}).get('id') or '') if getattr(reply, 'backend_confirmed', False) else ''
            if not event_id:
                return self._fail(draft, 'Lịch chưa được tạo vì phản hồi Backend không có event ID hợp lệ.')
            series_end = (datetime.fromisoformat(draft['repeat_until']).replace(tzinfo=ZoneInfo(self.timezone))
                          + timedelta(days=1)).isoformat() if draft.get('recurrence_rule') else draft['ends_at']
            verification = await adapter.execute('schedule.query', SimpleNamespace(
                from_iso=draft['starts_at'], to_iso=series_end), context,
                operation_id=self._operation_id(), request_context=request_context)
            items = (verification.data or {}).get('items', []) if verification.status == 'SUCCESS' else []
            expected_start = datetime.fromisoformat(draft['starts_at']).astimezone(ZoneInfo(self.timezone))
            expected_end = datetime.fromisoformat(draft['ends_at']).astimezone(ZoneInfo(self.timezone))
            verified = False
            for item in items:
                try:
                    matches = (str(item.get('id')) == event_id
                               and str(item.get('title') or '') == str(draft.get('title') or '')
                               and self._event_time(item, 'starts_at') == expected_start
                               and self._event_time(item, 'ends_at') == expected_end)
                except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
                    # Incomplete or malformed readback cannot prove persistence.
                    continue
                if matches:
                    verified = True
                    break
            series_rows = []
            if draft.get('recurrence_rule'):
                originals = set()
                for item in items:
                    original = item.get('original_start_at')
                    if (str(item.get('id')) == event_id and item.get('recurrence_rule') == draft['recurrence_rule']
                            and item.get('title') == draft['title'] and original and original not in originals):
                        start = self._event_time(item, 'starts_at')
                        end = self._event_time(item, 'ends_at')
                        if start.time() == expected_start.time() and end - start == expected_end - expected_start:
                            series_rows.append(item)
                            originals.add(original)
                verified = len(series_rows) == draft.get('total_occurrences') and bool(series_rows)
            _trace('result', context, event_id=event_id, verified=verified, status=verification.status)
            trace_event('calendar.create.readback', 'END', context=request_context,
                        operation='event.create', status=verification.status,
                        db_verified=verified,
                        http_status=getattr(adapter, 'last_http_status', None))
            if not verified:
                return self._fail(draft, 'Lịch chưa được xác nhận lưu trong MySQL; hệ thống sẽ không báo thành công.')
            if request_context is not None:
                request_context.business_result.update(status='SUCCESS', backend=reply.data)
            draft['state'] = 'SUCCESS'
            draft['execution_status']='SUCCESS'
            _trace('transition', context, state='COMPLETED', reason='read_after_write_verified')
            if self._drafts.get(key) is draft:
                self._drafts.pop(key, None)
            if series_rows:
                proposal = await self.reminders.offer_series(
                    series_rows, context, adapter, request_context, draft['starts_at'], series_end,
                    draft.get('requested_reminder_offset'))
                return 'Đã lưu chuỗi lịch. ' + proposal
            if draft.get('requested_reminder_offset') is not None:
                proposal = await self.reminders.offer(
                    event_id, context, adapter, request_context, offset=draft['requested_reminder_offset'])
                return ('Đã lưu lịch. ' + proposal if proposal else
                        'Đã lưu lịch. Chưa chuẩn bị được nhắc nhở đã yêu cầu.')
            proposal = await self.reminders.offer(event_id, context, adapter, request_context)
            return f'Đã lưu lịch. {proposal}' if proposal else 'Đã lưu lịch.'
        if not draft and confirmation == ConfirmationKind.CONFIRM:
            return 'Hiện không có lịch nào đang chờ xác nhận.'
        revision = self._CREATE_REVISION.match(low)
        if draft and revision and draft.get('state') != 'COLLECTING_INFO':
            if draft.get('state') == 'FAILED':
                return draft.get('failure_message') or 'Yêu cầu trước đã thất bại; hãy tạo một yêu cầu lịch mới.'
            if draft.get('state') in ('CONFIRMED', 'EXECUTING'):
                return 'Yêu cầu lưu lịch đang được xử lý.'
            if draft.get('recurrence_rule'):
                revised = self._parse(transcript, partial=True)
                if not revised.get('invalid') and any(revised.get(field) for field in (
                        'date', 'repeat_frequency', 'repeat_until', 'repeat_weekdays', 'ends_at')):
                    candidate = dict(draft)
                    for field in ('date', 'starts_at', 'ends_at', 'repeat_frequency', 'repeat_until', 'repeat_weekdays'):
                        if revised.get(field):
                            candidate[field] = revised[field]
                    if bool(revised.get('starts_at')) != bool(revised.get('ends_at')):
                        return 'B\u1ea1n h\u00e3y n\u00f3i c\u1ea3 gi\u1edd b\u1eaft \u0111\u1ea7u v\u00e0 k\u1ebft th\u00fac m\u1edbi.'
                    candidate.pop('pending_id', None)
                    return await self._advance_create_draft(candidate, key, context, adapter, request_context)
            draft.pop('pending_id', None)
            draft['state'] = 'PREPARED'
            change = re.fullmatch(rf'\s*{self._CLOCK}(?:\s+di)?', low[revision.end():])
            clock = self._clock_value(*change.groups()) if change else None
            original_start = datetime.fromisoformat(draft['starts_at'])
            if clock is None and change and not change[3]:
                revision_hour, revision_minute = int(change[1]), int(change[2] or 0)
                if 1 <= revision_hour <= 12:
                    period = 'sang' if original_start.hour < 12 else 'chieu'
                    clock = self._clock_value(str(revision_hour), str(revision_minute), period)
            if clock is None:
                return 'Bạn muốn đổi lịch sang mấy giờ? Hãy nói rõ buổi hoặc dùng giờ 24 tiếng.'
            hour, minute = clock
            duration = datetime.fromisoformat(draft['ends_at']) - original_start
            start = original_start.replace(hour=hour, minute=minute)
            draft['starts_at'] = start.isoformat(); draft['ends_at'] = (start + duration).isoformat(); draft['confirmed'] = False; draft['conflict_checked'] = False; draft['state'] = 'PREPARED'
            conflict = await self._conflict(draft, context, adapter, request_context)
            if conflict is True:
                draft['allow_conflict'] = False
                draft['conflict_checked'] = True
                return await self._offer_free_slot(draft, context, adapter, request_context)
            if conflict is not False: return 'Chưa thể xác nhận lại vì không kiểm tra được xung đột.'
            draft['allow_conflict'] = False
            draft['conflict_checked'] = True
            if not self.schedule_query_only:
                if not await self._prepare_create(draft, context, adapter, request_context):
                    return self._fail(draft, 'Backend chưa chuẩn bị được xác nhận lịch sau khi đổi giờ.')
            draft['state'] = 'WAITING_CONFIRMATION'
            end = datetime.fromisoformat(draft['ends_at'])
            return f"Bạn muốn đổi lịch {draft['title']} sang {self._spoken_slot(start, end)}, đúng không?"
        intent = self._calendar_intent(transcript)
        _trace('intent', context, intent=intent)
        if draft and draft.get('state') == 'COLLECTING_INFO' and intent != 'create':
            if not low or re.match(r'^(?:khong|chua|dung|dong y|xac nhan|ok)\b', low) and not revision:
                return self._ask_missing(draft)
            answer = re.sub(r'^\s*(?:(?:hello|xin chào|alo)\b[\s,.!?:-]*)+', '', transcript, flags=re.I)
            title_prefix = re.match(r'\s*(?:tên lịch là|đặt tên là)\s+', answer, re.I)
            if not title_prefix and self._missing(draft)[0] == 'title':
                # "Là lịch đi ngủ" / "Tên là đi ngủ" answers the name question with the same name.
                title_prefix = re.match(r'\s*(?:tên là|là lịch|là)\s+', answer, re.I)
            named_only = None
            if title_prefix:
                answer = answer[title_prefix.end():]
                if self._missing(draft)[0] == 'title':
                    named_only = self._name_without_time(answer)
            elif self._missing(draft)[0] in ('starts_at', 'ends_at'):
                answer = self._spoken_clock(answer)
            elif self._missing(draft)[0] == 'date' and not draft.get('repeat_frequency'):
                answer = self._date_for_weekday(answer)
            changes = re.split(r'\b(?:đổi|chuyển|sửa)(?:\s+giờ)?(?:\s+sang|\s+thành)?\s*',
                               answer, maxsplit=1, flags=re.I) if revision else [answer]
            missing = self._missing(draft)
            field = missing[0]
            if len(changes) == 2:
                if not re.match(r'^\s*\d', changes[1]):
                    return 'Bạn muốn đổi sang khung giờ nào? Hãy nói rõ giờ bắt đầu và kết thúc.'
                update = self._parse('từ ' + changes[1], partial=True)
                if not update.get('starts_at') or not update.get('ends_at'):
                    return 'Bạn muốn đổi sang khung giờ nào? Hãy nói rõ giờ bắt đầu và kết thúc.'
                title = changes[0].rstrip(' ,.!?')
                title = re.sub(r'\s+(?:và|rồi|nhưng)$', '', title, flags=re.I).strip()
                update['title'] = title if title_prefix or field == 'title' else None
            elif named_only:
                update = {'title': named_only}
            elif field == 'starts_at' and re.match(r'^\s*\d', answer):
                update = self._parse('lúc ' + answer, partial=True)
            elif field == 'ends_at' and re.match(r'^\s*\d', answer):
                minutes = re.fullmatch(r'\s*(\d{1,3}) phút[\s.!]*', answer, re.I)
                if minutes and int(minutes[1]) and draft.get('starts_at'):
                    update = {'ends_at': (datetime.fromisoformat(draft['starts_at'])
                                          + timedelta(minutes=int(minutes[1]))).isoformat()}
                elif re.search(r'\b(?:tiếng|tieng)\b', answer, re.I) and draft.get('starts_at'):
                    start = datetime.fromisoformat(draft['starts_at'])
                    hours = int(re.match(r'\s*(\d+)', answer)[1])
                    if not 1 <= hours <= 24 * 365:
                        return self._ask_missing(draft)
                    update = {'ends_at': (start + timedelta(hours=hours)).isoformat()}
                else:
                    update = self._parse('đến ' + answer, partial=True)
            else:
                update = self._parse(
                    transcript if title_prefix else answer, partial=True,
                    operation='followup' if title_prefix or field == 'title' else 'create')
            if field == 'repeat_frequency' and update.get('repeat_frequency') and draft.get('source_text'):
                update = self._parse(draft['source_text'] + ' ' + answer, partial=True)
                if update.get('unclear_time') and not update.get('invalid'):
                    # Resolving recurrence does not resolve an ambiguous clock.
                    # Retain the independent recurrence fields and keep asking
                    # for the still-missing time period through the same draft.
                    update = {name: update[name] for name in (
                        'repeat_frequency', 'repeat_until', 'repeat_weekdays') if update.get(name)}
            if (field in ('starts_at', 'ends_at') and not revision
                    and not update.get('starts_at') and not update.get('ends_at')
                    and draft.get('source_text')):
                # A period-only answer qualifies the original quoted range;
                # neither assistant history nor model annotations supply clocks.
                clocks = [m for m in re.finditer(self._CLOCK, draft['source_text'], re.I)
                          if any(c.isalpha() or c == ':' for c in m.group())]
                supplement = answer.strip(' ,.!?')
                if len(clocks) == 2 and re.fullmatch(self._CLOCK, clocks[-1].group() + ' ' + supplement, re.I):
                    update = self._parse('từ ' + clocks[0].group() + ' đến ' +
                                         clocks[1].group() + ' ' + supplement, partial=True)
            if update.get('invalid') or update.get('unclear_time'):
                return self._ask_missing(draft)
            anchor = update.get('starts_at') or update.get('ends_at')
            today = self._local_now().date()
            if draft.get('date') and not update.get('date') and anchor and anchor[:10] == today.isoformat():
                # A time-only answer belongs to the draft's day; the parser
                # only anchors bare clocks to today.
                shift = datetime.fromisoformat(draft['date']).date() - today
                for name in ('starts_at', 'ends_at'):
                    if update.get(name):
                        update[name] = (datetime.fromisoformat(update[name]) + shift).isoformat()
            if field == 'title' and len(changes) == 1 and (
                    update.get('starts_at') or update.get('ends_at')) and not revision and update.get('title'):
                update.pop('starts_at', None)
                update.pop('ends_at', None)
                update.pop('date', None)
            candidate = dict(draft)
            if update.get('repeat_frequency'):
                candidate.pop('unresolved_fields', None)
            if field == 'repeat_until' and update.get('date') and not update.get('repeat_until'):
                update['repeat_until'] = update.pop('date')
            for name in ('title', 'date', 'starts_at', 'ends_at', 'repeat_frequency', 'repeat_until',
                         'repeat_weekdays', 'requested_reminder_offset'):
                if update.get(name) and (name != 'title' or title_prefix or field == 'title'):
                    candidate[name] = update[name]
            if update.get('date') and draft.get('starts_at') and not update.get('starts_at'):
                # The hour was said before its day and is still anchored to today: move it to the named day,
                # or the end (said later, on that day) would land days after the start.
                shift = (datetime.fromisoformat(update['date']).date()
                         - datetime.fromisoformat(draft['starts_at']).date())
                for name in ('starts_at', 'ends_at'):
                    if draft.get(name) and not update.get(name):
                        candidate[name] = (datetime.fromisoformat(draft[name]) + shift).isoformat()
            if candidate == draft:
                return self._ask_missing(draft)
            parsed = candidate
            _trace('collect', context, reason='follow_up', missing=self._missing(parsed))
        elif intent != 'create':
            if draft and re.match(r'^(?:khong|chua|dung|dong y|xac nhan|ok)\b', low):
                return 'Lịch nháp chưa được lưu. Bạn muốn xác nhận, đổi giờ hay hủy?'
            if re.match(r'^(?:ten lich la|dat ten la)\b', low):
                return 'Phiên này chưa có lịch nháp cần bổ sung tên.'
            return None
        else:
            self._drafts.pop(key, None)
            parsed = self._parse(transcript, partial=True)
            parsed.update(created=self._now(), operation='create', state='COLLECTING_INFO')
        _trace('parse', context, result=parsed)
        if parsed is None: return 'Bạn muốn tạo lịch vào lúc mấy giờ?'
        if parsed.get('negated'):
            return 'Tôi sẽ không tạo lịch từ yêu cầu này.'
        if parsed.get('unclear_time'):
            return 'Bạn muốn tạo lịch vào giờ nào? Hãy nói rõ buổi hoặc dùng giờ 24 tiếng.'
        if parsed.get('unclear_title'):
            return 'Tôi chưa nghe rõ tên lịch. Bạn hãy nói lại tên lịch cùng ngày và giờ.'
        if parsed.get('invalid'): return 'Thời gian kết thúc phải sau thời gian bắt đầu.'
        return await self._advance_create_draft(parsed, key, context, adapter, request_context)

    async def _advance_create_draft(self, parsed, key, context, adapter, request_context):
        if self._missing(parsed):
            self._drafts[key] = parsed
            return self._ask_missing(parsed)
        start = datetime.fromisoformat(parsed['starts_at'])
        end = datetime.fromisoformat(parsed['ends_at'])
        final_start = datetime.fromisoformat(parsed['date'] + parsed['starts_at'][10:])
        parsed['starts_at'] = final_start.isoformat()
        parsed['ends_at'] = (final_start.replace(hour=end.hour, minute=end.minute)
                             + timedelta(days=max(0, (end.date() - start.date()).days))).isoformat()
        if datetime.fromisoformat(parsed['ends_at']) <= datetime.fromisoformat(parsed['starts_at']):
            return 'Giờ kết thúc phải sau giờ bắt đầu. Bạn hãy nói lại khung giờ.'
        if parsed.get('repeat_frequency'):
            limit = datetime.fromisoformat(parsed['repeat_until']).replace(
                hour=23, minute=59, second=59, tzinfo=final_start.tzinfo)
            if limit < final_start:
                return 'Ngày kết thúc lặp phải cùng ngày hoặc sau ngày bắt đầu.'
            weekly = ';BYDAY=' + ','.join(parsed['repeat_weekdays']) if parsed['repeat_frequency'] == 'WEEKLY' else ''
            parsed['recurrence_rule'] = (
                f"FREQ={parsed['repeat_frequency']}{weekly};UNTIL="
                + limit.astimezone(ZoneInfo('UTC')).strftime('%Y%m%dT%H%M%SZ'))
        parsed['confirmed'] = False; parsed['conflict_checked'] = False; parsed['idempotency_key'] = 'voice-' + uuid4().hex
        parsed['allow_conflict'] = False
        parsed['state'] = 'PREPARED'
        self._drafts[key] = parsed
        _trace('draft', context, state='PREPARED', title=parsed.get('title'), starts_at=parsed.get('starts_at'), ends_at=parsed.get('ends_at'), timezone=parsed.get('timezone'))
        conflict = await self._conflict(self._drafts[key], context, adapter, request_context)
        if self._drafts.get(key) is not parsed:
            return 'Lịch nháp đã thay đổi. Bạn hãy nói lại yêu cầu hiện tại.'
        if conflict is True:
            return await self._offer_free_slot(parsed, context, adapter, request_context)
        if conflict != False:
            self._drafts.pop(key, None); return 'Chưa thể kiểm tra xung đột lịch lúc này.'
        self._drafts[key]['conflict_checked'] = True
        if not self.schedule_query_only:
            prepared = await self._prepare_create(parsed, context, adapter, request_context)
            if not prepared and self._drafts.get(key) is parsed:
                message = self._fail(parsed, 'Chưa tạo lịch: yêu cầu chưa được cấp quyền hoặc Backend chưa chuẩn bị được xác nhận. Bạn có thể đưa yêu cầu mới.')
                self._drafts.pop(key, None)
                return message
            if self._drafts.get(key) is not parsed:
                return 'Lịch nháp đã thay đổi. Bạn hãy nói lại yêu cầu hiện tại.'
            if not prepared:
                return self._fail(self._drafts[key], 'Lịch chưa được tạo vì Backend chưa chuẩn bị được yêu cầu xác nhận.')
        self._drafts[key]['state'] = 'WAITING_CONFIRMATION'
        start = datetime.fromisoformat(parsed['starts_at']).astimezone(ZoneInfo(self.timezone))
        end = datetime.fromisoformat(parsed['ends_at']).astimezone(ZoneInfo(self.timezone))
        if parsed.get('recurrence_rule'):
            weekdays = ', '.join(parsed.get('repeat_weekdays', ()))
            period = ('hằng ngày' if parsed['repeat_frequency'] == 'DAILY' else 'hằng tuần')
            if weekdays:
                weekday_names = dict(zip(('MO','TU','WE','TH','FR','SA','SU'), (2,3,4,5,6,7,8)))
                period += ' vào ' + ', '.join(f'thứ {weekday_names[day]}' for day in parsed['repeat_weekdays'])
            return (f"Lịch {parsed['title']} {period}, {self._spoken_slot(start, end)}, "
                    f"đến ngày {parsed['repeat_until']}, {parsed['total_occurrences']} buổi. Bạn xác nhận lưu chứ?")
        return self._create_confirmation(parsed['title'], start, end)


        """PA-15 read-only query consuming ParsedOperation + EntityBundle (0 Gemma calls, no regex intent routing)."""
        if operation is None:
            return None
        if not adapter.supports('task.unfinished_query'):
            return 'Phiên thiết bị chưa có quyền xem công việc chưa hoàn thành.'
        entities = operation.entities
        args = {'query': operation.source_text or transcript or 'incomplete', 'timezone': self.timezone}
        if entities.start is not None:
            args['start'] = entities.start
        if entities.end is not None:
            args['end'] = entities.end
        try:
            result = await adapter.execute(
                'task.unfinished_query', args, context,
                operation_id=self._operation_id(), request_context=request_context,
            )
        except (BackendError, HTTPError, TimeoutError):
            return 'Hiện không thể truy vấn danh sách công việc chưa hoàn thành.'
        if result.status == 'FORBIDDEN':
            return 'Bạn không có quyền xem danh sách công việc này.'
        if result.status == 'NOT_FOUND':
            return 'Không tìm thấy công việc chưa hoàn thành phù hợp.'
        if result.status != 'SUCCESS':
            return 'Hiện không thể truy vấn danh sách công việc chưa hoàn thành từ hệ thống.'
        items = list((result.data or {}).get('items') or [])
        plan_filter = entities.target_query
        if plan_filter:
            plan_filter_clean = re.sub(r'^(?:kế hoạch|ke hoach)\s+', '', plan_filter, flags=re.I).strip()
            folded_plan = self._fold(plan_filter_clean)
            items = [
                it for it in items
                if folded_plan in self._fold(str(it.get('plan_title') or ''))
                or folded_plan in self._fold(str(it.get('title') or ''))
            ]
        if entities.status == 'overdue':
            items = [it for it in items if it.get('deadline_state') == 'overdue']
        elif entities.status == 'in_progress':
            items = [it for it in items if it.get('status') == 'in_progress']
        if not items:
            if entities.status == 'overdue':
                return 'Hiện bạn không có công việc nào quá hạn chưa hoàn thành.'
            if entities.status == 'in_progress':
                return 'Hiện bạn không có công việc nào đang thực hiện.'
            if plan_filter:
                return f'Không tìm thấy công việc chưa hoàn thành nào thuộc "{plan_filter}".'
            return 'Bạn không có công việc nào chưa hoàn thành.'
        self.remember_recent_query(context, 'task', items, read_tool='task.unfinished_query')
        missed = (result.data or {}).get('missed_plans') or []
        warnings = [
            f"kế hoạch {item.get('plan_id')} có {int(item.get('consecutive_missed_sessions', 0))} buổi liên tiếp bị bỏ lỡ"
            for item in missed if isinstance(item, dict) and item.get('plan_id')
        ]
        missed_line = ' Cảnh báo: ' + '; '.join(warnings) + '.' if warnings else ''
        parts = []
        for idx, it in enumerate(items[:5], 1):
            tag = 'quá hạn' if it.get('deadline_state') == 'overdue' else (
                'đang thực hiện' if it.get('status') == 'in_progress' else 'chưa hoàn thành')
            parts.append(f"{idx}. {it['title']} ({tag})")
        extra = f' (và {len(items) - 5} công việc khác)' if len(items) > 5 else ''
        return f"Bạn còn {len(items)} công việc chưa hoàn thành: {'; '.join(parts)}{extra}.{missed_line}"


    async def query_progress(self, transcript, context, adapter, request_context, *, operation=None):
        if operation is None:
            return None
        target = operation.entities.target_query
        if target:
            target = re.sub(r'^(?:công việc|cong viec|kế hoạch|ke hoach)\s+', '', target, flags=re.I).strip()

        async def _load_plans():
            if not adapter.supports('plan.query'):
                return None, 'UNAVAILABLE'
            try:
                res = await adapter.execute('plan.query', SimpleNamespace(), context,
                                            operation_id=self._operation_id(), request_context=request_context)
            except (BackendError, HTTPError, TimeoutError):
                return None, 'UNAVAILABLE'
            if res.status != 'SUCCESS':
                return None, res.status
            items = [p for p in (res.data or {}).get('plans', []) if isinstance(p, dict) and p.get('title')]
            return items, 'SUCCESS'

        if target:
            relation = self._command(target)
            if relation in ('do', 'nay', 'vua roi') or re.fullmatch(self._LIST_ORDINAL, relation):
                _, item = self._recent_item(context, relation, 'task')
                if item is not None and adapter.supports('task.query'):
                    detail = await self._read_task_tool(TaskQueryArgs(task_id=item['id']), context, adapter, request_context)
                    if detail.status == 'FORBIDDEN':
                        return 'Bạn không có quyền xem tiến độ công việc này.'
                    if detail.status == 'SUCCESS' and len((detail.data or {}).get('items') or []) == 1:
                        return self._format_task_progress(detail.data['items'][0])
                _, p_item = self._recent_item(context, relation, 'plan')
                if p_item is not None:
                    return self._format_plan_progress(p_item)
                return 'Bạn muốn xem tiến độ của mục số mấy? Nếu danh sách đã hết hạn, hãy nêu lại tên.'

            task_status = 'UNAVAILABLE'
            if adapter.supports('task.query'):
                try:
                    selector = TaskQueryArgs(reference=target)
                except ValueError:
                    return 'Bạn hãy nêu lại tên công việc hoặc kế hoạch ngắn gọn hơn.'
                t_res = await self._read_task_tool(selector, context, adapter, request_context)
                task_status = t_res.status
                t_rows = (t_res.data or {}).get('items', [])
                if t_res.status == 'FORBIDDEN':
                    return 'Bạn không có quyền xem tiến độ công việc này.'
                if t_res.status == 'CONFLICT' and t_rows:
                    self.remember_recent_query(context, 'task', t_rows, read_tool='task.query')
                    labels = '; '.join(f"{i}. {self._task_details(r, brief=True)}" for i, r in enumerate(t_rows, 1))
                    return f'Nhiều công việc phù hợp. {labels}. Bạn muốn xem tiến độ của công việc số mấy?'
                if t_res.status == 'SUCCESS' and len(t_rows) == 1:
                    self.remember_recent_query(context, 'task', t_rows, read_tool='task.query')
                    return self._format_task_progress(t_rows[0])

            plans, plan_status = await _load_plans()
            if plan_status == 'FORBIDDEN':
                return 'Bạn không có quyền xem tiến độ kế hoạch này.'
            if plans:
                folded_target = self._fold(target)
                exact = [p for p in plans if self._fold(p['title']) == folded_target]
                matched = exact if exact else [p for p in plans if folded_target in self._fold(p['title'])]
                if len(matched) == 1:
                    self.remember_recent_query(context, 'plan', matched)
                    return self._format_plan_progress(matched[0])
                if len(matched) > 1:
                    self.remember_recent_query(context, 'plan', matched)
                    labels = '; '.join(f"{i}. {p['title']}" for i, p in enumerate(matched[:10], 1))
                    return f'Nhiều kế hoạch phù hợp. {labels}. Bạn muốn xem tiến độ của kế hoạch số mấy?'
            if task_status == 'NOT_FOUND' and plan_status == 'SUCCESS':
                return 'Không tìm thấy công việc hoặc kế hoạch phù hợp để xem tiến độ.'
            if task_status == 'UNAVAILABLE' and plan_status == 'UNAVAILABLE':
                return 'Hiện không thể truy vấn tiến độ từ hệ thống.'
            return 'Không tìm thấy công việc hoặc kế hoạch phù hợp để xem tiến độ.'

        plans, plan_status = await _load_plans()
        if plan_status == 'FORBIDDEN':
            return 'Bạn không có quyền xem tiến độ kế hoạch.'
        if plans:
            self.remember_recent_query(context, 'plan', plans)
            summaries = [self._format_plan_progress(p) for p in plans[:5]]
            return ' '.join(summaries)
        if adapter.supports('task.query'):
            t_res = await self._read_task_tool(TaskQueryArgs(), context, adapter, request_context)
            if t_res.status == 'FORBIDDEN':
                return 'Bạn không có quyền xem tiến độ công việc.'
            if t_res.status == 'SUCCESS':
                rows = [r for r in (t_res.data or {}).get('items', []) if r.get('status') != 'cancelled']
                if not rows:
                    if plan_status == 'UNAVAILABLE':
                        return 'Hiện không thể truy vấn tiến độ từ hệ thống.'
                    return 'Hiện chưa có công việc hoặc kế hoạch nào để tính tiến độ.'
                done = sum(1 for r in rows if r.get('status') == 'completed')
                total = len(rows)
                rem = total - done
                pct = round(done * 100 / total)
                return f'Tổng tiến độ công việc: đã hoàn thành {done}/{total} công việc, còn {rem} công việc ({pct}%).'
        if plan_status == 'UNAVAILABLE':
            return 'Hiện không thể truy vấn tiến độ từ hệ thống.'
        return 'Hiện chưa có công việc hoặc kế hoạch nào để tính tiến độ.'


    async def query_task_priority(self, transcript, context, adapter, request_context, *, operation=None):
        if operation is None:
            return None
        target = operation.entities.target_query
        if target:
            target = re.sub(r'^(?:công việc|cong viec)\s+', '', target, flags=re.I).strip()
        filter_level = None
        if operation.entities.priority is not None:
            filter_level = self._parse_priority(operation.entities.priority)
            if filter_level is None:
                return 'Mức ưu tiên không hợp lệ. Vui lòng chọn thấp (LOW), trung bình (MEDIUM), cao (HIGH) hoặc khẩn cấp (URGENT).'
        if not adapter.supports('task.query'):
            return 'Phiên thiết bị chưa có quyền xem công việc.'
        if target:
            try:
                selector = TaskQueryArgs(reference=target)
            except ValueError:
                return 'Bạn hãy nói lại tên công việc.'
            result = await self._read_task_tool(selector, context, adapter, request_context)
            rows = (result.data or {}).get('items', [])
            if result.status == 'CONFLICT' and rows:
                self.remember_recent_query(context, 'task', rows, read_tool='task.query')
                labels = '; '.join(f"{i}. {self._task_details(row, brief=True)}" for i, row in enumerate(rows, 1))
                return f'Nhiều công việc phù hợp. {labels}. Bạn muốn xem mức ưu tiên của công việc số mấy?'
            if result.status == 'NOT_FOUND':
                return 'Không tìm thấy công việc phù hợp. Bạn hãy kiểm tra lại tên công việc.'
            if result.status != 'SUCCESS' or len(rows) != 1:
                return 'Chưa xác minh được công việc. Bạn hãy nêu rõ tên.'
            row = rows[0]
            prio = str(row.get('priority') or '').upper()
            if prio not in self._PRIORITY_LABELS:
                return f"Công việc {row['title']} hiện chưa có thông tin mức ưu tiên."
            return f"Công việc {row['title']} có mức ưu tiên {self._PRIORITY_LABELS[prio]}."
        result = await self._read_task_tool(TaskQueryArgs(), context, adapter, request_context)
        if result.status != 'SUCCESS':
            return 'Chưa tải được danh sách công việc từ hệ thống.'
        rows = [r for r in (result.data or {}).get('items', []) if r.get('status') != 'cancelled']
        if filter_level:
            upper = filter_level.upper()
            matched = [r for r in rows if str(r.get('priority') or '').upper() == upper]
            if not matched:
                return f'Hiện không có công việc nào ở mức ưu tiên {self._PRIORITY_LABELS[upper]}.'
            self.remember_recent_query(context, 'task', matched, read_tool='task.query')
            names = '; '.join(f"{i}. {r['title']}" for i, r in enumerate(matched[:5], 1))
            return f'Các công việc mức ưu tiên {self._PRIORITY_LABELS[upper]}: {names}.'
        active = [r for r in rows if r.get('status') != 'completed']
        if not active:
            return 'Hiện không có công việc đang mở nào cần ưu tiên.'
        active.sort(key=lambda r: self._PRIORITY_ORDER.get(str(r.get('priority') or '').upper(), 9))
        self.remember_recent_query(context, 'task', active, read_tool='task.query')
        parts = [
            f"{i}. {r['title']} ({self._PRIORITY_LABELS.get(str(r.get('priority') or '').upper(), 'chưa rõ')})"
            for i, r in enumerate(active[:5], 1)
        ]
        return f"Các công việc theo mức ưu tiên: {'; '.join(parts)}."


    async def query_unfinished_tasks(self, transcript, context, adapter, request_context, *, operation=None):
        """PA-15 read-only query consuming ParsedOperation + EntityBundle (0 Gemma calls, no regex intent routing)."""
        if operation is None:
            return None
        if not adapter.supports('task.unfinished_query'):
            return 'Phiên thiết bị chưa có quyền xem công việc chưa hoàn thành.'
        entities = operation.entities
        args = {'query': operation.source_text or transcript or 'incomplete', 'timezone': self.timezone}
        if entities.start is not None:
            args['start'] = entities.start
        if entities.end is not None:
            args['end'] = entities.end
        try:
            result = await adapter.execute(
                'task.unfinished_query', args, context,
                operation_id=self._operation_id(), request_context=request_context,
            )
        except (BackendError, HTTPError, TimeoutError):
            return 'Hiện không thể truy vấn danh sách công việc chưa hoàn thành.'
        if result.status == 'FORBIDDEN':
            return 'Bạn không có quyền xem danh sách công việc này.'
        if result.status == 'NOT_FOUND':
            return 'Không tìm thấy công việc chưa hoàn thành phù hợp.'
        if result.status != 'SUCCESS':
            return 'Hiện không thể truy vấn danh sách công việc chưa hoàn thành từ hệ thống.'
        items = list((result.data or {}).get('items') or [])
        plan_filter = entities.target_query
        # "chưa làm" is the state being asked about, not the name of a plan.
        if plan_filter and re.fullmatch(
                r'(?:con )?(?:(?:chua|dang) (?:lam|xong|hoan thanh|hoan tat|thuc hien)(?: xong)?|lai|ton dong|do dang)',
                self._fold(plan_filter)):
            plan_filter = None
        if plan_filter:
            plan_filter_clean = re.sub(r'^(?:kế hoạch|ke hoach)\s+', '', plan_filter, flags=re.I).strip()
            folded_plan = self._fold(plan_filter_clean)
            if not adapter.supports('plan.query'):
                return 'Chưa xác minh được kế hoạch cần truy vấn.'
            from types import SimpleNamespace
            try:
                owned = await adapter.execute('plan.query',
                    SimpleNamespace(reference=None, include_sessions=True), context,
                    operation_id=self._operation_id(), request_context=request_context)
            except (BackendError, HTTPError, TimeoutError, PermissionError):
                return 'Chưa xác minh được kế hoạch cần truy vấn.'
            if owned.status != 'SUCCESS':
                return 'Chưa xác minh được kế hoạch cần truy vấn.'
            matches = [p for p in (owned.data or {}).get('plans', [])
                if str(p.get('user_id')) == str(context.user_id)
                and p.get('status') != 'cancelled'
                and self._fold(re.sub(r'^(?:kế hoạch|ke hoach)\s+', '',
                    p.get('title', ''), flags=re.I).strip()) == folded_plan]
            if len(matches) > 1:
                self.remember_recent_query(context, 'plan', matches)
                return 'Có nhiều kế hoạch cùng tên. Bạn muốn xem kế hoạch nào?'
            if matches:
                plan = matches[0]
                items = [{**s, 'plan_id':plan['id'], 'plan_title':plan['title']}
                    for s in plan.get('sessions', [])
                    if s.get('status') not in ('completed', 'cancelled')]
            else:
                items = [it for it in items if not it.get('plan_id')
                    and self._fold(str(it.get('title') or '')) == folded_plan]
        if entities.status == 'overdue':
            items = [it for it in items if it.get('deadline_state') == 'overdue']
        elif entities.status == 'in_progress':
            items = [it for it in items if it.get('status') == 'in_progress']
        if not items:
            if entities.status == 'overdue':
                return 'Hiện bạn không có công việc nào quá hạn chưa hoàn thành.'
            if entities.status == 'in_progress':
                return 'Hiện bạn không có công việc nào đang thực hiện.'
            if plan_filter:
                return f'Không tìm thấy công việc chưa hoàn thành nào thuộc "{plan_filter}".'
            return 'Bạn không có công việc nào chưa hoàn thành.'
        self.remember_recent_query(context, 'task', items, read_tool='task.unfinished_query')
        missed = (result.data or {}).get('missed_plans') or []
        if plan_filter:
            plan_ids = {str(item.get('plan_id')) for item in items if item.get('plan_id')}
            missed = [item for item in missed if str(item.get('plan_id')) in plan_ids]
        warnings = [
            f"kế hoạch {item.get('plan_id')} có {int(item.get('consecutive_missed_sessions', 0))} buổi liên tiếp bị bỏ lỡ"
            for item in missed if isinstance(item, dict) and item.get('plan_id')
        ]
        missed_line = ' Cảnh báo: ' + '; '.join(warnings) + '.' if warnings else ''
        parts = []
        for idx, it in enumerate(items[:5], 1):
            tag = 'đã xác nhận không hoàn thành' if it.get('daily_outcome')=='not_completed' else 'quá hạn' if it.get('deadline_state') == 'overdue' else (
                'đang thực hiện' if it.get('status') == 'in_progress' else 'chưa hoàn thành')
            parts.append(f"{idx}. {it['title']} ({tag})")
        extra = f' (và {len(items) - 5} công việc khác)' if len(items) > 5 else ''
        return f"Bạn còn {len(items)} công việc chưa hoàn thành: {'; '.join(parts)}{extra}.{missed_line}"


    @staticmethod
    def _format_task_progress(row):
        title = row.get('title') or 'Công việc'
        status = row.get('status') or 'chưa rõ'
        progress = row.get('effective_progress_percent')
        if progress is None:
            progress = row.get('progress_percent')
        agg = row.get('aggregated_progress_percent')
        active_sub = row.get('active_subtask_count')
        subtasks = row.get('subtasks') or []
        if agg is not None and (active_sub or subtasks):
            pct = max(0, min(100, round(float(agg))))
            sub_cnt = active_sub if active_sub is not None else len(subtasks)
            return f"Công việc {title} (trạng thái: {status}): tiến độ tổng hợp từ {sub_cnt} công việc con là {pct}%."
        if progress is None:
            return f"Công việc {title} (trạng thái: {status}): hệ thống chưa có dữ liệu phần trăm tiến độ."
        pct = max(0, min(100, int(progress)))
        return f"Công việc {title} (trạng thái: {status}): tiến độ {pct}%."

    @staticmethod

    def _format_plan_progress(plan):
        title = str(plan.get('title') or 'Kế hoạch')
        plan_label = title if title.casefold().startswith('kế hoạch ') else f'Kế hoạch {title}'
        status = str(plan.get('status') or 'active')
        if plan.get('total_sessions') is None or plan.get('completed_sessions') is None:
            return f"{plan_label} (trạng thái: {status}): chưa đủ dữ liệu để tính tiến độ."
        total = max(0, int(plan['total_sessions']))
        completed = min(total, max(0, int(plan['completed_sessions'])))
        remaining = max(0, int(plan.get('remaining_sessions', total - completed)))
        unit = 'buổi' if plan.get('has_sessions', True) else 'công việc'
        if total == 0:
            return f"{plan_label} (trạng thái: {status}): chưa có {unit} nào (0%)."
        raw_pct = plan.get('progress_percent')
        pct = max(0, min(100, int(raw_pct) if raw_pct is not None else round(completed * 100 / total)))
        return (f"{plan_label} (trạng thái: {status}): đã hoàn thành {completed}/{total} {unit}, "
                f"còn {remaining} {unit}, tiến độ {pct}%.")
