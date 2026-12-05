"""PA-23 acceptance via the production post-STT dispatcher, isolated adapters."""
import asyncio
from copy import deepcopy
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from app.models.llm import ConversationKey
from app.models.audio import AudioError, ErrorCode
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.planning import PlanningEngine
from app.personal_assistant.planning_context import PlanningCommitError
from app.personal_assistant.planning_engine import PlanningContext
from app.personal_assistant.schema import Analysis, Entities, Operation, Temporal
from app.personal_assistant.tool_boundary import BackendToolReply
from app.personal_assistant.execution_contracts import BackendReceipt
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from app.services.planning_voice import PlanningVoiceFlow

ZONE = ZoneInfo('Asia/Ho_Chi_Minh')
NOW = datetime(2030, 12, 3, 8, tzinfo=ZONE)
KEY = ConversationKey('7', 'multi', '9')


class Fixture:
    def __init__(self, operations):
        self.session = SimpleNamespace(key=KEY, valid=True, delegation_token='fixture')
        self.calendar = CalendarVoiceWorkflow(clock=lambda: NOW)
        self.operations = operations
        self.text = ' và '.join(op.source_text for op in operations)
        self.analysis = Analysis(raw_input=self.text,scope='pa',operations=operations,
                                 model='fixture',timezone=ZONE.key,reference_time=NOW)
        self.analyzer_calls = 0
        self.calls = []
        self.pending = {}
        self.events = {}
        self.reminders = []
        self.fail_reminder = set()
        self.unknown_reminder = set()
        self.unknown_task = False
        self.plan_fail = False
        self.adapter = BackendScheduleAdapter('http://unused.invalid','fixture',delegation_provider=self.token)
        self.adapter._task_write_exchange = self.task_exchange
        self.adapter.reminder_exchange = self.reminder_exchange
        self.adapter.reminder_notify_ready = True
        self.plan_count = 0
        fixture = self

        class Reader:
            saved_events = ()

            async def read(self, session, period, request_context):
                assert session.key == KEY
                return PlanningContext(KEY,source_version='a'*64,wake_time=time(7),sleep_time=time(22))

            async def commit(self, session, proposal, request_context):
                fixture.plan_count += 1
                if fixture.plan_fail:
                    raise PlanningCommitError('CONFLICT')
                rows = [dict(id=str(100+i),title=title,starts_at=start.isoformat(),
                             ends_at=end.isoformat(),version='b'*64,status='scheduled')
                        for i,(title,start,end) in enumerate(proposal.sessions)]
                fixture.events = {row['id']:row for row in rows}
                self.saved_events = tuple(rows)
                return '50'

        self.flow = PlanningVoiceFlow(PlanningEngine(self.session,Reader()),
                                     clock=lambda:NOW,calendar=self.calendar)

    async def analyze(self,*args,**kwargs):
        self.analyzer_calls += 1
        assert self.analyzer_calls == 1, 'Confirmation must not reanalyze the original request'
        return self.analysis

    async def token(self,*args):
        return 'fixture'

    async def say(self,text=None,session=None):
        return await handle_local_voice_transcript(session or self.session,text or self.text,
            AudioContext(deadline=None),self.adapter,self.calendar,KEY.session_id,
            planning_flow=self.flow,understanding=self)

    async def task_exchange(self,action,payload,context,*args,**kwargs):
        assert (context.user_id,context.session_id,context.device_id)==('7','multi','9')
        self.calls.append((action,deepcopy(payload)))
        if action=='create-prepare':
            key=str(UUID(int=len(self.pending)+1))
            self.pending[key]=deepcopy(payload)
            return {'pending_id':key}
        assert action=='create-confirm'
        if self.unknown_task and len([a for a,_ in self.calls if a==action])==1:
            raise TimeoutError('Unknown write')
        body=self.pending[payload['pending_id']]
        return dict(id=str(len(self.calls)),user_id='7',title=body['title'],status='pending',
                    priority=body.get('priority','MEDIUM'),due_at=body['due_at'],parent_task_id=None)

    async def reminder_exchange(self,action,payload,context,*args):
        assert context.user_id=='7' and context.device_id=='9'
        self.calls.append((action,deepcopy(payload)))
        if action=='events':
            assert set(payload)=={'event_id'}, 'No name lookup for just-created plan events'
            return {'items':[deepcopy(self.events[payload['event_id']])]}
        if action=='query':return {'items':[]}
        if action=='create-prepare':
            key='r-'+payload['event_id'];self.pending[key]=deepcopy(payload)
            return {'pending_id':key}
        if action=='create-reject':return {'rejected':True}
        assert action=='create-confirm'
        body=self.pending[payload['pending_id']]
        if body['event_id'] in self.unknown_reminder:raise TimeoutError('Unknown reminder result')
        if body['event_id'] in self.fail_reminder:return {'conflict':True}
        event=self.events[body['event_id']]
        row=dict(id=str(len(self.reminders)+1),user_id='7',event_id=event['id'],channel='BOTH',
                 status='pending',remind_at=(datetime.fromisoformat(event['starts_at'])-
                 timedelta(minutes=body['offset_minutes'])).isoformat(),
                 deliveries=[{'channel':'WEB'},{'channel':'VOICE','device_id':'9'}])
        self.reminders.append(row)
        return row


