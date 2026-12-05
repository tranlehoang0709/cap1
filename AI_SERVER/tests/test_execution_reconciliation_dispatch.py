"""PA-23 failures through the real post-STT dispatcher; no network or database."""
import asyncio
from copy import deepcopy

import pytest

from tests.test_multi_intent_dispatch import Fixture, task, plan_operations


def receipt_fixture(*,status='SUCCESS',mismatch=False):
    f=Fixture([task(1,'Alpha'),task(2,'Beta')])
    exchange=f.adapter._task_write_exchange
    committed={};lookups=[]

    async def lose_response(action,payload,*args,**kwargs):
        row=await exchange(action,payload,*args,**kwargs)
        if action=='create-confirm' and not committed:
            committed[payload['pending_id']]=deepcopy(row)
            raise TimeoutError('HTTP response lost after commit')
        return row

    async def lookup(scope,args,context,request):
        assert scope=='task.create' and context.user_id=='7' and context.device_id=='9'
        lookups.append(deepcopy(args))
        if status!='SUCCESS':return {'status':status}
        row=deepcopy(committed[args['pending_id']])
        if mismatch:row['title']='Different'
        return {'status':'SUCCESS','data':row,'execution_id':args['pending_id']}

    f.adapter._task_write_exchange=lose_response
    f.adapter.execution_receipt=lookup
    return f,lookups


@pytest.mark.parametrize('status,mismatch,expected',[
    ('SUCCESS',False,'SUCCESS'),('UNKNOWN',False,'UNKNOWN'),('FAILED',False,'FAILED'),
    ('SUCCESS',True,'UNKNOWN')])
def test_reconcile_lost_response_never_resends_success_or_unknown(status,mismatch,expected):
    async def run():
        f,lookups=receipt_fixture(status=status,mismatch=mismatch)
        await f.say();await f.say('Đồng ý');await f.say('Đồng ý')
        chain=next(iter(f.calendar._multi_intent.values()))
        assert [s['status'] for s in chain['steps']]==['UNKNOWN','SUCCESS']
        original_key=chain['steps'][0]['retired_pending']['args'].pending_id
        reply=await f.say('Kiểm tra kết quả')
        assert chain['steps'][0]['status']==expected,reply
        assert lookups==[{'pending_id':original_key}]
        assert sum(a=='create-confirm' for a,_ in f.calls)==2
        assert f.analyzer_calls==1
        if expected in ('UNKNOWN','SUCCESS'):
            await f.say('Thử lại')
            assert sum(a=='create-prepare' for a,_ in f.calls)==2
            assert sum(a=='create-confirm' for a,_ in f.calls)==2
    asyncio.run(run())


def test_retry_only_proven_failed_step_prepares_fresh_confirmation():
    async def run():
        f,_=receipt_fixture(status='FAILED')
        await f.say();await f.say('Đồng ý');await f.say('Đồng ý')
        chain=next(iter(f.calendar._multi_intent.values()))
        old_key=chain['steps'][0]['retired_pending']['args'].pending_id
        success=deepcopy(chain['steps'][1]['backend'])
        reply=await f.say('Thử lại')
        assert 'Alpha' in reply,reply
        assert chain['steps'][0]['status']=='WAITING_CONFIRMATION'
        new_key=chain['steps'][0]['pending']['args'].pending_id
        assert new_key!=old_key
        assert sum(a=='create-confirm' for a,_ in f.calls)==2
        await f.say('Đồng ý')
        assert [s['status'] for s in chain['steps']]==['SUCCESS','SUCCESS']
        assert chain['steps'][1]['backend']==success
        assert sum(a=='create-confirm' for a,_ in f.calls)==3
        assert sum(a=='create-prepare' and p['title']=='Beta' for a,p in f.calls)==1
        assert f.analyzer_calls==1
    asyncio.run(run())


def test_cancelled_http_request_is_reconciled_without_replaying_mutation():
    async def run():
        f,lookups=receipt_fixture();exchange=f.adapter._task_write_exchange
        async def cancel(*args,**kwargs):
            try:return await exchange(*args,**kwargs)
            except TimeoutError:raise asyncio.CancelledError()
        f.adapter._task_write_exchange=cancel
        await f.say()
        with pytest.raises(asyncio.CancelledError):await f.say('Đồng ý')
        reply=await f.say('Kiểm tra kết quả')
        assert 'Beta' in reply,reply
        await f.say('Đồng ý')
        chain=next(iter(f.calendar._multi_intent.values()))
        assert [s['status'] for s in chain['steps']]==['SUCCESS','SUCCESS']
        assert len(lookups)==1 and sum(a=='create-confirm' for a,_ in f.calls)==2
    asyncio.run(run())


