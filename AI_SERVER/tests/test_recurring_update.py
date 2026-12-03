import asyncio
from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace
import time

import pytest
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.schema import UpdateChanges
from app.personal_assistant.semantic_roles import SemanticRepresentation, build_business_proposal


def fixture(conflicts=0, duplicate=False):
    flow=CalendarVoiceWorkflow(clock=lambda:datetime.fromisoformat('2026-12-03T08:00:00+07:00'))
    ctx=TrustedToolContext('7','series','fixture',delegation_token='fixture',device_id='9',dialogue_ready=True)
    request=AudioContext(deadline=time.monotonic()+5)
    row={'id':'21','title':'Toán','description':'Cũ','location':'A','timezone':'Asia/Ho_Chi_Minh',
         'starts_at':'2030-12-10T09:00:00+07:00','ends_at':'2030-12-10T10:00:00+07:00',
         'version':'a'*64,'recurrence_rule':'FREQ=DAILY;COUNT=10','status':'scheduled'}
    class Backend:
        def __init__(self):self.rows=[row]+([{**row,'id':'22'}] if duplicate else []);self.calls=[];self.prepared=[];self.bad_readback=False
        async def prepare_confirmation(self,operation,payload,*_):
            self.prepared.append(deepcopy(payload));return {'pending_id':str(len(self.prepared))}
        async def confirm_confirmation(self,*_):return {'confirmation_proof':'fixture-proof'}
        async def execute(self,tool,args,*_,**__):
            self.calls.append((tool,deepcopy(args)))
            if tool=='event.query':return SimpleNamespace(status='SUCCESS',data={'items':deepcopy(self.rows)})
            if tool=='event.check_conflict':return SimpleNamespace(status='SUCCESS',data={
                'has_conflict':bool(conflicts),'conflict_version':'b'*64,'conflicting_occurrences':conflicts,
                'total_occurrences':10,'conflict_ratio':conflicts/10,'suggest_alternative':conflicts>3})
            assert tool=='event.update'
            self.rows[0].update({k:v for k,v in args.items() if k in row})
            if self.bad_readback:self.rows[0]['location']='wrong'
            return SimpleNamespace(status='SUCCESS',backend_confirmed=True,data={'id':'21'})
    return flow,ctx,request,Backend()


def test_scope_is_required_and_single_occurrence_is_explicitly_blocked_without_mutation():
    async def run():
        flow,ctx,request,backend=fixture()
        reply=await flow.handle('Đổi lịch Toán sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        assert 'một buổi hay toàn bộ chuỗi' in reply
        draft=flow._drafts[flow._key(ctx)];assert draft['state']=='COLLECTING_SCOPE'
        await flow.handle('Một buổi',ctx,backend,request)
        assert not backend.prepared
        assert not any(t=='event.update' for t,_ in backend.calls)
        reply=await flow.handle('Toàn bộ chuỗi',ctx,backend,request)
        assert backend.prepared[-1]['edit_scope']=='series',reply
        assert '10 buổi' in reply and 'đúng không' in reply
    asyncio.run(run())


@pytest.mark.parametrize('conflicts',[0,3,4])
def test_explicit_series_scope_confirmation_conflict_readback_and_zero_inference(conflicts):
    async def run():
        flow,ctx,request,backend=fixture(conflicts)
        reply=await flow.handle('Đổi cả chuỗi lịch Toán sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        assert backend.prepared[-1]['edit_scope']=='series',reply
        assert ('vượt 30%' in reply)==(conflicts>3)
        if conflicts:
            await flow.handle('Xác nhận',ctx,backend,request)
            assert not any(t=='event.update' for t,_ in backend.calls)
        reply=await flow.handle('Xác nhận cập nhật dù trùng lịch' if conflicts else 'Xác nhận',ctx,backend,request)
        assert reply=='Đã cập nhật lịch.',reply
        assert sum(t=='event.update' for t,_ in backend.calls)==1
        assert backend.rows[0]['recurrence_rule']=='FREQ=DAILY;COUNT=10'
    asyncio.run(run())


@pytest.mark.parametrize('field,utterance,value',[
    ('location','Đổi cả chuỗi lịch Toán sang địa điểm Phòng A','Phòng A'),
    ('description','Đổi cả chuỗi lịch Toán sang mô tả Học nâng cao','Học nâng cao')])
def test_metadata_uses_same_direct_workflow_and_readback(field,utterance,value):
    async def run():
        flow,ctx,request,backend=fixture()
        reply=await flow.handle(utterance,ctx,backend,request)
        assert backend.prepared[-1][field]==value,reply
        assert value in reply
        reply=await flow.handle('Xác nhận',ctx,backend,request)
        assert reply=='Đã cập nhật lịch.',reply
        assert backend.rows[0][field]==value
    asyncio.run(run())


def test_metadata_mismatch_during_readback_is_not_success():
    async def run():
        flow,ctx,request,backend=fixture();backend.bad_readback=True
        await flow.handle('Đổi cả chuỗi lịch Toán sang địa điểm Phòng A',ctx,backend,request)
        reply=await flow.handle('Xác nhận',ctx,backend,request)
        assert reply!='Đã cập nhật lịch.' and 'chưa xác minh' in reply
    asyncio.run(run())


@pytest.mark.parametrize('utterance',['Hủy','Không đồng ý'])
def test_reject_and_cancel_preserve_stored_series(utterance):
    async def run():
        flow,ctx,request,backend=fixture()
        await flow.handle('Đổi cả chuỗi lịch Toán sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        await flow.handle(utterance,ctx,backend,request)
        assert flow._key(ctx) not in flow._drafts
        assert backend.rows[0]['starts_at'].endswith('09:00:00+07:00')
        assert not any(t=='event.update' for t,_ in backend.calls)
    asyncio.run(run())


def test_duplicate_titles_are_not_randomly_selected():
    async def run():
        flow,ctx,request,backend=fixture(duplicate=True)
        reply=await flow.handle('Đổi cả chuỗi lịch Toán sang từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        assert 'nhiều lịch' in reply and not backend.prepared
    asyncio.run(run())


def test_new_semantic_fields_are_exact_evidence_without_execution_authority():
    utterance='Sửa lịch Toán, toàn bộ chuỗi, địa điểm Phòng A'
    roles=[('ACTION','Sửa'),('TARGET_ENTITY','Toán'),('UPDATE_SCOPE','toàn bộ chuỗi'),('REPLACEMENT_LOCATION','Phòng A')]
    representation=SemanticRepresentation(intent='calendar.update',roles=[dict(role=r,text=t,source='current',slot='none') for r,t in roles])
    patch=build_business_proposal(representation,utterance).changes
    assert patch==UpdateChanges(location='Phòng A',scope_text='toàn bộ chuỗi')


@pytest.mark.parametrize('field,utterance,expected',[
    ('location','Đổi địa điểm cả chuỗi lịch Toán thành Phòng B','Phòng B'),
    ('description','Sửa mô tả cả chuỗi lịch Toán thành Học nâng cao','Học nâng cao'),
    ('ends_at','Đổi thời lượng cả chuỗi lịch Toán thành 90 phút','2030-12-10T10:30:00+07:00'),
    ('starts_at','Đổi giờ bắt đầu cả chuỗi lịch Toán sang lúc 8 giờ sáng','2030-12-10T08:00:00+07:00')])
def test_field_first_direct_requests_preserve_exact_values(field,utterance,expected):
    async def run():
        flow,ctx,request,backend=fixture()
        reply=await flow.handle(utterance,ctx,backend,request)
        assert backend.prepared,reply
        assert backend.prepared[-1][field]==expected
    asyncio.run(run())