def task(index,title):
    text=f'Tạo công việc {title} hạn ngày 06/12/2030 lúc 9 giờ sáng'
    return Operation(id=f'op{index}',intent='task.create',feature='PA-10',action='create',
        source_text=text,entities=Entities(title=title,deadline=Temporal(
            raw='ngày 06/12/2030 lúc 9 giờ sáng',date='2030-12-06',time='09:00')))


def plan_operations():
    text='Lập kế hoạch Piano 2 buổi mỗi buổi 30 phút ngày 04/12/2030'
    return [Operation(id='op1',intent='plan.create',feature='PA-06',action='create',source_text=text,
        entities=Entities(goal='Piano',session_count=2,duration_minutes=30,
            start=Temporal(raw='04/12/2030',date='2030-12-04'),
            end=Temporal(raw='04/12/2030',date='2030-12-04'))),
        Operation(id='op2',intent='reminder.create',feature='PA-02',action='create',
            source_text='tạo nhắc nhở trước 25 phút',depends_on=['op1'],
            entities=Entities(reminder_offset_minutes=25))]


@pytest.mark.parametrize('decision,status,mutations',[
    ('Đồng ý','SUCCESS',2),('Không đồng ý','REJECTED',1),
    ('Hủy toàn bộ chuỗi','CANCELLED',0)])
def test_sequential_mutations_through_dispatcher(decision,status,mutations):
    async def run():
        f=Fixture([task(1,'Alpha'),task(2,'Beta')])
        first=await f.say()
        assert 'Alpha' in first and f.analyzer_calls==1,first
        assert not any(a=='create-confirm' for a,_ in f.calls)
        reply=await f.say(decision)
        if status!='CANCELLED':
            assert 'Beta' in reply,reply
            await f.say('Đồng ý')
        chain=next(iter(f.calendar._multi_intent.values()))
        assert chain['steps'][0]['status']==status,chain
        assert sum(a=='create-confirm' for a,_ in f.calls)==mutations
        assert f.analyzer_calls==1
        await f.say('Đồng ý')
        assert sum(a=='create-confirm' for a,_ in f.calls)==mutations
    asyncio.run(run())


def test_unknown_mutation_advances_independent_step_without_replay():
    async def run():
        f=Fixture([task(1,'Alpha'),task(2,'Beta')]);f.unknown_task=True
        await f.say();reply=await f.say('Đồng ý')
        assert 'Beta' in reply,reply
        await f.say('Đồng ý')
        chain=next(iter(f.calendar._multi_intent.values()))
        assert [s['status'] for s in chain['steps']]==['UNKNOWN','SUCCESS']
        ids=[p['pending_id'] for a,p in f.calls if a=='create-confirm']
        assert len(ids)==len(set(ids))==2
    asyncio.run(run())


