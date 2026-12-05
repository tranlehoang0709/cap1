"""Isolated acceptance checks. No model, HTTP, database, or service startup."""
import asyncio
import ast
from datetime import datetime
from pathlib import Path
import runpy
from types import SimpleNamespace as NS
from unittest.mock import patch

from app.models.llm import ConversationKey, ProviderDelta, ProviderDone
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from app.services.llm import LLMRunner
from app.services.mock_tts import MockTTS

KEY = ConversationKey('7', 'isolated', '9')
NOW = datetime.fromisoformat('2026-12-02T09:00:00+07:00')


class Backend:
    def __init__(self, status='SUCCESS', readback=True):
        self.status, self.readback = status, readback
        self.calls, self.row = [], None
        self.reminder_notify_ready = True

    def supports(self, tool):
        return True

    async def prepare_confirmation(self, *args, **kwargs):
        return {'pending_id': 'server-pending'}

    async def confirm_confirmation(self, *args, **kwargs):
        return {'confirmation_proof': 'isolated-proof'}

    async def execute(self, tool, args, context, **kwargs):
        self.calls.append(tool)
        if tool == 'event.check_conflict':
            return NS(status='SUCCESS', data={'has_conflict': False, 'conflict_version': 'a' * 64}, backend_confirmed=True)
        if tool == 'event.create':
            self.row = dict(args, id='123', version=1, status='scheduled')
            return NS(status=self.status, data={'id': '123'}, backend_confirmed=True)
        if tool == 'schedule.query':
            return NS(status='SUCCESS', data={'items': [self.row] if self.readback else []})
        raise AssertionError(tool)

    async def reminder_exchange(self, action, body, *args):
        self.calls.append('reminder.' + action)
        if action == 'events':
            return {'items': [self.row]}
        if action == 'query':
            return {'items': []}
        if action == 'create-prepare':
            assert body['offset_minutes'] == 10
            return {'pending_id': 'reminder-pending'}
        raise AssertionError(action)


async def route(text, flow, backend, analyzer=None):
    context = AudioContext(deadline=None)
    session = NS(key=KEY, valid=True, _proof=None, delegation_token=None)
    reply = await handle_local_voice_transcript(
        session, text, context, backend, flow, 'voice', understanding=analyzer)
    return reply, context


