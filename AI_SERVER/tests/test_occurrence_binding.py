import asyncio
from types import SimpleNamespace
import pytest
from tests.test_recurring_update import fixture
from tests.test_reminder_voice import reminder_fixture


@pytest.mark.parametrize('choice,policy',[
    ('Giữ nguyên các buổi đã chỉnh riêng','keep'),('Áp dụng thay đổi mới','apply')])
def test_whole_series_requires_explicit_override_policy_then_confirmation_and_readback(choice,policy):
    async def run():
        flow,ctx,request,backend=fixture()
        execute=backend.execute
        async def checked(tool,args,*a,**kw):
            if tool=='event.check_conflict' and not args.get('exceptions_policy'):
                return SimpleNamespace(status='CONFLICT',data={'blocker':'RECURRENCE_POLICY_REQUIRED'})
            return await execute(tool,args,*a,**kw)
        backend.execute=checked
        response=await flow.handle('Đổi cả chuỗi lịch Toán sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        assert 'giữ nguyên chúng hay áp dụng' in response and not backend.prepared
        assert flow._drafts[flow._key(ctx)]['state']=='COLLECTING_EXCEPTION_POLICY'
        await flow.handle('Xác nhận',ctx,backend,request)
        assert not backend.prepared
        response=await flow.handle(choice,ctx,backend,request)
        assert backend.prepared[-1]['exceptions_policy']==policy
        assert 'đúng không' in response
        assert not any(t=='event.update' for t,_ in backend.calls)
        assert await flow.handle('Xác nhận',ctx,backend,request)=='Đã cập nhật lịch.'
        mutation=next(args for tool,args in backend.calls if tool=='event.update')
        assert mutation['exceptions_policy']==policy
    asyncio.run(run())


def test_cancel_during_policy_selection_preserves_series():
    async def run():
        flow,ctx,request,backend=fixture()
        execute=backend.execute
        async def checked(tool,args,*a,**kw):
            if tool=='event.check_conflict':return SimpleNamespace(status='CONFLICT',data={'blocker':'RECURRENCE_POLICY_REQUIRED'})
            return await execute(tool,args,*a,**kw)
        backend.execute=checked
        await flow.handle('Đổi cả chuỗi lịch Toán sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        await flow.handle('Hủy',ctx,backend,request)
        assert flow._key(ctx) not in flow._drafts and not backend.prepared
        assert not any(tool=='event.update' for tool,_ in backend.calls)
    asyncio.run(run())


@pytest.mark.parametrize('valid_readback',[True,False])
def test_occurrence_reminder_uses_server_origin_and_requires_matching_binding_readback(valid_readback):
    async def run():
        calendar,ctx,row,backend,request=reminder_fixture()
        backend.supports=lambda tool:tool in ('reminder.create','reminder.query')
        original='2026-12-03T03:00:00.000Z'
        row.update(recurrence_rule='FREQ=DAILY;COUNT=3',original_start_at=original)
        exchange=backend.reminder_exchange
        async def bound(action,args,*a):
            if action=='events':return {'items':[row]}
            result=await exchange(action,args,*a)
            if action=='create-confirm':result['original_start_at']=original if valid_readback else '2026-12-04T03:00:00.000Z'
            return result
        backend.reminder_exchange=bound
        response=await calendar.reminders.request('create','ngày 3 tháng 12 năm 2026',5,ctx,backend,request)
        assert 'đúng không' in response
        prepared=next(args for action,args in backend.calls if action=='create-prepare')
        assert prepared['occurrence_start']==original
        response=await calendar.reminders.handle('Xác nhận nhắc',ctx,backend,request,other_pending=False)
        assert (response=='Đã đặt nhắc nhở.') is valid_readback
        assert sum(a=='create-confirm' for a,_ in backend.calls)==1
    asyncio.run(run())