@pytest.mark.parametrize('failed',[False,True])
def test_plan_many_reminders_through_dispatcher_with_partial_failure(failed):
    async def run():
        f=Fixture(plan_operations())
        reply=await f.say()
        assert '2/2' in reply and '25' in reply,reply
        assert f.plan_count==0
        reply=await f.say('Đồng ý')
        assert f.plan_count==1 and 'đúng không' in reply,reply
        assert not f.reminders
        if failed:f.fail_reminder.add('100')
        reply=await f.say('Đồng ý')
        assert 'đúng không' in reply,reply
        reply=await f.say('Đồng ý')
        assert len(f.reminders)==(1 if failed else 2),reply
        assert f.plan_count==1 and f.analyzer_calls==1
        assert all(p['offset_minutes']==25 for a,p in f.calls if a=='create-prepare')
        assert {d['channel'] for r in f.reminders for d in r['deliveries']}=={'WEB','VOICE'}
    asyncio.run(run())


def test_failed_plan_never_prepares_reminder():
    async def run():
        f=Fixture(plan_operations());f.plan_fail=True
        await f.say();reply=await f.say('Đồng ý')
        assert f.plan_count==1 and not f.calls and not f.reminders,reply
    asyncio.run(run())


def test_other_owner_cannot_confirm_or_replace_original_chain():
    async def run():
        f=Fixture([task(1,'Alpha'),task(2,'Beta')]);await f.say()
        stranger=SimpleNamespace(key=ConversationKey('8','multi','10'),valid=True)
        await f.say('Đồng ý',session=stranger)
        assert not any(a=='create-confirm' for a,_ in f.calls)
        assert next(iter(f.calendar._multi_intent.values()))['index']==0
    asyncio.run(run())


@pytest.mark.parametrize('decision', ['Không đồng ý','Đồng ý'])
def test_plan_reminder_rejection_or_unknown_keeps_plan_and_continues(decision):
    async def run():
        f=Fixture(plan_operations());await f.say();await f.say('Đồng ý')
        if decision=='Đồng ý':f.unknown_reminder.add('100')
        reply=await f.say(decision)
        assert 'đúng không' in reply,reply
        reply=await f.say('Đồng ý')
        assert len(f.reminders)==1 and f.plan_count==1,reply
        results=next(iter(f.calendar._multi_intent.values()))['reminder_results']
        assert [r['status'] for r in results]==[
            'REJECTED' if decision=='Không đồng ý' else 'UNKNOWN','SUCCESS']
        assert sum(a=='create-confirm' and p['pending_id']=='r-100' for a,p in f.calls)==(decision=='Đồng ý')
    asyncio.run(run())


def test_existing_pending_blocks_new_chain_without_overwrite():
    async def run():
        f=Fixture([task(1,'Alpha'),task(2,'Beta')])
        await f.say(task(1,'Existing').source_text)
        original=next(iter(f.calendar._task_drafts.values()))
        await f.say()
        assert next(iter(f.calendar._task_drafts.values())) is original
        assert not f.calendar._multi_intent
        assert not any(a=='create-confirm' for a,_ in f.calls)
    asyncio.run(run())


def test_cancelling_remaining_chain_keeps_first_verified_result():
    async def run():
        f=Fixture([task(1,'Alpha'),task(2,'Beta')])
        await f.say();await f.say('Đồng ý');await f.say('Hủy toàn bộ chuỗi')
        chain=next(iter(f.calendar._multi_intent.values()))
        assert [s['status'] for s in chain['steps']]==['SUCCESS','CANCELLED']
        assert chain['steps'][0]['backend']['title']=='Alpha'
        assert sum(a=='create-confirm' for a,_ in f.calls)==1
    asyncio.run(run())


def test_plan_reminder_whole_chain_cancel_keeps_plan():
    async def run():
        f=Fixture(plan_operations());await f.say();await f.say('Đồng ý')
        reply=await f.say('Hủy toàn bộ chuỗi')
        assert f.plan_count==1 and not f.reminders and not f.calendar.reminders._pending,reply
        results=next(iter(f.calendar._multi_intent.values()))['reminder_results']
        assert len(results)==2 and all(r['status']=='REJECTED' for r in results)
    asyncio.run(run())


