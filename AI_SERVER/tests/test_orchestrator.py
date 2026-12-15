"""In-memory mock E2E only, no live speech/Cloud/robot validation."""

import asyncio
from datetime import datetime
import io
import json
import logging
from types import SimpleNamespace

import pytest

from app.core.llm_config import LLMSettings
from app.core.logging import configure_logging, get_logger, _JsonFormatter
from app.models.audio import AudioFrame, AudioMetadata, TranscriptionResult
from app.models.llm import ConversationKey, ProviderDelta, ProviderDone
from app.models.tts import AudioFormat, PlaybackLimits, TTSConfig, TTSAudioChunk
from app.services.llm import LLMRunner
from app.services.mock_llm import MockLLMAdapter
from app.services.mock_tts import MockAudioOutput, MockTTS
from app.services.orchestrator import AIOrchestrator, Control, OrchestrationLimits, SessionState
from app.services.turn_detection import TextRules, TurnDetectionConfig


class Clock:
    value = 0
    def __call__(self):
        return self.value


class MockSTT:
    def __init__(self, value="Chào.", *, early=False):
        self.value, self.early = value, early
        self.partial = asyncio.Event()
        self.frames = []
        self.released = 0
    async def transcribe(self, audio, context):
        try:
            frame = await audio.read()
            if frame is not None:
                self.frames.append(frame.payload)
            yield TranscriptionResult(self.value, False)
            self.partial.set()
            if not self.early:
                while (frame := await audio.read()) is not None:
                    self.frames.append(frame.payload)
            yield TranscriptionResult(self.value, True)
        finally:
            self.released += 1


def setup(*, user="u", device="d", stt=None, llm=None, tts=None, seconds=2, input_bytes=20, output=None, runner=None):
    clock = Clock()
    stt = stt or MockSTT()
    llm = llm or MockLLMAdapter((ProviderDelta("Xin chào. "), ProviderDelta("Tôi là AIVA."), ProviderDone(True, "completed")), delay_seconds=.01)
    tts = tts or MockTTS(((b"a0", b"a1"), (b"b0",)), delay_seconds=.005)
    output = output or MockAudioOutput()
    vad = []
    def activity(frame):
        vad.append(frame.payload)
        return frame.payload == b"speech"
    orch = AIOrchestrator(ConversationKey(user, "session", device), stt=stt, llm=llm, tts=tts, output=output,
        llm_runner=runner or LLMRunner(LLMSettings()), input_metadata=AudioMetadata("opus", 16000, 1, 60),
        turn_config=TurnDetectionConfig(700, 300, 15000), language_rules=TextRules((".",), ("...", "và")),
        speech_activity=activity, tts_config=TTSConfig("mock-model", "mock-voice", "vi",
            AudioFormat(AudioMetadata("pcm", 8000, 1, 10, "s16le"), "raw")),
        playback_limits=PlaybackLimits(2, 8, 4, 4, 500, 5),
        limits=OrchestrationLimits(seconds, .005, 4, input_bytes, 5, 10000), system_prompt="PRIVATE_PROMPT",
        clock_ms=clock)
    return orch, clock, stt, llm, tts, output, vad


async def end_input(items):
    orch, clock, stt, *_ = items
    assert orch.microphone(orch.turn.turn_id, AudioFrame(b"speech"))
    await asyncio.wait_for(stt.partial.wait(), 1)
    await asyncio.sleep(0)
    clock.value = 100
    assert orch.microphone(orch.turn.turn_id, AudioFrame(b"quiet"))
    clock.value = 800
    orch.tick()


