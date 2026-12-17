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


_SESSION_STATES={'completed':'đã xong','scheduled':'chưa làm','pending':'chưa làm','in_progress':'đang làm',
                 'missed':'bỏ lỡ','cancelled':'đã hủy','skipped':'bỏ qua'}

class PlanningVoiceFlow:
    def __init__(self, engine, *, clock=lambda: datetime.now(_ZONE), calendar=None):
        self.engine = engine
        self.clock = clock
        self.calendar = calendar

    def describe_sessions(self, number=None, *, window=None, attribute='sessions'):
        draft=self.engine.current
        if not draft or self.engine._saved is not None or draft.dialogue.confirmation=='DECLINED':
            return 'Không có bản nháp kế hoạch đang chờ.'
        if not draft.allocation.slots:
            return format_draft(draft,max_slots=0)
        if attribute in ('completed','unfinished','progress'):
            return 'Bản nháp chưa có kết quả thực hiện.'
        zone=ZoneInfo(draft.dialogue.analysis.timezone)
        rows=[]
        for index,slot in enumerate(draft.allocation.slots,1):
            start,end=slot.interval.start.astimezone(zone),slot.interval.end.astimezone(zone)
            if number and index!=number:continue
            if window and not (start<window[1] and end>window[0]):continue
            if attribute=='next_session' and start<self.clock():continue
            line=f'Buổi {index}: {start:%d/%m/%Y %H:%M} đến {end:%H:%M}'
            if draft.reminder_offset is not None:
                line+=f', dự kiến nhắc lúc {start-timedelta(minutes=draft.reminder_offset):%d/%m %H:%M}'
            elif attribute=='reminders':
                line+=', chưa đặt nhắc nhở'
            rows.append((start,line))
        if not rows:return 'Không có buổi phù hợp trong bản nháp.'
        if attribute=='next_session':rows=[min(rows)]
        return 'Bản nháp: '+'; '.join(line for _,line in rows)

    async def native_operation(self, analysis, context, *, tool_context, adapter):
        try:
            return await self._native_operation(analysis,context,tool_context=tool_context,adapter=adapter)
        except (BackendError,PermissionError,TimeoutError):
            return 'Chưa xác minh được dữ liệu hoặc quyền Planning. Chưa lưu thay đổi; bản nháp hợp lệ vẫn được giữ.'

    async def _native_operation(self, analysis, context, *, tool_context, adapter):
        """Registry-validated semantics reuse the one engine and saved-plan workflow."""
        from dataclasses import replace
        from app.personal_assistant.planning_semantic import PlanningSemantic,_PlanningDetails,_dates,_clock
        from app.personal_assistant.schema import Interpretation
        operation=analysis.operations[0]
        current=self.engine.current
        metadata=operation.planning or {}
        reference=operation.entities.target_query
        referenced_id=None
        referenced_result=None
        draft_read=operation.action=='query' and (metadata.get('source')=='draft' or (
            not metadata.get('source') and not reference and not metadata.get('reference_text')
            and current and self.engine._saved is None and current.dialogue.confirmation!='DECLINED'))
        if operation.action=='query' and not draft_read and not reference and (
                metadata.get('source')=='recent' or
                (metadata.get('session_number') and not metadata.get('reference_text') and not metadata.get('source'))):
            _,recent=self.calendar._recent_item(tool_context,None,'plan')
            if recent:
                referenced_id=str(recent['id'])
            elif metadata.get('source')=='recent' and (metadata.get('reference_text') or metadata.get('session_number')
                    or re.search(r'\b(?:vừa|đó|này|ấy|kia|trên)\b',operation.source_text or '',re.I)):
                return 'Bạn muốn xem kế hoạch tên gì? Phiên này chưa xác định được kế hoạch vừa nhắc.'
            # "Kế hoạch của mình tiến độ sao rồi" with nothing read before: every plan of this user, read only.
        if metadata.get('reference_text') and not draft_read and not referenced_id:
            _,item=self.calendar._recent_item(tool_context,self.calendar._command(metadata['reference_text']),'plan')
            from types import SimpleNamespace
            referenced_result=await adapter.execute('plan.query',SimpleNamespace(reference=None,include_sessions=operation.action=='query'),tool_context,
                operation_id='op1',request_context=context)
            plans=(referenced_result.data or {}).get('plans',[]) if referenced_result.status=='SUCCESS' else []
            if item is None:
                # A native selector may quote a concrete name in reference_text.
                # Resolve only an exact, unique owned name; pronouns still need
                # the verified conversation snapshot and never select by guess.
                matches=[p for p in plans if str(p.get('user_id'))==tool_context.user_id
                    and self.calendar._command(p['title'])==self.calendar._command(metadata['reference_text'])]
                if len(matches)!=1:return 'Bạn hãy chọn kế hoạch trong danh sách vừa xem hoặc nêu rõ tên kế hoạch.'
                item=matches[0]
            matched=next((p for p in plans if str(p.get('id'))==str(item['id'])
                and str(p.get('user_id'))==tool_context.user_id),None)
            if not matched:return 'Kế hoạch vừa nhắc chưa được Backend xác minh trong phiên này. Bạn muốn chọn kế hoạch nào?'
            referenced_id=str(matched['id']);reference=matched['title']
        if operation.action=='query':
            from types import SimpleNamespace
            attr=metadata.get('attribute','summary')
            # "Gồm những buổi/ngày nào" asks for the sessions, not the progress summary.
            if attr=='summary' and re.search(r'\b(?:gom|co) (?:nhung|cac) (?:buoi|ngay)\b|\b(?:buoi|ngay) nao\b|\b(?:cac|nhung|danh sach) buoi\b',
                                             self.calendar._fold(operation.source_text)):attr='sessions'
            window=None
            if metadata.get('period_text'):
                raw=metadata['period_text']
                window=self.calendar._pa08_window(self.calendar._fold(raw),raw,default_today=False)
                if not window:return 'Bạn muốn xem kế hoạch trong ngày hoặc khoảng thời gian nào?'
            number=metadata.get('session_number')
            if draft_read:
                return self.describe_sessions(number,window=window,attribute=attr)
            session_attributes=('sessions','next_session','unfinished','completed','reminders')
            # Resolve the grounded display name against owned records below;
            # Backend substring filtering cannot normalize a plan category prefix.
            result=referenced_result or await adapter.execute('plan.query',SimpleNamespace(reference=None,
                include_sessions=bool(window) or attr in session_attributes),tool_context,
                operation_id='op1',request_context=context)
            if result.status!='SUCCESS':return 'Chưa truy xuất được kế hoạch từ Backend.'
            plans=(result.data or {}).get('plans',[])
            target=reference
            said=self.calendar._fold(operation.source_text)
            # "kế hoạch của mình" or "tiến độ sao rồi" names no plan.
            if target and not set(self.calendar._fold(target).split())-set(
                    'ke hoach cua minh toi tien do sao roi the nao cac nay'.split()):
                target=None
            if referenced_id:plans=[p for p in plans if str(p.get('id'))==referenced_id and str(p.get('user_id'))==tool_context.user_id]
            elif target:
                norm_plan = lambda s: re.sub(r'^ke hoach\s+', '', self.calendar._fold(s)).strip()
                t_norm = norm_plan(target)
                plans = [p for p in plans if t_norm and norm_plan(p.get('title', '')) and
                    ((' '+norm_plan(p['title'])+' ') in (' '+t_norm+' ') or
                     (' '+t_norm+' ') in (' '+norm_plan(p['title'])+' '))]
                exact=[p for p in plans if norm_plan(p['title'])==t_norm]
                plans=exact or plans
            status=metadata.get('status')
            # A status the user did not speak of must not empty the answer.
            if status and not re.search(r'\b(?:xong|hoan thanh|huy|dang)\b', said):status=None
            if status:plans=[p for p in plans if p.get('status')==status]
            else:plans=[p for p in plans if p.get('status')!='cancelled']
            if attr=='overdue':plans=[p for p in plans if p.get('end_date') and p['end_date']<self.clock().date().isoformat() and p.get('status')=='active']
            if window:
                left,right=window[:2]
                if attr in ('deadline','overdue'):
                    plans=[p for p in plans if p.get('end_date') and left.date().isoformat()<=p['end_date']<=(right-timedelta(microseconds=1)).date().isoformat()]
                else:
                    def in_window(session):
                        raw=session.get('starts_at') or session.get('due_at')
                        if not raw:return False
                        start=datetime.fromisoformat(raw.replace('Z','+00:00'))
                        end=datetime.fromisoformat(session['ends_at'].replace('Z','+00:00')) if session.get('ends_at') else start+timedelta(microseconds=1)
                        return start<right and end>left
                    plans=[{**p,'sessions':[s for s in p.get('sessions',[]) if in_window(s)]} for p in plans]
                    if not target:plans=[p for p in plans if p['sessions']]
                    if attr=='summary':attr='sessions'
            if not plans:
                self.calendar.forget_recent_query(tool_context)
                return 'Không tìm thấy kế hoạch phù hợp trong phạm vi truy vấn.'
            if (len(plans)>1 or not target) and attr not in (*session_attributes,'deadline') and not (window and attr=='progress'):
                self.calendar.remember_recent_query(tool_context,'plan',plans)
                states={'active':'đang thực hiện','completed':'hoàn thành','cancelled':'bị hủy','paused':'tạm dừng','draft':'bản nháp'}
                return 'Kế hoạch: '+'; '.join(f"{p['title']}, {states.get(p['status'],p['status'])}, tiến độ {p.get('progress_percent',0)}%" for p in plans[:10])
            self.calendar.remember_recent_query(tool_context,'plan',plans)
            if window and attr=='progress':
                return '; '.join(f"{p['title']}, trong khoảng bạn hỏi: {sum(s.get('status')=='completed' for s in p.get('sessions',[]))}/{len(p.get('sessions',[]))} buổi hoàn thành" for p in plans)
            if attr in session_attributes:
                if (number or target) and len(plans)>1:
                    return 'Bạn muốn xem kế hoạch nào: '+', '.join(p['title'] for p in plans[:10])+'?'
                sessions=[{**s,'plan_title':p['title']} for p in plans for s in p.get('sessions',[])]
                if number:sessions=[s for s in sessions if str(s.get('session_number'))==str(number)]
                if attr=='completed':sessions=[s for s in sessions if s.get('status')=='completed']
                elif attr in ('unfinished','next_session'):sessions=[s for s in sessions if s.get('status') not in ('completed','cancelled')]
                if attr=='next_session':sessions=sorted([s for s in sessions if s.get('starts_at') and datetime.fromisoformat(s['starts_at'].replace('Z','+00:00'))>=self.clock()],key=lambda s:s['starts_at'])[:1]
                if not sessions:return 'Không có buổi phù hợp với thông tin bạn hỏi.'
                def spoken(value):
                    return (datetime.fromisoformat(value.replace('Z','+00:00'))
                        .astimezone(ZoneInfo(self.calendar.timezone)).strftime('%d/%m/%Y %H:%M')) if value else 'chưa đặt giờ'
                def timing(session):
                    if session.get('starts_at'):
                        end=spoken(session.get('ends_at'));begin=spoken(session['starts_at'])
                        return f"{begin} đến {end[11:] if end[:10]==begin[:10] else end}"
                    return 'hạn '+spoken(session['due_at']) if session.get('due_at') else 'chưa đặt giờ'
                lines=[]
                for s in sessions:
                    named=s.get('title') and s.get('title')!=s['plan_title']
                    line=(f"buổi {s.get('session_number')}" if len(plans)==1 else f"{s['plan_title']}, buổi {s.get('session_number')}")+(f": {s['title']}" if named else '')+f", {timing(s)}, {_SESSION_STATES.get(s.get('status'),s.get('status'))}"
                    if attr=='reminders':
                        event=s.get('event_id')
                        result=await adapter.reminder_exchange('query',{'event_id':str(event)},tool_context,context) if event else None
                        items=(result or {}).get('items')
                        if not isinstance(items,list) or result.get('total',len(items))>len(items):
                            line+=', chưa xác minh được nhắc nhở'
                        else:
                            times=[spoken(r['remind_at']) for r in items if str(r.get('event_id'))==str(event)
                                   and r.get('status')!='cancelled' and r.get('remind_at')]
                            line+=', nhắc lúc '+', '.join(times) if times else ', không có nhắc nhở trong kết quả'
                    lines.append(line)
                return (f"Kế hoạch {plans[0]['title']}: " if len(plans)==1 else '')+'; '.join(lines)+'.'
            if attr=='deadline':return '; '.join(f"Kế hoạch {p['title']}, hạn kết thúc {p.get('end_date') or p.get('target_end_at') or 'chưa đặt'}." for p in plans)
            plan=plans[0]
            return f"Kế hoạch {plan['title']}: {plan.get('completed_sessions',0)}/{plan.get('total_sessions',0)} buổi hoàn thành, tiến độ {plan.get('progress_percent',0)}%, hạn {plan.get('end_date') or 'chưa đặt'}."
        if operation.action=='create':
            details=_PlanningDetails.model_validate(operation.planning or {'planning_type':'date_range'})
            incoming,schedule=PlanningSemantic.validate_proposal(
                Interpretation(scope='pa',operations=[operation.model_copy(deep=True)]),details,
                operation.source_text,self.clock(),analysis.timezone,analysis.model)
            if current and self.engine._saved is None and current.dialogue.confirmation!='DECLINED':
                previous=current.dialogue.analysis.operations[0]
                values=previous.entities.model_dump(exclude_none=True,exclude_defaults=True)
                values.update(incoming.operations[0].entities.model_dump(exclude_none=True,exclude_defaults=True))
                operation=incoming.operations[0].model_copy(update={'entities':Entities.model_validate(values),
                    'source_text':previous.source_text+'\n'+operation.source_text})
                incoming=incoming.model_copy(update={'operations':[operation],'raw_input':operation.source_text})
                patch=details.model_fields_set
                schedule=replace(current.schedule,**{k:getattr(schedule,k) for k in (
                    'required_period','wake_time','sleep_time','required_window','forbidden','activities','consider_conflicts')
                    if {'required_period':'required_period','wake_time':'wake_evidence','sleep_time':'sleep_evidence',
                        'required_window':'required_window','forbidden':'excluded','activities':'activities',
                        'consider_conflicts':'conflict_evidence'}[k] in patch})
            updated=await self.engine.propose(incoming,schedule,request_context=context,
                expected_revision=current.revision if current else None)
            return format_draft(updated,max_slots=0)
        if not self.calendar or not adapter.supports('planning.commit'):
            return 'Phiên này chưa có quyền thay đổi kế hoạch.'
        entities=operation.entities
        if not reference:return 'Bạn muốn thao tác với kế hoạch nào?'
        if not referenced_id:
            reference=re.sub(r'^(?:kế\s+hoạch|ke\s+hoach)\s+','',reference.strip(' "“”'),flags=re.I).strip() or reference
        if self.calendar.has_task_draft(tool_context):return 'Bạn hãy xử lý đề xuất kế hoạch đang chờ trước.'
        fields={'reference':reference}
        if referenced_id:fields['plan_id']=referenced_id
        metadata=operation.planning or {}
        if operation.action in ('cancel','delete'):
            if metadata.get('session_number'):
                fields.update(cancel_scope='session',session_number=metadata['session_number'])
            elif metadata.get('scope_text'):
                if metadata.get('cancel_scope')=='remaining':
                    fields['cancel_scope']='remaining'
                else:
                # Reuse cancellation scope interpretation owned by the existing workflow.
                    reply=await self.calendar.start_saved_plan_cancellation(operation.source_text,tool_context,adapter,context)
                    if reply is not None:return reply
                    return 'Bạn muốn hủy một buổi hay phần còn lại? Các buổi đã hoàn thành được giữ nguyên.'
            else:
                return (f'Bạn muốn hủy buổi số mấy hay phần còn lại? Hãy nói cả câu, ví dụ '
                        f'“Hủy phần còn lại của kế hoạch {reference}”.')
        else:
            if entities.reschedule_requested:
                return await self.calendar.start_saved_plan_update(operation.source_text,tool_context,adapter,context,
                    operation=operation,planning_engine=self.engine,
                    **({'verified_target':{'id':referenced_id,'title':reference}} if referenced_id else {}))
            if not metadata.get('session_number'):
                fields.update({k:v for k,v in (('title',entities.title),('description',entities.content)) if v is not None})
            if metadata.get('session_number'):
                raw=operation.source_text
                parsed=self.calendar._parse(raw,partial=True,operation='update')
                if not all(parsed.get(k) for k in ('date','starts_at','ends_at')):
                    if not entities.start or not entities.end:return 'Bạn hãy nêu ngày và cả giờ bắt đầu, kết thúc của buổi cần dời.'
                    return 'Ngày giờ của buổi cần dời chưa rõ.'
                fields.update(session_number=metadata['session_number'],starts_at=parsed['starts_at'],ends_at=parsed['ends_at'])
            else:
                for name,value in (('start_date',entities.start),('end_date',entities.end or entities.deadline)):
                    if value:
                        if value.time or _clock(value.raw):
                            return 'Thông tin có giờ cụ thể. Bạn muốn dời buổi số mấy, hay xếp lại lịch của kế hoạch? Chưa thay đổi dữ liệu.'
                        day=_dates(value,self.clock(),is_end=name=='end_date')
                        if not day.date:return 'Ngày thay đổi chưa rõ. Kế hoạch chưa thay đổi.'
                        fields[name]=day.date
            if entities.session_count is not None:
                snapshot=await adapter.saved_plan_update('prepare',{'reference':reference,'snapshot_only':True},tool_context,context)
                if not snapshot or not snapshot.get('version'):return 'Chưa xác định duy nhất được kế hoạch cần đổi số buổi.'
                slots,removed,reason=await self.engine.resize_saved(snapshot,entities.session_count,
                    reference=self.clock(),zone=_ZONE,request_context=context)
                if reason:return reason
                fields.update(total_sessions=entities.session_count,additional_sessions=list(slots),
                    remove_session_ids=list(removed),source_version=snapshot['version'])
            if len(fields)==1:
                fallback=await self.calendar.start_saved_plan_update(
                    operation.source_text,tool_context,adapter,context,
                    operation=None,planning_engine=self.engine,
                    **({'verified_target':{'id':referenced_id,'title':reference}} if referenced_id else {}))
                if fallback is not None:return fallback
                return 'Bạn muốn thay đổi tên, deadline hay lịch thực hiện nào?' + self.calendar.plan_change_syntax(reference)
        draft={'created':self.calendar._now(),'saved_plan':fields}
        self.calendar._task_drafts[self.calendar._key(tool_context)]=draft
        return await self.calendar._prepare_saved_plan(draft,tool_context,adapter,context,planning_engine=self.engine)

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
        if self.calendar and tool_context and plan_id:
            self.calendar.remember_recent_query(tool_context,'plan',[{'id':plan_id,'title':draft.dialogue.analysis.operations[0].entities.title or ''}])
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
            saved_id = self.engine._saved
            self.engine._saved = None
            return f'Đã lưu kế hoạch. Mã kế hoạch là {saved_id}.'
        if proposal is not None and pending and not draft.allocation.missing:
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
                    return format_draft(updated,max_slots=0) + f' Nhắc trước mỗi buổi {reminder_offset} phút, với xác nhận riêng sau khi lưu.'
                return format_draft(updated,max_slots=0)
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
            return format_draft(updated,max_slots=0)
        except PlanningCommitError as error:
            if error.status in ('CONFLICT','INVALID','FORBIDDEN','NOT_FOUND') and getattr(context,'business_result',None):
                context.business_result.update(status='FAILED')
            if error.status == 'CONFLICT':
                return 'Backend từ chối lưu vì dữ liệu lịch hoặc kế hoạch đã đổi. Bạn muốn chỉnh bản dự thảo thế nào?'
            return 'Chưa nhận được xác nhận lưu từ Backend. Tôi không tự gửi lại thao tác.'
        except (UnderstandingError, BackendError, LocalLLMError, PermissionError, ValueError):
            return 'Tôi chưa thể xử lý lượt lập kế hoạch này. Bạn có thể nói rõ điều kiện hoặc phần cần sửa.'
