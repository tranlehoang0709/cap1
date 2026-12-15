import asyncio
import json
import pytest
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_pending_turn, native_tool_definitions
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript, handle_native_tool_calls
from tests.test_native_pending_31l10a14 import fixture


@pytest.mark.parametrize('domain',['calendar','memory','planning','task'])
@pytest.mark.parametrize('text,evidence,kind,expected',[
    ('Hello Ava. Xác nhận.','Xác nhận.','confirm','confirm'),
    ('Tôi đồng ý với đề xuất này','đồng ý','confirm','confirm'),
    ('Sạc nhạm!','Sạc nhạm!','reject','clarify'),
    ('Sát nhận.','Sát nhận.','confirm','clarify'),
    ('Tôi không đồng ý','đồng ý','confirm','clarify'),
    ('Tôi chưa đồng ý','đồng ý','confirm','clarify'),
    ('Bạn nói "đồng ý"','đồng ý','confirm','clarify'),
    ('Tôi đồng ý?','đồng ý','confirm','clarify'),
    ('Nếu đúng thì tôi đồng ý','đồng ý','confirm','clarify'),
    ('Tôi không đồng ý phương án này','không đồng ý','reject','reject'),
    ('Tôi đổi ý rồi, đừng lưu bản nháp này nữa','đừng lưu bản nháp này nữa','cancel','cancel'),
    ('Tôi đổi ý rồi, đừng lưu bản nháp này nữa','Tôi đổi ý rồi, đừng lưu bản nháp này nữa','cancel','cancel'),
    ('Không, đồng ý','Không, đồng ý','confirm','clarify'),
    ('Tôi đồng ý nhưng đổi giờ','đồng ý','confirm','clarify'),
])
def test_shared_grounded_control(domain,text,evidence,kind,expected):
    snap={'domain':domain,'state':'WAITING_CONFIRMATION','fields':{}}
    tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=snap)
    req=LLMRequest(ConversationKey('9','offline','6'),'t',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
    call=NativeToolCall('c','pending_response',json.dumps(dict(kind=kind,evidence=evidence)))
    assert native_pending_turn(call,req,snap).kind==expected


def test_grounded_title_supplement_preserves_calendar_time():
    async def run():
        flow,session,ctx,adapter=await fixture()
        flow.stop_draft(ctx,flow.stop_snapshot(ctx,'calendar'))
        await flow.recover_unconfirmed_create('ngày 07/12/2026 từ 13:00 đến 14:00',ctx,adapter,AudioContext(deadline=None))
        assert flow.collection_recovery_context(ctx)['missing']==('title',)
        text='Tên là đọc sách.'
        audio=AudioContext(deadline=None)
        await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=audio.native_pending_snapshot)
        req=LLMRequest(session.key,'title',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        result=await handle_native_tool_calls(req,(NativeToolCall('c','event_create_proposal',json.dumps({'title':'đọc sách','query':'đọc sách'})),),audio,
            session=session,schedule=adapter,calendar_workflow=flow,voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        draft=flow.pending_confirmation_context(ctx)
        assert draft['fields']['title']=='đọc sách'
        assert draft['fields']['starts_at'].endswith('13:00:00+07:00')
        assert not result[0]['mutated']
    asyncio.run(run())


def test_invalid_native_title_cannot_fall_back_to_raw_parser():
    async def run():
        flow,session,ctx,adapter=await fixture()
        flow.stop_draft(ctx,flow.stop_snapshot(ctx,'calendar'))
        await flow.recover_unconfirmed_create('ngày 07/12/2026 từ 13:00 đến 14:00',ctx,adapter,AudioContext(deadline=None))
        before=flow.collection_recovery_context(ctx)
        audio=AudioContext(deadline=None);text='Tạp thể yếu'
        await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=audio.native_pending_snapshot)
        req=LLMRequest(session.key,'bad-name',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        result=await handle_native_tool_calls(req,(NativeToolCall('c','pending_response',json.dumps({'kind':'supplement','evidence':text,'title':'tập thể dục'})),),audio,
            session=session,schedule=adapter,calendar_workflow=flow,voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        assert flow.collection_recovery_context(ctx)==before
        assert not result[0]['mutated'] and result[0]['status']=='validation_error'
    asyncio.run(run())


def test_uncertain_memory_content_is_retained_as_clarification_not_consent():
    from app.personal_assistant.dialogue import DialogueManager
    from app.personal_assistant.workflow import WorkflowOrchestrator
    from app.services.local_chat import LocalChatSessions
    from types import SimpleNamespace
    async def run():
        flow,session,ctx,adapter=await fixture()
        flow.stop_draft(ctx,flow.stop_snapshot(ctx,'calendar'))
        sessions=LocalChatSessions(max_sessions=8,max_turns=20,max_history_chars=16000,ttl_seconds=300)
        manager=DialogueManager(SimpleNamespace(),WorkflowOrchestrator())
        text='Gì nhớ giúp tôi là tôi thích tập thể dụng'
        req=LLMRequest(session.key,'memory-unclear',text,'System',(),LLMSettings(),
            tools=native_tool_definitions({'memory.create'},proposals=True,controls=True),tool_choice='required')
        reply=await handle_native_tool_calls(req,(NativeToolCall('c','memory_create_proposal',json.dumps({'category':'preference','content':'Tôi thích tập thể dục'})),),AudioContext(deadline=None),
            session=session,schedule=adapter,calendar_workflow=flow,voice_session_id='ws',allowed_tools={'memory.create'},proposals=True,controls=True,memory_dialogue=manager,memory_sessions=sessions)
        pending=await sessions.pending(session.key.user_id,session.key.session_id,device_id=session.key.device_id)
        assert pending and pending.uncertain and pending.confirmation=='UNCONFIRMED'
        assert pending.analysis.operations[0].entities.category=='preference'
        assert pending.analysis.operations[0].entities.content is None
        assert text in reply[0]['reply'] and not reply[0]['mutated']  # what was heard, not the guess
        from app.personal_assistant.tool_registry import native_pending_turn
        snap={'domain':'memory','state':pending.status,'fields':{},'revision':pending.revision}
        text2='Tôi thích tập thể dục'
        req2=LLMRequest(session.key,'memory-fill',text2,'System',(),LLMSettings(),
            tools=native_tool_definitions({'memory.create'},proposals=True,controls=True,pending=snap),tool_choice='required')
        patch=native_pending_turn(NativeToolCall('p','pending_response',json.dumps({'kind':'supplement','evidence':text2,'content':text2})),req2,snap)
        patch.operation_id='op1'
        ac=AudioContext(deadline=None);ac.native_pending_patch=('memory',patch,lambda:True)
        completed=await manager.turn(text2,key=session.key,timezone='Asia/Ho_Chi_Minh',context=ac,pending=pending)
        assert not completed.uncertain and completed.confirmation=='UNCONFIRMED'
        assert 'tập thể dục' in completed.analysis.operations[0].entities.content
        assert completed.analysis.operations[0].entities.category=='preference'
        assert completed.analysis.operations[0].memory.storage_policy=='CONSENT_REQUIRED'
        assert completed.status=='AWAITING_CONFIRMATION'
    asyncio.run(run())
