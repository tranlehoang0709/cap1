import asyncio
import time
import pytest
from types import SimpleNamespace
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


# How people say it: "xóa" as well as "hủy", and "buổi số 4" as well as "buổi 4".
@pytest.mark.parametrize('text,expected',[
    ('Hủy buổi 4 của kế hoạch Toán',('session',4)),
    ('Hủy buổi số 4 của kế hoạch Toán.',('session',4)),
    ('Xóa buổi số 4 của kế hoạch Toán.',('session',4)),
    ('Xoá buổi thứ 4 của kế hoạch Toán',('session',4)),
    ('Xóa phần còn lại của kế hoạch Toán',('remaining',None)),
    ('Hủy buổi một của kế hoạch Toán.',('session',1)),
    ('Hủy buổi số sáu của kế hoạch Toán.',('session',6)),
])
def test_plan_cancellation_words(text,expected):
    fields=CalendarVoiceWorkflow.saved_plan_cancellation_fields(text)
    assert (fields['cancel_scope'],fields.get('session_number'))==expected and fields['reference']=='Toán'


@pytest.mark.parametrize('text',['Xóa kế hoạch Toán','Xóa buổi số 4 lịch Toán','Xóa buổi số 4 của kế hoạch Toán được không?'])
def test_an_unclear_cancellation_is_left_alone(text):
    assert CalendarVoiceWorkflow.saved_plan_cancellation_fields(text) is None


# The spoken sentence must reach the cancellation workflow before the model in native mode.
@pytest.mark.parametrize('text,payload',[
    ('Xóa buổi số 4 của kế hoạch Toán.',{'reference':'Toán','cancel_scope':'session','session_number':4}),
    ('Hủy phần còn lại của kế hoạch Toán',{'reference':'Toán','cancel_scope':'remaining'}),
])
def test_native_voice_cancellation_prepares_without_the_model(text,payload):
    async def run():
        from types import SimpleNamespace
        from app.models.llm import ConversationKey
        from app.services.live_local import handle_local_voice_transcript
        flow=CalendarVoiceWorkflow()
        session=SimpleNamespace(valid=True,key=ConversationKey('1','session','2'),delegation_token='fixture')
        calls=[]
        class Adapter:
            def supports(self, tool):
                return True
            async def saved_plan_update(self,action,body,*_):
                calls.append((action,body))
                return {'pending_id':'proof','preview':dict(id='7',title='Toán',completed_sessions=3,
                    cancelling_sessions=1,tasks=1,events=1,reminders=1,queued_deliveries=1)}
        reply=await handle_local_voice_transcript(session,text,AudioContext(deadline=None),Adapter(),flow,'turn',
            native_mode=True,native_required=True)
        assert reply and calls==[('prepare',payload)],(reply,calls)
    asyncio.run(run())


class NamedPlans:
    """Backend that only knows the exact titles, like the real lookup."""

    def __init__(self, titles):
        self.titles, self.calls = titles, []

    def supports(self, tool):
        return tool in ('planning.commit', 'plan.query')

    async def execute(self, tool, *args, **kwargs):
        rows = [{'id': str(20 + i), 'title': title, 'status': 'active'} for i, title in enumerate(self.titles)]
        rows.append({'id': '99', 'title': 'đã hủy', 'status': 'cancelled'})
        return SimpleNamespace(status='SUCCESS', data={'plans': rows})

    async def saved_plan_update(self, action, payload, *_):
        self.calls.append((action, payload))
        if action == 'confirm':
            return {'id': '20', 'user_id': '1'}
        matches = [{'id': str(20 + i), 'title': title} for i, title in enumerate(self.titles)
                   if title == payload['reference']]
        if not matches:
            return {'matches': []}
        return {'pending_id': 'server-proof', 'preview': {
            'id': matches[0]['id'], 'title': matches[0]['title'], 'completed_sessions': 0, 'cancelling_sessions': 1,
            'tasks': 1, 'events': 1, 'reminders': 2, 'queued_deliveries': 0}}


def misheard(titles, *answers):
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-12-14T10:00:00+07:00'))
        context = TrustedToolContext('1', 'session', 'turn', device_id='2', dialogue_ready=True)
        request = AudioContext(deadline=time.monotonic() + 5)
        backend = NamedPlans(titles)
        replies = [await flow.start_saved_plan_cancellation(
            'Xóa buổi số 4 của kế hoạch học trăn màu.', context, backend, request)]
        for answer in answers:
            replies.append(await flow.continue_task_creation(answer, context, backend, request, other_pending=False))
        return replies, backend, flow.stop_snapshot(context, 'task')

    return asyncio.run(run())


def test_a_misheard_plan_name_offers_the_saved_plans_by_number():
    replies, backend, snapshot = misheard(['học tranh màu', 'ôn thi'], 'số 1')
    assert 'học trăn màu' in replies[0] and '1. học tranh màu; 2. ôn thi' in replies[0]
    assert 'đã hủy' not in replies[0]
    assert 'học tranh màu' in replies[1] and backend.calls[-1][1]['plan_id'] == '20'
    assert backend.calls[-1][1]['reference'] == 'học tranh màu'
    # Once a number is chosen the draft waits for yes or no, not for another number.
    assert 'selection_count' not in snapshot and snapshot['pending_id'] == 'server-proof'
    assert [action for action, _ in backend.calls].count('confirm') == 0


