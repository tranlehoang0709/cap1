"""Authorized no-write post-STT acceptance probe; runs against local Gemma."""
import asyncio
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.models.llm import ConversationKey
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.personal_assistant.tool_boundary import ToolExecutionBoundary, UnavailableBackendAdapter
from app.services.local_chat import LocalChatSessions
from app.services.live_local import handle_local_voice_transcript
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext

class RejectingAdapter(UnavailableBackendAdapter):
    def __init__(self):
        self.calls = []

    async def execute(self, *args, **kwargs):
        self.calls.append(str(args[0]) if args else 'unknown')
        raise AssertionError('Backend execution forbidden by acceptance probe')

async def main():
    load_dotenv(ROOT / '.env.local', override=False)
    settings = LocalLLMSettings(timeout_seconds=300, max_output_tokens=2048)
    llm = LlamaServerAdapter(settings)
    adapter = RejectingAdapter()
    sessions = LocalChatSessions(max_sessions=10, max_turns=20,
                                 max_history_chars=64000, ttl_seconds=3600)
    manager = DialogueManager(IntentUnderstanding(llm),
                              WorkflowOrchestrator(ToolExecutionBoundary(adapter)))
    session = SimpleNamespace(key=ConversationKey('2', 'cp2-'+uuid4().hex, '3'))
    calendar = CalendarVoiceWorkflow(schedule_query_only=True)
    inputs = [
        'Tuần tới tôi muốn dành ba buổi học tiếng Anh, mỗi buổi 30 phút, xếp sao cho vừa lịch của tôi?',
        'Buổi tối nhé.',
        'Mỗi buổi một tiếng đi.',
        'Đổi thành 5 buổi.',
    ]
    try:
        print(json.dumps({'model': await llm.discover_model()}, ensure_ascii=False), flush=True)
        for index, utterance in enumerate(inputs, 1):
            before = await sessions.pending('2', session.key.session_id+':planning')
            started = time.monotonic()
            reply = await handle_local_voice_transcript(
                session, utterance, AudioContext(deadline=time.monotonic()+300),
                adapter, calendar, session.key.session_id, manager, sessions)
            after = await sessions.pending('2', session.key.session_id+':planning')
            print(json.dumps({'turn':index, 'input':utterance, 'output':reply,
                'elapsed':time.monotonic()-started,
                'before': before.model_dump(mode='json') if before else None,
                'after': after.model_dump(mode='json') if after else None,
                'backend_calls':adapter.calls}, ensure_ascii=False), flush=True)
        assert not adapter.calls
    finally:
        await llm.aclose()

if __name__ == '__main__':
    asyncio.run(main())
