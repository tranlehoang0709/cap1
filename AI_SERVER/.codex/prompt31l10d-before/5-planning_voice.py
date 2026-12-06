"""Voice dispatch for clearly activated PA-06 requests and scoped draft controls."""
from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

from app.clients.backend import BackendError
from app.clients.local.llama import LocalLLMError
from app.personal_assistant.confirmation import ConfirmationKind, normalize_confirmation
from app.personal_assistant.planning import format_draft, planning_conflict_consent, planning_control
from app.personal_assistant.planning_context import PlanningCommitError
from app.personal_assistant.planning_engine import Interval, Schedule
from app.personal_assistant.schema import Analysis, Entities, Operation, Temporal
from app.personal_assistant.understanding import UnderstandingError


_ZONE = ZoneInfo('Asia/Ho_Chi_Minh')
_ACTION = r'(?:lap|len|tao|xay dung|sap xep|thiet ke)'
_EXPLICIT = re.compile(fr'\b{_ACTION}\s+(?:mot\s+)?(?:ban\s+)?ke hoach\b')
_SESSION = re.compile(r'\b(\d+|hai|ba|bon|nam|sau|bay|tam|chin|muoi)\s+buoi\b')
_OTHER_DOMAIN = re.compile(r'\b(ghi nho|nho giup|nho rang|kiem tra lich|xem lich|lich hien co)\b')
_FOLLOWUP = re.compile(r'^(?:toi |tao )?(?:chi (?:ranh|hoc|tap|luyen|lam)|dung xep|khong (?:xep|hoc|tap|luyen|lam)|tranh |tang |giam |doi |chuyen |them |bo |moi buoi|tu ngay|den ngay|thuc day|day luc|di ngu|ngu luc)')
_ORDINAL = re.compile(r'\bbuoi thu\s+(\d+|nhat|hai|ba|tu|nam|sau|bay|tam|chin|muoi)\b')
_ORDINALS = ('nhat', 'hai', 'ba', 'tu', 'nam', 'sau', 'bay', 'tam', 'chin', 'muoi')
_EXPLICIT_SAVE = re.compile(r'\bluu (?:ban du thao|ke hoach)\b')
_FREE = re.compile(
    r'(?:(?:hay |cho toi |giup toi )?)(?:tim|xem|kiem tra|de xuat) '
    r'(?:cac )?(?:khung gio|khoang thoi gian|gio) ranh'
    r'(?: (?P<duration>\d{1,3}) (?P<unit>phut|gio))?(?: (?:vao |trong )?(?P<range>.+))?')
_FREE_QUESTION = re.compile(
    r'(?P<range>.+?) (?:toi |minh )?(?:con )?ranh (?:khi nao|luc nao|gio nao)')
_DIRECT_PLAN = re.compile(
    r'(?:hãy |hay )?(?:lập|lap|tạo|tao|lên|len) (?:kế hoạch|ke hoach) '
    r'(?P<title>[^,;.!?]+?) (?P<count>\d{1,2}) (?:buổi|buoi),? '
    r'(?:mỗi|moi) (?:buổi|buoi) (?P<duration>\d{1,3}) (?P<unit>phút|phut|giờ|gio) '
    r'(?:vào|vao) (?:buổi |buoi )?(?P<period>sáng|sang|trưa|trua|chiều|chieu|tối|toi) '
    r'(?:trong )?(?P<range>.+)',re.I)


def activated_planning(normalized):
    if _OTHER_DOMAIN.search(normalized) or re.search(r'\b(?:dung|khong)\s+' + _ACTION, normalized):
        return False
    return bool(_EXPLICIT.search(normalized) or
                (re.search(r'\b(?:sap xep|len lich)\b', normalized) and _SESSION.search(normalized)))


