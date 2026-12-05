import asyncio
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from hashlib import sha256
from types import SimpleNamespace
import json,time
import pytest
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.schema import CalendarDeleteProposal

def fixture(queued=0,unbound=False,bad_readback=False):
    original='2030-12-11T02:00:00.000Z'
    master={'id':'21','title':'Toán','timezone':'Asia/Ho_Chi_Minh','status':'scheduled','deleted_at':None,
      'starts_at':'2030-12-10T09:00:00+07:00','ends_at':'2030-12-10T10:00:00+07:00',
      'recurrence_rule':'FREQ=DAILY;COUNT=3','recurrence_exceptions':{'version':1,'overrides':{
        original:{'start_at':'2030-12-11T06:00:00.000Z','end_at':'2030-12-11T07:00:00.000Z'}}}}
    class NeverAnalyze:
        async def analyze_calendar_delete(self,*a,**kw):raise AssertionError('Direct path must use 0 Gemma')
    flow=CalendarVoiceWorkflow(delete_understanding=NeverAnalyze(),clock=lambda:datetime.fromisoformat('2026-12-03T08:00:00+07:00'))
    context=TrustedToolContext('7','delete-recurring','fixture',delegation_token='fixture',device_id='9',dialogue_ready=True)
    request=AudioContext(deadline=time.monotonic()+5)
    class Backend:
        def __init__(self):self.calls=[];self.prepared=[];self.proofs=0
        def row(self):return {**deepcopy(master),'version':sha256(json.dumps(master,sort_keys=True).encode()).hexdigest()}
        async def prepare_confirmation(self,operation,payload,*_):
            if unbound and payload.get('occurrence_start'):return {'blocker':'REMINDER_OCCURRENCE_UNBOUND'}
            self.prepared.append(deepcopy(payload));return {'pending_id':'pending','delete_preview':{'queued_deliveries':queued}}
        async def confirm_confirmation(self,pending,payload,*_):
            assert self.prepared[-1]==payload;self.proofs+=1;return {'confirmation_proof':'fixture-proof'}
        async def execute(self,tool,args,*_,**__):
            self.calls.append((tool,deepcopy(args)))
            if tool=='event.query':
                if getattr(args,'event_id',None):
                    target=self.row()
                    if bad_readback:target['recurrence_exceptions']['overrides'].pop(original,None)
                    return SimpleNamespace(status='SUCCESS',data={'target':target,'items':[] if master['deleted_at'] else [target]})
                if not getattr(args,'from_iso',None):return SimpleNamespace(status='SUCCESS',data={'items':[self.row()]})
                rows=[]
                for index in range(3):
                    start=datetime.fromisoformat(master['starts_at'])+timedelta(days=index)
                    key=start.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
                    patch=master['recurrence_exceptions']['overrides'].get(key,{})
                    if patch.get('cancelled'):continue
                    left=datetime.fromisoformat(patch.get('start_at',start.isoformat()).replace('Z','+00:00'))
                    if datetime.fromisoformat(args.from_iso)<=left<datetime.fromisoformat(args.to_iso):
                        rows.append({**self.row(),'starts_at':left.isoformat(),'ends_at':(left+timedelta(hours=1)).isoformat(),'original_start_at':key})
                return SimpleNamespace(status='SUCCESS',data={'items':rows})
            assert tool=='event.delete' and args['confirmed'] and args['confirmation_proof']
            if args.get('occurrence_start'):
                assert args['occurrence_start']==original and args['edit_scope']=='single'
                master['recurrence_exceptions']['overrides'][original]['cancelled']=True
            else:
                assert args['edit_scope']=='series';master['deleted_at']='2030-12-10T00:00:00Z';master['status']='cancelled'
            return SimpleNamespace(status='SUCCESS',backend_confirmed=True,data={'id':'21','queued_deliveries':queued})
    return flow,context,request,Backend(),master,original