def test_mock_e2e_streaming_half_duplex_and_metrics():
    async def scenario():
        items = setup()
        orch, clock, stt, llm, tts, output, vad = items
        task = orch.start_turn("t1")
        await end_input(items)
        assert orch.state == SessionState.PROCESSING
        assert not orch.microphone("t1", AudioFrame(b"processing"))
        with pytest.raises(ValueError):
            orch.start_turn("duplicate")
        await asyncio.wait_for(output.finished.wait(), 1)
        assert orch.state == SessionState.SPEAKING and not task.done()
        assert not orch.microphone("t1", AudioFrame(b"speaking"))
        assert stt.frames == [b"speech", b"quiet"] and vad == stt.frames
        assert [(a.segment_index, a.chunk.sequence) for a in output.delivered] == [(0, 0), (0, 1), (1, 0)]
        output.confirm_complete(output.scope)
        result = await task
        assert result.state == SessionState.LISTENING and not result.error and result.receipt
        assert len(llm.requests) == 1 and stt.released == 1 and tts.released == 2
        assert all(value is not None and value >= 0 for value in vars(result.metrics).values())
        with pytest.raises(ValueError, match="Duplicate"):
            orch.start_turn("t1")
        assert not [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
        print("MOCK metrics:", vars(result.metrics))
    asyncio.run(scenario())


def test_final_alone_waits_for_vad_boundary():
    async def scenario():
        items = setup(stt=MockSTT(early=True))
        orch, clock, stt, llm, _, output, _ = items
        task = orch.start_turn("t")
        orch.microphone("t", AudioFrame(b"speech"))
        await stt.partial.wait()
        for _ in range(10):
            await asyncio.sleep(0)
        assert orch.state == SessionState.LISTENING and not llm.requests
        clock.value = 100
        orch.microphone("t", AudioFrame(b"quiet"))
        clock.value = 800
        orch.tick()
        await asyncio.wait_for(output.finished.wait(), 1)
        output.confirm_complete(output.scope)
        assert (await task).receipt and len(llm.requests) == 1
    asyncio.run(scenario())


@pytest.mark.parametrize("command", list(Control))
def test_controls_during_speaking_close_and_no_late_audio(command):
    async def scenario():
        items = setup()
        orch, _, _, _, _, output, _ = items
        task = orch.start_turn("t")
        await end_input(items)
        await output.finished.wait()
        before = len(output.delivered)
        assert not await orch.control(command, key=ConversationKey("wrong", "session", "d"), turn_id="t")
        assert await orch.control(command, key=orch.key, turn_id="t")
        result = await task
        assert result.state == (SessionState.LISTENING if command == Control.ABORT else SessionState.CLOSED)
        assert output.aborted and len(output.delivered) == before and orch.playback.queue.bytes == 0
        assert not orch.microphone("t", AudioFrame(b"late"))
    asyncio.run(scenario())


@pytest.mark.parametrize("mode", ["deadline", "turn_timeout", "empty", "provider", "overflow"])
def test_error_policies_never_call_llm(mode):
    class BrokenSTT(MockSTT):
        async def transcribe(self, audio, context):
            raise RuntimeError("PRIVATE_PROVIDER_SECRET")
            yield
    async def scenario():
        stt = BrokenSTT() if mode == "provider" else MockSTT("" if mode == "empty" else "Chào.", early=mode == "empty")
        items = setup(stt=stt, seconds=.03 if mode == "deadline" else 2, input_bytes=2 if mode == "overflow" else 20)
        orch, clock, _, llm, *_ = items
        task = orch.start_turn("t")
        if mode in ("empty", "provider", "overflow"):
            orch.microphone("t", AudioFrame(b"speech"))
        if mode == "turn_timeout":
            clock.value = 15000
            orch.tick()
        result = await asyncio.wait_for(task, 1)
        assert result.state == SessionState.ERROR and result.error and not llm.requests
        assert orch.turn.audio.buffered_bytes == 0
        assert "PRIVATE" not in result.error
    asyncio.run(scenario())


def test_two_sessions_and_second_turn_isolation():
    async def scenario():
        runner = LLMRunner(LLMSettings())
        a, b = setup(user="A", device="dA", runner=runner), setup(user="B", device="dB", runner=runner)
        ta, tb = a[0].start_turn("one"), b[0].start_turn("one")
        await asyncio.gather(end_input(a), end_input(b))
        await asyncio.gather(a[5].finished.wait(), b[5].finished.wait())
        a[5].confirm_complete(a[5].scope)
        b[5].confirm_complete(b[5].scope)
        assert (await ta).receipt and (await tb).receipt
        assert a[3].requests[0].key != b[3].requests[0].key
        assert a[0].conversation.history is not b[0].conversation.history
        a[1].value = 1000
        next_task = a[0].start_turn("two")
        assert not a[0].microphone("one", AudioFrame(b"late"))
        await a[0].control(Control.DISCONNECT, key=a[0].key, turn_id="two")
        assert (await next_task).state == SessionState.CLOSED
        assert b[0].state == SessionState.LISTENING
    asyncio.run(scenario())


def test_safe_structured_logs():
    configure_logging("info")
    sink = io.StringIO()
    handler = logging.StreamHandler(sink)
    handler.setFormatter(_JsonFormatter())
    get_logger().addHandler(handler)
    async def scenario():
        items = setup()
        orch = items[0]
        task = orch.start_turn("PRIVATE_TURN_ID")
        await end_input(items)
        await items[5].finished.wait()
        items[5].confirm_complete(items[5].scope)
        await task
    try:
        asyncio.run(scenario())
    finally:
        get_logger().removeHandler(handler)
    logs = sink.getvalue()
    assert "orchestrator.latency" in logs and "turn_ref" in logs and "latency_ms" in logs
    assert "PRIVATE_PROMPT" not in logs and "PRIVATE_TURN_ID" not in logs and "speech" not in logs


@pytest.mark.parametrize("stage", ["listening", "llm", "tts"])
def test_abort_at_each_stage_discards_late_provider_results(stage):
    class LateProvider:
        def __init__(self):
            self.started = asyncio.Event()
            self.released = False
        async def stream(self, request, context):
            self.started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                yield ProviderDelta("LATE_PRIVATE_TEXT.")
            finally:
                self.released = True
        async def synthesize(self, request, context):
            self.started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                yield TTSAudioChunk(0, b"xx", request.config.audio_format)
            finally:
                self.released = True
    async def scenario():
        provider = LateProvider()
        items = setup(llm=provider if stage == "llm" else None, tts=provider if stage == "tts" else None)
        orch, _, _, llm, tts, output, _ = items
        task = orch.start_turn("t")
        if stage != "listening":
            await end_input(items)
            await provider.started.wait()
        await orch.control(Control.ABORT, key=orch.key, turn_id="t")
        result = await task
        assert result.state == SessionState.LISTENING and not output.delivered
        if stage != "listening":
            assert provider.released
        assert orch.turn.audio.buffered_bytes == 0
        assert not [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
    asyncio.run(scenario())


def test_abort_is_idempotent_turn_scoped_and_keeps_session_history():
    async def scenario():
        items = setup()
        orch, _, _, _, _, output, _ = items
        first = orch.start_turn("old")
        await end_input(items)
        await output.finished.wait()
        assert await orch.control(Control.ABORT, key=orch.key, turn_id="old")
        assert await first
        assert orch.state == SessionState.LISTENING
        assert orch.conversation.history[-2].role == "user"
        assert orch.conversation.history[-1].text == "[response interrupted]"
        assert await orch.control(Control.ABORT, key=orch.key, turn_id="old")

        items[1].value = 1000
        second = orch.start_turn("new")
        assert not await orch.control(Control.ABORT, key=orch.key, turn_id="old")
        await orch.control(Control.ABORT, key=orch.key, turn_id="new")
        result = await second
        assert result.state == SessionState.LISTENING
        assert orch.conversation.history[-1].text == "[response interrupted]"
        assert output.aborted
    asyncio.run(scenario())


@pytest.mark.parametrize("mode", ["llm_failure", "llm_incomplete", "tts_oversized", "playback_timeout"])
def test_pipeline_errors_abort_without_reopening(mode):
    class FailureLLM:
        async def stream(self, request, context):
            raise RuntimeError("PRIVATE_SECRET")
            yield
    async def scenario():
        llm = FailureLLM() if mode == "llm_failure" else None
        if mode == "llm_incomplete":
            llm = MockLLMAdapter((ProviderDelta("Câu đủ. dở"), ProviderDone(False, "token_limit")))
        tts = MockTTS(((b"oversized",),)) if mode == "tts_oversized" else None
        items = setup(llm=llm, tts=tts, seconds=.12 if mode == "playback_timeout" else 2)
        task = items[0].start_turn("t")
        await end_input(items)
        result = await asyncio.wait_for(task, 1)
        assert result.state == SessionState.ERROR and result.error and not result.receipt
        assert items[0].playback.queue.bytes == 0
        assert items[5].aborted
        assert "PRIVATE" not in result.error
        with pytest.raises(ValueError):
            items[0].start_turn("new")
    asyncio.run(scenario())


def test_first_audio_before_llm_generation_finishes():
    class StreamingLLM:
        def __init__(self):
            self.proceed = asyncio.Event()
            self.finished = False
        async def stream(self, request, context):
            yield ProviderDelta("Câu một. ")
            await self.proceed.wait()
            yield ProviderDelta("Câu hai.")
            yield ProviderDone(True, "completed")
            self.finished = True
    class ObservedSink(MockAudioOutput):
        def __init__(self):
            super().__init__()
            self.first = asyncio.Event()
        async def write(self, audio, context):
            await super().write(audio, context)
            self.first.set()
    async def scenario():
        llm, output = StreamingLLM(), ObservedSink()
        items = setup(llm=llm, output=output)
        task = items[0].start_turn("t")
        await end_input(items)
        await asyncio.wait_for(output.first.wait(), 1)
        assert not llm.finished and items[0].state == SessionState.SPEAKING
        llm.proceed.set()
        await output.finished.wait()
        output.confirm_complete(output.scope)
        assert (await task).receipt and llm.finished
    asyncio.run(scenario())


def test_direct_task_cancel_before_start_clears_input():
    async def scenario():
        items = setup()
        orch = items[0]
        task = orch.start_turn("t")
        orch.microphone("t", AudioFrame(b"speech"))
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0)
        assert orch.turn.audio.buffered_bytes == 0 and orch.state == SessionState.ERROR
        assert not items[3].requests
    asyncio.run(scenario())

def test_manual_stop_preserves_silence_threshold_and_drops_mic():
    async def scenario():
        items=setup()
        orch,clock,stt,llm,tts,output,vad=items
        task=orch.start_turn('manual')
        assert orch.accepting_input
        orch.microphone('manual',AudioFrame(b'speech'))
        await stt.partial.wait()
        clock.value=100
        assert orch.stop_input('manual')
        assert not orch.accepting_input
        assert not orch.microphone('manual',AudioFrame(b'late'))
        clock.value=799; orch.tick()
        assert not llm.requests and orch.state==SessionState.LISTENING
        clock.value=800; orch.tick()
        await asyncio.wait_for(output.finished.wait(),1)
        output.confirm_complete(output.scope)
        result=await task
        assert result.state==SessionState.LISTENING and len(llm.requests)==1
        assert vad==[b'speech']
    asyncio.run(scenario())


def test_deferred_stt_waits_for_explicit_boundary_and_drops_late_mic():
    class DeferredSTT(MockSTT):
        def __init__(self):
            super().__init__()
            self.started = asyncio.Event()
        async def transcribe(self, audio, context):
            self.started.set()
            async for result in super().transcribe(audio, context):
                yield result

    async def scenario():
        stt = DeferredSTT()
        items = setup(stt=stt)
        orch, _, _, llm, _, output, vad = items
        orch.defer_stt_until_input_complete = True
        task = orch.start_turn("explicit-boundary")
        assert orch.microphone("explicit-boundary", AudioFrame(b"speech"))
        await asyncio.sleep(.02)
        assert not stt.started.is_set() and not llm.requests
        assert orch.stop_input("explicit-boundary")
        assert not orch.accepting_input
        assert not orch.microphone("explicit-boundary", AudioFrame(b"late"))
        await asyncio.wait_for(stt.started.wait(), 1)
        await asyncio.wait_for(output.finished.wait(), 1)
        output.confirm_complete(output.scope)
        result = await task
        assert result.receipt and result.state == SessionState.LISTENING
        assert vad == [b"speech"] and stt.frames == [b"speech"]
    asyncio.run(scenario())


def test_deferred_turn_cancel_before_stt_allows_a_fresh_turn():
    async def scenario():
        orch, _, stt, _, _, output, _ = setup()
        orch.defer_stt_until_input_complete = True
        first = orch.start_turn('cancel-before-stt')
        await asyncio.sleep(0)
        first.cancel()
        outcome = await first
        assert outcome.error == 'cancelled' and not stt.frames
        assert orch.recover_after_turn_error()
        next_turn = orch.start_turn('fresh-after-cancel')
        assert orch.microphone('fresh-after-cancel', AudioFrame(b'speech'))
        assert orch.stop_input('fresh-after-cancel')
        await asyncio.wait_for(output.finished.wait(), 1)
        output.confirm_complete(output.scope)
        assert (await next_turn).receipt

    asyncio.run(scenario())


@pytest.mark.parametrize('selector_kind,age,interactive,enabled,reason', [
    ('transport', 0, True, True, 'ready'),
    ('workflow', 0, True, True, 'selector_mismatch'),
    ('transport', 301, True, True, 'selector_expired'),
    ('transport', 0, False, True, 'stderr_not_interactive'),
    ('transport', 0, True, False, 'disabled'),
    ('invalid', 0, True, True, 'selector_invalid'),
    ('missing', 0, True, True, 'selector_not_configured'),
    ('unreadable', 0, True, True, 'selector_unreadable'),
])
def test_pa01_delete_diagnostic_scopes_stt_semantics_and_pre_tts(
        selector_kind, age, interactive, enabled, reason, monkeypatch):
    from app.core import logging as app_logging
    from app.personal_assistant.understanding import IntentUnderstanding
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.live_local import handle_local_voice_transcript

    class Selector(io.BytesIO):
        def fileno(self):
            return 1

    class Console(io.StringIO):
        def isatty(self):
            return interactive

    class MockGemma:
        async def discover_model(self):
            return 'fake-gemma'

        async def stream(self, request, context, *, response_schema):
            assert request.transcript == 'Xóa lịch.'
            yield ProviderDelta(' {"version":2,"intent":"calendar.delete","action":{"text":"Xóa"}} ')
            yield ProviderDone(True, 'completed')

    transport_id = 'test-robot-hello-session'
    canonical = app_logging.pa01_voice_session_ref(transport_id)
    selected = {'workflow': app_logging.pa01_voice_session_ref('session'),
                'invalid': 'x'}.get(selector_kind, canonical)
    console = Console()
    now = app_logging.time.time()
    getenv = app_logging.os.getenv
    monkeypatch.setenv('PA01_DELETE_DIAG_ENABLE', str(enabled).lower())
    monkeypatch.setenv('PA01_DELETE_DIAG_SELECTOR', 'fake-selector')
    if selector_kind == 'missing':
        monkeypatch.delenv('PA01_DELETE_DIAG_SELECTOR')

    def open_selector(mode):
        if selector_kind == 'unreadable':
            raise PermissionError('file path remains private')
        return Selector((selected + '\n').encode('ascii'))

    monkeypatch.setattr(app_logging, 'Path', lambda path: SimpleNamespace(
        open=open_selector))
    monkeypatch.setattr(app_logging, 'os', SimpleNamespace(
        getenv=getenv, fstat=lambda _: SimpleNamespace(st_mtime=now - age)))
    monkeypatch.setattr(app_logging, 'sys', SimpleNamespace(stderr=console))
    gate_events = []
    original_log_event = app_logging.log_event

    def capture_gate(logger, level, event, message, **fields):
        if event == 'pa01.delete.diagnostic.gate':
            gate_events.append(fields)
        else:
            original_log_event(logger, level, event, message, **fields)

    monkeypatch.setattr(app_logging, 'log_event', capture_gate)

    async def scenario():
        items = setup(stt=MockSTT('Xóa lịch.'), tts=MockTTS(((b'aa',),)))
        orch, _, _, _, tts, output, _ = items
        orch.pa01_session_ref = canonical
        orch.playback.coalesce_segments = True
        workflow = CalendarVoiceWorkflow(delete_understanding=IntentUnderstanding(MockGemma()))

        async def transcript_handler(text, context):
            return await handle_local_voice_transcript(SimpleNamespace(key=orch.key), text,
                                                       context, object(), workflow, transport_id)

        orch.transcript_handler = transcript_handler
        pending = orch.start_turn('test-turn')
        await end_input(items)
        await asyncio.wait_for(output.finished.wait(), 1)
        output.confirm_complete(output.scope)
        assert (await pending).receipt
        return tts.requests[0].text

    spoken = asyncio.run(scenario())
    rows = [json.loads(line) for line in console.getvalue().splitlines()]
    if reason == 'disabled':
        assert not gate_events
    else:
        assert len(gate_events) == 1
        gate = gate_events[0]
        assert set(gate) == {'session_ref', 'turn_ref', 'request_id', 'reason_code'}
        assert gate['session_ref'] == canonical and gate['reason_code'] == reason
    if reason != 'ready':
        assert not rows
        return
    stages = {row['stage']: row for row in rows}
    assert len({row['request_id'] for row in rows}) == 1
    assert all(row['session_ref'] == canonical and row['request_id'] == row['turn_ref'] for row in rows)
    assert all(row['request_id'] == gate['request_id'] for row in rows)
    assert stages['CP02.stt_final']['text'] == stages['CP02.semantic_input']['text'] == 'Xóa lịch.'
    assert stages['CP04.semantic_output']['text'].startswith(' {"version":2,')
    assert stages['CP04.semantic_parsed']['representation']['action']['text'] == 'Xóa'
    assert stages['CP04.semantic_proposal']['proposal']['target_selector']['title'] is None
    assert stages['CP04.workflow_gate']['reason_code'] == 'delete_proposal_blocked'
    assert stages['CP04.pre_tts_response']['text'] == spoken


@pytest.mark.parametrize('consumer,selected', [
    ('calendar_workflow', True), ('calendar_workflow', False), ('reminder', True), ('memory', True),
])
def test_pa01_create_diagnostic_records_selected_workflow_or_short_circuit(consumer, selected, monkeypatch):
    from app.core import logging as app_logging
    from app.services import calendar_voice, live_local

    class Selector(io.BytesIO):
        def fileno(self):
            return 1

    class Console(io.StringIO):
        def isatty(self):
            return True

    transcript = 'Tạo lịch phần nội dung riêng vào 7 giờ sáng ngày mai.'
    title = 'phần nội dung riêng'
    transport_id = 'create-diagnostic-transport'
    session_ref = app_logging.pa01_voice_session_ref(transport_id)
    selected_ref = session_ref if selected else app_logging.pa01_voice_session_ref('other-transport')
    console = Console()
    normal_logs = []
    # This test is about the diagnostic trail of the workflow reply, which is spoken exactly as written.
    monkeypatch.setenv('AIVA_NATURAL_BUSINESS_REPLY', 'false')
    monkeypatch.setenv('PA01_DELETE_DIAG_ENABLE', 'true')
    monkeypatch.setenv('PA01_DELETE_DIAG_SELECTOR', 'mock-selector')
    monkeypatch.setenv('PA01_TRACE_DEBUG', 'true')
    monkeypatch.setattr(app_logging, 'Path', lambda path: SimpleNamespace(
        open=lambda mode: Selector(selected_ref.encode('ascii'))))
    monkeypatch.setattr(app_logging, 'os', SimpleNamespace(
        getenv=app_logging.os.getenv, fstat=lambda _: SimpleNamespace(st_mtime=app_logging.time.time() - 1)))
    monkeypatch.setattr(app_logging, 'sys', SimpleNamespace(stderr=console))
    monkeypatch.setattr(logging.Logger, 'log', lambda self, level, message, *args, **kwargs:
                       normal_logs.append((message, args, kwargs)))

    async def shortcut(*args, **kwargs):
        return 'Đã nhận yêu cầu.'

    if consumer == 'memory':
        monkeypatch.setattr(live_local, 'handle_voice_memory', shortcut)
    elif consumer == 'reminder':
        monkeypatch.setattr(live_local, 'handle_reminder_receipt', shortcut)

    async def scenario():
        items = setup(stt=MockSTT(transcript), tts=MockTTS(((b'aa',),)))
        orch, _, _, llm, tts, output, _ = items
        orch.pa01_session_ref = session_ref
        orch.playback.coalesce_segments = True
        flow = calendar_voice.CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 26, 8))

        async def transcript_handler(text, context):
            # No Backend interface on the fake. The initial CREATE lacks end time.
            return await live_local.handle_local_voice_transcript(SimpleNamespace(key=orch.key), text,
                                                                 context, object(), flow, transport_id)

        orch.transcript_handler = transcript_handler
        pending = orch.start_turn('create-test-turn')
        await end_input(items)
        await asyncio.wait_for(output.finished.wait(), 1)
        output.confirm_complete(output.scope)
        assert (await pending).receipt and not llm.requests
        return tts.requests[0].text

    spoken = asyncio.run(scenario())
    assert transcript not in repr(normal_logs) and title not in repr(normal_logs)
    rows = [json.loads(line) for line in console.getvalue().splitlines()]
    if not selected:
        assert not rows
        return
    stages = {row['stage']: row for row in rows}
    assert len({row['request_id'] for row in rows}) == 1
    assert all(row['session_ref'] == session_ref and row['request_id'] == row['turn_ref'] for row in rows)
    assert stages['CP02.stt_final']['text'] == stages['CREATE.post_stt_input']['text'] == transcript
    assert stages['CREATE.post_stt_handler']['handler'] == consumer
    assert stages['CREATE.post_stt_handler']['response'] == stages['CP04.pre_tts_response']['text'] == spoken
    if consumer != 'calendar_workflow':
        assert 'CREATE.routing' not in stages and 'CREATE.parse_input' not in stages
        return
    loaded = stages['CREATE.analyzer_loaded']
    assert loaded['path'].endswith('calendar_voice.py') and len(loaded['source_sha256_at_import']) == 64
    assert stages['CREATE.draft_before']['state'] == 'IDLE'
    assert stages['CREATE.routing']['intent'] == 'create'
    assert stages['CREATE.routing']['normalized'].startswith('tao lich')
    assert stages['CREATE.parse_input']['text'] == transcript
    grounding = stages['CREATE.title_grounding']
    assert grounding['reason_code'] == 'title_grounded' and grounding['title'] == title
    assert any(role['text'] == title and role['role'] == 'TARGET_ENTITY'
               for role in grounding['representation']['roles'])
    parsed = stages['CREATE.parse_result']['fields']
    assert parsed['title'] == title and parsed['starts_at'] == '2026-11-27T07:00:00+07:00'
    assert stages['CREATE.draft_after']['state'] == 'COLLECTING_INFO'
    assert stages['CREATE.draft_after']['missing'] == ['ends_at']
