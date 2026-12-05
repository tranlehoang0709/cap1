"""Calendar reminder proposals and explicit delivery acknowledgement."""
import asyncio
from contextlib import aclosing
from datetime import datetime, timedelta, timezone
import math
import secrets
import struct
import time
from zoneinfo import ZoneInfo

from httpx import HTTPError
from app.personal_assistant.confirmation import (
    ConfirmationKind, classify_confirmation, confirmation_scope, normalize_confirmation, pending_stop_control,
)
from app.personal_assistant.semantic_roles import has_explicit_question_or_conditional_form
import re

from app.clients.backend import BackendError
from app.models.audio import AudioError
from app.models.llm import LLMError
from app.models.tts import PlaybackScope, TTSRequest
from app.services.audio_context import AudioContext
from app.personal_assistant.understanding import UnderstandingError


class ReminderVoiceFlow:
    def __init__(self, calendar):
        self.calendar = calendar
        self._pending = {}
        self._offer_disabled = set()

    def pending(self, context):
        key = self.calendar._key(context)
        draft = self._pending.get(key)
        if draft and self.calendar._now() - draft['created'] > self.calendar.ttl:
            self._pending.pop(key, None)
            return None
        return draft

    def disconnect(self, context):
        self._pending.pop(self.calendar._key(context), None)

    @staticmethod
    def _offset(text):
        match = re.search(r'\b(?:truoc|som hon)\s+(\d{1,5})\s*(phut|gio)\b', text)
        if not match:
            return None
        return int(match[1]) * (60 if match[2] == 'gio' else 1)

    def _absolute_offset(self, text, row):
        date = r'(?:hom nay|ngay mai|ngay kia|ngay \d{1,2}(?:/| thang )\d{1,2}(?:(?:/| nam )\d{4})?)'
        match = re.fullmatch(
            rf'(?:(?:doi|chuyen)(?: gio nhac)? (?:sang|thanh) |nhac (?:toi |minh )?)?'
            rf'(?:({date}) )?(?:vao )?luc ({self.calendar._CLOCK})(?: ({date}))?', text)
        if not match:
            return None
        start = self.calendar._event_time(row, 'starts_at')
        clock = self.calendar._clock_value(*match.groups()[2:5])
        day_text = match[1] or match[6]
        if not clock or (match[1] and match[6]):
            raise ValueError('Ambiguous reminder time')
        day = start.date()
        if day_text:
            parsed = self.calendar._parse(day_text, partial=True)
            if not parsed.get('date'):
                raise ValueError('Invalid reminder date')
            day = datetime.fromisoformat(parsed['date']).date()
        due = datetime.combine(day, start.timetz()).replace(hour=clock[0], minute=clock[1],
                                                            second=0, microsecond=0)
        seconds = (start - due).total_seconds()
        if due <= self.calendar._local_now() or seconds < 0 or seconds % 60:
            raise ValueError('Reminder must be a future minute no later than event start')
        return int(seconds // 60)

    async def _events(self, target, context, adapter, request_context, *, event_id=None):
        target = self.calendar._command(target)
        start, end, period = self.calendar._saved_range(target)
        if period:
            target = target.replace(period, '', 1).strip(' ,')
        clock_match = self.calendar._saved_clock_match(target)
        clock = self.calendar._saved_clock(target)
        if clock_match:
            if clock is None:
                return []
            target = (target[:clock_match.start()] + target[clock_match.end():]).strip(' ,')
        ref = re.fullmatch(self.calendar._RECENT_REFERENCE, target)
        if ref and not event_id:
            row = self.calendar._recent_event(context, target)
            if row is None:
                return []
            event_id = str(row['id'])
        if not (event_id or start or clock or target):
            return []
        result = await adapter.reminder_exchange('events', {
            name: value for name, value in {
                'event_id': event_id, 'from': start.isoformat() if start else None,
                'to': end.isoformat() if end else None,
            }.items() if value is not None
        }, context, request_context)
        if not result or not isinstance(result.get('items'), list):
            return None
        return [row for row in result['items']
                if (str(row.get('id')) == event_id if event_id else
                    (not target or self.calendar._fold(row.get('title', '')) == target)
                    and (not clock or self.calendar._event_time(row, 'starts_at').strftime('%H:%M')
                         == f'{clock[0]:02d}:{clock[1]:02d}'))]

    async def offer(self, event_id, context, adapter, request_context):
        key = self.calendar._key(context)
        if (key in self._offer_disabled or not hasattr(adapter, 'reminder_exchange')
                or not adapter.supports('reminder.create') or self.pending(context)):
            return None
        try:
            rows = await self._events('', context, adapter, request_context, event_id=event_id)
            if rows and len(rows) == 1:
                row = rows[0]
                if (self.calendar._event_time(row, 'starts_at') > self.calendar._local_now()
                        and row.get('status') not in ('cancelled', 'completed')
                        and not row.get('recurrence_rule') and not row.get('series_id')
                        and row.get('version') and not self.pending(context)):
                    return await self._prepare(row, 10, context, adapter, request_context, proactive=True)
        except (BackendError, HTTPError, TimeoutError, ValueError, KeyError, TypeError):
            request_context.check()
        return None

    async def _prepare(self, row, offset, context, adapter, request_context, *, replacing=None, proactive=False):
        key = self.calendar._key(context)
        if self.pending(context) is not replacing:
            return 'Phiên đang có một đề xuất nhắc nhở khác.'
        if offset > 10080 or offset < 0:
            return 'Khoảng nhắc phải từ 0 phút đến 7 ngày.'
        start = self.calendar._event_time(row, 'starts_at')
        now = self.calendar._local_now()
        if start <= now or row.get('status') in ('cancelled', 'completed'):
            return 'Lịch đã bắt đầu hoặc đã hủy. Không thể đặt nhắc nhở.'
        if row.get('recurrence_rule') or row.get('series_id'):
            return 'Phiên này chưa hỗ trợ một cấu hình nhắc cho cả lịch lặp.'
        if not row.get('version'):
            return 'Chưa xác minh được phiên bản lịch.'
        due = start - timedelta(minutes=offset)
        immediate = due <= now
        existing = await adapter.reminder_exchange('query', {'event_id': str(row['id'])}, context, request_context)
        if existing is None or not isinstance(existing.get('items'), list):
            return None if proactive else 'Chưa kiểm tra được nhắc nhở đã có.'
        if any(item.get('status') in ('pending', 'delivered', 'acknowledged', 'scheduled')
               and item.get('channel') in ('WEB', 'BOTH')
               and (immediate or self._time(item['remind_at']) == due) for item in existing['items']):
            return None if proactive else 'Lịch đã có một nhắc nhở phù hợp.'
        both = getattr(adapter, 'reminder_notify_ready', False) is True
        prepared = await adapter.reminder_exchange('create-prepare', {
            'event_id': str(row['id']), 'expected_version': row['version'],
            'offset_minutes': offset, 'immediate': immediate, 'both': both,
        }, context, request_context)
        if not prepared or not prepared.get('pending_id'):
            return None if proactive else 'Chưa chuẩn bị được đề xuất nhắc nhở.'
        request_context.check()
        if self.pending(context) is not replacing:
            return 'Đề xuất nhắc nhở đã thay đổi.'
        when = ('ngay' if immediate else
                f'lúc {self.calendar._spoken_time(due)} {self.calendar._spoken_day(due)}')
        question = (('Bạn có muốn tôi nhắc ngay không?' if immediate else
                     'Bạn có muốn tôi nhắc trước 10 phút không?')
                    if proactive else f'Nhắc {when}, đúng không?')
        self._pending[key] = {'created': replacing['created'] if replacing else self.calendar._now(),
                              'row': row, 'offset': offset, 'due': due, 'immediate': immediate,
                              'pending_id': prepared['pending_id'], 'state': 'WAITING_CONFIRMATION',
                              'question': question, 'both': both, 'default_offer': proactive}
        return question

    @staticmethod
    def _time(value):
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.utcoffset() is None:
            raise ValueError('Reminder timestamp requires timezone')
        return stamp

    async def _confirm(self, draft, context, adapter, request_context):
        now = self.calendar._local_now()
        if self.calendar._event_time(draft['row'], 'starts_at') <= now:
            self.disconnect(context)
            return 'Lịch đã bắt đầu. Không thể đặt nhắc nhở.'
        if draft.get('default_offer') and not draft['immediate'] and draft['due'] <= now:
            reply = await self._prepare(draft['row'], draft['offset'], context, adapter,
                                        request_context, replacing=draft)
            updated = self.pending(context)
            if updated is draft or not updated:
                return reply
            draft = updated
        draft['state'] = 'RECONCILING'
        result = await adapter.reminder_exchange(
            'create-confirm', {'pending_id': draft['pending_id']}, context, request_context)
        if result and result.get('conflict'):
            self.disconnect(context)
            return 'Nhắc nhở đã có, lịch đã đổi hoặc thời điểm nhắc không còn phù hợp. Bạn hãy kiểm tra lại.'
        if (not result or not result.get('id') or str(result.get('user_id')) != str(context.user_id)
                or str(result.get('event_id')) != str(draft['row']['id'])
                or result.get('channel') != ('BOTH' if draft.get('both') else 'WEB')
                or result.get('status') != 'pending'
                or not any(item.get('channel') == 'WEB' for item in result.get('deliveries', []))
                or (draft.get('both') and not any(item.get('channel') == 'VOICE'
                    and str(item.get('device_id')) == str(context.device_id)
                    for item in result.get('deliveries', [])))):
            return 'Chưa xác minh được kết quả đặt nhắc nhở. Hãy đọc danh sách để kiểm tra.'
        actual = self._time(result['remind_at'])
        if (not draft['immediate'] and actual != draft['due']) or (
                draft['immediate'] and not draft['due'] <= actual < self.calendar._event_time(draft['row'], 'starts_at')):
            return 'Backend chưa xác minh được đúng thời điểm nhắc. Hãy kiểm tra danh sách.'
        self.disconnect(context)
        return 'Đã đặt nhắc nhở.'

    async def _query(self, context, adapter, request_context, event_id=None):
        result = await adapter.reminder_exchange(
            'query', {'event_id': event_id} if event_id else {}, context, request_context)
        if not result or not isinstance(result.get('items'), list):
            return 'Chưa thể truy xuất nhắc nhở.'
        rows = result['items']
        if not rows:
            return 'Chưa có nhắc nhở phù hợp.'
        labels = {'pending': 'đang chờ', 'scheduled': 'đã lên lịch', 'delivered': 'đã giao',
                  'acknowledged': 'đã xác nhận nhận', 'cancelled': 'đã hủy', 'failed': 'giao thất bại'}
        return 'Nhắc nhở: ' + '; '.join(
            f"{r.get('event_title') or r['message']}, "
            f"{self._time(r['remind_at']).astimezone(ZoneInfo(r.get('timezone') or self.calendar.timezone)):%H:%M ngày %d/%m}, "
            f"{labels.get(r['status'], 'chưa rõ trạng thái')}" for r in rows[:5]) + (
                '. Tôi chỉ đọc 5 mục đầu.' if result.get('total', len(rows)) > 5 else '.')

    async def request(self, action, target, offset, context, adapter, request_context, *, absolute=None):
        if not hasattr(adapter, 'reminder_exchange') or not adapter.supports('reminder.' + action):
            return 'Phiên này chưa có quyền hoặc kết nối cho nhắc nhở.'
        if action == 'create' and self.pending(context):
            return 'Phiên đang có đề xuất nhắc nhở. Bạn muốn tiếp tục hay hủy đề xuất đó?'
        if not target and action == 'query':
            return await self._query(context, adapter, request_context)
        if not target:
            return 'Bạn muốn đặt nhắc cho lịch nào?'
        rows = await self._events(target, context, adapter, request_context)
        if rows is None:
            return 'Chưa thể truy xuất lịch để xác định nhắc nhở.'
        if not rows:
            return 'Không tìm thấy lịch phù hợp.'
        if len(rows) == 1:
            if action == 'query':
                return await self._query(context, adapter, request_context, str(rows[0]['id']))
            if absolute:
                offset = self._absolute_offset(absolute, rows[0])
                if offset is None:
                    return 'Bạn hãy nói rõ giờ nhắc.'
            return await self._prepare(rows[0], offset, context, adapter, request_context)
        if self.pending(context):
            return 'Có nhiều lịch phù hợp. Bạn hãy nêu rõ tên và thời gian của lịch cần xem.'
        rows = rows[:5]
        self._pending[self.calendar._key(context)] = {
            'created': self.calendar._now(), 'state': 'SELECTING_EVENT',
            'rows': rows, 'action': action, 'offset': offset, 'absolute': absolute,
        }
        options = '; '.join(f"{index}. {row['title']} {self.calendar._event_time(row, 'starts_at'):%H:%M ngày %d/%m}"
                            for index, row in enumerate(rows, 1))
        return f'Có nhiều lịch phù hợp: {options}. Bạn chọn lịch số mấy?'

    async def from_operation(self, operation, context, adapter, request_context):
        action, target = operation.action, operation.entities.target_query
        if action not in ('create', 'query'):
            return 'Phiên này chỉ hỗ trợ đặt hoặc đọc nhắc nhở.'
        if target and target not in operation.source_text:
            return 'Bạn hãy nêu rõ lịch cần tra cứu.'
        minutes = operation.entities.reminder_offset_minutes
        offset = self._offset(normalize_confirmation(operation.source_text))
        if minutes is not None and minutes != offset:
            return 'Bạn hãy nói rõ số phút hoặc giờ nhắc trước lịch.'
        absolute = None
        temporal = operation.entities.start
        if action == 'create' and offset is None and temporal:
            if temporal.raw not in operation.source_text:
                return 'Bạn hãy nói rõ giờ nhắc.'
            absolute = self.calendar._command(temporal.raw)
            if re.match(r'\d', absolute):
                absolute = 'luc ' + absolute
        try:
            return await self.request(action, target, offset if offset is not None else 10,
                                      context, adapter, request_context, absolute=absolute)
        except (BackendError, HTTPError, TimeoutError, ValueError, KeyError, TypeError):
            request_context.check()
            return 'Chưa thể xử lý nhắc nhở lúc này.'

    async def handle(self, transcript, context, adapter, request_context, *, other_pending, resolve=None):
        text = normalize_confirmation(transcript)
        draft = self.pending(context)
        offer_setting = re.fullmatch(r'(tat|bat) (?:de xuat|goi y) nhac(?: nho)?', text)
        if offer_setting:
            key = self.calendar._key(context)
            if offer_setting[1] == 'bat':
                self._offer_disabled.discard(key)
                return 'Đã bật đề xuất nhắc nhở trong phiên này.'
            self._offer_disabled.add(key)
            if draft and draft.get('default_offer') and draft['state'] == 'WAITING_CONFIRMATION':
                self.disconnect(context)
            return 'Đã tắt đề xuất nhắc nhở trong phiên này.'
        explicit = bool(re.search(r'\b(?:nhac nho|nhac lich|nhac truoc)\b', text))
        conditional = has_explicit_question_or_conditional_form(transcript)
        if conditional and not re.match(
                r'^(?:hay )?(?:xem|doc|liet ke|kiem tra)\b', text) and not explicit:
            return None
        if re.search(r'\b(?:tat|bat|xoa) (?:loi )?nhac nho\b', text):
            return None
        control = pending_stop_control(transcript)
        confirm = classify_confirmation(transcript, allow_bare_no=bool(draft and not other_pending))
        offset = self._offset(text)
        query = re.fullmatch(
            r'(?:hay )?(?:xem|doc|liet ke|kiem tra) (?:cac |danh sach )?nhac nho'
            r'(?: (?:cua|cho) lich (.+))?', text)
        create = re.fullmatch(
            r'(?:(?:hay|toi muon) )?(?:tao nhac nho cho|dat nhac nho cho|nhac (?:toi |minh )?)'
            r'\s*lich (.+)', text)
        try:
            if query:
                return await self.request('query', query[1], 10, context, adapter, request_context)
            if (create and not conditional
                    and not re.search(r'\b(?:va|roi|dong thoi|neu)\b', text)):
                target = re.sub(r'\s+(?:truoc|som hon)\s+\d{1,5}\s*(?:phut|gio)\b.*$', '', create[1])
                absolute = None
                if offset is None:
                    raw_create = re.fullmatch(create.re.pattern, self.calendar._command(transcript))
                    if raw_create:
                        timed_target = re.fullmatch(r'(.+?)\s+((?:vao )?luc\s+\d.*)', raw_create[1])
                        if timed_target:
                            target, absolute = timed_target.groups()
                return await self.request('create', target, offset if offset is not None else 10,
                                          context, adapter, request_context, absolute=absolute)
            scoped_confirm = re.fullmatch(r'(?:dong y|xac nhan) (?:dat )?nhac nho', text)
            scoped_stop = re.fullmatch(
                r'(?:huy|tu choi|khong (?:can|muon)|dung) (?:de xuat )?nhac(?: nho)?(?: dang cho)?', text)
            relative = re.fullmatch(
                r'(?:(?:hay|toi muon) )?(?:(?:doi|nhac)(?: (?:toi|minh))? )?'
                r'(?:(truoc|som hon) )?(\d{1,5})\s*(phut|gio)(?: nhe| nha| a)?', text)
            offset_reply = relative if relative and relative[1] else None
            if draft and draft['state'] == 'WAITING_CONFIRMATION' and not conditional and not other_pending:
                if relative:
                    minutes = int(relative[2]) * (60 if relative[3] == 'gio' else 1)
                    return await self._prepare(draft['row'], minutes, context, adapter,
                                               request_context, replacing=draft)
                try:
                    absolute = self._absolute_offset(self.calendar._command(transcript), draft['row'])
                except ValueError:
                    return 'Bạn muốn nhắc vào giờ nào trước khi lịch bắt đầu?'
                if absolute is not None:
                    return await self._prepare(draft['row'], absolute, context, adapter,
                                               request_context, replacing=draft)
            ordinal = self.calendar._pending_ordinal(self.calendar._command(transcript))
            if (draft and other_pending and not scoped_confirm and not scoped_stop
                    and re.fullmatch(r'(?:dong y|xac nhan|ok|dung roi|huy|huy di|thoi|khong dong y)', text)
                    and not confirmation_scope(transcript, classified=confirm)):
                return 'Bạn muốn xác nhận hoặc dừng đề xuất nhắc nhở hay bản nháp khác?'
            if draft and not conditional and (scoped_confirm or scoped_stop or offset_reply or ordinal or
                          (not other_pending and confirmation_scope(transcript, classified=confirm) is None
                           and (confirm != ConfirmationKind.OTHER or control != ConfirmationKind.OTHER))):
                if draft['state'] == 'RECONCILING':
                    return 'Kết quả ghi chưa rõ. Bạn hãy đọc danh sách nhắc nhở để kiểm tra.'
                if (scoped_stop or control in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL)
                        or confirm == ConfirmationKind.REJECT):
                    self.disconnect(context)
                    return 'Đã dừng đề xuất nhắc nhở. Lịch vẫn được giữ.'
                if draft['state'] == 'SELECTING_EVENT':
                    if not ordinal or other_pending:
                        return 'Bạn hãy nêu rõ lịch cần nhắc trong các lựa chọn.'
                    index = self.calendar._ordinal_index(ordinal[1], len(draft['rows']))
                    if index is None:
                        return 'Số thứ tự lịch chưa phù hợp.'
                    row = draft['rows'][index]
                    if draft['action'] == 'query':
                        self.disconnect(context)
                        return await self._query(context, adapter, request_context, str(row['id']))
                    selected_offset = draft['offset']
                    if draft.get('absolute'):
                        selected_offset = self._absolute_offset(draft['absolute'], row)
                        if selected_offset is None:
                            return 'Bạn hãy nói rõ giờ nhắc.'
                    return await self._prepare(row, selected_offset, context, adapter, request_context, replacing=draft)
                if offset_reply:
                    return await self._prepare(draft['row'], offset, context, adapter, request_context, replacing=draft)
                if scoped_confirm or confirm == ConfirmationKind.CONFIRM:
                    return await self._confirm(draft, context, adapter, request_context)
            if (explicit or (draft and not other_pending and re.search(r'\bnhac\b', text))) and (
                    resolve is not None and hasattr(adapter, 'reminder_exchange')):
                snapshot = {'domain': 'reminder', 'operation': 'reminder.create' if draft else 'reminder.query',
                            'state': draft['state'] if draft else 'IDLE',
                            'pending_id': draft.get('pending_id') if draft else None,
                            'revision': draft.get('created') if draft else None,
                            'offset_minutes': draft.get('offset') if draft else None,
                            'question': draft.get('question') if draft else None}
                turn = await resolve(snapshot)
                if self.pending(context) is not draft or turn is None:
                    return 'Bạn hãy nêu rõ lịch, khoảng nhắc hoặc quyết định của mình.'
                if draft and draft['state'] == 'WAITING_CONFIRMATION' and not other_pending and not conditional:
                    if turn.kind == 'confirm':
                        return await self._confirm(draft, context, adapter, request_context)
                    if turn.kind in ('cancel', 'reject'):
                        self.disconnect(context)
                        return 'Đã dừng đề xuất nhắc nhở. Lịch vẫn được giữ.'
                    if turn.kind in ('correct', 'supplement'):
                        if offset is not None and turn.entities.reminder_offset_minutes == offset:
                            return await self._prepare(draft['row'], offset, context, adapter, request_context, replacing=draft)
                        evidence = turn.entities.start
                        if evidence and evidence.raw in transcript:
                            absolute = self._absolute_offset(self.calendar._command(evidence.raw), draft['row'])
                            if absolute is not None:
                                return await self._prepare(draft['row'], absolute, context, adapter,
                                                           request_context, replacing=draft)
                analysis = turn.independent_analysis
                if analysis and turn.kind in ('new', 'query'):
                    op = analysis.operations[0]
                    if op.feature == 'PA-02':
                        return await self.from_operation(op, context, adapter, request_context)
                return 'Bạn muốn xem nhắc nhở hay đặt nhắc cho lịch nào?'
        except (BackendError, HTTPError, TimeoutError, ValueError, KeyError, TypeError,
                UnderstandingError, LLMError, AudioError):
            request_context.check()
            if draft and draft['state'] == 'RECONCILING':
                return 'Chưa xác minh được kết quả ghi nhắc nhở. Bạn hãy đọc danh sách để kiểm tra.'
            return 'Chưa thể xử lý nhắc nhở lúc này.'
        return None


