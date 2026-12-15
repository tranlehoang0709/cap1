import asyncio,json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import pytest
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall
from app.core.llm_config import LLMSettings
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript,handle_native_tool_calls
from app.personal_assistant.tool_registry import native_tool_definitions
from app.personal_assistant.tool_boundary import TrustedToolContext

class Adapter:
    def __init__(self):self.prepared=0;self.calls=[]
    async def execute(self,tool,*args,**kwargs):
        self.calls.append(tool)
        assert tool=='event.check_conflict'
        return SimpleNamespace(status='SUCCESS',data={'has_conflict':False,'conflict_version':'a'*64})
    async def prepare_confirmation(self,*args):
        self.prepared+=1
        return {'pending_id':f'pending-{self.prepared}'}

async def fixture():
    flow=CalendarVoiceWorkflow(clock=lambda:datetime(2026,12,5,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
    session=SimpleNamespace(valid=True,key=ConversationKey('9','pending-test','6'),delegation_token='fixture')
    ctx=TrustedToolContext('9','pending-test','ws',device_id='6',delegation_token='fixture',dialogue_ready=True)
    adapter=Adapter()
    await flow.handle('Tạo lịch đọc sách ngày 07/12/2026 từ 13:00 đến 14:00',ctx,adapter,AudioContext(deadline=None))
    return flow,session,ctx,adapter


def test_bound_conflict_question_reaches_native_pending_without_independent_calendar_search():
    async def run():
        flow,session,ctx,adapter=await fixture()
        before=flow.pending_confirmation_context(ctx)
        ac=AudioContext(deadline=None)
        reply=await handle_local_voice_transcript(session,'Tôi bị trùng với sự kiện nào, lúc mấy giờ?',ac,
            adapter,flow,'ws',native_mode=True,native_required=True)
        assert reply is None
        assert ac.native_pending_snapshot['domain']=='calendar'
        assert flow.pending_confirmation_context(ctx)==before
        assert adapter.calls==['event.check_conflict']
    asyncio.run(run())

def test_natural_confirmation_is_admitted_to_required_not_structured_fallback():
    async def run():
        flow,session,ctx,adapter=await fixture()
        audio=AudioContext(deadline=None)
        reply=await handle_local_voice_transcript(session,'Xác nhận yêu cầu',audio,adapter,flow,'ws',native_mode=True,native_required=True)
        assert reply is None
        assert audio.native_pending_snapshot['domain']=='calendar'
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=audio.native_pending_snapshot)
        assert 'pending_response' in {t['function']['name'] for t in tools}
        assert flow.pending_confirmation_context(ctx) is not None
    asyncio.run(run())

@pytest.mark.parametrize('kind,evidence,text',[
    ('explain','đề xuất','Bạn đọc lại đề xuất giúp tôi'),
    ('clarify','chắc','Tôi chưa chắc'),
    ('reject','không đồng ý','Tôi không đồng ý phương án này'),
])
def test_pending_native_choices_preserve_or_decline_without_mutation(kind,evidence,text):
    async def run():
        flow,session,ctx,adapter=await fixture();audio=AudioContext(deadline=None)
        await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
        assert getattr(audio,'native_pending_snapshot',None)
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=audio.native_pending_snapshot)
        req=LLMRequest(session.key,'decision',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        result=await handle_native_tool_calls(req,(NativeToolCall('c','pending_response',json.dumps({'kind':kind,'evidence':evidence})),),audio,
            session=session,schedule=adapter,calendar_workflow=flow,voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        assert result[0]['terminal'] and not result[0]['mutated']
        assert ('đọc sách' in result[0]['reply']) if kind=='explain' else result[0]['reply']
        assert (flow.pending_confirmation_context(ctx) is None)==(kind=='reject'), result
        assert adapter.calls==['event.check_conflict']
    asyncio.run(run())

def test_changed_revision_cannot_apply_old_native_decision():
    async def run():
        flow,session,ctx,adapter=await fixture();audio=AudioContext(deadline=None)
        text='Xác nhận yêu cầu'
        await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=audio.native_pending_snapshot)
        flow._drafts[flow._key(ctx)]['title']='đề xuất mới'
        req=LLMRequest(session.key,'decision',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        result=await handle_native_tool_calls(req,(NativeToolCall('c','pending_response','{"kind":"confirm","evidence":"Xác nhận"}'),),audio,
            session=session,schedule=adapter,calendar_workflow=flow,voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        assert result[0]['mutated'] is False
        assert adapter.calls==['event.check_conflict']
    asyncio.run(run())

@pytest.mark.parametrize('period,accepted',[('07/12/2026',True),('08/12/2026',False),
    ('ngày 7 tháng 12 năm 2026',True),('ngày 8 tháng 12 năm 2026',False),
    ('07/12/2026 và ngày 8 tháng 12 năm 2026',False)])
def test_time_edit_can_repeat_only_the_bound_calendar_date(period,accepted):
    async def run():
        flow,session,ctx,adapter=await fixture()
        audio=AudioContext(deadline=None)
        text='Đổi sang từ 9 giờ đến 10 giờ sáng cùng ngày.'
        await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
        before=flow.pending_confirmation_context(ctx)
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=audio.native_pending_snapshot)
        req=LLMRequest(session.key,'edit',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        call=NativeToolCall('edit','pending_response',json.dumps(
            {'kind':'correct','evidence':text,'period_text':period,'title':'đọc sách'}))
        result=await handle_native_tool_calls(req,(call,),audio,session=session,schedule=adapter,
            calendar_workflow=flow,voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        after=flow.pending_confirmation_context(ctx)
        if accepted:
            assert after['fields']['starts_at']=='2026-12-07T09:00:00+07:00'
            assert after['fields']['ends_at']=='2026-12-07T10:00:00+07:00'
            assert after['revision']!=before['revision']
        else:
            assert after==before and result[0]['status']=='validation_error'
        assert not result[0]['mutated']
    asyncio.run(run())


def test_edit_requires_new_revision_and_duplicate_decisions_are_rejected():
    async def run():
        flow,session,ctx,adapter=await fixture();audio=AudioContext(deadline=None)
        text='Tôi muốn đổi thời gian thành từ 14:00 đến 15:00'
        await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
        before=flow.pending_confirmation_context(ctx)
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=audio.native_pending_snapshot)
        req=LLMRequest(session.key,'edit',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        call=NativeToolCall('c','pending_response',json.dumps({'kind':'correct','evidence':'đổi thời gian','period_text':'từ 14:00 đến 15:00'}))
        result=await handle_native_tool_calls(req,(call,),audio,session=session,schedule=adapter,calendar_workflow=flow,
            voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        after=flow.pending_confirmation_context(ctx)
        assert after['revision']!=before['revision'] and after['pending_id']!=before['pending_id']
        assert after['fields']['starts_at'].startswith('2026-12-07T14:00')
        assert not result[0]['mutated']
        result=await handle_native_tool_calls(req,(call,call),audio,session=session,schedule=adapter,calendar_workflow=flow,
            voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        assert result[0]['status']=='validation_error'
        assert adapter.prepared==2
    asyncio.run(run())

@pytest.mark.parametrize('text,args',[
    ('Bạn có thể xác nhận không?',{'kind':'confirm','evidence':'xác nhận'}),
    ('Nếu đúng thì tôi xác nhận',{'kind':'confirm','evidence':'xác nhận'}),
    ('Tôi nói "xác nhận" chứ chưa đồng ý',{'kind':'confirm','evidence':'xác nhận'}),
    ('Tôi chưa quyết định',{'kind':'confirm','evidence':'đồng ý'}),
    ('Xác nhận yêu cầu',{'kind':'confirm','evidence':'Xác nhận','pending_id':'invented'}),
])
def test_untrusted_or_non_authorizing_evidence_never_confirms(text,args):
    from app.personal_assistant.tool_registry import native_pending_turn
    from app.personal_assistant.understanding import UnderstandingError
    tools=native_tool_definitions(set(),controls=True,pending={'domain':'calendar','state':'WAITING_CONFIRMATION'})
    req=LLMRequest(ConversationKey('9','test','6'),'c',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
    try:result=native_pending_turn(NativeToolCall('c','pending_response',json.dumps(args)),req,{})
    except (ValueError,UnderstandingError):return
    assert result.kind=='clarify'

def test_common_binding_is_domain_scoped_and_rechecked():
    from app.personal_assistant.confirmation import native_confirmation_for,ConfirmationKind
    audio=AudioContext(deadline=None);valid=[True]
    for domain in ('calendar','memory','task','planning','reminder'):
        audio.native_pending_control=(domain,ConfirmationKind.CONFIRM,lambda:valid[0])
        assert native_confirmation_for(audio,domain)==ConfirmationKind.CONFIRM
        assert native_confirmation_for(audio,'other') is None
        valid[0]=False
        assert native_confirmation_for(audio,domain) is None
        valid[0]=True

def test_pending_context_is_separate_from_transcript_and_history():
    req=LLMRequest(ConversationKey('9','s','6'),'c','Xác nhận yêu cầu','Conversation profile',(),LLMSettings(),
        pending_context='{"domain":"calendar","state":"WAITING_CONFIRMATION"}')
    assert req.transcript=='Xác nhận yêu cầu' and req.history==()
    assert req.system_prompt=='Conversation profile'

def test_control_may_repeat_verified_target_but_cannot_replace_it():
    from app.personal_assistant.tool_registry import native_pending_turn,native_pending_context
    snap={'domain':'calendar','state':'WAITING_CONFIRMATION','pending_id':'private','revision':'private',
        'fields':{'title':'đọc sách','confirmation_proof':'private'}}
    public=native_pending_context(snap)
    assert 'private' not in json.dumps(public)
    tools=native_tool_definitions(set(),controls=True,pending=snap)
    req=LLMRequest(ConversationKey('9','s','6'),'c','Bạn đọc lại đề xuất giúp tôi','System',(),LLMSettings(),tools=tools,tool_choice='required')
    turn=native_pending_turn(NativeToolCall('c','pending_response','{"kind":"explain","title":"đọc sách"}'),req,snap)
    assert turn.kind=='explain' and not turn.entities.model_fields_set
    with pytest.raises(ValueError):
        native_pending_turn(NativeToolCall('c','pending_response','{"kind":"explain","title":"đối tượng khác"}'),req,snap)

def test_clear_collection_supplement_keeps_existing_direct_path():
    async def run():
        flow,session,ctx,adapter=await fixture()
        flow._drafts.clear()
        await flow.handle('Tạo lịch đọc sách ngày 07/12/2026',ctx,adapter,AudioContext(deadline=None))
        audio=AudioContext(deadline=None)
        reply=await handle_local_voice_transcript(session,'Từ 4 giờ đến 5 giờ chiều',audio,adapter,flow,'ws',native_mode=True,native_required=True)
        assert reply is not None
        assert flow.pending_confirmation_context(ctx) is not None,(reply,flow._drafts)
        assert flow.pending_confirmation_context(ctx)['fields']['starts_at'].startswith('2026-12-07T16:00')
        assert audio.native_pending_snapshot is None
    asyncio.run(run())

@pytest.mark.parametrize('start,end', [
    ('Từ 7 giờ sáng.', 'Đến 8 giờ sáng.'),
    ('Bắt đầu lúc 07:00.', 'Kết thúc lúc 08:00.'),
    ('Bảy giờ sáng nhé.', 'Tám giờ sáng thì xong.'),
    ('Lúc 7 giờ sáng.', 'Một tiếng nhé.'),
    ('Bắt đầu 7 giờ sáng.', 'Một giờ sau kết thúc.'),
    ('Bắt đầu từ 7 giờ sáng.', 'Cho kéo dài 60 phút.'),
    ('Từ 7g sáng.', 'Đến 8g sáng.'),
    ('Bắt đầu 7 giờ sáng.', 'Kết thúc 8 giờ sáng.'),
])
def test_end_only_collection_supplement_keeps_start_and_requires_confirmation(start,end):
    async def run():
        flow,session,ctx,adapter=await fixture()
        flow._drafts.clear()
        await flow.handle('Tạo lịch đọc sách ngày 07/12/2026',ctx,adapter,AudioContext(deadline=None))
        for text in (start,end):
            reply=await handle_local_voice_transcript(session,text,AudioContext(deadline=None),
                adapter,flow,'ws',native_mode=True,native_required=True)
            assert reply is not None
        pending=flow.pending_confirmation_context(ctx)
        assert pending is not None, (reply,flow._drafts)
        assert pending['fields']['starts_at']=='2026-12-07T07:00:00+07:00'
        assert pending['fields']['ends_at']=='2026-12-07T08:00:00+07:00'
        assert adapter.calls.count('event.check_conflict')==2
        assert adapter.prepared==2
    asyncio.run(run())


def test_temporal_supplement_cannot_become_an_unverified_event_title():
    async def run():
        flow,session,ctx,adapter=await fixture();flow._drafts.clear()
        text='Thời gian học dự kiến là từ 8 giờ đến 9 giờ tối ngày mai'
        before=adapter.prepared
        reply=await flow.recover_unconfirmed_create(text,ctx,adapter,AudioContext(deadline=None))
        draft=flow._drafts[flow._key(ctx)]
        assert not draft.get('title')
        assert draft['date']=='2026-12-06'
        assert draft['starts_at'].startswith('2026-12-06T20:00')
        assert draft['ends_at'].startswith('2026-12-06T21:00')
        assert 'tên' in reply and adapter.prepared==before
        assert flow.pending_confirmation_context(ctx) is None
    asyncio.run(run())

def test_two_hour_units_are_not_a_minute_value():
    flow=CalendarVoiceWorkflow()
    parsed=flow._parse('Lịch bắt đầu từ 10h, 11h tối',partial=True)
    assert not parsed.get('starts_at'), parsed

@pytest.mark.parametrize('clock',['22:11','22h11','22 giờ 11 phút'])
def test_explicit_minutes_remain_supported(clock):
    parsed=CalendarVoiceWorkflow()._parse('Tạo lịch đọc sách ngày mai từ '+clock+' đến 23:00',partial=True)
    assert parsed['starts_at'][11:16]=='22:11'