def test_mixed_independent_plan_and_task_share_dispatcher():
    async def run():
        f=Fixture([plan_operations()[0],task(2,'Report')])
        await f.say();reply=await f.say('Đồng ý')
        assert 'Report' in reply and f.plan_count==1,reply
        reply=await f.say('Đồng ý')
        chain=next(iter(f.calendar._multi_intent.values()))
        assert [s['status'] for s in chain['steps']]==['SUCCESS','SUCCESS'],reply
        assert sum(a=='create-confirm' for a,_ in f.calls)==1
        assert f.analyzer_calls==1
    asyncio.run(run())


def test_failed_independent_plan_continues_task_without_reminders():
    async def run():
        f=Fixture([plan_operations()[0],task(2,'Report')]);f.plan_fail=True
        await f.say();reply=await f.say('Đồng ý')
        assert 'Report' in reply and f.plan_count==1 and not f.reminders,reply
        await f.say('Đồng ý')
        chain=next(iter(f.calendar._multi_intent.values()))
        assert [s['status'] for s in chain['steps']]==['FAILED','SUCCESS']
    asyncio.run(run())


def test_unrelated_pending_is_preserved_when_chain_advances():
    async def run():
        f=Fixture([task(1,'Alpha'),task(2,'Beta')]);await f.say()
        key=next(iter(f.calendar._task_drafts))
        other=dict(created=f.calendar._now(),operation='create',state='COLLECTING_INFO',title='Other')
        f.calendar._drafts[key]=other
        reply=await f.say('Xác nhận tạo công việc')
        assert f.calendar._drafts[key] is other
        chain=f.calendar._multi_intent[key]
        assert chain['index']==1 and chain['steps'][1]['status']=='NOT_STARTED',reply
        assert sum(a=='create-confirm' for a,_ in f.calls)==1
    asyncio.run(run())


def test_plan_saved_before_prepare_deadline_resumes_only_reminders():
    async def run():
        f=Fixture(plan_operations());await f.say()
        exchange=f.adapter.reminder_exchange
        async def expire(action,*args):
            if action=='events':raise AudioError(ErrorCode.DEADLINE_EXCEEDED)
            return await exchange(action,*args)
        f.adapter.reminder_exchange=expire
        with pytest.raises(AudioError):await f.say('Đồng ý')
        assert f.plan_count==1 and f.flow.engine._saved=='50'
        assert 'plan_reminder_queue' in next(iter(f.calendar.reminders._pending.values()))
        f.adapter.reminder_exchange=exchange
        reply=await f.say('Tiếp tục')
        assert 'đúng không' in reply,reply
        await f.say('Đồng ý');await f.say('Đồng ý')
        assert f.plan_count==1 and len(f.reminders)==2 and f.analyzer_calls==1
    asyncio.run(run())


def test_replaced_pending_survives_previous_mutation_readback():
    async def run():
        f=Fixture([task(1,'Alpha'),task(2,'Beta')]);await f.say()
        key=next(iter(f.calendar._task_drafts));exchange=f.adapter._task_write_exchange
        replacement=dict(created=f.calendar._now(),title='Other',state='COLLECTING_INFO')
        async def replace(action,*args,**kwargs):
            result=await exchange(action,*args,**kwargs)
            if action=='create-confirm':f.calendar._task_drafts[key]=replacement
            return result
        f.adapter._task_write_exchange=replace
        await f.say('Đồng ý')
        assert f.calendar._task_drafts[key] is replacement
        chain=f.calendar._multi_intent[key]
        assert chain['steps'][0]['status']=='SUCCESS' and chain['steps'][1]['status']=='NOT_STARTED'
    asyncio.run(run())


