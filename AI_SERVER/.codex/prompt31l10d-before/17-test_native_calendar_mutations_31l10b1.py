import json
from dataclasses import replace
import pytest
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_definitions, native_tool_analysis

ALLOWED={'schedule.query','event.create','event.update','event.delete'}

def test_native_patch_metadata_does_not_expand_shared_recovery_profile():
    from app.personal_assistant.schema import generation_schema
    assert not {'calendar_update','calendar_delete'} & generation_schema()['$defs']['Operation']['properties'].keys()

def analyze(text,name,args):
    request=LLMRequest(ConversationKey('9','fixture','6'),'turn',text,'System',(),LLMSettings())
    request=replace(request,tools=native_tool_definitions(ALLOWED,proposals=True,controls=True),tool_choice='required')
    return native_tool_analysis(NativeToolCall('call',name,json.dumps(args,ensure_ascii=False)),request,ALLOWED,proposals=True,controls=True).operations[0]

def test_catalog_uses_existing_selector_and_patch_contract():
    tools={t['function']['name']:t['function'] for t in native_tool_definitions(ALLOWED,proposals=True,controls=True)}
    assert {'target_selector','changes'} <= tools['event_update_proposal']['parameters']['properties'].keys()
    assert 'target_selector' in tools['event_delete_proposal']['parameters']['properties']
    assert 'event_update_proposal' not in {t['function']['name'] for t in native_tool_definitions({'schedule.query'},proposals=True,controls=True)}

def test_update_keeps_target_day_separate_from_new_hours():
    op=analyze('Sửa lịch ôn toán ngày mai thành 9 giờ đến 10 giờ sáng','event_update_proposal',
        {'target_selector':{'title':'ôn toán','date_text':'ngày mai'},'changes':{'start_text':'9 giờ','end_text':'10 giờ sáng'}})
    assert op.calendar_update.target_selector.date_text=='ngày mai'
    assert op.calendar_update.changes.end_text=='10 giờ sáng'
    assert op.action=='update'

@pytest.mark.parametrize('left,right,hours',[('9 giờ','10 giờ sáng',(9,10)),('05:00','06:00',(5,6))])
def test_native_patch_reuses_shared_clock_range_with_period_at_end(left,right,hours):
    from tests.test_recurring_update import fixture
    flow,ctx,request,backend=fixture()
    from datetime import datetime
    from app.personal_assistant.schema import UpdateChanges
    row=backend.rows[0]
    _,start,end=flow._verified_update_patch(UpdateChanges(start_text=left,end_text=right),
        row,None,datetime.fromisoformat(row['starts_at']),datetime.fromisoformat(row['ends_at']))
    assert (start.hour,end.hour)==hours

@pytest.mark.parametrize('changes',[{'title':'tên bịa'},{'date_text':'ngày kia'},{'start_text':'19:00'}])
def test_unquoted_change_is_rejected(changes):
    with pytest.raises((ValueError,Exception)):
        analyze('Sửa lịch ôn toán ngày mai','event_update_proposal',{'target_selector':{'title':'ôn toán'},'changes':changes})

def test_delete_proposal_has_no_execution_authority():
    op=analyze('Xóa lịch ôn toán ngày mai','event_delete_proposal',{'target_selector':{'title':'ôn toán','date_text':'ngày mai'}})
    assert op.calendar_delete.can_lookup and op.action=='delete'
    assert op.calendar_delete.occurrence_scope is None

def test_native_date_fragment_and_clock_range_reuse_original_evidence():
    op=analyze('Sửa lịch ôn toán ngày 25/12/2026 thành 9 giờ đến 10 giờ sáng','event_update_proposal',
        {'target_selector':{'title':'ôn toán','date_text':'25/12/2026'},'changes':{'start_text':'9 giờ đến 10 giờ sáng'}})
    assert op.calendar_update.target_selector.date_text=='ngày 25/12/2026'
    assert op.calendar_update.changes.start_text=='9 giờ'
    assert op.calendar_update.changes.end_text=='10 giờ sáng'