def test_the_chosen_plan_is_written_only_after_consent():
    replies, backend, _ = misheard(['học tranh màu', 'ôn thi'], 'số 1', 'Đồng ý')
    assert replies[2] == 'Đã hủy phạm vi đã xác nhận.'
    assert backend.calls[-1] == ('confirm', {'pending_id': 'server-proof', 'allow_conflict': False})


def test_without_saved_plans_the_reply_says_what_to_say():
    replies, _, snapshot = misheard([])
    assert snapshot is None
    # One example, for the thing the user tried, and it says nothing is waiting for a yes.
    assert 'Chưa thay đổi gì' in replies[0] and replies[0].count('“') == 1
    assert 'Xóa buổi số 1 của kế hoạch học trăn màu' in replies[0]


@pytest.mark.parametrize('said,example', [
    ('Thay đổi hạn kế hoạch tập đàn.', 'Thay đổi hạn kế hoạch A đến ngày 13 tháng 1 năm 2027'),
    ('Đổi tên kế hoạch tập đàn.', 'Đổi tên kế hoạch A thành tên mới'),
    ('Hủy kế hoạch tập đàn.', 'Xóa buổi số 1 của kế hoạch A'),
])
def test_the_spoken_example_matches_the_attempt(said, example):
    flow = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-12-14T10:00:00+07:00'))
    assert flow.plan_change_syntax(said=said).endswith(f'“{example}”.')

@pytest.mark.parametrize('command,field,value', [
    ('Thay đổi hạn kế hoạch hợp đàn đến ngày 28 tháng 1 năm 2027.', 'end_date', '2027-01-28'),
    ('Dời hạn kế hoạch hợp đàn đến ngày 28 tháng 1 năm 2027.', 'end_date', '2027-01-28'),
    ('Thay đổi deadline kế hoạch hợp đàn thành ngày 29 tháng 1 năm 2027.', 'end_date', '2027-01-29'),
    ('Đổi tên kế hoạch hợp đàn thành luyện piano.', 'title', 'luyện piano'),
])
def test_a_spoken_plan_change_is_read_without_the_model(command, field, value):
    from app.models.llm import ConversationKey
    from app.services.live_local import handle_local_voice_transcript

    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-12-14T10:00:00+07:00'))
        session = SimpleNamespace(valid=True, key=ConversationKey('1', 'session', '2'), delegation_token='fixture')
        backend = NamedPlans(['tập đàn', 'ôn thi'])
        reply = await handle_local_voice_transcript(
            session, command, AudioContext(deadline=None), backend, flow, 'ws',
            native_mode=True, native_required=True)
        assert '1. tập đàn; 2. ôn thi' in reply, reply
        sent = backend.calls[0][1]
        # The retry with "kế hoạch ..." rewrites the same payload, so only the name's tail is fixed.
        assert set(sent) == {'reference', field} and sent[field] == value and sent['reference'].endswith('hợp đàn')

    asyncio.run(run())


@pytest.mark.parametrize('text', [
    'Đổi hạn kế hoạch tập đàn đến ngày 28 được không?', 'Tiến độ kế hoạch tập đàn thế nào?',
    'Đổi kế hoạch tập đàn mỗi buổi thành 45 phút.',
])
def test_other_sentences_about_a_plan_still_go_to_the_model(text):
    assert not CalendarVoiceWorkflow().saved_plan_change_command(text)


# Board 18/12: STT keeps "buổi một" as a word; the move was read as a rearrange and refused.
@pytest.mark.parametrize('number',['một','1'])
def test_board_18_12_a_session_move_with_a_spoken_number_word(number):
    async def run():
        workflow = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-12-18T01:30:00+07:00'))
        context = TrustedToolContext('4', 'session', 'turn', device_id='3', dialogue_ready=True)
        request = AudioContext(deadline=time.monotonic()+5)
        calls = []

        class Adapter:
            def supports(self, tool):
                return tool == 'planning.commit'

            async def saved_plan_update(self, action, payload, *_):
                calls.append((action, payload))
                if not payload.get('plan_id'):
                    return {'matches':[{'id':'14', 'title':'ôn thi cuối kỳ', 'start_date':'2026-12-20'}]}
                return {'pending_id':'p', 'preview':{'id':'14', 'moved_sessions':1, 'moved_tasks':1,
                                                       'conflicting_sessions':[], 'suggest_alternative':False}}

        entities = SimpleNamespace(reschedule_requested=True, target_query='ôn thi cuối kỳ', end=object(),
                                   deadline=None, duration_minutes=None, session_count=None, start=None,
                                   recurrence=None, sessions_per_week=None, preferred_period=None)
        command = f'Dời buổi {number} của kế hoạch ôn thi cuối kỳ sang ngày 23 tháng 12 năm 2026 từ 6 giờ sáng đến 7 giờ sáng.'
        reply = await workflow.start_saved_plan_update(command, context, Adapter(), request,
                                                       operation=SimpleNamespace(entities=entities))
        assert 'tách' not in reply and 'chọn số' in reply
        reply = await workflow.continue_task_creation('số 1', context, Adapter(), request, other_pending=False)
        assert 'đồng ý' in reply.lower()
        change = calls[-1][1]
        assert change['session_number'] == 1 and change['plan_id'] == '14'
        assert change['starts_at'].startswith('2026-12-23T06:00') and change['ends_at'].startswith('2026-12-23T07:00')

    asyncio.run(run())
