import asyncio
import time
from datetime import datetime

from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow


def test_saved_plan_change_requires_selection_and_confirmation():
    async def run():
        workflow = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-12-03T10:00:00+07:00'))
        context = TrustedToolContext('1', 'session', 'turn', device_id='2', dialogue_ready=True)
        request = AudioContext(deadline=time.monotonic()+5)
        calls = []

        class Adapter:
            def supports(self, tool):
                return tool == 'planning.commit'

            async def saved_plan_update(self, action, payload, *_):
                calls.append((action, payload))
                if action == 'confirm':
                    return {'id':'8', 'user_id':'1'}
                if not payload.get('plan_id'):
                    return {'matches':[
                        {'id':'7', 'title':'Toán', 'start_date':'2026-12-04'},
                        {'id':'8', 'title':'Toán', 'start_date':'2026-12-05'},
                    ]}
                return {'pending_id':'server-proof', 'preview':{
                    'id':'8', 'moved_sessions':1, 'moved_tasks':1,
                    'conflicting_sessions':['11'], 'suggest_alternative':True,
                }}

        adapter = Adapter()
        command = 'Dời buổi 2 của kế hoạch Toán sang ngày 6 tháng 12 năm 2026 từ 10 giờ sáng đến 11 giờ sáng'
        reply = await workflow.start_saved_plan_update(command,context,adapter,request)
        assert 'chọn số' in reply
        reply = await workflow.continue_task_creation('số 2',context,adapter,request,other_pending=False)
        assert 'trùng lịch' in reply and '10:00' in reply and '11:00' in reply
        assert calls[-1][1]['plan_id']=='8'
        assert calls[-1][1]['session_number']==2
        reply = await workflow.continue_task_creation('Đồng ý',context,adapter,request,other_pending=True)
        assert 'yêu cầu đang chờ khác' in reply
        assert len(calls)==2
        assert 'trùng' in await workflow.continue_task_creation('Đồng ý',context,adapter,request,other_pending=False)
        assert await workflow.continue_task_creation('Đồng ý lưu dù trùng lịch',context,adapter,request,other_pending=False)=='Đã cập nhật kế hoạch.'
        assert calls[-1] == ('confirm', {'pending_id':'server-proof','allow_conflict':True})
        assert await workflow.continue_task_creation('Đồng ý',context,adapter,request,other_pending=False) is None

    asyncio.run(run())

def test_rescheduling_reuses_allocator_with_order_scope_and_unchanged_durations():
    from datetime import time as clock, timedelta
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo
    from app.models.llm import ConversationKey
    from app.personal_assistant.planning import PlanningEngine
    from app.personal_assistant.planning_engine import Habit, Interval, PlanningContext

    async def run():
        zone = ZoneInfo('Asia/Ho_Chi_Minh')
        now = datetime(2026,12,3,8,tzinfo=zone)
        key = ConversationKey('1','test','2')
        selected = set()
        exhausted = False
        busy = Interval(now,now+timedelta(days=1))
        class Reader:
            async def read(self, _session, period, _request, *, replacing):
                selected.clear()
                selected.update(replacing)
                return PlanningContext(key,busy=(period if exhausted else busy,),
                                       habits=(Habit('habit.item.1','Toán','EVENING'),),
                                       wake_time=clock(8),sleep_time=clock(22))
        snapshot = dict(title='Toán',start='2026-12-01',end='2026-12-18',inclusive_end=True,sessions=[])
        for i in range(1,11):
            old = datetime(2026,12,i,9,tzinfo=zone)
            end = old+timedelta(minutes=30+i)
            snapshot['sessions'].append(dict(number=i,task_id=str(i),title=f'Buổi {i}',
                due_at=end.isoformat(),status='completed' if i<=3 else 'pending',
                event=dict(id=f'event-{i}',start_at=old.isoformat(),end_at=end.isoformat())))
        engine = PlanningEngine(SimpleNamespace(key=key,valid=True),Reader())
        args = dict(reference=now,zone=zone,request_context=AudioContext(deadline=None))
        slots, error = await engine.reschedule_saved(snapshot,**args)
        assert not error and [s['task_id'] for s in slots]==list(map(str,range(4,11)))
        assert selected=={f'event-{i}' for i in range(4,11)}
        assert datetime.fromisoformat(slots[0]['starts_at']).astimezone(zone).hour >= 18
        for slot in slots:
            duration=datetime.fromisoformat(slot['ends_at'])-datetime.fromisoformat(slot['starts_at'])
            assert duration==timedelta(minutes=30+int(slot['task_id']))
        slots, error = await engine.reschedule_saved(snapshot,**args,from_day='2026-12-07',required_period='MORNING')
        assert not error and [s['task_id'] for s in slots]==['7','8','9','10']
        assert selected=={f'event-{i}' for i in range(7,11)}
        assert all(datetime.fromisoformat(s['starts_at']).astimezone(zone).hour<12 for s in slots)
        exhausted = True
        slots,error = await engine.reschedule_saved(snapshot,**args)
        assert slots==() and '7 buổi' in error
    asyncio.run(run())

