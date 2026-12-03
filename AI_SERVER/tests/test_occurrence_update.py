import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from tests.test_recurring_update import fixture


def occurrence_fixture():
    flow,ctx,request,backend=fixture()
    master=deepcopy(backend.rows[0]);display=deepcopy(master)
    original=datetime.fromisoformat(master['starts_at']).astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
    display['original_start_at']=original
    execute=backend.execute
    async def exchange(tool,args,*a,**kw):
        if tool=='event.query' and getattr(args,'from_iso',None):
            return SimpleNamespace(status='SUCCESS',data={'items':[deepcopy(display)]})
        if tool=='event.update':
            backend.calls.append((tool,deepcopy(args)))
            display.update({k:v for k,v in args.items() if k in display})
            return SimpleNamespace(status='SUCCESS',backend_confirmed=True,data={'id':master['id']})
        return await execute(tool,args,*a,**kw)
    backend.execute=exchange
    return flow,ctx,request,backend,master,display,original


def test_single_scope_collects_date_then_preserves_original_on_second_edit():
    async def run():
        flow,ctx,request,backend,master,display,original=occurrence_fixture()
        response=await flow.handle('Đổi một buổi lịch Toán sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        assert 'buổi ngày nào' in response
        response=await flow.handle('Ngày 10 tháng 12 năm 2030',ctx,backend,request)
        assert 'chỉ sửa buổi này' in response and 'đúng không' in response
        assert backend.prepared[-1]['occurrence_start']==original
        assert await flow.handle('Xác nhận',ctx,backend,request)=='Đã cập nhật lịch.'
        response=await flow.handle('Đổi một buổi lịch Toán ngày 10 tháng 12 năm 2030 sang từ 1 giờ chiều đến 2 giờ chiều',ctx,backend,request)
        assert len(backend.prepared)==2 and backend.prepared[-1]['occurrence_start']==original,response
        assert await flow.handle('Xác nhận',ctx,backend,request)=='Đã cập nhật lịch.'
        writes=[args for tool,args in backend.calls if tool=='event.update']
        assert len(writes)==2 and all(w['edit_scope']=='single' and w['occurrence_start']==original for w in writes)
        assert backend.rows[0]['starts_at']==master['starts_at']
        assert display['starts_at'].endswith('13:00:00+07:00')
    asyncio.run(run())


def test_missing_occurrence_reminder_binding_is_reported_without_confirmation_or_write():
    async def run():
        flow,ctx,request,backend,_,_,_=occurrence_fixture()
        execute=backend.execute
        async def exchange(tool,*a,**kw):
            if tool=='event.check_conflict':return SimpleNamespace(status='CONFLICT',data={'blocker':'REMINDER_OCCURRENCE_UNBOUND'})
            return await execute(tool,*a,**kw)
        backend.execute=exchange
        response=await flow.handle('Đổi một buổi lịch Toán ngày 10 tháng 12 năm 2030 sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        assert 'chưa có định danh riêng theo buổi' in response
        assert not backend.prepared and not any(t=='event.update' for t,_ in backend.calls)
    asyncio.run(run())


def test_readback_must_match_original_occurrence_even_when_event_id_is_correct():
    async def run():
        flow,ctx,request,backend,_,display,_=occurrence_fixture()
        await flow.handle('Đổi một buổi lịch Toán ngày 10 tháng 12 năm 2030 sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        display['original_start_at']='2030-12-11T02:00:00.000Z'
        response=await flow.handle('Xác nhận',ctx,backend,request)
        assert response!='Đã cập nhật lịch.' and 'chưa xác minh' in response
    asyncio.run(run())


@pytest.mark.parametrize('state_reply',['Một buổi','Ngày 10 tháng 12 năm 2030'])
def test_pending_can_be_cancelled_before_or_after_selecting_occurrence(state_reply):
    async def run():
        flow,ctx,request,backend,_,_,_=occurrence_fixture()
        await flow.handle('Đổi một buổi lịch Toán sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        await flow.handle(state_reply,ctx,backend,request)
        response=await flow.handle('Hủy',ctx,backend,request)
        assert 'hủy yêu cầu' in response.lower() and flow._key(ctx) not in flow._drafts
        assert not any(tool=='event.update' for tool,_ in backend.calls)
    asyncio.run(run())