@pytest.mark.parametrize('owner,device,session',[('8','9','multi'),('7','10','multi'),('7','9','reconnect')])
def test_reconnect_or_other_binding_does_not_guess_chain(owner,device,session):
    from types import SimpleNamespace
    from app.models.llm import ConversationKey
    async def run():
        f,lookups=receipt_fixture()
        await f.say();await f.say('Đồng ý');await f.say('Đồng ý')
        other=SimpleNamespace(key=ConversationKey(owner,session,device),valid=True)
        reply=await f.say('Thử lại',session=other)
        assert not lookups and 'context' in reply,reply
        assert sum(a=='create-confirm' for a,_ in f.calls)==2
    asyncio.run(run())


def test_retry_failed_reminder_keeps_plan_and_successful_sibling():
    async def run():
        f=Fixture(plan_operations());await f.say();await f.say('Đồng ý')
        f.fail_reminder.add('101')
        await f.say('Đồng ý');await f.say('Đồng ý')
        assert f.plan_count==1 and len(f.reminders)==1
        first=deepcopy(f.reminders[0]);f.fail_reminder.clear()
        reply=await f.say('Thử lại nhắc nhở còn thiếu')
        assert 'đúng không' in reply,reply
        assert len(f.reminders)==1
        await f.say('Đồng ý')
        assert f.plan_count==1 and len(f.reminders)==2 and f.reminders[0]==first
        assert sum(a=='create-confirm' and p['pending_id']=='r-100' for a,p in f.calls)==1
        assert sum(a=='create-confirm' and p['pending_id']=='r-101' for a,p in f.calls)==2
        assert f.analyzer_calls==1
    asyncio.run(run())


def test_unknown_reminder_requires_receipt_before_retry():
    async def run():
        f=Fixture(plan_operations());await f.say();await f.say('Đồng ý')
        f.unknown_reminder.add('100')
        await f.say('Đồng ý');await f.say('Đồng ý')
        async def missing(*args):return {'status':'UNKNOWN'}
        f.adapter.execution_receipt=missing
        await f.say('Thử lại')
        assert len(f.reminders)==1 and not f.calendar.reminders._pending
        assert sum(a=='create-confirm' and p['pending_id']=='r-100' for a,p in f.calls)==1
    asyncio.run(run())


def test_lost_plan_response_reconciles_then_prepares_reminders_without_second_commit():
    from app.personal_assistant.planning_context import PlanningCommitError
    async def run():
        f=Fixture(plan_operations());reader=f.flow.engine.reader;commit=reader.commit
        state={}
        async def lose(session,proposal,context):
            state['plan_id']=await commit(session,proposal,context)
            state['payload']=proposal.payload()
            raise PlanningCommitError('TIMEOUT')
        async def lookup(session,proposal,context):
            assert proposal.payload()==state['payload']
            return {'status':'SUCCESS','data':{'plan_id':state['plan_id'],'events':list(reader.saved_events)}}
        reader.commit=lose;reader.reconcile=lookup
        await f.say();reply=await f.say('Đồng ý')
        assert f.plan_count==1 and not f.reminders,reply
        reply=await f.say('Thử lại')
        assert 'đúng không' in reply and f.plan_count==1,reply
        await f.say('Đồng ý');await f.say('Đồng ý')
        assert f.plan_count==1 and len(f.reminders)==2 and f.analyzer_calls==1
    asyncio.run(run())


def test_retry_reminder_reads_new_snapshot_and_waits_for_confirmation():
    async def run():
        f=Fixture(plan_operations());await f.say();await f.say('Đồng ý')
        f.fail_reminder.add('101');await f.say('Đồng ý');await f.say('Đồng ý')
        f.events['101']['starts_at']='2030-12-04T18:00:00+07:00'
        f.events['101']['ends_at']='2030-12-04T18:30:00+07:00'
        f.events['101']['version']='e'*64
        f.fail_reminder.clear()
        await f.say('Thử lại')
        draft=next(iter(f.calendar.reminders._pending.values()))
        assert draft['row']['version']=='e'*64
        assert draft['due'].hour==17 and draft['due'].minute==35
        assert len(f.reminders)==1
        await f.say('Không đồng ý')
        assert len(f.reminders)==1 and f.plan_count==1
    asyncio.run(run())