class PlanningVoiceFlow:
    def __init__(self, engine, *, clock=lambda: datetime.now(_ZONE), calendar=None):
        self.engine = engine
        self.clock = clock
        self.calendar = calendar

    async def read_availability(self, text, context, *, operation=None, schedule=None):
        normalized = normalize_confirmation(text)
        match = _FREE.fullmatch(normalized) or _FREE_QUESTION.fullmatch(normalized)
        if not match and operation is None:
            return None
        zone = ZoneInfo(self.calendar.timezone) if self.calendar else _ZONE
        now = self.clock()
        duration = operation.entities.duration_minutes if operation else None
        schedule = schedule or Schedule('free_time')
        if match:
            if not self.calendar or not match['range']:
                return 'Bạn muốn xem giờ rảnh trong ngày hoặc khoảng nào?'
            if not self.calendar._SAVED_RANGE.fullmatch(match['range']):
                return None
            try:
                start,end,_ = self.calendar._saved_range(match['range'])
            except (ValueError, OverflowError):
                return 'Bạn muốn xem giờ rảnh vào ngày nào?'
            if match.groupdict().get('duration'):
                duration = int(match['duration']) * (60 if match['unit']=='gio' else 1)
                if duration < 1:
                    return 'Bạn cần bao nhiêu phút rảnh?'
            operation = Operation(id='op1',intent='availability',feature='PA-06',action='query',
                source_text=text,entities=Entities(
                    start=Temporal(raw=match['range'],date=start.date().isoformat()),
                    end=Temporal(raw=match['range'],date=(end-timedelta(microseconds=1)).date().isoformat())))
            schedule = Schedule('free_time', required_window=Interval(start,end))
        try:
            allocation = await self.engine.availability(operation,schedule,reference=now,zone=zone,request_context=context)
        except (BackendError, ValueError, PermissionError, TimeoutError):
            return 'Chưa xác minh được lịch rảnh.'
        if allocation.blockers:
            return 'Chưa đủ dữ liệu lịch bận để xác minh giờ rảnh.'
        if allocation.missing:
            return 'Bạn muốn xem ngày nào hoặc một khoảng không quá 62 ngày?'
        windows = [slot for slot in allocation.free
                   if not duration or slot.end-slot.start >= timedelta(minutes=duration)]
        if not windows:
            return 'Không có khoảng rảnh phù hợp trong phạm vi này.'
        shown = []
        for slot in windows[:3]:
            left, right = slot.start.astimezone(zone), slot.end.astimezone(zone)
            if duration:
                right = (slot.start+timedelta(minutes=duration)).astimezone(zone)
            end_format = '%H:%M' if left.date() == right.date() else '%d/%m %H:%M'
            shown.append(f'{left:%d/%m %H:%M} đến {right:{end_format}}')
        label = 'Khung giờ đề xuất' if duration else 'Khoảng rảnh'
        return label + ': ' + '; '.join(shown) + ('. Còn khoảng khác.' if len(windows)>3 else '.')

    def direct_plan(self, text, now):
        match = _DIRECT_PLAN.fullmatch(text.strip(' .!?'))
        if not match or not self.calendar:
            return None
        phrase = normalize_confirmation(match['range'])
        if not self.calendar._SAVED_RANGE.fullmatch(phrase):
            return None
        start,end,_ = self.calendar._saved_range(phrase)
        period = {'sang':'MORNING','trua':'NOON','chieu':'AFTERNOON','toi':'EVENING'}[
            normalize_confirmation(match['period'])]
        count,duration = int(match['count']),int(match['duration'])
        if normalize_confirmation(match['unit'])=='gio':
            duration *= 60
        if not count or not duration:
            return None
        operation = Operation(id='op1',intent='plan.create',feature='PA-06',action='create',source_text=text,
            entities=Entities(goal=match['title'].strip(),session_count=count,duration_minutes=duration,
                start=Temporal(raw=match['range'],date=start.date().isoformat()),
                end=Temporal(raw=match['range'],date=(end-timedelta(microseconds=1)).date().isoformat())))
        return (Analysis(raw_input=text,scope='pa',operations=[operation],model='direct',
            timezone=self.calendar.timezone,reference_time=now),
            Schedule('date_range',required_window=Interval(start,end),required_period=period))

    async def saved_response(self,draft,plan_id,context,tool_context,adapter):
        offset = draft.reminder_offset
        if offset is not None and self.calendar and tool_context and adapter:
            events = self.engine.saved_events
            if len(events)!=len(draft.allocation.slots):
                return 'Đã lưu kế hoạch. Chưa đủ liên kết Backend để đặt nhắc nhở.'
            reply = await self.calendar.reminders.prepare_plan_reminder(
                events,offset,tool_context,adapter,context)
            return 'Đã lưu kế hoạch. ' + reply
        return f'Đã lưu kế hoạch. Mã kế hoạch là {plan_id}.'

    async def handle(self, text, context, *, other_pending=False, proposal=None, reminder_offset=None,
                     tool_context=None, adapter=None):
        from app.personal_assistant.confirmation import native_confirmation_for
        native_decision=native_confirmation_for(context,'planning')
        if proposal is None:
            availability = await self.read_availability(text,context)
            if availability is not None:
                return availability
        normalized = normalize_confirmation(text)
        draft = self.engine.current
        pending = draft is not None and draft.dialogue.confirmation != 'DECLINED' and self.engine._saved is None
        new = proposal is not None or activated_planning(normalized)
        if (self.engine._saved is not None and not new and not other_pending
                and planning_control(text) == ConfirmationKind.CONFIRM):
            return f'Đã lưu kế hoạch. Mã kế hoạch là {self.engine._saved}.'
        if proposal is not None and pending:
            return 'Phiên đang có bản nháp kế hoạch. Hãy giữ hoặc hủy bản nháp trước khi lập kế hoạch mới.'
        if not pending and not new and _EXPLICIT_SAVE.search(normalized) and (
                planning_control(text) == ConfirmationKind.CONFIRM):
            return 'Phiên này chưa có bản dự thảo kế hoạch để lưu.'
        if not new and (not pending or other_pending or _OTHER_DOMAIN.search(normalized)):
            return None
        now = self.clock()
        try:
            if new:
                if proposal is None:
                    direct = self.direct_plan(text,now)
                    if direct is None:
                        if not context.claim_semantic_recovery():
                            return 'Bạn hãy nêu mục tiêu, số buổi, thời lượng và phạm vi ngày còn thiếu.'
                        direct = await self.engine.analyze(
                            text, activated=True, reference_time=now, request_context=context)
                    analysis, schedule = direct
                else:
                    analysis, schedule = proposal
                    context.check()
                    if analysis.raw_input != text:
                        raise ValueError('Planning proposal belongs to a different turn')
                if schedule.planning_type == 'free_time':
                    operation = analysis.operations[0].model_copy(update={'action':'query'})
                    return await self.read_availability(text,context,operation=operation,schedule=schedule)
                updated = await self.engine.propose(analysis, schedule, request_context=context,
                    expected_revision=draft.revision if draft else None)
                if reminder_offset is not None:
                    self.engine.set_reminder_offset(updated.revision, reminder_offset)
                    return format_draft(updated,max_slots=3) + f' Nhắc trước mỗi buổi {reminder_offset} phút, với xác nhận riêng sau khi lưu.'
                return format_draft(updated,max_slots=3)
            decision = native_decision or planning_control(text)
            accepts_conflict = bool(draft.conflict_proposal and planning_conflict_consent(text))
            if decision == ConfirmationKind.CONFIRM and draft.conflict_proposal and not accepts_conflict:
                return 'Phương án có lịch trùng. Bạn có muốn lưu dù trùng lịch không?'
            if decision == ConfirmationKind.CONFIRM or accepts_conflict:
                if native_decision is None:self.engine.confirm(draft.revision, text)
                else:self.engine.confirm(draft.revision, text, decision=native_decision)
                context.business_result = {'reference': ('planning', draft.dialogue.correlation_id,draft.revision),
                                           'status': 'UNKNOWN', 'backend': None}
                plan_id = await self.engine.save(draft.revision, reference_time=now, request_context=context)
                context.business_result.update(status='SUCCESS', backend={'plan_id': plan_id,
                                                'events': self.engine.saved_events})
                return await self.saved_response(draft,plan_id,context,tool_context,adapter)
            if decision in {ConfirmationKind.REJECT, ConfirmationKind.CANCEL}:
                context.business_result = {'reference': ('planning', draft.dialogue.correlation_id,draft.revision),
                                           'status': 'REJECTED', 'backend': None}
                return format_draft(self.engine.decline_pending(draft.revision, decision))
            if not _FOLLOWUP.search(normalized):
                return None
            if draft.dialogue.analysis.model == 'direct':
                return 'Bạn hãy nêu lại đề xuất với số buổi, thời lượng, ngày và khung giờ mới.'
            if not context.claim_semantic_recovery():
                return 'Bạn hãy nêu rõ buổi và thời gian cần đổi.'
            ordinal = _ORDINAL.search(normalized)
            if ordinal:
                token = ordinal[1]
                index = int(token) - 1 if token.isdecimal() else _ORDINALS.index(token)
                if not 0 <= index < len(draft.allocation.slots):
                    return 'Bạn muốn đổi buổi nào trong bản dự thảo hiện tại?'
                updated = await self.engine.revise_from_text(
                    draft.revision, draft.allocation.slots[index].activity.key, text,
                    reference_time=now, request_context=context)
            else:
                updated = await self.engine.revise_plan_from_text(
                    draft.revision, text, reference_time=now, request_context=context)
            return format_draft(updated,max_slots=3)
        except PlanningCommitError as error:
            if error.status in ('CONFLICT','INVALID','FORBIDDEN','NOT_FOUND') and getattr(context,'business_result',None):
                context.business_result.update(status='FAILED')
            if error.status == 'CONFLICT':
                return 'Backend từ chối lưu vì dữ liệu lịch hoặc kế hoạch đã đổi. Bạn muốn chỉnh bản dự thảo thế nào?'
            return 'Chưa nhận được xác nhận lưu từ Backend. Tôi không tự gửi lại thao tác.'
        except (UnderstandingError, BackendError, LocalLLMError, PermissionError, ValueError):
            return 'Tôi chưa thể xử lý lượt lập kế hoạch này. Bạn có thể nói rõ điều kiện hoặc phần cần sửa.'