def test_task_priority_warning_dependency_dispatch_regression():
    async def run():
        operations=[task(1,'Report'),
            Operation(id='op2',intent='priority.update',feature='PA-11',action='update',
                source_text='đặt mức ưu tiên cao',depends_on=['op1'],entities=Entities(priority='high')),
            Operation(id='op3',intent='deadline.update',feature='PA-22',action='update',
                source_text='đổi cảnh báo deadline trước 2 ngày',depends_on=['op1'],
                entities=Entities(deadline_warning_minutes=[2880]))]
        f=Fixture(operations)
        original=f.adapter.execute

        async def configuration(task_id,*args):
            f.calls.append(('warning-read',task_id))
            return dict(id=task_id,user_id='7',title='Report',enabled=True,minutes=[4320,1440],revision='c'*64)

        async def prepare(args,*_):
            f.calls.append(('warning-prepare',args.model_dump()))
            return {'pending_id':str(UUID(int=100))}

        async def execute(tool,args,context,**kwargs):
            if tool!='deadline.configure':return await original(tool,args,context,**kwargs)
            f.calls.append(('warning-confirm',args.model_dump()))
            return BackendToolReply('SUCCESS',dict(id=args.target_id,title='Report'),True,BackendReceipt(
                execution_id='warning',tool_id=tool,operation_id=kwargs['operation_id'],
                user_id=context.user_id,session_id=context.session_id,correlation_id=context.correlation_id))

        f.adapter.deadline_configuration=configuration
        f.adapter.prepare_deadline_configuration=prepare
        f.adapter.execute=execute
        reply=await f.say()
        assert any(a=='create-prepare' for a,_ in f.calls),reply
        prepared=next(p for a,p in f.calls if a=='create-prepare')
        assert prepared['priority']=='HIGH'
        reply=await f.say('Đồng ý')
        assert 'Bạn đồng ý không' in reply,reply
        assert not any(a=='warning-confirm' for a,_ in f.calls)
        reply=await f.say('Đồng ý')
        assert 'Đã cập nhật cảnh báo' in reply,reply
        assert sum(a=='create-confirm' for a,_ in f.calls)==1
        assert sum(a=='warning-confirm' for a,_ in f.calls)==1
        assert f.analyzer_calls==1
    asyncio.run(run())


def test_calendar_reminder_dependency_dispatch_regression():
    async def run():
        text='Tạo lịch Piano ngày 04/12/2030 từ 9 giờ sáng đến 10 giờ sáng'
        operations=[Operation(id='op1',intent='calendar.create',feature='PA-01',action='create',source_text=text,
            entities=Entities(title='Piano',start=Temporal(raw='ngày 04/12/2030 từ 9 giờ sáng',date='2030-12-04',time='09:00'),
                end=Temporal(raw='10 giờ sáng',time='10:00'))),
            plan_operations()[1]]
        f=Fixture(operations);original=f.adapter.execute

        async def prepare(operation,payload,*_):
            f.event_payload=deepcopy(payload)
            return {'pending_id':'calendar-proof'}

        async def confirm(pending,payload,*_):
            assert pending=='calendar-proof' and payload==f.event_payload
            return {'confirmation_proof':'server-proof'}

        async def execute(tool,args,context,**kwargs):
            if tool=='event.check_conflict':return BackendToolReply('SUCCESS',{'has_conflict':False,'conflict_version':'d'*64})
            if tool=='event.create':
                f.calls.append((tool,deepcopy(args)))
                assert args['confirmation_proof']=='server-proof'
                f.events['100']={'id':'100','title':args['title'],'starts_at':args['starts_at'],
                    'ends_at':args['ends_at'],'version':'b'*64,'status':'scheduled'}
                return BackendToolReply('SUCCESS',{'id':'100'},True)
            if tool=='schedule.query':return BackendToolReply('SUCCESS',{'items':list(f.events.values())})
            return await original(tool,args,context,**kwargs)

        f.adapter.prepare_confirmation=prepare;f.adapter.confirm_confirmation=confirm;f.adapter.execute=execute
        reply=await f.say()
        assert 'xác nhận' in reply,reply
        reply=await f.say('Đồng ý')
        assert 'Đã lưu lịch' in reply and 'đúng không' in reply,reply
        assert not f.reminders
        reply=await f.say('Đồng ý')
        assert 'Đã đặt nhắc nhở' in reply and len(f.reminders)==1,reply
        assert sum(a=='event.create' for a,_ in f.calls)==1
        assert f.analyzer_calls==1
    asyncio.run(run())