def test_shared_period_is_grounded_by_existing_temporal_parser():
    op=analyze('Sửa lịch ôn toán ngày 25/12/2026 thành 9 giờ đến 10 giờ sáng','event_update_proposal',
        {'target_selector':{'date_text':'25/12/2026'},'reference_text':'ôn toán',
         'changes':{'start_text':'9 giờ sáng','end_text':'10 giờ sáng'}})
    assert op.calendar_update.changes.start_text=='9 giờ sáng'

def test_invented_occurrence_scope_is_rejected():
    with pytest.raises(Exception):
        analyze('Xóa lịch ôn toán ngày mai','event_delete_proposal',{'target_selector':{'title':'ôn toán'},'occurrence_scope':'series','scope_text':'toàn bộ chuỗi'})

@pytest.mark.parametrize('operation',['update','delete'])
def test_isolated_http_policy_allows_only_granted_calendar_operation(operation):
    import httpx
    from tests.test_delivery_scope_31l10a14 import policy
    p=policy()
    body={'operation':operation,'payload':{'event_id':'fixture','title':'fixture',
        'starts_at':'2026-12-10T10:00:00+07:00','ends_at':'2026-12-10T11:00:00+07:00','timezone':'Asia/Ho_Chi_Minh'}}
    request=httpx.Request('POST','http://127.0.0.1:43000/internal/tool-execution/event-prepare?device_id=6&session_id=new',json=body)
    assert not p['scoped_post'](request)
    p['CREATE_TEST']['scopes']=['event.create','event.update','event.delete']
    assert p['scoped_post'](request)
    p['CREATE_TEST']['scopes'].append('memory.delete')
    assert not p['scoped_post'](request)

def test_occurrence_lookup_accepts_verified_master_title_after_series_rename():
    import asyncio
    from tests.test_occurrence_update import occurrence_fixture
    async def run():
        flow,ctx,request,backend,master,display,original=occurrence_fixture()
        display['master']={**master,'title':'Tên chuỗi mới'}
        from datetime import timedelta
        start=flow._event_time(display,'starts_at').replace(hour=0)
        await flow._resolve_saved_candidates('delete',flow._fold('Tên chuỗi mới'),start,start+timedelta(days=1),None,
            ctx,backend,request,edit_scope='single')
        assert backend.prepared and backend.prepared[-1]['occurrence_start']==original
    asyncio.run(run())

def test_missing_update_fields_can_be_completed_without_losing_selected_event():
    import asyncio
    from tests.test_recurring_update import fixture
    async def run():
        flow,ctx,request,backend=fixture();backend.rows[0]['recurrence_rule']=None
        op=analyze('Sửa lịch Toán','event_update_proposal',{'target_selector':{'title':'Toán'},'changes':{}})
        await flow.start_recovered_saved(op,ctx,backend,request)
        assert flow._drafts[flow._key(ctx)]['state']=='COLLECTING_UPDATE'
        await flow.handle('từ 11 giờ sáng đến 12 giờ trưa',ctx,backend,request)
        assert backend.prepared and backend.prepared[-1]['event_id']=='21'
        assert backend.prepared[-1]['starts_at'][11:16]=='11:00'
    asyncio.run(run())

def test_required_pending_admission_preserves_existing_saved_calendar_collection():
    import asyncio
    from types import SimpleNamespace
    from tests.test_recurring_update import fixture
    from app.services.live_local import handle_local_voice_transcript
    async def run():
        flow,ctx,request,backend=fixture();backend.rows[0]['recurrence_rule']=None
        op=analyze('Sửa lịch Toán','event_update_proposal',{'target_selector':{'title':'Toán'},'changes':{}})
        await flow.start_recovered_saved(op,ctx,backend,request)
        session=SimpleNamespace(valid=True,key=ConversationKey(ctx.user_id,ctx.session_id,ctx.device_id),delegation_token='fixture')
        reply=await handle_local_voice_transcript(session,'từ 11 giờ sáng đến 12 giờ trưa',request,backend,flow,
            ctx.correlation_id,native_mode=True,native_required=True)
        assert reply and backend.prepared
    asyncio.run(run())
