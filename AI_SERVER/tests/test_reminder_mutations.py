import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
from types import SimpleNamespace
import time

import pytest

from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext
from app.personal_assistant.tool_boundary import TrustedToolContext


def setup(rows=1):
    now = datetime.fromisoformat('2026-12-03T08:00:00+07:00')
    calendar = CalendarVoiceWorkflow(now=lambda:100,clock=lambda:now)
    context = TrustedToolContext('7','mutation','test',delegation_token='fixture',device_id='9',dialogue_ready=True)
    event={'id':'11','title':'Toán','starts_at':'2026-12-03T10:00:00+07:00','ends_at':'2026-12-03T11:00:00+07:00',
           'timezone':'Asia/Ho_Chi_Minh','version':'b'*64,'status':'scheduled'}
    class Backend:
        reminder_notify_ready=True
        def __init__(self):
            self.calls=[];self.pending={};self.timeout=False;self.wrong_owner=False
            self.rows=[{'id':str(21+i),'user_id':'7','event_id':'11','event_title':'Toán','message':'Toán',
                'timezone':'Asia/Ho_Chi_Minh','status':'pending','advance_minutes':10+i,'revision':str(i+1)*64,
                'channel':'BOTH','event_starts_at':event['starts_at'],
                'remind_at':(datetime.fromisoformat(event['starts_at'])-timedelta(minutes=10+i)).isoformat(),
                'deliveries':[{'channel':'WEB','status':'pending'},{'channel':'VOICE','device_id':'9','status':'pending'}]}
                for i in range(rows)]
        def supports(self,tool):return True
        async def reminder_exchange(self,action,args,*_):
            self.calls.append((action,deepcopy(args)))
            if action=='query':return {'items':deepcopy(self.rows),'total':len(self.rows)}
            if action=='events':return {'items':[deepcopy(event)]}
            if action=='change-prepare':
                row=next(r for r in self.rows if r['id']==args['reminder_id'])
                if args['expected_revision']!=row['revision']:return {'conflict':True}
                preview=deepcopy(row)
                preview['status']={'disable':'disabled','delete':'cancelled'}.get(args['action'],'pending')
                if args.get('offset_minutes') is not None:
                    preview['advance_minutes']=args['offset_minutes']
                    preview['remind_at']=(datetime.fromisoformat(event['starts_at'])-timedelta(minutes=args['offset_minutes'])).isoformat()
                if args.get('remind_at'):preview['remind_at']=args['remind_at']
                key='pending-'+str(len(self.pending));self.pending[key]=(row,preview,args['action'])
                return {'pending_id':key,'preview':preview}
            if action=='change-reject':
                self.pending.pop(args['pending_id']);return {'rejected':True}
            assert action=='change-confirm'
            if self.timeout:raise TimeoutError('uncertain')
            row,preview,expected_action=self.pending.pop(args['pending_id'])
            assert args['action']==expected_action
            row.update(preview);row['revision']='f'*64
            if self.wrong_owner:return {**row,'user_id':'other'}
            return deepcopy(row)
    return calendar.reminders,context,Backend(),AudioContext(deadline=time.monotonic()+5),event


async def no_recovery(_):
    raise AssertionError('A clear reminder operation must not invoke Gemma')


@pytest.mark.parametrize('utterance,action,offset',[
    ('Đổi nhắc lịch Toán trước 5 phút','update',5),
    ('Sửa thời gian nhắc cho lịch Toán sang trước 20 phút','update',20),
    ('Đổi nhắc lịch Toán sang lúc 9 giờ 15 phút sáng','update',None),
    ('Bật nhắc lịch Toán','enable',None),('Tắt nhắc nhở cho lịch Toán','disable',None),
    ('Xóa nhắc lịch Toán','delete',None)])
