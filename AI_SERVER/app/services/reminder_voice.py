"""Calendar reminder proposals and explicit delivery acknowledgement."""
import asyncio
from contextlib import aclosing
from datetime import datetime, timedelta, timezone
import math
import secrets
import struct
import time
import unicodedata
from zoneinfo import ZoneInfo

from httpx import HTTPError
from app.personal_assistant.confirmation import (
    ConfirmationKind, classify_confirmation, confirmation_scope, normalize_confirmation, pending_stop_control,
    native_confirmation_for, user_supports_native_decision,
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
        self._asked = {}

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
    def _offsets(text):
        match = re.search(r'\b(?:truoc|som hon)\s+(\d{1,6}\s*(?:phut|gio|ngay)(?:(?:\s*,\s*|\s+va\s+|\s+)\d{1,6}\s*(?:phut|gio|ngay))*)\b', text)
        if not match:
            return None
        return [int(n) * {'phut': 1, 'gio': 60, 'ngay': 1440}[unit]
                for n,unit in re.findall(r'(\d{1,6})\s*(phut|gio|ngay)', match[1])]

    @staticmethod
    def _offset(text):
        values = ReminderVoiceFlow._offsets(text)
        return values[0] if values and len(values) == 1 else None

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

    async def _events(self, target, context, adapter, request_context, *, event_id=None, original=None):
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
        target = re.sub(r'^(?:nhac nho\s+)?(?:cho\s+)?(?:lich|su kien|buoi)\s+', '', target).strip(' ,')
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
                'occurrence_start':original,
            }.items() if value is not None
        }, context, request_context)
        if not result or not isinstance(result.get('items'), list):
            return None
        return [row for row in result['items']
                if (str(row.get('id')) == event_id if event_id else
                    (not target or self.calendar._fold(row.get('title', '')) == target)
                    and (not clock or self.calendar._event_time(row, 'starts_at').strftime('%H:%M')
                         == f'{clock[0]:02d}:{clock[1]:02d}'))]

    async def offer(self, event_id, context, adapter, request_context, *, offset=None):
        key = self.calendar._key(context)
        if ((offset is None and key in self._offer_disabled) or not hasattr(adapter, 'reminder_exchange')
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
                    return await self._prepare(row, 10 if offset is None else offset,
                                               context, adapter, request_context, proactive=offset is None)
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
        if (row.get('recurrence_rule') or row.get('series_id')) and not row.get('original_start_at'):
            return 'Bạn hãy nêu ngày của buổi cần nhắc trong chuỗi.'
        if not row.get('version'):
            return 'Chưa xác minh được phiên bản lịch.'
        due = start - timedelta(minutes=offset)
        immediate = due <= now
        existing = await adapter.reminder_exchange('query', {'event_id': str(row['id'])}, context, request_context)
        if existing is None or not isinstance(existing.get('items'), list):
            return None if proactive else 'Chưa kiểm tra được nhắc nhở đã có.'
        if any((not row.get('original_start_at') or item.get('original_start_at') == row['original_start_at']) and item.get('status') in ('pending', 'delivered', 'acknowledged', 'scheduled')
               and item.get('channel') in ('WEB', 'BOTH')
               and (immediate or self._time(item['remind_at']) == due) for item in existing['items']):
            return None if proactive else 'Lịch đã có một nhắc nhở phù hợp.'
        both = getattr(adapter, 'reminder_notify_ready', False) is True
        prepared = await adapter.reminder_exchange('create-prepare', {
            'event_id': str(row['id']), 'expected_version': row['version'],
            'offset_minutes': offset, 'immediate': immediate, 'both': both,
            **({'occurrence_start':row['original_start_at']} if row.get('original_start_at') else {}),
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
        if replacing:
            self._pending[key].update({name:value for name,value in replacing.items()
                                       if name.startswith('plan_reminder_')})
        return question

    @staticmethod
    def _time(value):
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.utcoffset() is None:
            raise ValueError('Reminder timestamp requires timezone')
        return stamp

    async def _prepare_change(self, row, action, offset, absolute, context, adapter, request_context, *, replacing=None):
        if self.pending(context) is not replacing:
            return 'Đang có đề xuất nhắc nhở khác. Bạn muốn tiếp tục hay hủy đề xuất đó?'
        body = {'reminder_id': row['id'], 'expected_revision': row['revision'],
                'action': action, 'immediate': True}
        if action == 'update':
            if absolute:
                events = await self._events('', context, adapter, request_context, event_id=row.get('event_id'),original=row.get('original_start_at'))
                if not events or len(events) != 1:
                    return 'Chưa xác minh được lịch liên kết để đổi giờ nhắc.'
                try:
                    offset = self._absolute_offset(absolute, events[0])
                except ValueError:
                    offset = None
                if offset is not None:
                    body['remind_at'] = (self.calendar._event_time(events[0], 'starts_at') - timedelta(minutes=offset)).isoformat()
            elif offset is not None:
                body['offset_minutes'] = offset
            if offset is None:
                self._pending[self.calendar._key(context)] = {'created':self.calendar._now(),
                    'state':'COLLECTING_INFO','row':row,'change_action':'update','offset':None}
                return 'Bạn muốn nhắc trước bao nhiêu phút hoặc vào ngày giờ nào?'
        prepared = await adapter.reminder_exchange('change-prepare', body, context, request_context)
        request_context.check()
        if self.pending(context) is not replacing:
            return 'Đề xuất nhắc nhở đã thay đổi.'
        if not prepared or prepared.get('conflict') or not prepared.get('pending_id'):
            return 'Chưa thể thay đổi: nhắc nhở có thể đã phát, đang giao hoặc dữ liệu đã đổi.'
        preview = prepared.get('preview', {})
        expected = {'disable':'disabled','delete':'cancelled','enable':'pending'}.get(
            action, 'disabled' if row['status'] == 'disabled' else 'pending')
        if (str(preview.get('id')) != str(row['id']) or str(preview.get('user_id')) != str(context.user_id)
                or preview.get('revision') != row['revision'] or preview.get('status') != expected
                or preview.get('event_id') != row.get('event_id') or preview.get('channel') != row.get('channel')):
            return 'Backend chưa xác minh được đúng nhắc nhở.'
        label = preview.get('event_title') or preview.get('message') or row['message']
        when = 'ngay' if preview.get('immediate') else (self.calendar._spoken_time(self._time(preview['remind_at']).astimezone(ZoneInfo(preview['timezone']))) + ' ' + self.calendar._spoken_day(self._time(preview['remind_at']).astimezone(ZoneInfo(preview['timezone']))))
        verb = {'update': f'Đổi nhắc {label} sang {when}', 'enable': f'Bật nhắc {label}, nhắc {when}',
                'disable': f'Tắt nhắc {label}', 'delete': f'Xóa nhắc {label}, giữ nguyên lịch'}[action]
        if action == 'update' and preview.get('status') == 'disabled': verb += ', vẫn giữ tắt'
        question = verb + ', đúng không?'
        if any(d.get('status') == 'queued' for d in preview.get('deliveries', [])):
            question += ' Lượt đang giao có thể vẫn phát.'
        self._pending[self.calendar._key(context)] = {
            'created': self.calendar._now(), 'state': 'WAITING_CONFIRMATION', 'row': row,
            'change_action': action, 'pending_id': prepared['pending_id'], 'question': question,
            'preview': preview, 'offset': offset, 'due': self._time(preview['remind_at'])}
        return question

    async def _request_change(self, action, target, offset, absolute, context, adapter, request_context):
        if self.pending(context):
            return 'Đang có đề xuất nhắc nhở. Bạn muốn tiếp tục hay hủy đề xuất đó?'
        events = await self._events(target, context, adapter, request_context) if target else None
        query = {'event_id': str(events[0]['id'])} if events and len(events) == 1 else {}
        result = await adapter.reminder_exchange('query', query, context, request_context)
        if not result or not isinstance(result.get('items'), list):
            return 'Chưa truy xuất được nhắc nhở.'
        if target:
            result = await self._all_pages(result, query, context, adapter, request_context)
        truncated = result.get('total', len(result['items'])) > len(result['items'])
        if truncated and not target:
            return 'Có nhiều nhắc nhở. Bạn hãy nêu rõ lịch cần thao tác.'
        rows = [r for r in result['items'] if r.get('revision') and r.get('status') != 'cancelled']
        if target:
            wanted = re.sub(r'^(?:loi nhac|nhac nho|nhac) ', '', self.calendar._fold(target))
            if events is None: return 'Chưa xác minh được lịch liên kết.'
            ids = {str(e['id']) for e in events}
            occurrence_keys = {(str(e['id']),e['original_start_at']) for e in events if e.get('original_start_at')}
            rows = [r for r in rows if (str(r.get('event_id')) in ids and (not occurrence_keys or
                    (str(r.get('event_id')),r.get('original_start_at')) in occurrence_keys)) or
                    self.calendar._fold(r.get('event_title') or r['message']) == wanted]
        else:
            recent = self.calendar._recent_event(context, 'do')
            if recent:
                rows = [r for r in rows if str(r.get('event_id')) == str(recent['id'])]
        if not rows:
            return ('Có nhiều nhắc nhở. Bạn hãy nêu rõ lịch cần thao tác.' if truncated
                    else 'Không tìm thấy nhắc nhở phù hợp.')
        if len(rows) == 1:
            return await self._prepare_change(rows[0], action, offset, absolute, context, adapter, request_context)
        self._pending[self.calendar._key(context)] = {
            'created': self.calendar._now(), 'state': 'SELECTING_REMINDER', 'rows': rows[:5],
            'change_action': action, 'offset': offset, 'absolute': absolute}
        return 'Bạn chọn nhắc số mấy: ' + '; '.join(
            f"{i}. {r.get('event_title') or r['message']}, {self.calendar._spoken_day(self._time(r['remind_at']).astimezone(ZoneInfo(r['timezone'])))}, {self.calendar._spoken_time(self._time(r['remind_at']).astimezone(ZoneInfo(r['timezone'])))}"
            for i, r in enumerate(rows[:5], 1)) + '?'

    async def _reject(self, draft, context, adapter, request_context):
        if draft['state'] == 'RECONCILING':
            return 'Kết quả ghi chưa rõ. Hãy kiểm tra danh sách nhắc nhở.'
        if (draft.get('change_action') or 'series_rows' in draft) and draft.get('pending_id'):
            series = 'series_rows' in draft
            payload = {'pending_id': draft['pending_id']}
            if not series:
                payload['action'] = draft['change_action']
            try:
                result = await adapter.reminder_exchange('series-reject' if series else 'change-reject',
                    payload, context, request_context)
            except (BackendError, HTTPError, TimeoutError, AudioError):
                result = None
            if self.pending(context) is not draft:
                return 'Yêu cầu đang chờ đã thay đổi. Tôi không hủy yêu cầu mới.'
            if not result or result.get('rejected') is not True:
                self.disconnect(context)
                return 'Đã dừng yêu cầu tại phiên. Chưa xác minh được trạng thái xác nhận Backend; hãy kiểm tra danh sách.'
        self.disconnect(context)
        request_context.business_result = {'reference':draft,'status':'REJECTED','backend':None}
        if 'plan_reminder_remaining' in draft:
            return await self._finish_plan_reminder(draft,'REJECTED',context,adapter,request_context)
        return 'Đã dừng đề xuất nhắc nhở. Lịch vẫn được giữ.'

    def verify_receipt(self,draft,result,context):
        """One readback contract for initial writes and read-only reconciliation."""
        try:
            if not result or not result.get('id') or str(result.get('user_id'))!=str(context.user_id):
                return False
            actual=self._time(result['remind_at'])
            if draft.get('change_action'):
                preview=draft['preview']
                return (str(result['id'])==str(draft['row']['id']) and result.get('status')==preview['status']
                    and bool(result.get('revision')) and result.get('event_id')==preview.get('event_id')
                    and result.get('channel')==preview.get('channel')
                    and (draft['due']<=actual<self._time(preview['event_starts_at']) if preview.get('immediate')
                         else actual==draft['due']))
            return (str(result.get('event_id'))==str(draft['row']['id'])
                and (not draft['row'].get('original_start_at') or result.get('original_start_at')==draft['row']['original_start_at'])
                and result.get('channel')==('BOTH' if draft.get('both') else 'WEB')
                and result.get('status') in ('pending','scheduled','delivered','acknowledged')
                and any(item.get('channel')=='WEB' for item in result.get('deliveries',[]))
                and (not draft.get('both') or any(item.get('channel')=='VOICE'
                     and str(item.get('device_id'))==str(context.device_id) for item in result.get('deliveries',[])))
                and (draft['due']<=actual<self.calendar._event_time(draft['row'],'starts_at') if draft['immediate']
                     else actual==draft['due']))
        except (ValueError,TypeError,KeyError,AttributeError):
            return False

    async def _confirm_change(self, draft, context, adapter, request_context):
        if draft['state'] != 'WAITING_CONFIRMATION':
            return 'Kết quả ghi chưa rõ. Hãy kiểm tra danh sách nhắc nhở.'
        draft['state'] = 'RECONCILING'
        request_context.business_result = {'reference':draft,'status':'UNKNOWN','backend':None}
        result = await adapter.reminder_exchange('change-confirm',
            {'pending_id': draft['pending_id'], 'action': draft['change_action']}, context, request_context)
        request_context.check()
        if self.pending(context) is not draft:
            return 'Phiên hoặc đề xuất đã thay đổi. Hãy kiểm tra danh sách nhắc nhở.'
        if result and result.get('conflict'):
            request_context.business_result.update(status='FAILED')
            self.disconnect(context)
            return 'Dữ liệu nhắc nhở đã đổi hoặc lượt giao không thể phát lại. Hãy chọn lại nhắc nhở.'
        if not self.verify_receipt(draft,result,context):
            return 'Chưa xác minh được kết quả nhắc nhở. Tôi không tự gửi lại thao tác.'
        self.disconnect(context)
        request_context.business_result.update(status='SUCCESS',backend=result)
        reply = {'update': 'Đã đổi thời gian nhắc.', 'enable': 'Đã bật nhắc nhở.',
                 'disable': 'Đã tắt nhắc nhở.', 'delete': 'Đã xóa nhắc nhở. Lịch vẫn được giữ.'}[draft['change_action']]
        if any(d.get('status') == 'queued' for d in result.get('deliveries', [])):
            reply += ' Lượt đang giao có thể vẫn phát.'
        return reply

    async def _confirm(self, draft, context, adapter, request_context):
        if draft.get('change_action'):
            return await self._confirm_change(draft, context, adapter, request_context)
        now = self.calendar._local_now()
        if self.calendar._event_time(draft['row'], 'starts_at') <= now:
            self.disconnect(context)
            if 'plan_reminder_remaining' in draft:
                return await self._finish_plan_reminder(draft,'FAILED',context,adapter,request_context)
            return 'Lịch đã bắt đầu. Không thể đặt nhắc nhở.'
        if draft.get('default_offer') and not draft['immediate'] and draft['due'] <= now:
            reply = await self._prepare(draft['row'], draft['offset'], context, adapter,
                                        request_context, replacing=draft)
            updated = self.pending(context)
            if updated is draft or not updated:
                return reply
            draft = updated
        draft['state'] = 'RECONCILING'
        request_context.business_result = {'reference':draft,'status':'UNKNOWN','backend':None}
        try:
            result = await adapter.reminder_exchange(
                'create-confirm', {'pending_id': draft['pending_id']}, context, request_context)
        except (BackendError,HTTPError,TimeoutError):
            result = None
        if self.pending(context) is not draft:
            request_context.business_result = None
            return 'Đề xuất đã thay đổi. Hãy kiểm tra danh sách nhắc nhở.'
        if result and result.get('conflict'):
            self.disconnect(context)
            request_context.business_result.update(status='FAILED')
            if 'plan_reminder_remaining' in draft:
                return await self._finish_plan_reminder(draft,'FAILED',context,adapter,request_context)
            return 'Nhắc nhở đã có, lịch đã đổi hoặc thời điểm nhắc không còn phù hợp. Bạn hãy kiểm tra lại.'
        if not self.verify_receipt(draft,result,context):
            if 'plan_reminder_remaining' in draft:
                self.disconnect(context)
                return await self._finish_plan_reminder(draft,'UNKNOWN',context,adapter,request_context)
            return 'Chưa xác minh được kết quả nhắc nhở. Tôi không tự gửi lại thao tác.'
        request_context.business_result.update(status='SUCCESS',backend=result)
        self.disconnect(context)
        if 'plan_reminder_remaining' in draft:
            return await self._finish_plan_reminder(draft,'SUCCESS',context,adapter,request_context,result)
        return 'Đã đặt nhắc nhở.'

    async def _finish_plan_reminder(self,draft,status,context,adapter,request_context,backend=None):
        results = [*draft.get('plan_reminder_results',[]),
                   {'event_id':str(draft['row']['id']),'status':status,'backend':backend,
                    'pending_id':draft['pending_id'],'draft':{name:draft[name] for name in
                        ('row','offset','due','immediate','both','pending_id','created') if name in draft}}]
        request_context.business_result=None
        return await self.prepare_plan_reminder(draft['plan_reminder_remaining'],draft.get('plan_reminder_offset',draft['offset']),
            context,adapter,request_context,results=results)

    async def reconcile_draft(self,draft,context,adapter,request_context):
        scope=('reminder.delete' if draft.get('change_action')=='delete' else
               'reminder.update' if draft.get('change_action') else 'reminder.create')
        receipt=await adapter.execution_receipt(scope,{'pending_id':draft['pending_id']},context,request_context)
        if receipt['status']=='SUCCESS' and not self.verify_receipt(draft,receipt['data'],context):
            return {'status':'UNKNOWN'}
        return receipt

    async def reconcile_plan_results(self,context,adapter,request_context,*,retry=False):
        record=self.calendar._multi_intent.get(self.calendar._key(context))
        if not record or 'reminder_results' not in record:
            return None
        rows=record['reminder_results']
        for row in rows:
            if row['status']=='UNKNOWN' and row.get('draft'):
                result=await self.reconcile_draft(row['draft'],context,adapter,request_context)
                row.update(status=result['status'],backend=result.get('data'))
        if self.calendar._multi_intent.get(self.calendar._key(context)) is not record:
            return 'Chuỗi đã thay đổi trong lúc xác minh. Giữ yêu cầu mới.'
        if retry:
            if self.pending(context):
                return 'Hãy xử lý đề xuất nhắc nhở đang chờ trước khi thử lại phần còn thiếu.'
            events=[];retained=[]
            for row in rows:
                if row['status']!='FAILED':
                    retained.append(row)
                    continue
                current=await self._events('',context,adapter,request_context,event_id=row['event_id'])
                if not current or len(current)!=1:
                    retained.append(row)
                    continue
                offset=row.get('draft',{}).get('offset',row.get('offset'))
                if offset is None:
                    retained.append(row)
                    continue
                events.append({**current[0],'reminder_offset':offset})
            if events:
                return await self.prepare_plan_reminder(events,events[0]['reminder_offset'],context,adapter,
                    request_context,results=retained)
        return (f"Đã xác minh {sum(r['status']=='SUCCESS' for r in rows)} nhắc nhở; "
                f"{sum(r['status']=='FAILED' for r in rows)} chưa thực hiện được, "
                f"{sum(r['status']=='UNKNOWN' for r in rows)} chưa rõ kết quả. Kế hoạch vẫn được giữ.")

    async def offer_series(self, events, context, adapter, request_context, start, end, offset=None):
        key = self.calendar._key(context)
        if self.pending(context) or (offset is None and key in self._offer_disabled):
            return ''
        offset = 10 if offset is None else offset
        both = getattr(adapter, 'reminder_notify_ready', False) is True
        expected = {row['original_start_at']: row for row in events}
        try:
            prepared = await adapter.reminder_exchange('series-prepare', {
                'event_id': str(events[0]['id']), 'from': start, 'to': end,
                'offset_minutes': offset, 'both': both,
                'occurrence_starts': list(expected),
            }, context, request_context)
            slots = (prepared or {}).get('slots', [])
            if (not (prepared or {}).get('pending_id') or len(slots) != len(expected)
                    or {slot['original_start_at'] for slot in slots} != expected.keys()
                    or any(self._time(slot['remind_at']) !=
                           self._time(expected[slot['original_start_at']]['starts_at']) - timedelta(minutes=offset)
                           for slot in slots) or self.pending(context)):
                return 'Ch\u01b0a x\u00e1c minh \u0111\u01b0\u1ee3c ph\u1ea1m vi nh\u1eafc cho chu\u1ed7i.'
        except (BackendError,HTTPError,TimeoutError,ValueError,KeyError,TypeError):
            request_context.check()
            return 'Ch\u01b0a chu\u1ea9n b\u1ecb \u0111\u01b0\u1ee3c nh\u1eafc cho chu\u1ed7i.'
        question = f'B\u1ea1n c\u00f3 mu\u1ed1n \u0111\u1eb7t nh\u1eafc tr\u01b0\u1edbc {offset} ph\u00fat cho c\u1ea3 {len(slots)} bu\u1ed5i kh\u00f4ng?'
        self._pending[key] = {
            'created': self.calendar._now(), 'state': 'WAITING_CONFIRMATION', 'offset': offset,
            'pending_id': prepared['pending_id'], 'series_rows': expected, 'both': both,
            'question': question, 'series_from': start, 'series_to': end,
        }
        return question

    async def _revise_series(self, draft, offset, context, adapter, request_context):
        """Replace only the confirmed occurrence scope, never reuse old offset proof."""
        if self.pending(context) is not draft or draft['state'] == 'RECONCILING':
            return 'Kết quả nhắc cả chuỗi chưa rõ. Chưa gửi lại thao tác.'
        events = list(draft['series_rows'].values())
        old_pending = draft.get('pending_id')
        # Invalidate local confirmation immediately: a failed revision must not
        # silently leave the previous default eligible for a later "OK".
        draft.update(state='COLLECTING_INFO', offset=offset)
        try:
            result = await adapter.reminder_exchange('series-reject',
                {'pending_id':old_pending}, context, request_context)
            if self.pending(context) is not draft:
                return 'Đề xuất nhắc đã thay đổi. Chưa sửa đề xuất mới.'
            if not result or result.get('rejected') is not True:
                return 'Chưa xác minh được việc thay đề xuất cũ. Mức nhắc mới chưa được chuẩn bị; chưa lưu nhắc nhở.'
            draft['pending_id'] = None
            self.disconnect(context)
            start = draft.get('series_from') or min(r['original_start_at'] for r in events)
            end = draft.get('series_to') or max(r['ends_at'] for r in events)
            reply = await self.offer_series(events,context,adapter,request_context,start,end,offset)
            if self.pending(context) is None:
                self._pending[self.calendar._key(context)] = draft
            return reply
        except (BackendError, HTTPError, TimeoutError, ValueError, KeyError, TypeError):
            return 'Chưa chuẩn bị được mức nhắc mới. Đề xuất cũ chưa được xác nhận; chưa lưu nhắc nhở.'

    async def _confirm_series(self, draft, context, adapter, request_context):
        draft['state'] = 'RECONCILING'
        try:
            reply = await adapter.reminder_exchange('series-confirm', {
                'pending_id': draft['pending_id'],
            }, context, request_context)
        except (BackendError, HTTPError, TimeoutError):
            reply = None
        if self.pending(context) is not draft:
            return 'Phi\u00ean nh\u1eafc nh\u1edf \u0111\u00e3 thay \u0111\u1ed5i.'
        rows = (reply or {}).get('results')
        expected = draft['series_rows']
        if not isinstance(rows, list) or len(rows) != len(expected) or {
                row.get('original_start_at') for row in rows if isinstance(row, dict)} != expected.keys():
            return 'Ch\u01b0a x\u00e1c minh \u0111\u01b0\u1ee3c k\u1ebft qu\u1ea3 nh\u1eafc c\u1ea3 chu\u1ed7i.'
        success = failed = 0
        for row in rows:
            event = expected[row['original_start_at']]
            due = self._time(event['starts_at']) - timedelta(minutes=draft['offset'])
            if row.get('status') == 'SUCCESS' and self.verify_receipt({
                    'row': event, 'due': due, 'immediate': False, 'both': draft['both'],
                }, row.get('data'), context):
                success += 1
            elif row.get('status') == 'FAILED':
                failed += 1
        self.disconnect(context)
        unknown = len(expected) - success - failed
        return (f'\u0110\u00e3 \u0111\u1eb7t {success}/{len(expected)} nh\u1eafc nh\u1edf. '
                f'{failed} ch\u01b0a \u0111\u1eb7t \u0111\u01b0\u1ee3c, {unknown} ch\u01b0a r\u00f5 k\u1ebft qu\u1ea3.')

    async def prepare_plan_reminder(self, events, offset, context, adapter, request_context, *, results=()):
        results = list(results)
        remaining = list(events)
        while remaining:
            event = remaining.pop(0)
            selected_offset=event.get('reminder_offset',offset)
            failed={'event_id':event['id'],'status':'FAILED','event':event,'offset':selected_offset}
            try:
                request_context.check()
                rows = await self._events('',context,adapter,request_context,event_id=str(event['id']),
                                          original=event.get('original_start_at'))
                if not rows or len(rows)!=1:
                    results.append(failed)
                    continue
                row = rows[0]
                if (str(row['id'])!=str(event['id']) or row['title']!=event['title']
                        or row.get('original_start_at')!=event.get('original_start_at')
                        or self._time(row['starts_at'])!=self._time(event['starts_at'])
                        or self._time(row['ends_at'])!=self._time(event['ends_at'])):
                    results.append(failed)
                    continue
                reply = await self._prepare(row,selected_offset,context,adapter,request_context)
                pending = self.pending(context)
                if pending:
                    pending['plan_reminder_remaining'] = remaining
                    pending['plan_reminder_results'] = results
                    pending['plan_reminder_offset'] = offset
                    return f"Đặt nhắc cho {row['title']}. {reply}"
                results.append(failed)
            except (BackendError,HTTPError,TimeoutError,ValueError,KeyError,TypeError):
                results.append(failed)
            except AudioError:
                if self.pending(context) is None:
                    self._pending[self.calendar._key(context)] = {
                        'created':self.calendar._now(),'state':'COLLECTING_INFO','offset':offset,
                        'plan_reminder_queue':[event,*remaining],'plan_reminder_results':results}
                raise
        record=self.calendar._multi_intent.setdefault(self.calendar._key(context),{})
        record.update(created=self.calendar._now(),status='FINISHED',reminder_results=results)
        counts = {state:sum(row['status']==state for row in results)
                  for state in ('SUCCESS','FAILED','REJECTED','UNKNOWN')}
        return (f"Đã đặt {counts['SUCCESS']} nhắc nhở; {counts['FAILED']} chưa đặt được, "
                f"{counts['REJECTED']} bị từ chối, {counts['UNKNOWN']} chưa rõ kết quả."
                + ('' if any((r.get('event') or r.get('draft', {}).get('row', {})).get('original_start_at')
                             for r in results) else ' K\u1ebf ho\u1ea1ch v\u1eabn \u0111\u01b0\u1ee3c gi\u1eef.'))

    @staticmethod
    def _spoken_title(row):
        """Internal schedule markers such as [PA-22:...] are never read aloud."""
        text = str(row.get('event_title') or row['message'])
        return re.sub(r'\s*\[PA-\d+:[^\]]*\]', '', text).strip() or 'Nhắc nhở'

    @staticmethod
    def _spoken_advance(minutes):
        """1440 -> '1 ngày', 90 -> '1 giờ 30 phút': the same offset in words a listener follows."""
        minutes = int(minutes)
        if minutes and minutes % 1440 == 0:
            return f'{minutes // 1440} ngày'
        hours, rest = divmod(minutes, 60)
        return ' '.join(part for part in (f'{hours} giờ' if hours else '', f'{rest} phút' if rest or not hours else '') if part)

    @staticmethod
    async def _all_pages(result, query, context, adapter, request_context, limit=10):
        """Backend pages 50 rows oldest first: upcoming reminders sit on later pages (sim 17/12 g9r3)."""
        items = list(result['items'])
        for page in range(2, min(int(result.get('total_pages') or 1), limit) + 1):
            more = await adapter.reminder_exchange('query', {**query, 'page': page}, context, request_context)
            if not more or not isinstance(more.get('items'), list):
                break
            items.extend(more['items'])
        return {**result, 'items': items}

    async def _query(self, context, adapter, request_context, event_id=None):
        result = await adapter.reminder_exchange(
            'query', {'event_id': event_id} if event_id else {}, context, request_context)
        if not result or not isinstance(result.get('items'), list):
            return 'Chưa thể truy xuất nhắc nhở.'
        if event_id is None:
            result = await self._all_pages(result, {}, context, adapter, request_context)
        rows = [row for row in result['items']
                if event_id is None or str(row.get('event_id')) == event_id]
        if not rows:
            return 'Chưa có nhắc nhở phù hợp.'
        total, overdue = result.get('total', len(rows)), 0
        if event_id is None:
            now = self.calendar._local_now()
            closed = ('cancelled', 'disabled', 'acknowledged')
            active = [r for r in rows if r['status'] not in closed]
            rows = sorted((r for r in active if r['status'] != 'failed' and self._time(r['remind_at']) >= now),
                          key=lambda r: self._time(r['remind_at']))
            overdue = sum(self._time(r['remind_at']) < now for r in active)
            total = len(rows)
        late = f' Có {overdue} nhắc nhở đã quá giờ.' if overdue else ''
        if not rows:
            return 'Chưa có nhắc nhở sắp tới.' + late
        labels = {'pending': 'đang chờ', 'scheduled': 'đã lên lịch', 'delivered': 'đã giao',
                  'acknowledged': 'đã xác nhận nhận', 'cancelled': 'đã hủy', 'disabled': 'đã tắt', 'failed': 'giao thất bại'}
        return 'Nhắc nhở: ' + '; '.join(
            f"{self._spoken_title(r)}, "
            f"{self._time(r['remind_at']).astimezone(ZoneInfo(r.get('timezone') or self.calendar.timezone)):%H:%M ngày %d/%m}, " +
            (f"trước {self._spoken_advance(r['advance_minutes'])}, " if r.get('advance_minutes') is not None else '') +
            f"{labels.get(r['status'], 'chưa rõ trạng thái')}" for r in rows[:5]) + (
                '. Tôi chỉ đọc 5 mục đầu.' if total > 5 else '.') + late

    async def request(self, action, target, offset, context, adapter, request_context, *, absolute=None):
        if not hasattr(adapter, 'reminder_exchange') or not adapter.supports('reminder.' + ('update' if action in ('enable','disable') else action)):
            return 'Phiên này chưa có quyền hoặc kết nối cho nhắc nhở.'
        if action in ('update','enable','disable','delete'):
            return await self._request_change(action, target, offset, absolute, context, adapter, request_context)
        if action == 'create' and self.pending(context):
            return 'Phiên đang có đề xuất nhắc nhở. Bạn muốn tiếp tục hay hủy đề xuất đó?'
        if not target and action == 'query':
            return await self._query(context, adapter, request_context)
        if not target and action == 'create' and absolute:
            # Independent one-time reminder: Backend owns confirmation and persistence;
            # no Calendar event is fabricated or queried.
            try:
                prepared = await adapter.reminder_exchange('standalone-prepare', {
                    'message': absolute.get('message') or 'Nhắc nhở',
                    'remind_at': absolute['remind_at'],
                    'timezone': self.calendar.timezone,
                    # Required by the shared Backend DTO; unused without an event.
                    'offset_minutes': 0, 'immediate': False,
                    'both': getattr(adapter, 'reminder_notify_ready', False) is True,
                }, context, request_context)
                if not prepared or not prepared.get('pending_id'):
                    return 'Chưa chuẩn bị được đề xuất nhắc nhở.'
                key = self.calendar._key(context)
                self._pending[key] = {'created': self.calendar._now(), 'state':'WAITING_CONFIRMATION',
                    'pending_id':prepared['pending_id'], 'standalone':True,
                    'message':absolute.get('message') or 'Nhắc nhở', 'remind_at':absolute['remind_at'],
                    'question':(f"Bạn có muốn đặt nhắc nhở lúc {absolute['spoken']} không?"
                                 if not absolute.get('message') or absolute['message'] == 'Nhắc nhở' else
                                 f"Bạn có muốn đặt nhắc nhở “{absolute['message']}” lúc {absolute['spoken']} không?")}
                return self._pending[key]['question']
            except (BackendError, HTTPError, TimeoutError, ValueError, KeyError):
                request_context.check()
                return 'Chưa thể chuẩn bị nhắc nhở lúc này.'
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

    _STANDALONE = re.compile(
        r'^\W*(?:(?:à|ừ|ờ|này|mà|vậy|thôi|hãy|nhớ|đừng\s+quên(?:\s+là)?|(?:chán|mệt|buồn)\s+quá|'
        r'giúp\s+(?:tôi|mình)|(?:tôi|mình)\s+muốn|vui\s+lòng|làm\s+ơn|ê|ơi|bạn(?:\s+ơi)?|'
        r'(?:(?:tôi|mình)\s+)?sợ\s+quên(?:\s+nên)?)\b[\s,.]*)*'
        r'(?:nhắc\s+(?:tôi|mình)\b|(?<=nhớ )nhắc\s+(?:anh|chị|em)\b|(?:tạo|đặt|thêm)\s+(?:lời\s+)?nhắc'
        r'(?:\s+nhở)?\b(?:\s+cho\s+(?:tôi|mình)\b)?)', re.I)

    # "7 giờ tối mai nhắc mình ..." says the time first.
    _TIME_FIRST = re.compile(
        r'^\W*((?:(?:\d{1,2}(?::\d{2})?|giờ|rưỡi|phút|sáng|trưa|chiều|tối|đêm|mai|nay|ngày|tháng|năm|hôm|lúc|vào|một|nửa|tiếng|nữa|sau)'
        r'\b[\s,]*)+)(?=(?:nhớ\s+)?nhắc\s+(?:tôi|mình)\b)', re.I)
    _AFTER_WHILE = re.compile(
        r'(?:\bsau\s+)?\b(\d{1,3}|một|nửa)\s*(phút|tiếng|giờ)(?:\s+đồng\s+hồ)?\s+nữa\b|'
        r'\bsau\s+(\d{1,3}|một|nửa)\s*(phút|tiếng)\b', re.I)

    def standalone_request(self, source):
        """Parse "nhắc tôi <việc> lúc <giờ> <ngày>" from the user's own words.

        None: not such a request. A string: what is still missing. A dict: ready to prepare.
        """
        source = unicodedata.normalize('NFC', source).strip()
        found = self._standalone_sentence(source)
        if found is not None:
            return found
        # "Đau đầu quá à 15 phút nữa nhắc mình ...": only a complete reminder may follow chit-chat.
        for tail in self.calendar.after_chat_lead(source):
            later = self._standalone_sentence(tail)
            if isinstance(later, dict):
                return later
        # The same when the talk before it has no spoken pause: "Mình hay quay 30 phút nữa nhắc mình ...".
        for start in re.finditer(r'(?<=\s)(?=(?:sau\s+)?(?:\d{1,3}|một|nửa)\s*(?:phút|tiếng|giờ)\s+nữa\s+nhắc\s+(?:tôi|mình)\b)',
                                 source, re.I):
            later = self._standalone_sentence(source[start.start():])
            if isinstance(later, dict):
                return later
        return None

    _FOLLOWS_QUESTION = re.compile(r'\d|\b(?:giờ|sáng|trưa|chiều|tối|đêm|mai|nay|ngày)\b', re.I)
    _EARLIER_CLOCK = re.compile(
        r'\b(?:vào\s+)?lúc\s+\d{1,2}(?:\s*(?:giờ|h)(?:\s*\d{1,2})?(?:\s*phút)?)?(?:\s+(?:sáng|trưa|chiều|tối|đêm))?', re.I)

    def standalone_for_turn(self, context, source):
        """standalone_request, plus the answer to the question it asked a turn ago.

        "Nhắc mình lúc 7 giờ gọi cho ba" asks for the day; "Nhắc vào lúc 7 giờ tối hôm nay"
        then names no task, so the task is taken from the user's own earlier words.
        """
        key = self.calendar._key(context)
        earlier = self._asked.pop(key, None)
        found = self.standalone_request(source)
        if isinstance(found, str):
            self._asked[key] = source
            return found
        if found is None and earlier and len(source.split()) <= 14 and self._FOLLOWS_QUESTION.search(source):
            when = re.sub(r'^\W*(?:nhắc(?:\s+(?:tôi|mình))?\s+)?', '', source.strip(), flags=re.I).strip(' .!?')
            # "Ngày mai nha" (STT: "Này mai nhà"): the day only, said casually.
            when = re.sub(r'(?:\s+(?:nha|nhé|nhá|nhà|nhạc|nhen|đi|á|à|thôi))+$', '', when, flags=re.I)
            when = re.sub(r'^này mai\b', 'ngày mai', when, flags=re.I)
            # A day-only answer keeps the clock the user already gave; a new clock replaces it.
            has_clock = re.search(r'\d|\bgiờ\b', when, re.I)
            task = self._EARLIER_CLOCK.sub('', earlier, count=1) if has_clock else earlier
            return self.standalone_request(f'{when} {task}')
        return found

    def _standalone_sentence(self, source):
        source = re.sub(r'\bgọi\s+(tôi|mình)\s+dậy\b', r'nhắc \1 dậy', source, flags=re.I)
        # An alarm is a reminder to get up.
        source = re.sub(r'^\W*(?:đặt|hẹn|tạo|bật)\s+(?:(?:cho|giúp)\s+(?:mình|tôi)\s+)?báo\s+thức'
                        r'(?:\s+(?:cho|giúp)\s+(?:mình|tôi))?\b', 'nhắc mình dậy', source, flags=re.I)
        if re.search(r'\bnhắc\b', source, re.I):
            source = self.calendar._date_for_weekday(source)
        first = self._TIME_FIRST.match(source)
        if first:
            source = f'{source[first.end():].rstrip(" .!?")} {first[1].strip(" ,")}'
        # "8 giờ rưỡi" is 8:30; "20 giờ tối mai" already says the part of day.
        source = re.sub(r'\b(\d{1,2})\s*(?:giờ\s*)?rưỡi\b', r'\1 giờ 30', source, flags=re.I)
        source = re.sub(
            r'\b((?:1[3-9]|2[0-3])(?::\d{2}|\s*giờ(?:\s*\d{1,2}(?:\s*phút)?)?))\s+(?:chiều|tối)(\s+(?:mai|nay))?\b',
            lambda found: found[1] + ({'mai': ' ngày mai', 'nay': ' hôm nay'}.get((found[2] or '').strip().lower(), '')),
            source, flags=re.I)
        source = self.calendar._share_day_part(source)
        prefix = self._STANDALONE.match(source)
        if not prefix:
            return None
        body = source[prefix.end():]
        folded = self.calendar._fold(body)
        if re.search(r'\b(?:lich|su kien|cuoc hen|buoi|truoc|som hon|hang ngay|moi ngay|hang tuan)\b', folded):
            return None
        after = self._AFTER_WHILE.search(body)
        if after:
            amount = (after[1] or after[3]).lower()
            unit = (after[2] or after[4]).lower()
            count = {'một': 1, 'nửa': .5}.get(amount) or int(amount)
            minutes = count * (1 if unit == 'phút' else 60)
            if not 0 < minutes <= 24 * 60:
                return 'Bạn muốn nhắc vào ngày nào, lúc mấy giờ?'
            due = self.calendar._local_now().replace(second=0, microsecond=0) + timedelta(minutes=minutes)
            return self._proposal(due, body[:after.start()] + ' ' + body[after.end():])
        this_year = r'\s*\bnăm nay\b'
        body = re.sub(this_year, '', body, flags=re.I)
        folded = self.calendar._fold(body)
        day = self.calendar._SAVED_RANGE.search(folded)
        phrase = day[0] if day else None
        if not phrase:
            part = re.search(r'\b(?:sang|trua|chieu|toi) (mai|nay)\b', folded)
            phrase = ('ngay mai' if part[1] == 'mai' else 'hom nay') if part else None
        if not phrase or phrase.startswith(('tuan ', 'thang ')) or phrase.endswith(' ngay toi'):
            # The clock is already said: ask only for the day.
            return ('Bạn muốn nhắc vào ngày nào?' if re.search(r'\d{1,2}\s*(?:giờ|h\b|:)', body, re.I)
                    else 'Bạn muốn nhắc vào ngày nào, lúc mấy giờ?')
        # A bare number ("ngày 20", "2 hộp sữa") is not a clock.
        clock_match = next((found for found in re.finditer(
            rf'(?:(?:vào\s+)?lúc\s+)?{self.calendar._CLOCK}', body, re.I)
            if re.search(r'lúc|giờ|gio|\dh\b|:|sáng|trưa|chiều|tối|đêm', found[0], re.I)), None)
        clock = (self.calendar._clock_value(*clock_match.groups(), explicit_24h=':' in clock_match[0])
                 if clock_match else None)
        if clock is None:
            return 'Bạn muốn nhắc lúc mấy giờ, sáng hay chiều?'
        try:
            start = self.calendar._saved_range(phrase)[0]
        except (ValueError, OverflowError):
            return 'Ngày nhắc chưa hợp lệ. Bạn hãy nói lại.'
        due = start.replace(hour=clock[0], minute=clock[1])
        if due <= self.calendar._local_now():
            return 'Thời điểm đó đã qua. Bạn hãy nói lại ngày giờ.'
        spans = [clock_match.span()]
        if day:
            spans += self.calendar._calendar_temporal_spans(body, phrase)
        else:
            tomorrow = re.search(r'\b(?:mai|nay)\b', body[clock_match.end():], re.I)
            if tomorrow:
                spans.append((clock_match.end() + tomorrow.start(), clock_match.end() + tomorrow.end()))
        chars = list(body)
        for first, last in spans:
            chars[first:last] = ' ' * (last - first)
        return self._proposal(due, ''.join(chars))

    def _proposal(self, due, words):
        # A closing particle said after the time ('… lúc 7 giờ sáng mai nhà'): the time left a gap before it.
        words = re.sub(r'\s{2,}(?:nhà|nha|nhé|nhá|nga|nhạc|nhen|á|à|ạ)\s*[.!?]*\s*$', '', words, flags=re.I)
        message = re.sub(r'\s+', ' ', words).strip(' ,.!?')
        # "... nha trời nóng quá", "... lâu rồi chưa gọi" is talk after the request, not the task.
        message = re.sub(r'(?<=\S)\s+(?:(?:nhé|nha|nhá|nghen)(?=\s+(?!sĩ|khoa|trang|đam)\S)|'
                         r'(?:lâu rồi|kẻo|chứ không|trời (?:nóng|lạnh|mưa|nắng))\b).*$', '', message, flags=re.I)
        message = re.sub(r'(?:\s+(?:lúc|vào|nhé|nha))+$', '', message, flags=re.I)
        message = re.sub(r'^(?:(?:là|để|rằng|lúc|vào)\s+)+', '', message, flags=re.I) or 'Nhắc nhở'
        # "… 2 phút nữa nhắc tôi uống nước": the command repeated before the task is not its name.
        message = re.sub(r'^nhắc\s+(?:(?:cho\s+)?(?:tôi|mình|tao|tớ|em)\s+)?(?=\S)', '', message, flags=re.I) or message
        return {'remind_at': due.isoformat(), 'message': message,
                'spoken': f'{self.calendar._spoken_time(due)}, {self.calendar._spoken_day(due)}'}

    async def replace_standalone(self, transcript, context, adapter, request_context):
        draft = self.pending(context)
        if not (draft and draft.get('standalone') and draft['state'] == 'WAITING_CONFIRMATION'):
            return None
        fields = self.standalone_request(transcript)
        if not isinstance(fields, dict):
            return None
        try:
            await adapter.reminder_exchange('standalone-reject', {'pending_id': draft['pending_id']},
                                            context, request_context)
        except (BackendError, HTTPError, TimeoutError, ValueError, KeyError):
            request_context.check()
            return 'Chưa bỏ được đề xuất đang chờ. Bạn hãy nói “Hủy đi” rồi nói lại.'
        self.disconnect(context)
        return await self.request('create', None, None, context, adapter, request_context, absolute=fields)

    async def from_operation(self, operation, context, adapter, request_context):
        action, target = operation.action, operation.entities.target_query
        if action in ('create', 'update'):
            standalone = self.standalone_request(operation.source_text)
            if isinstance(standalone, str):
                return standalone
            if standalone:
                try:
                    return await self.request('create', None, None, context, adapter, request_context,
                                              absolute=standalone)
                except (BackendError, HTTPError, TimeoutError, ValueError, KeyError, TypeError):
                    request_context.check()
                    return 'Chưa thể xử lý nhắc nhở lúc này.'
        if action == 'update':
            action = operation.entities.reminder_action or 'update'
            if action in ('update', 'enable'):
                folded_src = normalize_confirmation(operation.source_text)
                if re.search(r'\b(?:tat|huy|xoa|bo)\s+nhac', folded_src):
                    action = 'delete'
                elif re.search(r'\b(?:dat|them|tao)\s+nhac', folded_src):
                    action = 'create'
        elif action == 'cancel':
            action = 'delete'
        if action not in ('create', 'query', 'update', 'enable', 'disable', 'delete'):
            return 'Phiên này chỉ hỗ trợ đặt hoặc đọc nhắc nhở.'
        if target and target not in operation.source_text:
            return 'Bạn hãy nêu rõ lịch cần tra cứu.'
        minutes = operation.entities.reminder_offset_minutes
        offset = self._offset(normalize_confirmation(operation.source_text))
        if minutes is not None and minutes != offset:
            return 'Bạn hãy nói rõ số phút hoặc giờ nhắc trước lịch.'
        absolute = None
        temporal = operation.entities.start
        if action in ('create','update') and offset is None and temporal:
            if temporal.raw not in operation.source_text:
                return 'Bạn hãy nói rõ giờ nhắc.'
            absolute = self.calendar._command(temporal.raw)
            if re.match(r'\d', absolute):
                absolute = 'luc ' + absolute
            if action == 'create' and not target and temporal.date and temporal.time:
                try:
                    stamp = datetime.fromisoformat(f"{temporal.date}T{temporal.time}:00").replace(
                        tzinfo=ZoneInfo(self.calendar.timezone))
                    absolute = {'remind_at': stamp.isoformat(), 'message': operation.entities.content,
                                'spoken': self.calendar._spoken_time(stamp)}
                except (TypeError, ValueError):
                    return 'Bạn hãy nói rõ ngày và giờ nhắc.'
        try:
            return await self.request(action, target, offset if offset is not None else (10 if action == 'create' else None),
                                      context, adapter, request_context, absolute=absolute)
        except (BackendError, HTTPError, TimeoutError, ValueError, KeyError, TypeError):
            request_context.check()
            return 'Chưa thể xử lý nhắc nhở lúc này.'

    @staticmethod
    def timing_query_target(text):
        match = re.fullmatch(
            r'(?:lich|su kien) (.+?) (?:duoc )?nhac(?: nho)? (?:vao |luc )?(?:may gio|bao gio|khi nao|luc nao)', text)
        return match[1] if match else None

    async def handle(self, transcript, context, adapter, request_context, *, other_pending, resolve=None):
        text = normalize_confirmation(transcript)
        draft = self.pending(context)
        if draft and draft.get('standalone') and not other_pending:
            decision = native_confirmation_for(request_context,'reminder') or classify_confirmation(transcript)
            if decision == ConfirmationKind.CONFIRM:
                result = await adapter.reminder_exchange('standalone-confirm', {'pending_id':draft['pending_id']}, context, request_context)
                self.disconnect(context)
                if result and result.get('status') not in ('FAILED','UNKNOWN'):
                    return 'Đã đặt nhắc nhở độc lập.'
                return 'Chưa xác minh được việc lưu nhắc nhở.'
            if decision in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL):
                await adapter.reminder_exchange('standalone-reject', {'pending_id':draft['pending_id']}, context, request_context)
                self.disconnect(context)
                return 'Đã hủy đề xuất nhắc nhở.'
        if draft and 'series_rows' in draft and not other_pending:
            decision = native_confirmation_for(request_context,'reminder') or classify_confirmation(transcript)
            if decision in (ConfirmationKind.CONFIRM, ConfirmationKind.REJECT, ConfirmationKind.CANCEL):
                if draft['state'] == 'RECONCILING':
                    return ('Chưa rõ kết quả nhắc cả chuỗi.')
                if decision == ConfirmationKind.CONFIRM:
                    if draft['state'] != 'WAITING_CONFIRMATION':
                        return 'Mức nhắc mới chưa có đề xuất hợp lệ. Chưa lưu nhắc nhở.'
                    return await self._confirm_series(draft, context, adapter, request_context)
                return await self._reject(draft, context, adapter, request_context)
        if draft and 'plan_reminder_queue' in draft and not other_pending:
            decision = native_confirmation_for(request_context,'reminder') or classify_confirmation(transcript)
            if decision in (ConfirmationKind.REJECT,ConfirmationKind.CANCEL) or re.fullmatch(
                    r'(?:huy|dung) (?:toan bo|ca) (?:chuoi|cac yeu cau)',text):
                self.disconnect(context)
                return 'Đã dừng phần nhắc nhở chưa thực hiện. Kế hoạch vẫn được giữ.'
            if decision==ConfirmationKind.CONFIRM or text in ('tiep tuc','tiep tuc chuoi'):
                self.disconnect(context)
                return await self.prepare_plan_reminder(draft['plan_reminder_queue'],draft['offset'],
                    context,adapter,request_context,results=draft['plan_reminder_results'])
        if (draft and 'plan_reminder_remaining' in draft and not other_pending
                and re.fullmatch(r'(?:huy|dung) (?:toan bo|ca) (?:chuoi|cac yeu cau)(?: dang cho)?',text)):
            if draft['state']=='RECONCILING':
                return 'Kết quả ghi chưa rõ. Tôi không hủy hoặc gửi lại thao tác đó.'
            draft['plan_reminder_results'] = [*draft.get('plan_reminder_results',[]),
                *({'event_id':row['id'],'status':'REJECTED'} for row in draft['plan_reminder_remaining'])]
            draft['plan_reminder_remaining'] = []
            return await self._reject(draft,context,adapter,request_context)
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
        timing_target = self.timing_query_target(text)
        if conditional and not timing_target and not re.match(
                r'^(?:hay )?(?:xem|doc|liet ke|kiem tra)\b', text) and not explicit:
            return None
        control = pending_stop_control(transcript)
        confirm = native_confirmation_for(request_context,'reminder') or classify_confirmation(transcript, allow_bare_no=bool(draft and not other_pending))
        offset = self._offset(text)
        query = re.fullmatch(
            r'(?:hay )?(?:xem|doc|liet ke|kiem tra) (?:cac |danh sach )?nhac nho'
            r'(?: (?:cua|cho) lich (.+))?', text)
        create = re.fullmatch(
            r'(?:(?:hay|toi muon) )?(?:tao nhac nho|dat nhac nho|nhac (?:toi |minh )?)(?: cho)?'
            r'\s*lich (.+)', text)
        mutation = re.fullmatch(
            r'(?:(?:hay|toi muon) )?(doi|sua|cap nhat|bat|tat|xoa|huy) '
            r'(?:(?:thoi gian|gio|loi) )?nhac(?: nho)?(?: (?:cua|cho))?(?: lich)?(?: (.*))?', text)
        try:
            # A timing-only correction belongs to the verified event proposal.
            # Saved-reminder mutations with an explicit target still use request().
            correction = re.fullmatch(
                r'(?:(?:hay|toi muon) )?(?:doi|sua|cap nhat) (?:gio |thoi gian )?'
                r'nhac(?: nho)? (?:sang |thanh )?(?:truoc|som hon) \d{1,5}\s*(?:phut|gio)'
                r'(?: nhe| nha| a)?', text)
            if (correction and offset is not None and draft and not draft.get('change_action')
                    and draft['state']=='WAITING_CONFIRMATION' and not other_pending and not conditional):
                if 'series_rows' in draft:
                    return await self._revise_series(draft,offset,context,adapter,request_context)
                return await self._prepare(draft['row'], offset, context, adapter,
                                           request_context, replacing=draft)
            if mutation and not conditional and not (draft and mutation[1] == 'huy' and not mutation[2]):
                action = {'doi':'update','sua':'update','cap nhat':'update','bat':'enable',
                          'tat':'disable','xoa':'delete','huy':'delete'}[mutation[1]]
                target, absolute = mutation[2] or '', None
                if action == 'update':
                    timing = re.search(r'(?:^| )(?:sang |thanh )?((?:truoc|som hon) \d{1,5}\s*(?:phut|gio)|(?:vao )?luc .+)$', target)
                    if timing:
                        target = target[:timing.start()].strip()
                        if offset is None: absolute = timing[1]
                return await self.request(action,target,offset,context,adapter,request_context,absolute=absolute)
            if query or timing_target:
                return await self.request('query', timing_target or query[1], 10, context, adapter, request_context)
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
            scoped_confirm = re.fullmatch(r'(?:dong y|xac nhan) (?:(?:dat|doi|sua|bat|tat|xoa|huy) )?nhac(?: nho)?', text)
            scoped_stop = re.fullmatch(
                r'(?:huy|tu choi|khong (?:can|muon)|dung) (?:de xuat )?nhac(?: nho)?(?: dang cho)?', text)
            if draft and draft['state'] == 'SELECTING_REMINDER':
                if not other_pending and control in (ConfirmationKind.CANCEL,ConfirmationKind.REJECT):
                    return await self._reject(draft,context,adapter,request_context)
                selection = re.sub(r'^(?:chon )?nhac(?: nho)? ', '', text)
                if selection.isdecimal(): selection = 'so ' + selection
                index = self.calendar._ordinal_index(selection,len(draft['rows']))
                if index is None: return 'Bạn chọn nhắc số mấy trong danh sách?'
                return await self._prepare_change(draft['rows'][index],draft['change_action'],draft['offset'],
                    draft['absolute'],context,adapter,request_context,replacing=draft)
            relative = re.fullmatch(
                r'(?:(?:hay|toi muon) )?(?:(?:doi|nhac)(?: (?:toi|minh))? )?'
                r'(?:(truoc|som hon) )?(\d{1,5})\s*(phut|gio)(?: nhe| nha| a)?', text)
            offset_reply = relative if relative and relative[1] else None
            if draft and draft.get('change_action') and other_pending and relative and 'nhac' not in text:
                return 'Bạn muốn đổi giờ nhắc hay bổ sung cho bản nháp khác?'
            if (draft and 'series_rows' not in draft
                    and draft['state'] in ('WAITING_CONFIRMATION','COLLECTING_INFO')
                    and not conditional and not other_pending):
                if relative:
                    minutes = int(relative[2]) * (60 if relative[3] == 'gio' else 1)
                    if draft.get('change_action'):
                        if draft['change_action'] != 'update': return 'Bạn muốn đổi giờ nhắc hay tiếp tục thao tác đang chờ?'
                        return await self._prepare_change(draft['row'],'update',minutes,None,context,adapter,request_context,replacing=draft)
                    return await self._prepare(draft['row'], minutes, context, adapter,
                                               request_context, replacing=draft)
                try:
                    if draft.get('change_action'):
                        command = self.calendar._command(transcript)
                        if re.search(r'\bluc \d',command):
                            if draft['change_action'] != 'update': return 'Bạn muốn đổi giờ nhắc hay tiếp tục yêu cầu đang chờ?'
                            return await self._prepare_change(draft['row'],'update',None,command,context,adapter,request_context,replacing=draft)
                        absolute = None
                    else:
                        absolute = self._absolute_offset(self.calendar._command(transcript), draft['row'])
                except ValueError:
                    return 'Bạn muốn nhắc vào giờ nào trước khi lịch bắt đầu?'
                if absolute is not None:
                    return await self._prepare(draft['row'], absolute, context, adapter,
                                               request_context, replacing=draft)
            ordinal = self.calendar._pending_ordinal(self.calendar._command(transcript))
            if (draft and draft.get('state') == 'WAITING_CONFIRMATION' and other_pending and not scoped_confirm and not scoped_stop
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
                    return await self._reject(draft,context,adapter,request_context)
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
                    if 'series_rows' in draft:
                        return await self._revise_series(draft,offset,context,adapter,request_context)
                    if draft.get('change_action'):
                        if draft['change_action'] != 'update': return 'Bạn muốn đổi giờ nhắc hay tiếp tục yêu cầu đang chờ?'
                        return await self._prepare_change(draft['row'],'update',offset,None,context,adapter,request_context,replacing=draft)
                    return await self._prepare(draft['row'], offset, context, adapter, request_context, replacing=draft)
                if scoped_confirm or confirm == ConfirmationKind.CONFIRM:
                    return await self._confirm(draft, context, adapter, request_context)
            if (explicit or (draft and not other_pending and re.search(r'\bnhac\b', text))) and (
                    resolve is not None and hasattr(adapter, 'reminder_exchange')):
                snapshot = {'domain': 'reminder', 'operation': 'reminder.' + draft.get('change_action','create') if draft else 'reminder.query',
                            'state': draft['state'] if draft else 'IDLE',
                            'pending_id': draft.get('pending_id') if draft else None,
                            'revision': draft.get('created') if draft else None,
                            'offset_minutes': draft.get('offset') if draft else None,
                            'question': draft.get('question') if draft else None}
                turn = await resolve(snapshot)
                if self.pending(context) is not draft or turn is None:
                    if draft and draft.get('default_offer') and not other_pending:
                        return 'Bạn muốn nhắc trước bao nhiêu phút, giữ mức 10 phút hay bỏ nhắc?'
                    return 'Bạn hãy nêu rõ lịch, khoảng nhắc hoặc quyết định của mình.'
                if draft and draft['state'] == 'WAITING_CONFIRMATION' and not other_pending and not conditional:
                    if (turn.kind in ('confirm', 'confirm_conflict', 'cancel', 'reject')
                            and not user_supports_native_decision(turn.kind, transcript)):
                        return 'Yêu cầu nhắc vẫn đang chờ. Bạn muốn xác nhận, sửa hay hủy?'
                    if turn.kind == 'confirm':
                        return await self._confirm(draft, context, adapter, request_context)
                    if turn.kind in ('cancel', 'reject'):
                        return await self._reject(draft,context,adapter,request_context)
                    if turn.kind in ('correct', 'supplement'):
                        if offset is not None and turn.entities.reminder_offset_minutes == offset:
                            if 'series_rows' in draft:
                                return await self._revise_series(draft,offset,context,adapter,request_context)
                            if draft.get('change_action'):
                                if draft['change_action'] != 'update': return 'Bạn muốn đổi giờ nhắc hay tiếp tục yêu cầu đang chờ?'
                                return await self._prepare_change(draft['row'],'update',offset,None,context,adapter,request_context,replacing=draft)
                            return await self._prepare(draft['row'], offset, context, adapter, request_context, replacing=draft)
                        evidence = turn.entities.start
                        if evidence and evidence.raw in transcript:
                            if draft.get('change_action'):
                                if draft['change_action'] != 'update': return 'Bạn muốn đổi giờ nhắc hay tiếp tục yêu cầu đang chờ?'
                                return await self._prepare_change(draft['row'],'update',None,self.calendar._command(evidence.raw),context,adapter,request_context,replacing=draft)
                            absolute = self._absolute_offset(self.calendar._command(evidence.raw), draft['row'])
                            if absolute is not None:
                                return await self._prepare(draft['row'], absolute, context, adapter,
                                                           request_context, replacing=draft)
                analysis = turn.independent_analysis
                if draft and draft.get('default_offer') and not other_pending and turn.kind == 'clarify':
                    return 'Bạn muốn nhắc trước bao nhiêu phút, giữ mức 10 phút hay bỏ nhắc?'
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
        self.play_lock = asyncio.Lock()
        self.next_preview = 0.0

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
        notice = row.get('kind')=='task_result'
        expiry = datetime.fromisoformat(row['expires_at'].replace('Z','+00:00')) if notice and row.get('expires_at') else None
        if expiry and expiry<=datetime.now(timezone.utc):return
        if notice:
            if row.get('starts_at') is not None or not isinstance(row.get('message'),str) or not row['message'].strip():
                return
            start = None
        else:
            if not isinstance(row.get('starts_at'),str):return
            start = datetime.fromisoformat(row['starts_at'].replace('Z', '+00:00'))
        seconds_until = (start - datetime.now(timezone.utc)).total_seconds() if start else 0
        if seconds_until < -900:
            return
        minutes = math.ceil(seconds_until / 60)
        if row.get('message'):
            text = row['message']
        elif minutes >= 1:
            text = f'Còn {minutes} phút nữa đến lịch {row["title"][:150]}.'
        else:
            text = f'Đã đến giờ nhắc nhở: {row["title"][:150]}.'
        key, audio = await self._audio(row['delivery_id'], text)
        if not audio or not self.available():
            return
        ready = await self._exchange('voice-ready', {'grant': grant})
        if not ready or not ready.get('item') or not self.available():
            return
        current = ready['item']
        if (current['starts_at'] != row['starts_at'] or current['title'] != row['title']
                or current.get('kind')!=row.get('kind') or current.get('message')!=row.get('message')
                or current.get('expires_at')!=row.get('expires_at')):
            return
        def valid():
            return (self.available() and (not expiry or expiry>datetime.now(timezone.utc))
                    and (start is None or (start - datetime.now(timezone.utc)).total_seconds() >= -900))
        if not valid():
            return
        outcome = await self._deliver(row['delivery_id'], key, audio, valid)
        if self.session.valid and self.session.key == self.key:
            if outcome == 'completed':
                await self._exchange('voice-complete', {'grant': grant})
            elif outcome in ('failed', 'interrupted', 'timeout'):
                await self._exchange('voice-fail', {'grant': grant})

    async def preview(self, text):
        if self.play_lock.locked() or not self.available() or time.monotonic() < self.next_preview:
            return 'busy'
        async with self.play_lock:
            self.next_preview = time.monotonic() + 3
            # Firmware accepts decimal delivery IDs. No reminder row or receipt is created.
            delivery = str(secrets.randbelow(10**18)+1)
            key, audio = await self._audio(delivery, text)
            if not audio or not self.available():
                return 'interrupted'
            outcome = await self._deliver(delivery, key, audio, self.available)
            return outcome if self.session.valid and self.session.key == self.key else 'offline'

    async def _audio(self, delivery, text):
        key = secrets.token_hex(24)
        scope = PlaybackScope(self.key, 'notify-' + delivery, key)
        request = TTSRequest(scope, 0, text, self.orch.tts_config)
        packets = []
        self.preparing = self._context()
        try:
            async with aclosing(self.orch.tts.synthesize(request, self.preparing)) as stream:
                async for chunk in stream:
                    if not self.available() or len(packets) >= 350 or len(chunk.payload) > 1275:
                        return key, None
                    packets.append(chunk.payload)
        finally:
            self.preparing = None
        if not packets or not self.available():
            return key, None
        return key, await asyncio.to_thread(_ogg_opus, packets)

    async def _deliver(self, delivery, key, audio, valid):
        result = asyncio.get_running_loop().create_future()
        self.current = delivery, key, result
        _NOTIFY_AUDIO[key] = (audio, time.monotonic() + 25, valid)
        try:
            await self.output.json({'type': 'notify', 'session_id': self.context.correlation_id,
                                    'delivery_id': delivery, 'attempt': key,
                                    'audio_url': self.origin + NOTIFY_AUDIO_PATH})
            try:
                outcome = await asyncio.wait_for(result, timeout=40)
            except TimeoutError:
                outcome = 'timeout'
            return outcome
        finally:
            self.current = None
            _NOTIFY_AUDIO.pop(key, None)

    async def run(self):
        while self.session.valid:
            try:
                async with self.play_lock:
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


async def handle_deadline_receipt(text, calendar, adapter, context, request_context, *, operation=None):
    """Resolve explicit receipt intent against Backend delivery evidence."""
    from app.personal_assistant.confirmation import normalize_confirmation
    normalized = normalize_confirmation(text)
    match = re.fullmatch(
        r'(?:(?:toi|minh) )?(?:xac nhan (?:toi |minh )?)?da nhan(?: duoc)? '
        r'(?:canh bao|thong bao) (?:deadline|han chot)(?: (?P<target>.+))?', normalized)
    if has_explicit_question_or_conditional_form(text):
        return None
    if not match and (operation is None or not re.search(r'\b(?:canh bao|thong bao)\b', normalized)
                      or not re.search(r'\b(?:da nhan|nhan duoc)\b', normalized)):
        return None
    target = (match['target'] or '') if match else normalize_confirmation(operation.entities.target_query or '')
    if not match and target and target not in normalized:
        return 'Bạn muốn xác nhận cảnh báo deadline nào?'
    offset_text = re.search(r'\b(?:truoc|moc) (\d+ (?:ngay|gio|phut))$', target)
    minutes = None
    if offset_text:
        minutes = ReminderVoiceFlow._offset('truoc ' + offset_text[1])
        target = target[:offset_text.start()].strip()
    due_text = re.search(r'\bhan (\d{1,2})/(\d{1,2})(?:/(\d{4}))?$', target)
    if due_text:
        target = target[:due_text.start()].strip()
    target = re.sub(r'^(?:(?:cua|cho) )?(?:cong viec )?', '', target)
    try:
        result = await adapter.deadline_receipt(context, request_context)
        if not result or result.get('truncated'):
            return 'Chưa xác định được duy nhất cảnh báo deadline. Bạn có thể chọn cảnh báo trên Website.'
        candidates = {}
        for row in result['items']:
            if ((not target or target == normalize_confirmation(row['title']))
                    and (minutes is None or minutes == row['minutes'])):
                if due_text:
                    due = calendar._event_time(row, 'due_at')
                    if (due.day != int(due_text[1]) or due.month != int(due_text[2])
                            or (due_text[3] and due.year != int(due_text[3]))):
                        continue
                candidates.setdefault(row['reminder_id'], row)
        if not candidates:
            return 'Chưa tìm thấy cảnh báo deadline phù hợp đã được gửi.'
        if len(candidates) > 1:
            options = []
            for row in list(candidates.values())[:4]:
                when = calendar._event_time(row, 'due_at')
                options.append(f"{row['title']}, hạn {when:%d/%m/%Y}, mốc trước {row['minutes']} phút")
            return 'Bạn muốn xác nhận cảnh báo nào? ' + '; '.join(options) + '.'
        row = next(iter(candidates.values()))
        ids = {key: row[key] for key in ('reminder_id', 'delivery_id')}
        request_context.check()
        receipt = await adapter.deadline_receipt(context, request_context, ids)
        if (receipt and receipt.get('status') == 'acknowledged' and receipt.get('acknowledgedAt')
                and receipt.get('reminderId') == ids['reminder_id']
                and receipt.get('deliveryId') == ids['delivery_id']):
            return 'Đã ghi nhận bạn đã nhận cảnh báo deadline.'
    except (BackendError, HTTPError, TimeoutError, ValueError, KeyError, TypeError):
        pass
    return 'Chưa xác minh được việc ghi nhận cảnh báo deadline.'
