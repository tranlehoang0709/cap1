import asyncio,json
import pytest
from app.models.llm import LLMRequest,NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_pending_turn,native_tool_definitions
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript,handle_native_tool_calls
from tests.test_native_pending_31l10a14 import fixture


@pytest.mark.parametrize('text',['Hello Hỡi','hmm','Tôi chưa rõ'])
def test_model_confirm_cannot_authorize_ambiguous_current_utterance(text):
    async def run():
        flow,session,ctx,adapter=await fixture()
        audio=AudioContext(deadline=None)
        await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
        snap=flow.stop_snapshot(ctx,'calendar')
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=snap)
        req=LLMRequest(session.key,'ambiguous',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        call=NativeToolCall('c','pending_response',json.dumps({'kind':'confirm','evidence':text}))
        turn=native_pending_turn(call,req,snap)
        assert turn.kind=='clarify'
        result=await handle_native_tool_calls(req,(call,),audio,session=session,schedule=adapter,
            calendar_workflow=flow,voice_session_id='ws',allowed_tools={'event.create'},proposals=True,controls=True)
        assert flow.stop_snapshot(ctx,'calendar')==snap
        assert not result[0]['mutated']
        assert adapter.calls==['event.check_conflict']
    asyncio.run(run())


@pytest.mark.parametrize('text,kind',[('đồng ý','confirm'),('không đồng ý','reject'),('hủy','cancel')])
def test_clear_short_controls_keep_existing_contract(text,kind):
    async def run():
        flow,session,ctx,adapter=await fixture()
        snap=flow.stop_snapshot(ctx,'calendar')
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True,pending=snap)
        req=LLMRequest(session.key,'clear',text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
        assert native_pending_turn(NativeToolCall('c','pending_response',json.dumps(
            {'kind':kind,'evidence':text})),req,snap).kind==kind
    asyncio.run(run())