def test_malformed_receipt_never_falls_back_to_confirm_endpoint():
    async def run():
        f,_=receipt_fixture();await f.say();await f.say('Đồng ý');await f.say('Đồng ý')
        async def malformed(*_):return {'status':'SUCCESS','data':None}
        f.adapter.execution_receipt=malformed
        await f.say('Thử lại')
        assert sum(a=='create-confirm' for a,_ in f.calls)==2
        assert next(iter(f.calendar._multi_intent.values()))['steps'][0]['status']=='UNKNOWN'
    asyncio.run(run())


def test_unknown_calendar_skips_dependency_runs_independent_then_resumes_from_receipt():
    from app.personal_assistant.schema import Operation,Entities,Temporal
    from app.personal_assistant.tool_boundary import BackendToolReply
    async def run():
        event_op=Operation(id='op1',intent='calendar.create',feature='PA-01',action='create',
            source_text='Tạo lịch Piano ngày 04/12/2030 từ 9 giờ sáng đến 10 giờ sáng',entities=Entities(
                title='Piano',start=Temporal(raw='ngày 04/12/2030 từ 9 giờ sáng',date='2030-12-04',time='09:00'),
                end=Temporal(raw='10 giờ sáng',time='10:00')))
        f=Fixture([event_op,plan_operations()[1],task(3,'Report')]);original=f.adapter.execute
        async def prepare(*_):return {'pending_id':'event-proof'}
        async def confirm(*_):return {'confirmation_proof':'proof'}
        async def execute(tool,args,context,**kwargs):
            if tool=='event.check_conflict':return BackendToolReply('SUCCESS',{'has_conflict':False,'conflict_version':'a'*64})
            if tool=='event.create':
                f.calls.append((tool,deepcopy(args)))
                f.events['100']={'id':'100','title':'Piano','starts_at':args['starts_at'],
                    'ends_at':args['ends_at'],'version':'b'*64,'status':'scheduled'}
                return BackendToolReply('TIMEOUT')
            return await original(tool,args,context,**kwargs)
        async def lookup(scope,args,*_):
            assert scope=='event.create' and args['idempotency_key']
            return {'status':'SUCCESS','data':{'id':'100'}}
        f.adapter.prepare_confirmation=prepare;f.adapter.confirm_confirmation=confirm
        f.adapter.execute=execute;f.adapter.execution_receipt=lookup
        await f.say();await f.say('Đồng ý');await f.say('Đồng ý')
        chain=next(iter(f.calendar._multi_intent.values()))
        assert [s['status'] for s in chain['steps']]==['UNKNOWN','SKIPPED','SUCCESS']
        assert not f.reminders
        reply=await f.say('Kiểm tra kết quả')
        assert 'đúng không' in reply and not f.reminders,reply
        await f.say('Đồng ý')
        assert [s['status'] for s in chain['steps']]==['SUCCESS','SUCCESS','SUCCESS']
        assert sum(a=='event.create' for a,_ in f.calls)==1
        assert sum(a=='create-confirm' for a,_ in f.calls)==2 # one Task, one Reminder
        assert f.analyzer_calls==1
    asyncio.run(run())


@pytest.mark.parametrize('change',[None,'owner','session','execution','missing'])
def test_adapter_receipt_binding_and_read_only_transport(monkeypatch,change):
    import json
    import httpx
    from app.personal_assistant.backend_schedule import BackendScheduleAdapter
    from app.personal_assistant.tool_boundary import TrustedToolContext
    from app.services.audio_context import AudioContext
    calls=[]
    pending='00000000-0000-4000-8000-000000000001'
    def respond(request):
        calls.append(request)
        assert request.url.path=='/internal/tool-execution/execution-receipt'
        assert json.loads(request.content)=={'scope':'task.create','pending_id':pending}
        data={'status':'SUCCESS','user_id':'7','device_id':'9','session_id':'s','scope':'task.create',
              'execution_id':pending,'data':{'id':'31'}}
        if change=='owner':data['user_id']='8'
        if change=='session':data['session_id']='other'
        if change=='execution':data['execution_id']='other'
        if change=='missing':return httpx.Response(404,json={})
        return httpx.Response(200,json=data)
    client=httpx.AsyncClient;transport=httpx.MockTransport(respond)
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kwargs:client(transport=transport,**kwargs))
    async def token(*_):return 'fixture'
    async def run():
        adapter=BackendScheduleAdapter('https://fixture.invalid','fixture',delegation_provider=token)
        result=await adapter.execution_receipt('task.create',{'pending_id':pending},
            TrustedToolContext('7','s','turn',device_id='9',dialogue_ready=True),AudioContext(deadline=None))
        assert result['status']==('SUCCESS' if change is None else 'UNKNOWN')
        assert len(calls)==1
    asyncio.run(run())