def test_direct_delete_moved_occurrence_uses_original_and_does_not_announce_success_before_confirmation():
    async def run():
        flow,ctx,request,backend,master,original=fixture(queued=1)
        response=await flow.handle('Xóa một buổi lịch Toán ngày 11 tháng 12 năm 2030',ctx,backend,request)
        assert 'chỉ xóa buổi này' in response and '13 giờ' in response and 'xếp hàng' in response
        assert backend.prepared[-1]['occurrence_start']==original and not any(t=='event.delete' for t,_ in backend.calls)
        response=await flow.handle('Xác nhận xóa',ctx,backend,request)
        assert response.startswith('Đã xóa buổi đã chọn') and 'có thể vẫn phát' in response
        assert master['deleted_at'] is None and backend.proofs==1
        await flow.handle('Xác nhận xóa',ctx,backend,request)
        assert sum(t=='event.delete' for t,_ in backend.calls)==1
    asyncio.run(run())

@pytest.mark.parametrize('selection',['Ngày 11 tháng 12 năm 2030','Xóa buổi ngày 11 tháng 12 năm 2030'])
def test_unspecified_scope_asks_then_collects_exact_occurrence(selection):
    async def run():
        flow,ctx,request,backend,_,original=fixture()
        response=await flow.handle('Xóa lịch Toán',ctx,backend,request)
        assert 'một buổi hay toàn bộ chuỗi' in response and not backend.prepared
        response=await flow.handle('Một buổi',ctx,backend,request)
        assert 'xóa buổi ngày nào' in response
        await flow.handle(selection,ctx,backend,request)
        assert backend.prepared[-1]['occurrence_start']==original
    asyncio.run(run())

def test_direct_whole_series_scope_covers_all_overrides_and_is_verified():
    async def run():
        flow,ctx,request,backend,master,_=fixture()
        response=await flow.handle('Xóa toàn bộ chuỗi lịch Toán',ctx,backend,request)
        assert 'toàn bộ chuỗi' in response and 'chỉnh riêng' in response
        assert backend.prepared[-1]['edit_scope']=='series' and not backend.prepared[-1].get('occurrence_start')
        assert await flow.handle('Xác nhận xóa',ctx,backend,request)=='Đã xóa toàn bộ chuỗi.'
        assert master['deleted_at']
    asyncio.run(run())

@pytest.mark.parametrize('reply',['Không đồng ý','Hủy'])
def test_reject_and_cancel_do_not_delete_anything(reply):
    async def run():
        flow,ctx,request,backend,master,_=fixture()
        await flow.handle('Xóa toàn bộ chuỗi lịch Toán',ctx,backend,request)
        await flow.handle(reply,ctx,backend,request)
        assert flow._key(ctx) not in flow._drafts and master['deleted_at'] is None and backend.proofs==0
    asyncio.run(run())

def test_unbound_legacy_reminder_is_explained_without_automatic_scope_escalation():
    async def run():
        flow,ctx,request,backend,master,_=fixture(unbound=True)
        response=await flow.handle('Xóa một buổi lịch Toán ngày 11 tháng 12 năm 2030',ctx,backend,request)
        assert 'chưa xác định được buổi' in response and not backend.prepared
        await flow.handle('Xác nhận xóa',ctx,backend,request)
        assert not any(t=='event.delete' for t,_ in backend.calls) and master['deleted_at'] is None
    asyncio.run(run())

def test_backend_success_without_cancellation_readback_is_not_success():
    async def run():
        flow,ctx,request,backend,_,_=fixture(bad_readback=True)
        await flow.handle('Xóa một buổi lịch Toán ngày 11 tháng 12 năm 2030',ctx,backend,request)
        response=await flow.handle('Xác nhận xóa',ctx,backend,request)
        assert not response.startswith('Đã xóa') and 'chưa xác minh' in response
    asyncio.run(run())

def test_ambiguous_delete_uses_existing_analyzer_at_most_once_per_turn():
    async def run():
        flow,ctx,request,backend,_,_=fixture()
        class Analyzer:
            calls=0
            async def analyze_calendar_delete(self,text,**kw):
                self.calls+=1
                return CalendarDeleteProposal(intent='unknown',target_selector={},evidence=[text],ambiguities=[{'field':'target_selector','evidence':text}])
        analyzer=Analyzer();flow.delete_understanding=analyzer
        await flow.handle('Xóa lịch',ctx,backend,request)
        await flow.handle('Xóa lịch',ctx,backend,request)
        assert analyzer.calls==1 and not any(t=='event.delete' for t,_ in backend.calls)
    asyncio.run(run())