def test_direct_mutation_prepares_then_requires_confirmation(utterance,action,offset):
    async def run():
        flow,ctx,backend,request,event=setup()
        reply=await flow.handle(utterance,ctx,backend,request,other_pending=False,resolve=no_recovery)
        draft=flow.pending(ctx)
        assert draft and draft['change_action']==action and draft['state']=='WAITING_CONFIRMATION',reply
        assert 'đúng không' in reply
        assert not any(a=='change-confirm' for a,_ in backend.calls)
        body=next(body for a,body in backend.calls if a=='change-prepare')
        if offset is not None:assert body['offset_minutes']==offset
        if action=='update' and offset is None:assert datetime.fromisoformat(body['remind_at']).strftime('%H:%M')=='09:15'
        result=await flow.handle('Xác nhận',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert result.startswith('Đã ') and flow.pending(ctx) is None,result
        assert sum(a=='change-confirm' for a,_ in backend.calls)==1
        assert event['id']=='11' and backend.rows[0]['event_id']=='11'
    asyncio.run(run())


def test_multiple_reminders_require_selection_and_rejection_retires_only_selected_proof():
    async def run():
        flow,ctx,backend,request,_=setup(2)
        await flow.handle('Tắt nhắc lịch Toán',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert flow.pending(ctx)['state']=='SELECTING_REMINDER'
        assert not any(a=='change-prepare' for a,_ in backend.calls)
        await flow.handle('Nhắc số 2',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert flow.pending(ctx)['row']['id']=='22'
        result=await flow.handle('Không đồng ý',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert flow.pending(ctx) is None and 'Lịch vẫn được giữ' in result
        assert any(a=='change-reject' for a,_ in backend.calls)
        assert not any(a=='change-confirm' for a,_ in backend.calls)
        assert all(r['status']=='pending' for r in backend.rows)
    asyncio.run(run())


def test_update_collects_missing_time_and_invalidates_old_local_draft_on_revision():
    async def run():
        flow,ctx,backend,request,_=setup()
        await flow.handle('Đổi nhắc lịch Toán',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert flow.pending(ctx)['state']=='COLLECTING_INFO'
        await flow.handle('Trước 7 phút',ctx,backend,request,other_pending=False,resolve=no_recovery)
        first=flow.pending(ctx)['pending_id']
        await flow.handle('Trước 8 phút',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert flow.pending(ctx)['pending_id']!=first
        assert flow.pending(ctx)['preview']['advance_minutes']==8
        assert not any(a=='change-confirm' for a,_ in backend.calls)
    asyncio.run(run())


@pytest.mark.parametrize('replace_pending', [False, True])
def test_reject_timeout_clears_only_original_pending_without_business_mutation(replace_pending):
    async def run():
        flow,ctx,backend,request,_=setup()
        await flow.handle('Tắt nhắc lịch Toán',ctx,backend,request,other_pending=False)
        original=flow.pending(ctx)
        replacement={**original,'pending_id':'different-pending'}
        exchange=backend.reminder_exchange
        async def reject_timeout(action,*args):
            if action=='change-reject':
                if replace_pending:flow._pending[flow.calendar._key(ctx)]=replacement
                raise TimeoutError('retirement outcome unknown')
            return await exchange(action,*args)
        backend.reminder_exchange=reject_timeout
        reply=await flow.handle('Không đồng ý',ctx,backend,request,other_pending=False)
        assert flow.pending(ctx) is (replacement if replace_pending else None)
        assert 'Đã tắt' not in reply
        assert not any(action=='change-confirm' for action,_ in backend.calls)
        assert backend.rows[0]['status']=='pending'
    asyncio.run(run())


@pytest.mark.parametrize('failure',['timeout','wrong_owner'])
def test_uncertain_or_invalid_readback_never_claims_success_or_retries(failure):
    async def run():
        flow,ctx,backend,request,_=setup()
        await flow.handle('Xóa nhắc lịch Toán',ctx,backend,request,other_pending=False,resolve=no_recovery)
        setattr(backend,failure,True)
        result=await flow.handle('Xác nhận',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert not result.startswith('Đã ')
        assert flow.pending(ctx)['state']=='RECONCILING'
        await flow.handle('Xác nhận',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert sum(a=='change-confirm' for a,_ in backend.calls)==1
    asyncio.run(run())


def test_other_pending_needs_scoped_confirmation_and_saved_channels_remain_independent():
    async def run():
        flow,ctx,backend,request,_=setup()
        backend.rows[0]['deliveries'][1]['status']='queued'
        reply=await flow.handle('Tắt nhắc lịch Toán',ctx,backend,request,other_pending=True,resolve=no_recovery)
        assert 'đang giao' in reply
        await flow.handle('Xác nhận',ctx,backend,request,other_pending=True,resolve=no_recovery)
        assert not any(a=='change-confirm' for a,_ in backend.calls)
        reply=await flow.handle('Xác nhận tắt nhắc',ctx,backend,request,other_pending=True,resolve=no_recovery)
        assert 'Đã tắt' in reply and 'có thể vẫn phát' in reply
        assert backend.rows[0]['deliveries'][1]['status']=='queued'
    asyncio.run(run())


def test_validated_semantic_operation_dispatches_to_same_change_handler():
    async def run():
        flow,ctx,backend,request,_=setup()
        from app.personal_assistant.schema import Entities
        op=SimpleNamespace(action='update',source_text='Tắt nhắc lịch Toán',
            entities=Entities(target_query='Toán',reminder_action='disable'))
        reply=await flow.from_operation(op,ctx,backend,request)
        assert 'đúng không' in reply and flow.pending(ctx)['change_action']=='disable'
        assert not any(a=='change-confirm' for a,_ in backend.calls)
    asyncio.run(run())


def test_semantic_recovery_correction_reuses_pending_without_router_loop():
    async def run():
        flow,ctx,backend,request,_=setup()
        await flow.handle('Đổi nhắc lịch Toán trước 5 phút',ctx,backend,request,other_pending=False)
        calls=[]
        async def recover(snapshot):
            from app.personal_assistant.schema import Entities
            calls.append(snapshot)
            return SimpleNamespace(kind='correct',entities=Entities(reminder_offset_minutes=9),independent_analysis=None)
        await flow.handle('Tôi đề nghị nhắc trước 9 phút',ctx,backend,request,other_pending=False,resolve=recover)
        assert len(calls)==1 and calls[0]['operation']=='reminder.update'
        assert flow.pending(ctx)['preview']['advance_minutes']==9
        assert not any(a=='change-confirm' for a,_ in backend.calls)
    asyncio.run(run())


def test_ambiguous_absolute_time_asks_instead_of_inventing_a_period():
    async def run():
        flow,ctx,backend,request,_=setup()
        reply=await flow.handle('Đổi nhắc lịch Toán sang lúc 9 giờ',ctx,backend,request,other_pending=False,resolve=no_recovery)
        assert flow.pending(ctx)['state']=='COLLECTING_INFO'
        assert 'ngày giờ' in reply
        assert not any(a=='change-prepare' for a,_ in backend.calls)
    asyncio.run(run())


@pytest.mark.parametrize('tool,action,status',[
    ('reminder.update','disable','disabled'),('reminder.update','enable','pending'),
    ('reminder.update','update','pending'),('reminder.delete','delete','cancelled')])
def test_registry_adapter_requires_server_pending_and_validates_backend_receipt(tool,action,status):
    async def run():
        from app.personal_assistant.backend_schedule import BackendScheduleAdapter
        from app.personal_assistant.tool_contracts import ReminderUpdateArgs, ReminderTargetArgs, RecordOutput
        from app.personal_assistant.tool_registry import get_tool
        _,ctx,_,request,_=setup()
        adapter=BackendScheduleAdapter('http://unused.invalid','fixture',delegation_provider=lambda *_:None)
        calls=[]
        async def exchange(endpoint,payload,*_):
            calls.append((endpoint,payload))
            return {'id':'21','user_id':'7','revision':'c'*64,'status':status,'message':'Toán'}
        adapter.reminder_exchange=exchange
        args=(ReminderUpdateArgs(target_id='21',timezone='Asia/Ho_Chi_Minh',changes={'reminder_action':action}) if tool=='reminder.update'
              else ReminderTargetArgs(target_id='21'))
        reply=await adapter.execute(tool,args,ctx,operation_id='op1',request_context=request)
        assert reply.status=='FORBIDDEN' and not calls
        args.pending_id='12345678-1234-4234-8234-123456789012'
        reply=await adapter.execute(tool,args,ctx,operation_id='op1',request_context=request)
        assert reply.status=='SUCCESS' and reply.backend_confirmed and reply.receipt.user_id=='7'
        RecordOutput.model_validate(reply.data)
        assert calls==[('change-confirm',{'pending_id':args.pending_id,'action':action})]
        assert get_tool(tool).status=='AVAILABLE'
    asyncio.run(run())


def test_backend_adapter_binds_change_and_reject_to_mutation_scope(monkeypatch):
    async def run():
        import httpx
        from app.personal_assistant.backend_schedule import BackendScheduleAdapter
        _,ctx,_,request,_=setup()
        scopes=[];paths=[]
        async def grant(scope,_):scopes.append(scope);return 'fixture'
        def respond(req):
            paths.append(req.url.path)
            assert req.url.params['session_id']==ctx.session_id and req.url.params['device_id']==ctx.device_id
            return httpx.Response(200,json={'rejected':True})
        original=httpx.AsyncClient
        monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(respond),**kw))
        adapter=BackendScheduleAdapter('http://mock.invalid','fixture',delegation_provider=grant)
        await adapter.reminder_exchange('change-reject',{'pending_id':'p','action':'disable'},ctx,request)
        await adapter.reminder_exchange('change-confirm',{'pending_id':'p','action':'delete'},ctx,request)
        assert scopes==['reminder.update','reminder.delete']
        assert paths==['/internal/tool-execution/reminders/change-reject','/internal/tool-execution/reminders/change-confirm']
    asyncio.run(run())