def test_intelligent_voice_preview_sends_verified_slots_and_reject_does_not_commit():
    async def run():
        workflow = CalendarVoiceWorkflow(clock=lambda:datetime.fromisoformat('2026-12-03T09:00:00+07:00'))
        context = TrustedToolContext('1','session','turn',device_id='2',dialogue_ready=True)
        req = AudioContext(deadline=None)
        calls = []
        slots = ({'task_id':'11','starts_at':'2026-12-07T09:00:00+07:00','ends_at':'2026-12-07T10:00:00+07:00'},)
        class Adapter:
            def supports(self, name):
                return True
            async def saved_plan_update(self, action, payload, *_):
                calls.append((action,payload))
                if payload.get('snapshot_only'):
                    return {'id':'7','version':'a'*64}
                if action=='confirm':
                    assert payload=={'pending_id':'proof','rejected':True}
                    return {'rejected':True}
                assert action=='prepare'
                return {'pending_id':'proof','preview':dict(id='7',moved_sessions=1,moved_tasks=1,
                                                           conflicting_sessions=[],suggest_alternative=False)}
        class Engine:
            async def reschedule_saved(self,snapshot,**kwargs):
                assert snapshot['id']=='7'
                assert kwargs['from_day']=='2026-12-07' and kwargs['required_period']=='MORNING'
                return slots,None
        adapter=Adapter()
        question = await workflow.start_saved_plan_update(
            'Xếp lại kế hoạch Toán từ ngày 7 tháng 12 năm 2026 vào buổi sáng',
            context,adapter,req,planning_engine=Engine())
        assert 'xếp lại 1 buổi' in question
        assert calls[-1][1]['slots']==list(slots) and calls[-1][1]['source_version']=='a'*64
        await workflow.continue_task_creation('Không đồng ý',context,adapter,req,other_pending=False)
        assert not workflow.has_task_draft(context)
        assert [action for action,_ in calls]==['prepare','prepare','confirm']
    asyncio.run(run())

def test_saved_plan_cancellation_preview_and_rejection_are_separate_from_plan_mutation():
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda:datetime.fromisoformat('2026-12-03T09:00:00+07:00'))
        ctx = TrustedToolContext('1','session','turn',device_id='2',dialogue_ready=True)
        req = AudioContext(deadline=None)
        calls = []
        class Adapter:
            def supports(self, tool):
                return True
            async def saved_plan_update(self,action,payload,*_):
                calls.append((action,payload))
                if action=='confirm':
                    assert payload.get('rejected')
                    return {'rejected':True}
                return {'pending_id':'proof','preview':dict(id='7',title='Toán',completed_sessions=3,
                    cancelling_sessions=1,tasks=1,events=1,reminders=1,queued_deliveries=1)}
        adapter=Adapter()
        assert await flow.start_saved_plan_cancellation('Hủy bản nháp kế hoạch',ctx,adapter,req) is None
        reply=await flow.start_saved_plan_cancellation('Hủy buổi 4 của kế hoạch Toán',ctx,adapter,req)
        assert 'Giữ 3 buổi' in reply and 'vẫn đến' in reply
        assert calls==[('prepare',{'reference':'Toán','cancel_scope':'session','session_number':4})]
        assert 'Đã hủy đề xuất' in await flow.continue_task_creation('Không đồng ý',ctx,adapter,req,other_pending=False)
        assert not flow.has_task_draft(ctx)
    asyncio.run(run())