async def main():
    flow = CalendarVoiceWorkflow(clock=lambda: NOW)
    backend = Backend()
    reply, context = await route('Giải thích cầu vồng', flow, backend)
    assert reply is None and context.general_chat_admission == (KEY, 'Giải thích cầu vồng')
    assert not context._recovery_claimed and not backend.calls
    print('T01 clear chat admission, no recovery: PASS')

    reply, context = await route('ừm...', flow, backend)
    assert reply and context.general_chat_admission is None
    print('T02 UNKNOWN without analyzer clarifies, no chat: PASS')

    create = 'Tạo lịch học đàn ngày mai từ 8 giờ sáng đến 9 giờ sáng'
    reply, context = await route(create, flow, backend)
    assert reply and context.general_chat_admission is None
    assert backend.calls == ['event.check_conflict'] and not context._recovery_claimed
    snapshot = next(iter(flow._drafts.values())).copy()
    reply, context = await route('ừm...', flow, backend)
    assert reply and context.general_chat_admission is None
    assert next(iter(flow._drafts.values())) == snapshot
    print('T03 clear business direct; T04 unclear confirmation preserves pending: PASS')

    reply, context = await route('Giải thích cầu vồng', flow, backend)
    assert reply is None and context.general_chat_admission
    assert next(iter(flow._drafts.values())) == snapshot
    print('T05 independent chat preserves pending: PASS')

    for status, readback, success in [('FORBIDDEN', True, False), ('SUCCESS', False, False), ('SUCCESS', True, True)]:
        local_flow = CalendarVoiceWorkflow(clock=lambda: NOW)
        fake = Backend(status, readback)
        await route(create, local_flow, fake)
        reply, context = await route('Xác nhận', local_flow, fake)
        assert ('Đã lưu lịch.' in reply) == success, (status, readback, reply)
        assert context.general_chat_admission is None and not context._recovery_claimed
        assert fake.calls.count('event.create') == 1
        if success:
            assert 'nhắc trước 10 phút' in reply
            assert fake.calls.index('schedule.query') < fake.calls.index('reminder.create-prepare')
        print(f'T06 backend={status}, readback={readback}, success={success}: PASS')

    calls = []
    async def recover(_, text, snapshot, key, context):
        calls.append((text, snapshot))
        assert context.claim_semantic_recovery()
        return NS(kind='chat')
    with patch('app.services.live_local.DialogueManager.resolve_recovery', recover):
        reply, context = await route('Bầu trời có màu gì?', CalendarVoiceWorkflow(clock=lambda: NOW), Backend(), NS())
        assert reply is None and context.general_chat_admission and len(calls) == 1
        assert not context.claim_semantic_recovery()
    print('T07 validated recovery chat and once-per-turn cap: PASS')
    async def unavailable(_, text, snapshot, key, context):
        assert context.claim_semantic_recovery()
        raise ValueError('isolated invalid semantic result')
    with patch('app.services.live_local.DialogueManager.resolve_recovery', unavailable):
        reply, context = await route('Bầu trời có màu gì?', CalendarVoiceWorkflow(clock=lambda: NOW), Backend(), NS())
        assert reply and context.general_chat_admission is None
        assert not context.claim_semantic_recovery()
    print('T07b invalid recovery result fails closed: PASS')

    # Reuse only offline fixtures; no test function or test runner is invoked.
    fixtures = runpy.run_path('tests/test_orchestrator.py')
    async def playback(admit, invalidate=False):
        started, release = asyncio.Event(), asyncio.Event()
        class Provider:
            def __init__(self): self.requests = 0
            async def stream(self, request, context):
                self.requests += 1
                yield ProviderDelta('Cầu vồng là hiện tượng quang học. ')
                await release.wait()
                yield ProviderDone(True, 'completed')
        class Speech(MockTTS):
            async def synthesize(self, request, context):
                started.set()
                async for event in super().synthesize(request, context):
                    yield event
        provider, speech = Provider(), Speech(((b'a0',), (b'b0',)))
        items = fixtures['setup'](llm=provider, tts=speech, seconds=4)
        orch, _, _, _, _, output, _ = items
        orch.require_chat_admission = True
        orch.chat_runner = LLMRunner(LLMSettings(_env_file=None, voice_chat_streaming=True))
        async def handler(text, context):
            context.general_chat_admission = (orch.key, text) if admit else None
            return None
        orch.transcript_handler = handler
        if invalidate:
            # Invalidate after LLM runner emits text, before TTS consumes it.
            original = orch.playback.play
            async def guarded(tts, audio_output, texts, **kwargs):
                async def revoke():
                    async for chunk in texts:
                        orch.turn.audio.context.general_chat_admission = None
                        yield chunk
                return await original(tts, audio_output, revoke(), **kwargs)
            orch.playback.play = guarded
        task = orch.start_turn('isolated-turn')
        await fixtures['end_input'](items)
        if admit and not invalidate:
            await asyncio.wait_for(started.wait(), 1)
            assert not release.is_set() and provider.requests == 1
        release.set()
        if not invalidate:
            await asyncio.wait_for(output.finished.wait(), 1)
            output.confirm_complete(output.scope)
        outcome = await asyncio.wait_for(task, 2)
        if invalidate:
            assert outcome.error and not speech.requests
        elif not admit:
            assert provider.requests == 0
            assert 'chưa hiểu' in speech.requests[0].text
        else:
            assert not outcome.error and outcome.receipt
    await playback(True)
    await playback(False)
    await playback(True, invalidate=True)
    print('T08 streaming before provider done; T09 no admission; T10 revoked pre-TTS: PASS')
    for filename in ('app/services/live_local.py', 'app/services/orchestrator.py'):
        ast.parse(Path(filename).read_text(encoding='utf-8'))
    print('AST: PASS')


asyncio.run(main())