_NOTIFY_AUDIO = {}
NOTIFY_AUDIO_PATH = '/internal/robot/reminder-audio'


def take_notify_audio(key):
    entry = _NOTIFY_AUDIO.pop(key, None)
    if entry is None:
        return None
    payload, expires, usable = entry
    return payload if time.monotonic() < expires and usable() else None


def _ogg_opus(packets):
    """Wrap the existing 60 ms Piper Opus packets in an Ogg Opus stream."""
    serial = secrets.randbits(32)
    pages = []
    head = b'OpusHead' + struct.pack('<BBHIhB', 1, 1, 0, 16000, 0, 0)
    tags = b'OpusTags' + struct.pack('<II', 0, 0)
    for index, packet in enumerate([head, tags, *packets]):
        flags = 2 if index == 0 else 4 if index == len(packets) + 1 else 0
        lacing = bytes([255] * (len(packet) // 255) + [len(packet) % 255])
        page = bytearray(struct.pack('<4sBBQIIIB', b'OggS', 0, flags, max(index - 1, 0) * 2880,
                                     serial, index, 0, len(lacing)) + lacing + packet)
        crc = 0
        for byte in page:
            crc ^= byte << 24
            for _ in range(8):
                crc = ((crc << 1) ^ (0x04C11DB7 if crc & 0x80000000 else 0)) & 0xffffffff
        struct.pack_into('<I', page, 22, crc)
        pages.append(page)
    return b''.join(pages)


class ReminderNotifyConsumer:
    """One background consumer on an authenticated transport. Backend owns delivery state."""
    def __init__(self, session, orch, output, context, origin, idle):
        self.session, self.orch, self.output = session, orch, output
        self.context, self.origin, self.idle = context, origin, idle
        self.key = session.key
        self.adapter = orch.reminder_adapter
        self.current = None
        self.preparing = None

    def available(self):
        return self.session.valid and self.session.key == self.key and self.idle()

    def conversation_started(self):
        if self.preparing is not None:
            self.preparing.cancel()

    def acknowledge(self, event):
        current = self.current
        if current is None:
            return
        delivery, key, result = current
        outcome = event.get('state')
        if (self.session.valid and self.session.key == self.key and not result.done()
                and event.get('delivery_id') == delivery and event.get('attempt') == key
                and outcome in ('completed', 'failed', 'interrupted', 'unknown')):
            result.set_result(outcome)

    @staticmethod
    def _context(seconds=12):
        return AudioContext(deadline=time.monotonic() + seconds)

    async def _exchange(self, action, body):
        return await self.adapter.reminder_exchange(action, body, self.context, self._context())

    async def _one(self):
        if not self.available():
            return
        response = await self._exchange('voice-claim', {})
        if not response or not response.get('item') or not self.available():
            return
        row, grant = response['item'], response['grant']
        start = datetime.fromisoformat(row['starts_at'].replace('Z', '+00:00'))
        minutes = math.ceil((start - datetime.now(timezone.utc)).total_seconds() / 60)
        if minutes < 1:
            return
        text = f'Còn {minutes} phút nữa đến lịch {row["title"][:150]}.'
        key = secrets.token_hex(24)
        scope = PlaybackScope(self.key, 'notify-' + row['delivery_id'], key)
        request = TTSRequest(scope, 0, text, self.orch.tts_config)
        packets = []
        self.preparing = self._context()
        try:
            async with aclosing(self.orch.tts.synthesize(request, self.preparing)) as stream:
                async for chunk in stream:
                    if not self.available() or len(packets) >= 350 or len(chunk.payload) > 1275:
                        return
                    packets.append(chunk.payload)
        finally:
            self.preparing = None
        if not packets or not self.available():
            return
        audio = await asyncio.to_thread(_ogg_opus, packets)
        if not self.available():
            return
        ready = await self._exchange('voice-ready', {'grant': grant})
        if not ready or not ready.get('item') or not self.available():
            return
        current = ready['item']
        remaining = math.ceil((start - datetime.now(timezone.utc)).total_seconds() / 60)
        if (current['starts_at'] != row['starts_at'] or current['title'] != row['title']
                or remaining != minutes):
            return
        if not self.available() or datetime.now(timezone.utc) >= start:
            return
        result = asyncio.get_running_loop().create_future()
        self.current = row['delivery_id'], key, result
        _NOTIFY_AUDIO[key] = (audio, time.monotonic() + 25,
                              lambda: self.available() and datetime.now(timezone.utc) < start)
        try:
            await self.output.json({'type': 'notify', 'session_id': self.context.correlation_id,
                                    'delivery_id': row['delivery_id'], 'attempt': key,
                                    'audio_url': self.origin + NOTIFY_AUDIO_PATH})
            outcome = await asyncio.wait_for(result, timeout=40)
            if outcome == 'completed' and self.session.valid and self.session.key == self.key:
                await self._exchange('voice-complete', {'grant': grant})
        finally:
            self.current = None
            _NOTIFY_AUDIO.pop(key, None)

    async def run(self):
        while self.session.valid:
            try:
                await self._one()
            except Exception:
                # A claim with uncertain output stays queued. Never log the grant or audio key.
                pass
            await asyncio.sleep(5)


_COMMAND = re.compile(
    r"^(?:tôi\s+)?xác\s+nhận\s+đã\s+nhận\s+(?:lời\s+)?nhắc\s+nhở"
    r"(?:\s+mã)?\s+([1-9][0-9]{0,18})(?:\s*,)?\s+mã\s+giao"
    r"(?:\s+hàng)?\s+([1-9][0-9]{0,18})[.!]?$", re.I)


async def handle_reminder_receipt(session, transcript, context):
    match = _COMMAND.fullmatch(transcript.strip())
    if not match:
        return None
    reminder_id, delivery_id = match.groups()
    if any(int(value) > 9223372036854775807 for value in (reminder_id, delivery_id)):
        return 'Mã nhắc nhở hoặc mã giao không hợp lệ.'
    try:
        await session.confirm_reminder_receipt(reminder_id, delivery_id, context)
    except BackendError:
        return 'Tôi chưa thể xác nhận đã nhận nhắc nhở này.'
    return 'Đã xác nhận bạn nhận được nhắc nhở.'
