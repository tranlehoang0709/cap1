import asyncio
import json
import pytest
from types import SimpleNamespace
from pydantic import SecretStr
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import TOOLS, native_tool_analysis
from app.models.backend import DeviceProof
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.local_chat import LocalChatSessions
from app.services.live_local import handle_local_voice_transcript
from app.services.voice_memory import voice_memory_change
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.confirmation import ConfirmationKind
from app.personal_assistant.tool_boundary import TrustedToolContext
from tests.test_pa_memory_workflow import engine


@pytest.mark.parametrize('text,mode', [('Thay thế','replace'),('Bổ sung','append'),('Tôi chưa quyết định',None)])
def test_required_memory_keeps_existing_explicit_mode_path_without_inference_or_mutation(monkeypatch,text,mode):
    async def run():
        workflows, backend = engine(monkeypatch)
        dialogue = DialogueManager(SimpleNamespace(), workflows, max_turns=20)
        key = ConversationKey('u','s','d')
        trusted = TrustedToolContext('u','s','correlation',device_id='d',dialogue_ready=True,allowed_tools=frozenset(TOOLS))
        source = 'Hãy cập nhật nơi sống của tôi thành Huế.'
        request = LLMRequest(key,'turn',source,'System',(),LLMSettings())
        analysis = native_tool_analysis(NativeToolCall('call','memory_update_proposal',json.dumps({
            'target_query':'nơi sống','content':'Huế','category':'personal_information'})),
            request,{'memory.update'},proposals=True,controls=True)
        pending = await dialogue.turn(source,key=key,timezone='Asia/Ho_Chi_Minh',context=AudioContext(deadline=None),
            analysis=analysis,trusted_context=trusted,classified_confirmation=ConfirmationKind.OTHER)
        if pending.workflow_id:
            wf = await workflows.store.get(pending.workflow_id, dialogue._context(pending,key,trusted=trusted))
            if wf.memory_operations[0].stage == 'SELECT_SCOPE':
                pending = await dialogue.turn('1',key=key,timezone='Asia/Ho_Chi_Minh',context=AudioContext(deadline=None),
                    pending=pending,trusted_context=trusted,classified_confirmation=ConfirmationKind.OTHER)
        sessions = LocalChatSessions(max_sessions=4,max_turns=20,max_history_chars=30000,ttl_seconds=600)
        await sessions.claim('u','s',device_id='d')
        await sessions.save_pending('u','s',pending,device_id='d')
        await sessions.finish('u','s',source,None,device_id='d')
        session = SimpleNamespace(valid=True,key=key,delegation_token='unit',
            _proof=DeviceProof(deviceUid='unit-fixture',credential=SecretStr('x'*43)))
        audio = AudioContext(deadline=None)
        reply = await handle_local_voice_transcript(session,text,audio,backend,CalendarVoiceWorkflow(),
            'correlation',dialogue,sessions,native_mode=True,native_required=True)
        after = await sessions.pending('u','s',device_id='d')
        if mode is not None:
            assert reply is not None and after.memory_modes == {'op1':mode}, reply
            assert not getattr(audio,'native_pending_snapshot',None)
        else:
            assert reply is None and after.memory_modes == {}
            assert audio.native_pending_snapshot['domain'] == 'memory'
        assert all(tool == 'memory.query' for tool,_,_ in backend.calls)
        assert after.confirmation == 'UNCONFIRMED'
    asyncio.run(run())


def test_board_17_12_a_listed_memory_is_chosen_by_its_words(monkeypatch):
    # "Bạn muốn chọn thông tin nào? 1. …; 2. …" answered with the item itself, not its number.
    async def run():
        workflows, _ = engine(monkeypatch)
        dialogue = DialogueManager(SimpleNamespace(), workflows, max_turns=20)
        key = ConversationKey('u','s','d')
        trusted = TrustedToolContext('u','s','correlation',device_id='d',dialogue_ready=True,allowed_tools=frozenset(TOOLS))
        source = 'Hãy cập nhật nơi sống của tôi thành Huế.'
        request = LLMRequest(key,'turn',source,'System',(),LLMSettings())
        analysis = native_tool_analysis(NativeToolCall('call','memory_update_proposal',json.dumps({
            'target_query':'nơi sống','content':'Huế','category':'personal_information'})),
            request,{'memory.update'},proposals=True,controls=True)
        pending = await dialogue.turn(source,key=key,timezone='Asia/Ho_Chi_Minh',context=AudioContext(deadline=None),
            analysis=analysis,trusted_context=trusted,classified_confirmation=ConfirmationKind.OTHER)
        from dataclasses import replace as _replace
        ctx = _replace(dialogue._context(pending,key,trusted=trusted), dialogue_ready=True)
        wf = await workflows.store.get(pending.workflow_id, ctx)
        if wf.memory_operations[0].stage == 'LOOKUP':
            wf = await workflows.run(wf.id, ctx)
        item = wf.memory_operations[0]
        assert item.stage == 'SELECT_SCOPE' and item.candidates
        chosen = await dialogue.turn(item.candidates[0].content.capitalize() + '.',key=key,timezone='Asia/Ho_Chi_Minh',
            context=AudioContext(deadline=None),pending=pending,trusted_context=trusted,
            classified_confirmation=ConfirmationKind.OTHER)
        wf = await workflows.store.get(chosen.workflow_id, dialogue._context(chosen,key,trusted=trusted))
        assert wf.memory_operations[0].selected_ids == [item.candidates[0].id], wf.memory_operations[0]
    asyncio.run(run())
