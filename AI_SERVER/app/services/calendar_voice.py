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
from app.personal_assistant.semantic_algorithms import (
    SimilarityWeights, normalized_levenshtein_similarity, hybrid_entity_similarity,
)
from app.personal_assistant.semantic_roles import (
    calendar_evidence_projection, calendar_named_title, extract_calendar_roles,
    grounded_calendar_title, normalize_utterance,
)
from app.personal_assistant.confirmation import (
    ConfirmationKind, classify_confirmation, confirmation_scope,
    has_explicit_question_or_conditional_form,
)
from app.personal_assistant.schema import CalendarDeleteProposal
from app.personal_assistant.research_telemetry import record_research_event, research_enabled
from app.personal_assistant.shadow_evaluation import ShadowEvaluationInput, evaluate_shadow
from app.models.llm import ConversationKey
from app.personal_assistant.understanding import UnderstandingError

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
    def __init__(self, ttl_seconds=300, now=None, clock=None, timezone='Asia/Ho_Chi_Minh',
                 *, schedule_query_only=False, delete_understanding=None):
        self.ttl = ttl_seconds
        self._drafts = {}
        self._now = now or time.monotonic
        self._clock = clock or (lambda: datetime.now(ZoneInfo(timezone)))
        self.timezone = timezone
        self.schedule_query_only = schedule_query_only
        self.delete_understanding = delete_understanding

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

    def _spoken_slot(self, start, end, *, include_day=True):
        def day(value):
            offset = (value.date() - self._local_now().date()).days
            return {0: 'hôm nay', 1: 'ngày mai', 2: 'ngày kia'}.get(
                offset, f'ngày {value.day} tháng {value.month}')

        prefix = f'{day(start)}, ' if include_day else ''
        end_day = f' {day(end)}' if end.date() != start.date() else ''
        return f'{prefix}từ {self._spoken_time(start)} đến {self._spoken_time(end)}{end_day}'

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
    def _calendar_intent(cls, transcript):
        """Separate lookup questions from explicit calendar mutations."""
        source = cls.routing_source(transcript)
        text = cls._fold(source)
        command = cls._command(source)
        question_utterance = has_explicit_question_or_conditional_form(source)
        if re.match(r'^(?:khong|dung|chua)\b', command):
            return None
        if re.match(r'^(?:hay |cho (?:toi|minh) |ban )?(?:cap nhat(?: lai)?|sua|doi(?: gio| ngay| ten)?|chuyen)\s+(?:lich|su kien)\b', command):
            return None if question_utterance else 'update'
        explicit_delete = bool(re.search(r'\b(?:xoa|huy|bo)\b.{0,100}\b(?:lich|su kien)\b|\b(?:lich|su kien)\b.{0,100}\b(?:xoa|huy|bo)\b', command))
        # A deletion verb with a temporal/activity target is only a candidate
        # intent; _begin_saved still performs authorized lookup and confirmation.
        activity_delete = bool(re.search(r'\b(?:xoa|huy|bo)\b.{0,100}\b(?:di|nua|thoi)\b', command))
        activity_delete = activity_delete and bool(re.search(r'\b(?:hom nay|ngay mai|ngay kia|sang|trua|chieu|toi)\b', command))
        if (explicit_delete or activity_delete) and command not in ('huy lich nhap', 'xoa lich nhap', 'bo lich nhap'):
            return None if question_utterance else 'delete'
        schedule_noun = bool(re.search(r'\b(lich|lich trinh|su kien)\b', text))
        query = schedule_noun and any((
            re.search(r'\b(cho (toi|minh) xem|xem|kiem tra|liet ke|tim)\b.{0,50}\b(lich|su kien)\b', text),
            re.search(r'\b(toi|minh)?\s*co\s+lich\b.{0,50}\b(gi|nao|khong)\b', text),
            re.search(r'\b(lich|lich trinh|su kien)\b.{0,50}\b(gi|nao|bao gio|luc nao)\b', text),
            re.search(r'\b(hom nay|mai|ngay mai|sang mai|trua mai|chieu mai|toi mai)\b.{0,40}\bco\s+lich\b', text),
        ))
        if query:
            return 'query'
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
            re.search(r'\b(hom nay|mai|ngay mai|ngay\s+\d{1,2}|luc\s+\d{1,2})\b.{0,70}\b(hoc|hop|tap|lam|di)\b', text),
        ))
        return 'create' if create and not question_utterance else None

    @classmethod
    def _command(cls, transcript):
        text = cls._fold(transcript).strip(' ,.!?:;')
        return re.sub(r'^(?:(?:hello|xin chao|alo)[\s,.!?:;]+)+', '', text)

    def _saved_range(self, text):
        today = self._local_now().replace(hour=0, minute=0, second=0, microsecond=0)
        match = re.search(r'\b(ngay \d{1,2}(?:/| thang )\d{1,2}(?:(?:/| nam )\d{4})?|hom nay|ngay mai|ngay kia|tuan (?:nay|sau|truoc)|thang (?:nay|sau|truoc)|\d+ ngay toi)\b', text)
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

    def _saved_clock(self, text):
        match = self._saved_clock_match(text)
        if not match:
            return None
        return self._clock_value(*match.groups())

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
        """Rank authorized candidates for clarification; never select a mutation target."""
        weights = SimilarityWeights(lexical=0.5, edit=0.5, context=0.0, temporal=0.0)
        ranked = []
        for row in rows:
            title = str(row.get('title') or '')
            edit_score = normalized_levenshtein_similarity(name, self._fold(title))
            hybrid_score = hybrid_entity_similarity(
                {'lexical': edit_score, 'edit': edit_score,
                 'context': None, 'temporal': None}, weights)
            ranked.append((hybrid_score or 0.0, edit_score, row))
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

    def _split_saved_update(self, transcript):
        """Keep accents until the old selector and the new fields are separated."""
        raw = unicodedata.normalize('NFC', transcript)
        normalized = self._command(raw)
        rename = bool(re.match(r'^(?:hay |cho (?:toi|minh) |ban )?doi ten (?:lich|su kien)\b',
                               normalized))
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
            if is_rename or re.match(r'^(?:(?:tu|luc)\s+)?(?:\d|ngay\b|hom\b|tuan\b|thang\b)',
                                    self._fold(suffix)):
                boundaries.append((marker, suffix, is_rename))
        if len(boundaries) > 1:
            return None
        if not boundaries:
            return raw, '', ''
        marker, suffix, is_rename = boundaries[0]
        old = raw[:marker.start()]
        if marker[0].strip().casefold() == 'sang' and ' '.join(raw.casefold().split()) == self._fold(raw) and (
                re.match(r'^(?:ngay|hom|tuan|thang)\b', self._fold(suffix))
                and not self._saved_range(self._command(old))[2]):
            return None
        return old, '' if is_rename else self._fold(suffix), suffix if is_rename else ''

    async def _begin_saved(self, transcript, operation, context, adapter, request_context, *, semantic_entities=None):
        key = self._key(context)
        self._drafts.pop(key, None)
        normalized = self._command(transcript)
        if operation == 'update':
            pa01_delete_diagnostic('UPDATE.parser_input', transcript=transcript, normalized=normalized,
                                   state='IDLE')
        split = self._split_saved_update(transcript) if operation == 'update' else (normalized, '', '')
        if split is None:
            return 'Tôi chưa phân biệt được lịch cũ và nội dung mới. Bạn hãy nói rõ tên, ngày cũ rồi nói phần muốn đổi.'
        old, change, new_title = split
        if semantic_entities is not None and semantic_entities.target_query:
            old = semantic_entities.target_query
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
            return 'Bạn muốn thao tác với lịch tên gì hoặc vào ngày nào?'
        name = self._fold(title or '')
        if re.search(r'\b(?:luc\s+\d|\d{1,2}(?::\d{2}|\s*(?:h|gio)\b))', remainder) and not clock:
            return 'Giờ của lịch cũ chưa rõ. Bạn hãy nói rõ buổi hoặc dùng giờ 24 tiếng.'
        if not name and not period and not clock:
            return 'Bạn muốn thao tác với lịch tên gì hoặc vào ngày nào?'
        return await self._resolve_saved_candidates(
            operation, name, start, end, clock, context, adapter, request_context,
            normalized=normalized, change=change, new_title=new_title,
            shift_start=bool(re.match(r'\s*(?:hãy\s+)?dời\s+', transcript, re.I)))

    async def _resolve_saved_candidates(self, operation, name, start, end, clock, context, adapter,
                                        request_context, *, normalized='', change='', new_title='', shift_start=False):
        """Filter authorized candidates before title matching or confirmation preparation."""
        key = self._key(context)
        args = SimpleNamespace(from_iso=start.isoformat() if start else None,
                               to_iso=end.isoformat() if end else None)
        reply = await self._saved_tool(adapter, 'event.query', args, context, request_context)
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
            exact_candidates = [row for row in candidates
                                if self._fold(str(row.get('title') or '')) == name]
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
                     'candidates': candidates[:5], 'change': change,
                     'new_title': new_title}
            self._drafts[key] = draft
            choices = '; '.join(
                f"{index}. {row.get('title', '')}, {self._event_time(row, 'starts_at'):%d/%m %H:%M}"
                for index, row in enumerate(draft['candidates'], 1))
            _trace('candidate_clarification', context,
                   request_id=getattr(context, 'correlation_id', None),
                   candidate_count=len(draft['candidates']),
                   reason='fuzzy_match_requires_user_selection')
            return f'Tên lịch chưa khớp chính xác. Bạn muốn chọn mục nào? {choices}'
        draft = {'created': self._now(), 'operation': operation,
                 'state': 'CLARIFYING_UPDATE_TITLE' if awaiting_title else 'SELECTING_EVENT',
                 'candidates': clarification_candidates if awaiting_title else
                               candidates[:5] if operation == 'delete' else candidates,
                 'change': change, 'new_title': new_title, 'shift_start': shift_start}
        self._drafts[key] = draft
        if awaiting_title:
            _trace('saved_title_clarification', context, phase='requested',
                   candidate_ids=[str(row.get('id')) for row in clarification_candidates])
            return 'Tên lịch chưa khớp. Bạn hãy nói lại đúng tên lịch đã lưu cần sửa.'
        return await self._advance_saved(draft, context, adapter, request_context)

    def _parse_delete_selector(self, text, semantic_entities=None):
        if semantic_entities is not None and semantic_entities.target_query:
            text = semantic_entities.target_query
        utterance = normalize_utterance(text)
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
            object_type='event' if 'OBJECT_TYPE' in by_role else 'activity' if kind else 'unspecified',
            object_type_evidence=kind, action_evidence=action, explicit_name=bool(named and title),
            explicit_name_evidence=utterance[slice(*named[2])].strip() if named and title else None,
            temporal_reference=selector.get('date_text') or selector.get('time_text'),
            reference=by_role.get('CONTEXT_REFERENCE'),
            evidence=list(dict.fromkeys(role.text for role in roles.roles))[:8],
            ambiguities=[{'field': 'target_selector', 'evidence': value}
                         for value in list(dict.fromkeys(issues))[:4]]))

    async def _begin_delete(self, proposal, context, adapter, request_context):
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
            return 'Bạn muốn xóa lịch nào? Hãy nêu tên hoặc thời gian.'

        start = end = None
        if date_text:
            start, end, _ = self._saved_range(self._fold(date_text))
            if start is None or end is None:
                return 'Ngày của lịch cần xóa chưa rõ. Bạn hãy nói lại ngày.'
        clock = self._saved_clock(self._fold(time_text)) if time_text else None
        if time_text and clock is None:
            return 'Giờ của lịch cần xóa chưa rõ. Bạn hãy nói lại giờ.'

        return await self._resolve_saved_candidates(
            'delete', name, start, end, clock, context, adapter, request_context)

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
        if operation == 'update':
            draft['state'] = 'COLLECTING_UPDATE'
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
                    first = self._clock_value(h1, m1, p1 or (p2 if int(h1) < 12 else None))
                    last = self._clock_value(h2, m2, p2)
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
            conflict = await self._saved_tool(adapter, 'event.check_conflict', payload, context, request_context)
            data = conflict.data or {}
            if conflict.status != 'SUCCESS' or not data.get('conflict_version'):
                return 'Chưa kiểm tra được lịch trùng. Lịch chưa thay đổi.'
            draft['has_conflict'] = data.get('has_conflict') is True
            payload['conflict_version'] = data['conflict_version']
            summary += f', thành lịch {title}, {self._spoken_slot(start, end)}'
        _trace('saved_target', context, operation=operation, event_id=event_id, old_slot=original,
               new_start=payload.get('starts_at'), new_end=payload.get('ends_at'),
               conflict=bool(draft.get('has_conflict')))
        if operation == 'update':
            pa01_delete_diagnostic('UPDATE.target',
                                   event_id=event_id, old_slot=original,
                                   new_start=payload.get('starts_at'), new_end=payload.get('ends_at'),
                                   conflict=bool(draft.get('has_conflict')))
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
            return self._fail(draft, 'Backend chưa chuẩn bị được xác nhận. Lịch chưa thay đổi.')
        draft.update(state='WAITING_CONFIRMATION', payload=payload, pending_id=prepare['pending_id'])
        if draft.get('has_conflict'):
            return summary + '. Khung giờ mới trùng lịch. Nếu vẫn muốn cập nhật, hãy nói “Xác nhận cập nhật dù trùng lịch”.'
        return summary + ', đúng không?'

    async def _continue_saved(self, draft, transcript, low, context, adapter, request_context, *,
                             semantic_confirmation=None, classified_confirmation=None,
                             resolved_confirmation_scope=None):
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
                return 'Tên lịch chưa khớp. Bạn hãy nói lại đúng tên lịch đã lưu cần sửa.'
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
            start, end, phrase = self._saved_range(low)
            clock = self._saved_clock(low.replace(phrase, '', 1) if phrase else low)
            index = re.fullmatch(r'(?:chon )?(?:lich )?so (\d+)', low)
            if index:
                if draft['selection'] == 'date':
                    return 'Bạn hãy chọn ngày trước.'
                number = int(index[1])
                selected = candidates[number-1:number] if 1 <= number <= min(len(candidates), 10) else []
            else:
                selected = candidates
                if start:
                    selected = [row for row in selected if start <= self._event_time(row, 'starts_at') < end]
                if clock:
                    selected = [row for row in selected
                                if self._event_time(row, 'starts_at').strftime('%H:%M') == f'{clock[0]:02d}:{clock[1]:02d}']
                if not start and not clock:
                    if not fuzzy:
                        return await self._advance_saved(draft, context, adapter, request_context)
                    names = {low, re.sub(r'^(?:chon(?: lich)?|lich)\s+', '', low)}
                    selected = [row for row in candidates if self._fold(str(row.get('title') or '')) in names]
                    if len(selected) != 1:
                        return choose_message
            _trace('saved_filter', context, before=len(candidates), after=len(selected))
            if not selected:
                return 'Không có lịch phù hợp trong các lựa chọn. Bạn hãy chọn lại.'
            draft['candidates'] = selected
            return await self._advance_saved(draft, context, adapter, request_context)
        if state == 'COLLECTING_UPDATE':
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
        override = operation == 'update' and low == 'xac nhan cap nhat du trung lich'
        if not confirmed and not override:
            return 'Chưa thay đổi lịch. Hãy xác nhận đúng thao tác đang chờ hoặc nói “Hủy lịch nháp”.'
        if draft.get('has_conflict') and not override:
            return 'Giờ mới trùng lịch. Nếu vẫn muốn cập nhật, hãy nói “Xác nhận cập nhật dù trùng lịch”.'
        draft['state'] = 'EXECUTING'
        payload = draft['payload']
        proof = await self._confirm_confirmation(draft['pending_id'], payload, context, adapter, request_context)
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
        self._drafts.pop(self._key(context), None)
        return result

    async def query(self, transcript, context, adapter, request_context, *, semantic_entities=None):
        _trace('workflow', context, path='query', transcript=transcript)
        original = normalize_utterance(transcript)
        named = calendar_named_title(original)
        temporal_source = calendar_evidence_projection(original, (named[2],)) if named else original
        folded = self._fold(temporal_source)
        # Date tokens are matched on accent-folded UTF-8 text below; this also
        # covers STT output when the legacy source literals are mojibake.
        transcript = folded
        period = re.search(r'\b(hom nay|ngay mai|tuan nay)\b', transcript, re.I)
        explicit = re.search(
            r'\bngày\s+(\d{1,2})(?:\s+tháng\s+|/)(\d{1,2})(?:(?:\s+năm\s+|/)(\d{4}))?\b',
            transcript, re.I)
        asks_plan = bool(re.search(r'\b(kế hoạch|bao nhiêu buổi|còn bao nhiêu buổi)\b', transcript, re.I))
        if semantic_entities is None and asks_plan and re.search(r'\b(tiến độ|hoàn thành|còn|báo cáo)\b', transcript, re.I):
            if not context.delegation_token:
                return 'Phiên xác thực kế hoạch chưa sẵn sàng.'
            result = await adapter.execute('plan.query', SimpleNamespace(), context,
                operation_id=self._operation_id(), request_context=request_context)
            if result.status != 'SUCCESS': return 'Hiện không thể truy vấn tiến độ kế hoạch của bạn.'
            plans = (result.data or {}).get('plans', [])
            plan = next((p for p in plans if 'tiếng anh' in str(p.get('title','')).casefold()), None)
            if not plan: return 'Bạn chưa có kế hoạch học tiếng Anh.'
            title=str(plan.get('title') or 'Học tiếng Anh'); total=int(plan.get('total_sessions',0))
            completed=int(plan.get('completed_sessions',0)); remaining=int(plan.get('remaining_sessions',0))
            progress=int(plan.get('progress_percent',0))
            plan_label = title if title.casefold().startswith('kế hoạch ') else 'Kế hoạch ' + title
            if re.search(r'đã hoàn thành bao nhiêu buổi', transcript, re.I):
                return f"Bạn đã hoàn thành {completed} trên {total} buổi của {plan_label}."
            if re.search(r'còn bao nhiêu buổi', transcript, re.I):
                return f"Bạn còn {remaining} trên {total} buổi chưa hoàn thành trong {plan_label}."
            return (f"{plan_label}: {completed}/{total} buổi đã hoàn thành, "
                    f"còn {remaining} buổi, tiến độ {progress}%.")
        asks_report = bool(re.search(r'\b(báo cáo|tổng kết|đã hoàn thành bao nhiêu)\b', transcript, re.I))
        asks_week_incomplete = bool(re.search(r'chưa hoàn thành.*tuần này', transcript, re.I))
        if semantic_entities is None and (asks_report or asks_week_incomplete):
            if not context.delegation_token:
                return 'Phiên xác thực báo cáo chưa sẵn sàng.'
            start = self._local_now().replace(hour=0, minute=0, second=0, microsecond=0)
            label = 'hôm nay'
            if re.search(r'\btuần này\b', transcript, re.I):
                start -= timedelta(days=start.weekday()); end = start + timedelta(days=7); label = 'tuần này'
            elif re.search(r'\btháng này\b', transcript, re.I):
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
                return 'Các công việc chưa hoàn thành trong tuần này: ' + ', '.join(
                    str(item.get('title') or 'không tên') for item in pending) + '.'
            if re.search(r'đã hoàn thành bao nhiêu', transcript, re.I):
                return f"Bạn đã hoàn thành {data.get('completed_tasks', 0)} công việc trong {label}."
            return (f"Báo cáo {label}: {data.get('total_tasks', 0)} công việc, "
                    f"{data.get('completed_tasks', 0)} đã hoàn thành, "
                    f"{data.get('incomplete_tasks', 0)} chưa hoàn thành, "
                    f"tiến độ {data.get('completion_percent', 0)}%.")
        asks_tasks = bool(re.search(r'\b(công việc|việc nào|những gì cần làm)\b', transcript, re.I))
        asks_overdue = bool(re.search(r'\bquá hạn\b', transcript, re.I))
        asks_incomplete = bool(re.search(r'\b(chưa hoàn thành|còn công việc)\b', transcript, re.I))
        combined = bool(re.search(r'\bnhững gì cần làm\b', transcript, re.I))
        if semantic_entities is None and (asks_tasks or asks_overdue or asks_incomplete):
            if not context.delegation_token:
                return 'Phiên xác thực công việc chưa sẵn sàng.'
            start = self._local_now().replace(hour=0, minute=0, second=0, microsecond=0)
            if period and period.group().casefold() == 'ngay mai':
                start += timedelta(days=1)
            end = start + timedelta(days=1)
            mode = 'overdue' if asks_overdue else 'incomplete' if asks_incomplete else 'date'
            arguments = SimpleNamespace(mode=mode,
                from_iso=None if mode != 'date' else start.isoformat(),
                to_iso=None if mode != 'date' else end.isoformat())
            result = await adapter.execute('assistant.query', arguments, context,
                operation_id=self._operation_id(), request_context=request_context)
            if result.status != 'SUCCESS':
                return 'Hiện không thể truy vấn lịch trình và công việc của bạn.'
            data = result.data or {}; tasks = data.get('tasks', []); events = data.get('events', [])
            if not tasks and (not combined or not events):
                if asks_overdue: return 'Bạn không có công việc quá hạn.'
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
            for item in tasks:
                due = item.get('due_at'); suffix = ''
                try:
                    when = datetime.fromisoformat(str(due).replace('Z', '+00:00')).astimezone(zone)
                    suffix = f", hạn {when.strftime('%d/%m/%Y %H:%M')}"
                except (TypeError, ValueError): pass
                parts.append(f"Công việc {item.get('title') or 'không tên'}{suffix}")
            return '. '.join(parts) + '.'
        if semantic_entities is None and self._calendar_intent(original) != 'query':
            return None
        # A clear lookup supersedes an unfinished create only for this exact
        # authenticated user/device/session. Saved Backend events are untouched.
        if semantic_entities is None:
            self._drafts.pop(self._key(context), None)
        if not context.delegation_token:
            return 'Phiên xác thực lịch chưa sẵn sàng.'
        start = self._local_now().replace(hour=0, minute=0, second=0, microsecond=0)
        match = period.group().casefold() if period else 'ngay cu the'
        day_part = None
        if re.search(r'\bngay kia\b', folded):
            match = 'ngay kia'
        elif re.search(r'\bchieu\s+(?:ngay\s+)?mai\b', folded):
            match, day_part = 'ngay mai', 'afternoon'
        elif re.search(r'\bsang\s+(?:ngay\s+)?mai\b', folded):
            match, day_part = 'ngay mai', 'morning'
        elif re.search(r'\btrua\s+(?:ngay\s+)?mai\b', folded):
            match, day_part = 'ngay mai', 'noon'
        elif re.search(r'\btoi\s+(?:ngay\s+)?mai\b', folded):
            match, day_part = 'ngay mai', 'evening'
        elif not period and re.search(r'\b(?:ngay\s+)?mai\b', folded):
            match = 'ngay mai'
        if explicit:
            year = int(explicit.group(3) or start.year)
            try:
                start = start.replace(year=year, month=int(explicit.group(2)), day=int(explicit.group(1)))
            except ValueError:
                return 'Ngày bạn hỏi không hợp lệ.'
        else:
            if match == 'ngay mai':
                start += timedelta(days=1)
            if match == 'ngay kia':
                start += timedelta(days=2)
            if match == 'tuan nay':
                start -= timedelta(days=start.weekday())
        end = start + timedelta(days=7 if match == 'tuan nay' else 1)
        if day_part == 'morning':
            start, end = start.replace(hour=6), start.replace(hour=12)
        elif day_part == 'noon':
            start, end = start.replace(hour=11), start.replace(hour=14)
        elif day_part == 'afternoon':
            start, end = start.replace(hour=12), start.replace(hour=18)
        elif day_part == 'evening':
            start, end = start.replace(hour=18), end
        day_part_phrase = re.search(r'\b(?:sang|trua|chieu|toi)\s+(?:ngay\s+)?mai\b',
                                    folded) if day_part else None
        query_period = (day_part_phrase[0] if day_part_phrase else explicit[0] if explicit
                        else period[0] if period else match if match != 'ngay cu the' else '')
        temporal = self._calendar_temporal_spans(temporal_source, query_period)
        representation = extract_calendar_roles(original, 'query', temporal, named)
        title_filter = grounded_calendar_title(representation, original)
        if any(role.role in ('AMBIGUITY', 'CONTEXT_REFERENCE', 'NEGATION') for role in representation.roles):
            return 'Bạn muốn xem lịch tên gì?'
        if semantic_entities is not None:
            title_filter = semantic_entities.title or title_filter
            begins, ends = semantic_entities.start, semantic_entities.end
            if begins and begins.date:
                day = datetime.fromisoformat(begins.date).date()
                shift = day - start.date()
                start += shift
                end += shift
                if begins.time:
                    hour, minute = map(int, begins.time.split(':'))
                    start = start.replace(hour=hour, minute=minute)
                label_date = True
            else:
                label_date = False
            if ends and (ends.date or ends.time):
                end = datetime.fromisoformat(f'{ends.date or start.date()}T{ends.time or "00:00"}').replace(
                    tzinfo=ZoneInfo(self.timezone))
                if not ends.time:
                    end += timedelta(days=1)
            if end <= start:
                return 'Khoảng giờ cần xem chưa hợp lệ.'
        reply = await adapter.execute('schedule.query',
            SimpleNamespace(from_iso=start.isoformat(), to_iso=end.isoformat()), context,
            operation_id=self._operation_id(), request_context=request_context)
        if reply.status != 'SUCCESS':
            return 'Hiện không thể truy vấn lịch của bạn.'
        items = reply.data.get('items', [])
        if title_filter:
            items = [item for item in items if self._fold(item.get('title') or '') == self._fold(title_filter)]
        label = {'hom nay': 'Hôm nay', 'ngay mai': 'Ngày mai', 'ngay kia': 'Ngày kia',
                 'tuan nay': 'Tuần này'}.get(match)
        if explicit or (semantic_entities is not None and label_date):
            label = f'Ngày {start.day} tháng {start.month}'
        if day_part:
            label = {'morning': 'Sáng mai', 'noon': 'Trưa mai',
                     'afternoon': 'Chiều mai', 'evening': 'Tối mai'}[day_part]
        if not items and title_filter:
            return f'Không tìm thấy lịch {title_filter} trong khoảng thời gian bạn hỏi.'
        if not items:
            return f'{label} bạn chưa có lịch.' if label else 'Bạn chưa có lịch hôm nay.'
        zone = ZoneInfo(self.timezone)
        rendered = []
        for item in items[:10]:
            title = str(item.get('title') or 'Lịch')
            try:
                begins = datetime.fromisoformat(str(item['starts_at']).replace('Z', '+00:00')).astimezone(zone)
                ends = datetime.fromisoformat(str(item['ends_at']).replace('Z', '+00:00')).astimezone(zone)
                rendered.append(f'{title}, {self._spoken_slot(begins, ends, include_day=begins.date() != start.date() or match == "tuan nay")}')
            except (KeyError, TypeError, ValueError):
                rendered.append(title)
        return f'{label or "Hôm nay"} bạn có lịch ' + '; '.join(rendered) + '.'

    def _key(self, context): return (context.user_id, context.device_id or 'web', context.session_id)
    def pending_confirmation_context(self, context):
        """Return minimal app-owned metadata for semantic confirmation of one draft."""
        self.cleanup()
        draft = self._drafts.get(self._key(context))
        if not draft or draft.get('state') != 'WAITING_CONFIRMATION':
            return None
        operation = draft.get('operation')
        if operation not in {'create', 'update', 'delete'}:
            return None
        fingerprint = json.dumps(
            {name: draft.get(name) for name in (
                'operation', 'state', 'pending_id', 'created', 'title', 'date',
                'starts_at', 'ends_at', 'timezone',
            )}, ensure_ascii=False, sort_keys=True, default=str)
        return {
            'domain': 'calendar',
            'operation': f'calendar.{operation}',
            'status': 'AWAITING_CONFIRMATION',
            'revision': sha256(fingerprint.encode('utf-8')).hexdigest(),
        }

    def has_pending_confirmation(self, context):
        """Expose only whether this authenticated session has a confirmable calendar draft."""
        return self.pending_confirmation_context(context) is not None

    def retire_pending(self, context):
        """Retire an unexecuted draft during a validated topic switch."""
        self._drafts.pop(self._key(context), None)

    def cleanup(self):
        now = self._now()
        for key, value in list(self._drafts.items()):
            if now - value['created'] > self.ttl: self._drafts.pop(key, None)
    def disconnect(self, context): self._drafts.pop(self._key(context), None)

    async def mutate_saved(self, operation, event_id, arguments, context, adapter, request_context, confirmation_proof):
        """Execute an already-confirmed saved-event mutation through Backend only."""
        if operation not in ('event.update', 'event.delete') or not confirmation_proof:
            return 'Chưa thể lưu lịch vì thiếu confirmation proof hợp lệ.'
        payload = dict(arguments); payload.update(event_id=event_id, confirmed=True,
                                                   confirmation_proof=confirmation_proof)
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
            return 'Lịch hoặc tình trạng trùng đã thay đổi. Hãy yêu cầu lại để kiểm tra và xác nhận lại.'
        if result.status != 'SUCCESS':
            return 'Backend chưa xác nhận thay đổi lịch. Hãy kiểm tra lịch trước khi thử lại.'
        if not result.backend_confirmed or str((result.data or {}).get('id')) != event_id:
            return 'Chưa xác minh được kết quả ghi lịch. Hệ thống sẽ không tự gửi lại thao tác.'
        if operation == 'event.update':
            lookup = SimpleNamespace(from_iso=payload['starts_at'], to_iso=payload['ends_at'])
            read = await self._read_after_write(adapter, lookup, context, request_context)
            row = next((item for item in (read.data or {}).get('items', [])
                        if str(item.get('id')) == event_id), None)
            verified = False
            if read.status == 'SUCCESS' and row:
                try:
                    verified = (row.get('title') == payload['title'] and row.get('timezone') == payload['timezone']
                                and all(self._event_time(row, field) == datetime.fromisoformat(payload[field])
                                        for field in ('starts_at', 'ends_at')))
                except (KeyError, ValueError, TypeError):
                    pass
        else:
            read = await self._read_after_write(adapter, SimpleNamespace(event_id=event_id),
                                                context, request_context)
            target = (read.data or {}).get('target') or {}
            verified = (read.status == 'SUCCESS' and str(target.get('id')) == event_id
                        and bool(target.get('deleted_at')) and (read.data or {}).get('items') == [])
        _trace('saved_verification', context, operation=operation, event_id=event_id, verified=verified)
        if operation == 'event.update':
            pa01_delete_diagnostic('UPDATE.read_after_write',
                                   event_id=event_id, status=getattr(read, 'status', None), verified=verified,
                                   query_from=lookup.from_iso, query_to=lookup.to_iso)
        if not verified:
            return 'Backend đã phản hồi thao tác ghi, nhưng chưa xác minh được kết quả. Hệ thống sẽ không tự gửi lại.'
        return 'Đã cập nhật lịch.' if operation == 'event.update' else 'Đã xóa lịch.'
    _CLOCK = r'(\d{1,2})(?::(\d{2}))?\s*(?:giờ|gio|h)?\s*(sáng|sang|trưa|trua|chiều|chieu|tối|toi|đêm|dem)?\b'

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
    def _clock_value(cls, hour, minute, part):
        hour, minute = int(hour), int(minute or 0)
        part = cls._fold(part or '')
        if hour > 23 or minute > 59 or (part and not 1 <= hour <= 12):
            return None
        if not part and 1 <= hour <= 12:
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

    def _parse(self, text, *, partial=False, operation='create'):
        utterance = normalize_utterance(text)
        named = calendar_named_title(utterance, separate_temporal_tail=operation == 'create')
        text = calendar_evidence_projection(utterance, (named[2],)) if named else utterance
        pa01_delete_diagnostic('CREATE.parse_input', operation=operation, partial=partial,
                               text=utterance, temporal_projection=text, naming_spans=named)

        def parsed(value, reason):
            pa01_delete_diagnostic('CREATE.parse_result', operation=operation, reason_code=reason,
                                   fields=value)
            return value

        day_pattern = (r'\b(?:(?:vào|vao)\s+)?(?:ngày|ngay)\s+(\d{1,2})(?:\s+(?:tháng|thang)\s+|/)'
                       r'(\d{1,2})(?:(?:\s+(?:năm|nam)\s+|/)(\d{4}))?\b')
        explicit = re.search(day_pattern, text, re.I)
        relative = re.search(
            r'\b(?:(?:vào|vao)\s+(?:(?:sáng|sang|trưa|trua|chiều|chieu|tối|toi)\s+)?'
            r'|^\s*(?:sáng|sang|trưa|trua|chiều|chieu|tối|toi)\s+)?'
            r'(?:hôm nay|hom nay|ngày kia|ngay kia|(?:(?:ngày|ngay)\s+)?mai)\b',
            text, re.I)
        base = self._local_now()
        if explicit:
            try:
                base = base.replace(year=int(explicit[3] or base.year),
                                    month=int(explicit[2]), day=int(explicit[1]))
            except ValueError:
                return parsed({'invalid': True}, 'invalid_date')
        else:
            base += timedelta(days=self._relative_day_offset(text))
        has_date = explicit or relative

        interval = re.search(
            rf'\b(?:(?:từ|tu|lúc|luc|vào|vao)\s+)?{self._CLOCK}\s+(?:đến|den|tới|toi)\s+{self._CLOCK}',
            text, re.I)
        duration = re.search(r'\b(?:trong\s+)?(\d+)\s*(?:tiếng|tieng)\b', text, re.I)
        if interval:
            h1, m1, p1, h2, m2, p2 = interval.groups()
            if not p1 and 1 <= int(h1) < 12:
                p1 = p2
            start_clock = self._clock_value(h1, m1, p1)
            end_clock = self._clock_value(h2, m2, p2)
            if not partial and (start_clock is None or end_clock is None):
                return parsed({'unclear_time': True}, 'unclear_time')
        else:
            interval = re.search(rf'\b(?:lúc|luc|từ|tu|vào|vao)\s+{self._CLOCK}', text, re.I)
            end_only = None if interval else re.search(
                rf'\b(?:kết thúc(?: lúc)?|ket thuc(?: luc)?|đến|den|tới|toi)\s+{self._CLOCK}', text, re.I)
            if not interval and not end_only and not partial:
                return parsed(None, 'clock_not_found')
            start_clock = self._clock_value(*interval.groups()) if interval else None
            end_clock = self._clock_value(*end_only.groups()) if end_only else None
            interval = interval or end_only

        start = base.replace(hour=start_clock[0], minute=start_clock[1], second=0, microsecond=0) if start_clock else None
        end = base.replace(hour=end_clock[0], minute=end_clock[1], second=0, microsecond=0) if end_clock else None
        if duration and not end_clock:
            hours = int(duration[1])
            if not 1 <= hours <= 24 * 365:
                return parsed({'invalid': True}, 'invalid_duration')
            end = start + timedelta(hours=hours) if start else None
        if start is not None and end is not None and end <= start:
            return parsed({'invalid': True}, 'invalid_interval')

        temporal = tuple(match.span() for match in (explicit, relative, interval, duration) if match)
        representation = extract_calendar_roles(utterance, operation, temporal, named)
        title = grounded_calendar_title(representation, utterance)
        blockers = [role.role for role in representation.roles
                    if role.role in ('NEGATION', 'CONTEXT_REFERENCE', 'AMBIGUITY')]
        pa01_delete_diagnostic('CREATE.title_grounding', representation=representation, title=title,
                               reason_code=('title_grounded' if title else
                                            'title_role_blocked' if blockers else 'title_not_grounded'),
                               blockers=blockers)
        result = {'title': title, 'starts_at': start.isoformat() if start else None,
                  'ends_at': end.isoformat() if end else None, 'timezone': self.timezone}
        if any(role.role == 'NEGATION' for role in representation.roles):
            result['negated'] = True
        if partial:
            result['date'] = base.date().isoformat() if has_date else None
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
        return bool(result.data.get('has_conflict')) if isinstance(result.data, dict) else 'INVALID'

    @staticmethod
    def _create_payload(draft):
        return {key: draft[key] for key in ('title', 'starts_at', 'ends_at', 'timezone',
                                             'idempotency_key')}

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
        return [field for field in ('title', 'date', 'starts_at', 'ends_at') if not draft.get(field)]

    def _ask_missing(self, draft):
        prompts = {
            'title': 'Bạn muốn đặt tên lịch là gì?',
            'date': 'Bạn muốn tạo lịch vào ngày nào?',
            'starts_at': 'Lịch bắt đầu lúc mấy giờ? Hãy nói rõ buổi.',
            'ends_at': 'Lịch kết thúc lúc mấy giờ? Bạn cũng có thể nói thời lượng.',
        }
        return prompts[self._missing(draft)[0]]

    async def handle(self, transcript, context, adapter, request_context, *,
                     semantic_confirmation=None, classified_confirmation=None,
                     resolved_confirmation_scope=None):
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
                                      resolved_confirmation_scope=resolved_confirmation_scope)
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

    async def handle_semantic(self, analysis, context, adapter, request_context):
        """Dispatch the validated action and reuse the authorized Calendar workflow."""
        if analysis.scope != 'pa' or len(analysis.operations) != 1:
            return 'Bạn vui lòng nêu một yêu cầu lịch rõ ràng.'
        op = analysis.operations[0]
        if op.feature != 'PA-01' or op.state == 'unsupported':
            return 'Yêu cầu lịch này chưa được hỗ trợ.'
        if op.action == 'query':
            return await self.query(op.source_text, context, adapter, request_context,
                                    semantic_entities=op.entities)
        if op.action == 'create':
            return await self.handle_semantic_create(analysis, context, adapter, request_context)
        if op.action == 'update':
            return await self._begin_saved(op.source_text, 'update', context, adapter, request_context,
                                           semantic_entities=op.entities)
        if op.action == 'delete':
            self._drafts.pop(self._key(context), None)
            proposal = self._parse_delete_selector(op.source_text, semantic_entities=op.entities)
            return await self._begin_delete(proposal, context, adapter, request_context)
        return 'Yêu cầu lịch chưa sẵn sàng để thực hiện.'

    async def handle_semantic_selection(self, transcript, context, adapter, request_context):
        """Accept a selector only against an existing, authorized calendar choice set."""
        self.cleanup()
        draft = self._drafts.get(self._key(context))
        if not draft or draft.get('state') not in {'SELECTING_EVENT', 'CLARIFYING_UPDATE_TITLE'}:
            return None
        low = self._command(transcript)
        title = re.sub(r'^(?:ten lich (?:cu )?la|lich (?:cu )?la|chon(?: lich)?|lich)\s+', '', low)
        exact_titles = [row for row in draft['candidates']
                        if title and self._fold(row.get('title') or '') == title]
        if exact_titles:
            draft.update(state='SELECTING_EVENT', candidates=exact_titles)
            return await self._advance_saved(draft, context, adapter, request_context)
        if draft['state'] == 'CLARIFYING_UPDATE_TITLE':
            return None
        position = re.fullmatch(r'(?:chon )?(?:lich )?so \d+', low)
        _, _, date_phrase = self._saved_range(low)
        clock_phrase = re.fullmatch(rf'(?:luc )?{self._CLOCK}', low)
        if not (position or (date_phrase and date_phrase == low) or clock_phrase):
            return None
        return await self._continue_saved(
            draft, transcript, low, context, adapter, request_context,
            classified_confirmation=ConfirmationKind.OTHER, resolved_confirmation_scope='calendar')

    async def handle_semantic_create(self, analysis, context, adapter, request_context, *,
                                     confirmation=ConfirmationKind.OTHER):
        """Project a guarded CREATE into the existing confirmation/write workflow."""
        if len(analysis.operations) != 1:
            raise ValueError('Calendar requires one operation')
        op = analysis.operations[0]
        if op.feature != 'PA-01' or op.action != 'create' or op.state == 'unsupported':
            raise ValueError('Unsupported calendar semantic operation')
        entities = op.entities
        def timestamp(value, fallback_date=None):
            if value is None or not (value.date or fallback_date) or not value.time:
                return None
            return datetime.fromisoformat(f'{value.date or fallback_date}T{value.time}').replace(
                tzinfo=ZoneInfo(self.timezone)).isoformat()
        date = entities.start.date if entities.start else None
        parsed = {'title': entities.title, 'date': date,
                  'starts_at': timestamp(entities.start), 'ends_at': timestamp(entities.end, date),
                  'timezone': self.timezone}
        if parsed['starts_at'] and not parsed['ends_at'] and entities.duration_minutes:
            parsed['ends_at'] = (datetime.fromisoformat(parsed['starts_at']) +
                                timedelta(minutes=entities.duration_minutes)).isoformat()
        return await self._handle('', context, adapter, request_context,
                                  classified_confirmation=confirmation,
                                  resolved_confirmation_scope='calendar', semantic_create=parsed)

    async def _handle(self, transcript, context, adapter, request_context, *,
                      semantic_confirmation=None, classified_confirmation=None,
                      resolved_confirmation_scope=None, semantic_create=None):
        _trace('workflow', context, path='handle', transcript=transcript)
        self.cleanup(); key = self._key(context)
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
        operation = 'create' if semantic_create is not None else self._calendar_intent(transcript)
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
        routing_text = self._command(self.routing_source(transcript))
        removal = re.search(r'\b(?:xoa|huy|bo)\b', routing_text)
        delete_signal = bool(removal)
        negated_removal = re.search(
            r'\b(?:khong|dung|chua)\s+(?:(?:muon|can|nen|duoc|hay)\s+)*(xoa|huy|bo)\b',
            routing_text)
        if removal and negated_removal and removal.start() == negated_removal.start(1):
            if saved_draft and draft['operation'] == 'delete':
                self._drafts.pop(key, None)
            return 'Yêu cầu xóa đã dừng. Lịch đã lưu vẫn giữ nguyên.'
        if draft and has_explicit_question_or_conditional_form(transcript):
            return 'Yêu cầu lịch vẫn đang chờ. Bạn hãy nói rõ muốn xác nhận hay hủy.'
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
                    resolved_confirmation_scope=confirmation_target)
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
                if self.delete_understanding is None:
                    pa01_delete_diagnostic('CP02.semantic_input', text=transcript)
                    proposal = self._parse_delete_selector(transcript)
                    pa01_delete_diagnostic('CP04.semantic_proposal', proposal=proposal,
                                           can_lookup=proposal.can_lookup)
                else:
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
                if operation in ('update', 'delete'):
                    return await self._begin_saved(transcript, operation, context, adapter, request_context)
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
            self._drafts.pop(key, None); return 'Đã hủy lịch nháp, chưa lưu vào hệ thống.'
        if draft and confirmation == ConfirmationKind.CONFIRM:
            if draft.get('state') == 'COLLECTING_INFO':
                return self._ask_missing(draft)
            if draft.get('state') == 'FAILED':
                return draft.get('failure_message') or 'Yêu cầu tạo lịch trước đã thất bại; hệ thống sẽ không tự ghi lại.'
            if draft.get('state') != 'WAITING_CONFIRMATION':
                return 'Lịch nháp chưa sẵn sàng để xác nhận.'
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
            if not confirmation or not confirmation.get('confirmation_proof'):
                return self._fail(draft, 'Lịch chưa được tạo vì Backend không cấp confirmation proof hợp lệ.')
            args = {**payload, 'confirmed': True,
                    'confirmation_proof': confirmation['confirmation_proof']}
            draft['state'] = 'EXECUTING'
            reply = await adapter.execute('event.create', args, context,
                operation_id=self._operation_id(), request_context=request_context)
            if reply.status != 'SUCCESS':
                return self._fail(draft, self._mutation_failure(reply.status))
            event_id = str((reply.data or {}).get('id') or '') if getattr(reply, 'backend_confirmed', False) else ''
            if not event_id:
                return self._fail(draft, 'Lịch chưa được tạo vì phản hồi Backend không có event ID hợp lệ.')
            verification = await adapter.execute('schedule.query', SimpleNamespace(
                from_iso=draft['starts_at'], to_iso=draft['ends_at']), context,
                operation_id=self._operation_id(), request_context=request_context)
            items = (verification.data or {}).get('items', []) if verification.status == 'SUCCESS' else []
            expected_start = datetime.fromisoformat(draft['starts_at']).astimezone(ZoneInfo(self.timezone))
            expected_end = datetime.fromisoformat(draft['ends_at']).astimezone(ZoneInfo(self.timezone))
            verified = any(str(item.get('id')) == event_id
                           and str(item.get('title') or '') == str(draft.get('title') or '')
                           and self._event_time(item, 'starts_at') == expected_start
                           and self._event_time(item, 'ends_at') == expected_end
                           for item in items)
            _trace('result', context, event_id=event_id, verified=verified, status=verification.status)
            if not verified:
                return self._fail(draft, 'Lịch chưa được xác nhận lưu trong MySQL; hệ thống sẽ không báo thành công.')
            draft['state'] = 'SUCCESS'
            _trace('transition', context, state='COMPLETED', reason='read_after_write_verified')
            self._drafts.pop(key, None)
            start = datetime.fromisoformat(draft['starts_at']).astimezone(ZoneInfo(self.timezone))
            end = datetime.fromisoformat(draft['ends_at']).astimezone(ZoneInfo(self.timezone))
            return f"Đã tạo lịch {draft['title']} {self._spoken_slot(start, end)}."
        if not draft and confirmation == ConfirmationKind.CONFIRM:
            return 'Hiện không có lịch nào đang chờ xác nhận.'
        revision = re.match(r'^(?:doi|chuyen|sua)(?: gio)?(?: sang| thanh)?\b', low)
        if draft and revision and draft.get('state') != 'COLLECTING_INFO':
            if draft.get('state') == 'FAILED':
                return draft.get('failure_message') or 'Yêu cầu trước đã thất bại; hãy tạo một yêu cầu lịch mới.'
            if draft.get('state') in ('CONFIRMED', 'EXECUTING'):
                return 'Yêu cầu lưu lịch đang được xử lý.'
            draft.pop('pending_id', None)
            draft['state'] = 'PREPARED'
            change = re.fullmatch(rf'\s*{self._CLOCK}(?:\s+di)?', low[revision.end():])
            clock = self._clock_value(*change.groups()) if change else None
            if clock is None:
                return 'Bạn muốn đổi lịch sang mấy giờ? Hãy nói rõ buổi hoặc dùng giờ 24 tiếng.'
            hour, minute = clock
            original_start = datetime.fromisoformat(draft['starts_at'])
            duration = datetime.fromisoformat(draft['ends_at']) - original_start
            start = original_start.replace(hour=hour, minute=minute)
            draft['starts_at'] = start.isoformat(); draft['ends_at'] = (start + duration).isoformat(); draft['confirmed'] = False; draft['conflict_checked'] = False; draft['state'] = 'PREPARED'
            conflict = await self._conflict(draft, context, adapter, request_context)
            if conflict is not False: return 'Chưa thể xác nhận lại vì không kiểm tra được xung đột.'
            draft['conflict_checked'] = True
            if not self.schedule_query_only:
                payload = self._create_payload(draft); payload['operation'] = 'create'
                prepared = await self._prepare_confirmation('create', payload, context, adapter, request_context)
                if not prepared or not prepared.get('pending_id'):
                    return self._fail(draft, 'Backend chưa chuẩn bị được xác nhận lịch sau khi đổi giờ.')
                draft['pending_id'] = prepared['pending_id']
            draft['state'] = 'WAITING_CONFIRMATION'
            end = datetime.fromisoformat(draft['ends_at'])
            return f"Bạn muốn đổi lịch {draft['title']} sang {self._spoken_slot(start, end)}, đúng không?"
        intent = 'create' if semantic_create is not None else self._calendar_intent(transcript)
        _trace('intent', context, intent=intent)
        if draft and draft.get('state') == 'COLLECTING_INFO' and intent != 'create':
            if not low or re.match(r'^(?:khong|chua|dung|dong y|xac nhan|ok)\b', low) and not revision:
                return self._ask_missing(draft)
            answer = re.sub(r'^\s*(?:(?:hello|xin chào|alo)\b[\s,.!?:-]*)+', '', transcript, flags=re.I)
            title_prefix = re.match(r'\s*(?:tên lịch là|đặt tên là)\s+', answer, re.I)
            if title_prefix:
                answer = answer[title_prefix.end():]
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
            elif field == 'starts_at' and re.match(r'^\s*\d', answer):
                update = self._parse('lúc ' + answer, partial=True)
            elif field == 'ends_at' and re.match(r'^\s*\d', answer):
                if re.search(r'\b(?:tiếng|tieng)\b', answer, re.I) and draft.get('starts_at'):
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
            if update.get('invalid') or update.get('unclear_time'):
                return self._ask_missing(draft)
            if field == 'title' and len(changes) == 1 and (
                    update.get('starts_at') or update.get('ends_at')) and not revision:
                update.pop('starts_at', None)
                update.pop('ends_at', None)
                update.pop('date', None)
            candidate = dict(draft)
            for name in ('title', 'date', 'starts_at', 'ends_at'):
                if update.get(name) and (name != 'title' or title_prefix or field == 'title'):
                    candidate[name] = update[name]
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
            parsed = dict(semantic_create) if semantic_create is not None else self._parse(transcript, partial=True)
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
        parsed['confirmed'] = False; parsed['conflict_checked'] = False; parsed['idempotency_key'] = 'voice-' + uuid4().hex
        parsed['state'] = 'PREPARED'
        self._drafts[key] = parsed
        _trace('draft', context, state='PREPARED', title=parsed.get('title'), starts_at=parsed.get('starts_at'), ends_at=parsed.get('ends_at'), timezone=parsed.get('timezone'))
        conflict = await self._conflict(self._drafts[key], context, adapter, request_context)
        if conflict is True:
            return 'Lịch đang bị trùng. Bạn muốn đổi giờ không?'
        if conflict != False:
            self._drafts.pop(key, None); return 'Chưa thể kiểm tra xung đột lịch lúc này.'
        self._drafts[key]['conflict_checked'] = True
        if not self.schedule_query_only:
            payload = self._create_payload(self._drafts[key])
            payload['operation'] = 'create'
            prepared = await self._prepare_confirmation('create', payload, context, adapter, request_context)
            if not prepared or not prepared.get('pending_id'):
                return self._fail(self._drafts[key], 'Lịch chưa được tạo vì Backend chưa chuẩn bị được yêu cầu xác nhận.')
            self._drafts[key]['pending_id'] = prepared['pending_id']
        self._drafts[key]['state'] = 'WAITING_CONFIRMATION'
        start = datetime.fromisoformat(parsed['starts_at']).astimezone(ZoneInfo(self.timezone))
        end = datetime.fromisoformat(parsed['ends_at']).astimezone(ZoneInfo(self.timezone))
        return f"Bạn muốn tạo lịch {parsed['title']} {self._spoken_slot(start, end)}, đúng không?"
