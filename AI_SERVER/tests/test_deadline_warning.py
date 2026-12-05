import asyncio
import time
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from datetime import datetime
import pytest
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.tool_contracts import DeadlineConfigureArgs
from app.services.reminder_voice import ReminderVoiceFlow


def fixture(count=1):
    flow=CalendarVoiceWorkflow(now=lambda:100,clock=lambda:datetime.fromisoformat('2030-12-01T09:00:00+07:00'))
    context=TrustedToolContext('7','warning-session','warning-turn',device_id='9',dialogue_ready=True)
    request=AudioContext(deadline=time.monotonic()+5)
    class Backend:
        def __init__(self):self.calls=[];self.fail=False;self.receipt=True
        def supports(self,tool):return True
        async def deadline_configuration(self,task_id,*_):
            self.calls.append(('read',task_id))
            return {'id':task_id,'user_id':'7','title':'Report','due_at':'2030-12-06T02:00:00Z',
                    'enabled':True,'minutes':[4320,1440],'revision':'a'*64,'timezone':'Asia/Ho_Chi_Minh'}
        async def prepare_deadline_configuration(self,args,*_):
            self.calls.append(('prepare',deepcopy(args)))
            return {'pending_id':'11111111-1111-4111-8111-111111111111'}
        async def execute(self,tool,args,*_args,**_kwargs):
            self.calls.append((tool,deepcopy(args)))
            if tool=='task.query':
                rows=[{'id':str(21+i),'title':'Report','due_at':'2030-12-06T02:00:00Z','status':'pending'} for i in range(count)]
                return SimpleNamespace(status='CONFLICT' if count>1 else 'SUCCESS',data={'items':rows})
            assert tool=='deadline.configure'
            return SimpleNamespace(status='UNAVAILABLE' if self.fail else 'SUCCESS',backend_confirmed=not self.fail,
                                   receipt=object() if self.receipt else None,data={'id':'21','title':'Report'})
    return flow,context,request,Backend()

@pytest.mark.parametrize('text,minutes,enabled',[
    ('Đổi cảnh báo deadline công việc Report trước 2 ngày và 6 giờ',[2880,360],None),
    ('Tắt cảnh báo deadline công việc Report',None,False),
    ('Bật cảnh báo deadline công việc Report',None,True),
])
def test_direct_configuration_uses_existing_pending_confirmation_and_never_changes_deadline(text,minutes,enabled):
    async def run():
        f,c,r,b=fixture()
        response=await f.configure_deadline_warning(text,c,b,r)
        assert 'Bạn đồng ý không' in response
        args=[args for name,args in b.calls if name=='prepare'][0]
        assert args.minutes==minutes and args.enabled==enabled
        assert not any(name=='deadline.configure' for name,_ in b.calls)
        assert await f.continue_task_creation('Đồng ý',c,b,r,other_pending=False)=='Đã cập nhật cảnh báo deadline.'
        assert len([call for call in b.calls if call[0]=='deadline.configure'])==1
        assert not f.has_task_draft(c)
        assert await f.continue_task_creation('Đồng ý',c,b,r,other_pending=False) is None
    asyncio.run(run())

def test_query_configuration_is_readonly():
    async def run():
        f,c,r,b=fixture()
        response=await f.configure_deadline_warning('Xem cảnh báo deadline công việc Report',c,b,r)
        assert '3 ngày, 1 ngày' in response
        assert [name for name,_ in b.calls]==['task.query','read']
        assert not f.has_task_draft(c)
    asyncio.run(run())

@pytest.mark.parametrize('text',['Không đồng ý','Hủy'])
def test_reject_or_cancel_does_not_write_or_change_task(text):
    async def run():
        f,c,r,b=fixture();await f.configure_deadline_warning('Tắt cảnh báo deadline công việc Report',c,b,r)
        response=await f.continue_task_creation(text,c,b,r,other_pending=False)
        assert 'hủy' in response and not f.has_task_draft(c)
        assert not any(name=='deadline.configure' for name,_ in b.calls)
    asyncio.run(run())

def test_ambiguous_targets_require_existing_ordinal_selection():
    async def run():
        f,c,r,b=fixture(count=2)
        response=await f.configure_deadline_warning('Tắt cảnh báo deadline công việc Report',c,b,r)
        assert 'Bạn chọn số mấy' in response
        assert not any(name=='prepare' for name,_ in b.calls)
        response=await f.continue_task_creation('số 2',c,b,r,other_pending=False)
        assert 'Bạn đồng ý không' in response
        args=[args for name,args in b.calls if name=='prepare'][0]
        assert args.target_id=='22'
    asyncio.run(run())

@pytest.mark.parametrize('missing_receipt',[True,False])
def test_unknown_write_result_is_not_successful_or_retried(missing_receipt):
    async def run():
        f,c,r,b=fixture();b.receipt=not missing_receipt;b.fail=not missing_receipt
        await f.configure_deadline_warning('Bật cảnh báo deadline công việc Report',c,b,r)
        response=await f.continue_task_creation('Đồng ý',c,b,r,other_pending=False)
        assert 'không tự gửi lại' in response
        assert await f.continue_task_creation('Đồng ý',c,b,r,other_pending=False) is None
        assert len([call for call in b.calls if call[0]=='deadline.configure'])==1
    asyncio.run(run())

def test_configuration_contract_rejects_invalid_offsets():
    for minutes in ([0],[1,1],[525601],[]):
        with pytest.raises(ValueError):
            DeadlineConfigureArgs(target_id='21',timezone='Asia/Ho_Chi_Minh',expected_revision='a'*64,minutes=minutes)
    assert ReminderVoiceFlow._offsets('truoc 3 ngay va 1 ngay')==[4320,1440]
    assert ReminderVoiceFlow._offset('truoc 5 phut')==5

def test_deadline_receipt_requires_distinct_intent_and_disambiguates_milestones():
    from app.services.reminder_voice import handle_deadline_receipt

    async def run():
        flow, context, request, backend = fixture()
        backend.deadline_receipt = AsyncMock(side_effect=[
            {'items': [
                dict(title='Report', minutes=4320, reminder_id='31', delivery_id='41', due_at='2030-12-06T02:00:00Z'),
                dict(title='Report', minutes=1440, reminder_id='32', delivery_id='42', due_at='2030-12-06T02:00:00Z'),
            ]},
            {'items': [dict(title='Report', minutes=4320, reminder_id='31', delivery_id='41')]},
            dict(status='acknowledged', reminderId='31', deliveryId='41', acknowledgedAt='2030-12-03T02:00:00Z'),
        ])
        await flow.configure_deadline_warning('Tắt cảnh báo deadline công việc Report', context, backend, request)
        assert await handle_deadline_receipt('Đồng ý', flow, backend, context, request) is None
        assert backend.deadline_receipt.await_count == 0
        reply = await handle_deadline_receipt('Đã nhận cảnh báo deadline Report', flow, backend, context, request)
        assert 'cảnh báo nào' in reply
        reply = await handle_deadline_receipt('Đã nhận cảnh báo deadline Report trước 3 ngày', flow, backend, context, request)
        assert reply.startswith('Đã ghi nhận')
        assert backend.deadline_receipt.await_args.args[-1] == {'reminder_id': '31', 'delivery_id': '41'}
        assert flow.has_task_draft(context)
        assert not any(name == 'deadline.configure' for name, _ in backend.calls)
    asyncio.run(run())
