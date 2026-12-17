"""Per authenticated scope orchestration. No wire protocol/authentication inference."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
import hashlib
import logging
import math
import time

from app.core.logging import (
    get_logger, log_event, pa01_delete_diagnostic, pa01_diagnostic_session_ref, trace_event, voice_turn_ref,
)
import os
from app.models.audio import AudioError, AudioFrame, AudioMetadata, ErrorCode, TranscriptionResult, positive_int
from app.models.llm import ConversationKey, LLMError, LLMErrorCode, LLMRequest, ProviderDelta, ProviderDone
from app.models.tts import PlaybackLimits, PlaybackReceipt, TTSConfig, TTSError
from app.services.audio_context import AudioContext, VoiceDeadlines
from app.services.audio_input import BoundedAudioInput
from app.services.llm import Conversation, LLMRunner, _BoundedTurnIds, repair_transcript, reword_verified_reply
from app.services.playback import PlaybackScheduler
from app.services.stt import stream_transcription
from app.services.turn_detection import SpeechActivity, TranscriptEvent, TurnDetectionConfig, TurnDetector
from app.services.turn_input import HalfDuplexTurn, TurnEnded, TurnTimedOut


class SessionState(StrEnum):
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    SPEAKING = "SPEAKING"
    ERROR = "ERROR"
    CLOSED = "CLOSED"


class Control(StrEnum):
    ABORT = "ABORT"
    DISCONNECT = "DISCONNECT"
    REVOKE = "REVOKE"


@dataclass(frozen=True)
class OrchestrationLimits:
    turn_deadline_seconds: float
    tick_seconds: float
    input_frames: int
    input_bytes: int
    history_turns: int
    history_chars: int

    def __post_init__(self):
        if (any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0
                for v in (self.turn_deadline_seconds, self.tick_seconds))
            or self.tick_seconds >= self.turn_deadline_seconds
            or not all(positive_int(v) for v in (self.input_frames, self.input_bytes, self.history_turns, self.history_chars))):
            raise ValueError("Explicit positive orchestration budgets required")


@dataclass
class TurnMetrics:
    stt_ms: float | None = None
    llm_first_token_ms: float | None = None
    tts_first_audio_ms: float | None = None
    total_ms: float | None = None


@dataclass(frozen=True)
class TurnOutcome:
    turn_id: str
    state: SessionState
    error: str | None
    receipt: PlaybackReceipt | None
    metrics: TurnMetrics


class _InputLease:
    """STT can close its stream, but only the turn owner closes the shared input."""
    def __init__(self, audio):
        self.audio = audio

    @property
    def metadata(self):
        return self.audio.metadata

    async def read(self):
        return await self.audio.read()

    async def aclose(self):
        pass


class _Failure(Exception):
    pass


class AIOrchestrator:
    def __init__(self, key: ConversationKey, *, stt, llm, tts, output, llm_runner: LLMRunner,
                 input_metadata: AudioMetadata, turn_config: TurnDetectionConfig, language_rules,
                 speech_activity: Callable[[AudioFrame], bool], tts_config: TTSConfig,
                 playback_limits: PlaybackLimits, limits: OrchestrationLimits, system_prompt: str,
                 defer_stt_until_input_complete: bool = False,
                 prompt_enricher=None,
                 transcript_handler=None,
                 require_chat_admission: bool = False,
                 pa01_session_ref: str | None = None,
                 voice_deadlines: VoiceDeadlines | None = None,
                 chat_runner: LLMRunner | None = None,
                 chat_generation_seconds: float = 90,
                 chat_playback_seconds: float = 180,
                 chat_segment_chars: int | None = None,
                 native_tools=(), native_tool_handler=None, native_tool_choice='auto',
                 transcript_repair: bool = False,
                 clock_ms: Callable[[], float] = lambda: time.monotonic() * 1000):
        self.key = key  # Must come from trusted auth, never wire session_id.
        self.stt, self.llm, self.tts, self.output = stt, llm, tts, output
        self.runner, self.metadata = llm_runner, input_metadata
        self.turn_config, self.rules, self.vad = turn_config, language_rules, speech_activity
        self.tts_config, self.limits, self.prompt = tts_config, limits, system_prompt
        self.defer_stt_until_input_complete = defer_stt_until_input_complete
        self.prompt_enricher = prompt_enricher
        self.transcript_handler = transcript_handler
        self.require_chat_admission = require_chat_admission
        self.pa01_session_ref = pa01_session_ref
        self.voice_deadlines = voice_deadlines
        self.chat_runner = chat_runner
        self.chat_generation_seconds = chat_generation_seconds
        self.chat_playback_seconds = chat_playback_seconds
        self.chat_segment_chars = chat_segment_chars
        self.native_tools = tuple(native_tools)
        self.native_tool_handler = native_tool_handler
        self.native_tool_choice = native_tool_choice
        # Only a robot on the real local model reads what a misheard user meant.
        self.transcript_repair = transcript_repair
        self.clock = clock_ms
        self.conversation = Conversation(key, max_turns=limits.history_turns, max_history_chars=limits.history_chars)
        self.playback = PlaybackScheduler(key, playback_limits)
        self.state = SessionState.LISTENING
        self.turn = None
        self.task = None
        self._attempted = _BoundedTurnIds()
        self._aborted = _BoundedTurnIds()
        self._error = None
        self._metrics = TurnMetrics()

    def _state(self, state):
        self.state = state
        log_event(get_logger("orchestrator"), logging.INFO, "orchestrator.state", "Session state changed",
                  turn_ref=self._ref(), state=state.value)

    def _ref(self):
        identity = (self.key.user_id, self.key.session_id, self.key.device_id, self.turn.turn_id if self.turn else "")
        return hashlib.sha256(repr(identity).encode()).hexdigest()[:16]

    def start_turn(self, turn_id: str):
        if self.state != SessionState.LISTENING or (self.task is not None and not self.task.done()):
            raise ValueError("Session is not ready for another turn")
        if not isinstance(turn_id, str) or not turn_id.strip():
            raise ValueError("Explicit turn ID required")
        if turn_id in self._attempted:
            raise ValueError("Duplicate turn")
        self._attempted.add(turn_id)
        self._error, self._metrics = None, TurnMetrics()
        self._started = time.monotonic()
        self._boundary = asyncio.Event()
        self._input_stopped = False
        capture_deadline = (None if self.voice_deadlines else
                            self._started + self.limits.turn_deadline_seconds)
        audio = BoundedAudioInput(self.metadata, AudioContext(deadline=capture_deadline),
                                 max_frames=self.limits.input_frames, max_bytes=self.limits.input_bytes)
        turn = HalfDuplexTurn(turn_id, TurnDetector(self.turn_config, self.rules, started_at_ms=self.clock()),
                              audio, speech_activity=self.vad, emit=self._event)
        self.turn = turn
        trace_event("voice.request", "START", request_id=self._ref(), context=self.key)
        self._state(SessionState.LISTENING)
        self.task = asyncio.create_task(self._run(turn))
        def cancelled_before_start(task):
            if task.cancelled() and self.turn is turn:
                turn.cancel()
                self._error = self._error or "cancelled"
                trace_event("voice.request", "CANCELLED", request_id=self._ref(), context=self.key)
                if self.state != SessionState.CLOSED:
                    self._state(SessionState.ERROR)
        self.task.add_done_callback(cancelled_before_start)
        return self.task

    def _event(self, event):
        if self.turn is None or event.turn_id != self.turn.turn_id or self.state != SessionState.LISTENING:
            return
        if isinstance(event, TurnTimedOut):
            self._error = "turn_timeout"
            if self.voice_deadlines:
                log_event(get_logger("orchestrator"), logging.INFO, "voice.deadline",
                          "Voice deadline reached", turn_ref=self._ref(), stage="capture",
                          reason="capture_limit")
            self._state(SessionState.ERROR)
        elif isinstance(event, TurnEnded) and not self._boundary.is_set():
            if self.voice_deadlines:
                self.turn.audio.context.begin_response(time.monotonic(), self.voice_deadlines)
            self._state(SessionState.PROCESSING)
            self._boundary.set()

    def microphone(self, turn_id, frame: AudioFrame):
        if self.state != SessionState.LISTENING or self.turn is None or turn_id != self.turn.turn_id or self._input_stopped:
            return False  # BEFORE VAD, framing/conversion, STT input or holding buffer.
        try:
            return self.turn.microphone(frame, metadata=self.metadata, at_ms=self.clock())
        except Exception as error:
            return self.fail_input(error)

    def fail_input(self, error, *, stage='microphone'):
        """Retire invalid ingress without losing its safe exception/limit evidence."""
        if self.turn is None or self.state != SessionState.LISTENING:
            return False
        audio = self.turn.audio
        code = getattr(getattr(error, 'code', None), 'value', 'invalid_audio')
        log_event(get_logger('orchestrator'), logging.ERROR, 'voice.input_error',
                  'Input turn rejected', turn_ref=self._ref(), stage=stage,
                  error_type=type(error).__name__, error_code=code,
                  buffered_bytes=audio.buffered_bytes, buffered_frames=audio.buffered_frames,
                  max_input_bytes=audio.max_bytes, max_input_frames=audio.max_frames,
                  exc_info=(type(error), error, error.__traceback__))
        self._input_stopped = True
        self._error = 'input_error'
        self._state(SessionState.ERROR)
        self.turn.cancel()  # Discard audio and wake the task, never start STT.
        return False

    @property
    def accepting_input(self):
        return (self.state == SessionState.LISTENING and self.turn is not None
                and self.task is not None and not self.task.done() and not self._input_stopped)

    def recover_after_turn_error(self) -> bool:
        """Prepare a completed failed turn for the next explicit listen.

        Provider failures (for example a transient TTS 429) are turn-scoped;
        they must not tear down the authenticated WebSocket session.  The
        caller invokes this only after ``task`` has completed.
        """
        if self.state != SessionState.ERROR or self.task is None or not self.task.done():
            return False
        self.turn = None
        self._error = None
        self._state(SessionState.LISTENING)
        return True

    def stop_input(self, turn_id):
        """End ingress; real file/frame STT may begin only after this boundary."""
        if self.state != SessionState.LISTENING or self.turn is None or turn_id != self.turn.turn_id:
            return False
        self._input_stopped = True
        if self.defer_stt_until_input_complete:
            return self.turn.end_input(self.clock())
        self.turn.detector.speech(SpeechActivity(self.clock(), False))
        self.tick()
        return True

    def tick(self):
        if self.state == SessionState.LISTENING and self.turn is not None:
            return self.turn.tick(self.clock())

    async def control(self, command: Control, *, key: ConversationKey, turn_id: str):
        """Trusted internal command, NOT a parser for any invented firmware message."""
        if not isinstance(command, Control) or key != self.key or self.turn is None or turn_id != self.turn.turn_id:
            return False
        if command == Control.ABORT:
            if turn_id in self._aborted:
                return True
            self._aborted.add(turn_id)
            if self.task is None or self.task.done():
                return True  # Idempotent if playback completed just before the abort.
            self._error = "aborted"
            self.turn.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            return True
        if self.task is None or self.task.done():
            return True
        self._error = command.value.lower()
        self._state(SessionState.CLOSED)
        self.turn.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        return True

    async def _monitor(self, turn):
        while self.turn is turn:
            try:
                turn.audio.context.check()
            except AudioError:
                return
            if self.state == SessionState.LISTENING:
                self.tick()
            await asyncio.sleep(self.limits.tick_seconds)

    async def _transcribe(self, turn):
        started = time.monotonic()
        trace_event("stt", "START", started_at=started, request_id=self._ref(), context=self.key)
        log_event(get_logger("orchestrator"), logging.INFO, "stt.start", "STT started", turn_ref=self._ref(), stage="stt")
        final = None
        diagnostic_token = pa01_diagnostic_session_ref.set(self.pa01_session_ref)
        turn_token = voice_turn_ref.set(self._ref())
        pa01_delete_diagnostic('stt.input_start', capture_device_id=self.key.device_id)
        try:
            async for result in stream_transcription(self.stt, _InputLease(turn.audio), turn.audio.context):
                turn.audio.context.check()
                if self.turn is not turn:
                    raise _Failure("stale_turn")
                if self.state == SessionState.LISTENING:
                    turn.transcription(TranscriptEvent(self.clock(), result))
                if result.is_final:
                    final = result
                    self._metrics.stt_ms = (time.monotonic() - started) * 1000
        except asyncio.CancelledError as error:
            trace_event("stt", "CANCELLED", started_at=started, request_id=self._ref(), context=self.key, error=error)
            raise
        except Exception as error:
            trace_event("stt", "ERROR", started_at=started, request_id=self._ref(), context=self.key, error=error)
            raise
        finally:
            voice_turn_ref.reset(turn_token)
            pa01_diagnostic_session_ref.reset(diagnostic_token)
        if self.pa01_session_ref and final is not None:
            pa01_delete_diagnostic('CP02.stt_final', session_ref=self.pa01_session_ref,
                                   turn_ref=self._ref(), capture_device_id=self.key.device_id,
                                   text=final.text)
        if final is None or not final.text.strip():
            error = _Failure("empty_transcript")
            trace_event("stt", "ERROR", started_at=started, request_id=self._ref(), context=self.key, error=error)
            raise error
        trace_event("stt", "END", started_at=started, request_id=self._ref(), context=self.key,
                    transcript_chars=len(final.text))
        log_event(get_logger("orchestrator"), logging.INFO, "stt.success", "STT completed", turn_ref=self._ref(), stage="stt", latency_ms=self._metrics.stt_ms)
        return final

    async def _run(self, turn):
        stt = None if self.defer_stt_until_input_complete else asyncio.create_task(self._transcribe(turn))
        monitor = asyncio.create_task(self._monitor(turn))
        boundary = asyncio.create_task(self._boundary.wait())
        receipt = None
        turn_finalized = False
        terminal_error = None
        phase = "capture"
        try:
            pending = (boundary, monitor) if stt is None else (stt, boundary, monitor)
            done, _ = await turn.audio.context.run(lambda: asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED))
            if monitor in done:
                await monitor
                raise _Failure("turn_timeout")
            if stt is not None and stt in done:
                stt.result()  # Surface Provider/empty errors immediately, not after timeout.
            await turn.audio.context.run(lambda: asyncio.shield(boundary))
            phase = "stt"
            if stt is None:
                if self.state != SessionState.PROCESSING:
                    raise _Failure("invalid_state")
                stt = asyncio.create_task(self._transcribe(turn))
            final = await turn.audio.context.run(lambda: asyncio.shield(stt))
            if self.state != SessionState.PROCESSING:
                raise _Failure("invalid_state")
            llm_started = time.monotonic()
            owner = self
            first_audio_sent = False

            def chat_admitted():
                return (not owner.require_chat_admission or
                        getattr(turn.audio.context, 'general_chat_admission', None)
                        == (owner.key, final.text))

            class ObservedLLM:
                # A verified workflow reply is worded by the model itself, outside the Backend turn and quota records.
                reword_adapter = property(lambda _: getattr(owner.llm, 'delegate', owner.llm))

                async def stream(_, request, context):
                    if not chat_admitted():
                        raise LLMError(LLMErrorCode.INVALID_INPUT)
                    inference_started = time.monotonic()
                    trace_event("gemma.inference", "START", started_at=inference_started,
                                request_id=owner._ref(), context=owner.key)
                    streaming = request.config.voice_chat_streaming
                    inference_context = (AudioContext(deadline=min(
                        context.deadline, inference_started + owner.chat_generation_seconds))
                        if streaming else context)
                    unsubscribe = context.on_cancel(inference_context.cancel) if streaming else None
                    stream = owner.llm.stream(request, inference_context)
                    outcome = "END"
                    provider_done = False
                    generation_timed_out = False
                    try:
                        while True:
                            try:
                                event = (await inference_context.run(lambda: anext(stream))
                                         if streaming else await anext(stream))
                            except StopAsyncIteration:
                                break
                            context.check()
                            if isinstance(event, ProviderDelta) and event.text and owner._metrics.llm_first_token_ms is None:
                                owner._metrics.llm_first_token_ms = (time.monotonic() - llm_started) * 1000
                                log_event(get_logger("orchestrator"), logging.INFO, "llm.first_token", "LLM first token received", turn_ref=owner._ref(), stage="llm", latency_ms=owner._metrics.llm_first_token_ms)
                            provider_done = provider_done or isinstance(event, ProviderDone)
                            yield event
                    except asyncio.CancelledError as error:
                        outcome = "CANCELLED"
                        trace_event("gemma.inference", outcome, started_at=inference_started,
                                    request_id=owner._ref(), context=owner.key, error=error)
                        raise
                    except Exception as error:
                        outcome = "ERROR"
                        trace_event("gemma.inference", outcome, started_at=inference_started,
                                    request_id=owner._ref(), context=owner.key, error=error)
                        if not (streaming and getattr(error, 'code', None) in (
                                ErrorCode.DEADLINE_EXCEEDED, 'timeout')):
                            raise
                        context.check()
                        generation_timed_out = True
                    finally:
                        if unsubscribe is not None:
                            unsubscribe()
                        await stream.aclose()
                        if outcome == "END":
                            trace_event("gemma.inference", outcome, started_at=inference_started,
                                        request_id=owner._ref(), context=owner.key)
                    if generation_timed_out and not provider_done:
                        yield ProviderDone(False, 'generation_timeout')

            class ObservedTTS:
                async def synthesize(_, request, context):
                    # Enforce the source boundary for every streamed segment,
                    # before Piper sees text. A missing handler reply is not
                    # evidence that a business request became General Chat.
                    if direct is None and not chat_admitted():
                        raise LLMError(LLMErrorCode.INVALID_INPUT)
                    trace_event('tts.response_source', 'END', request_id=owner._ref(),
                                context=owner.key,
                                response_source='handler' if direct is not None else 'general_chat',
                                execution_authority='handler_only')
                    started = time.monotonic()
                    trace_event("tts", "START", started_at=started, request_id=owner._ref(), context=owner.key)
                    if owner.pa01_session_ref:
                        pa01_delete_diagnostic('CP04.pre_tts_response', session_ref=owner.pa01_session_ref,
                                               turn_ref=owner._ref(), text=request.text)
                    stream = owner.tts.synthesize(request, context)
                    session_token = pa01_diagnostic_session_ref.set(owner.pa01_session_ref)
                    turn_token = voice_turn_ref.set(owner._ref())
                    try:
                        async for event in stream:
                            context.check()
                            if owner._metrics.tts_first_audio_ms is None:
                                owner._metrics.tts_first_audio_ms = (time.monotonic() - started) * 1000
                                log_event(get_logger("orchestrator"), logging.INFO, "tts.first_audio", "TTS first audio received", turn_ref=owner._ref(), stage="tts", latency_ms=owner._metrics.tts_first_audio_ms, audio_bytes=len(event.payload))
                            yield event
                        trace_event("tts", "END", started_at=started, request_id=owner._ref(), context=owner.key)
                    except asyncio.CancelledError as error:
                        trace_event("tts", "CANCELLED", started_at=started, request_id=owner._ref(), context=owner.key, error=error)
                        raise
                    except TTSError as error:
                        trace_event("tts", "ERROR", started_at=started, request_id=owner._ref(), context=owner.key, error=error)
                        log_event(get_logger("orchestrator"), logging.WARNING, "tts.failure", "TTS failed before audio output",
                                  error_code=error.code.value, model=request.config.model, stage="tts")
                        raise
                    except Exception as error:
                        trace_event("tts", "ERROR", started_at=started, request_id=owner._ref(), context=owner.key, error=error)
                        raise
                    finally:
                        try:
                            await stream.aclose()
                        finally:
                            voice_turn_ref.reset(turn_token)
                            pa01_diagnostic_session_ref.reset(session_token)

            class ObservedOutput:
                async def start(_, scope, audio_format, context):
                    owner._state(SessionState.SPEAKING)
                    await owner.output.start(scope, audio_format, context)
                async def write(_, audio, context):
                    nonlocal first_audio_sent
                    await owner.output.write(audio, context)
                    if not first_audio_sent and context.response_started_at is not None:
                        first_audio_sent = True
                        log_event(get_logger("orchestrator"), logging.INFO, "voice.first_audio_sent",
                                  "First audio sent after end of input", turn_ref=owner._ref(),
                                  latency_ms=(time.monotonic() - context.response_started_at) * 1000)
                async def finish(_, scope, context):
                    await owner.output.finish(scope, context)
                async def wait_playback_complete(_, scope, context):
                    return await owner.output.wait_playback_complete(scope, context)
                async def abort(_, scope):
                    await owner.output.abort(scope)

            prompt = self.prompt
            if self.prompt_enricher is not None:
                prompt = await self.prompt_enricher(final.text, prompt, turn.audio.context)
            direct = None
            restore_history=getattr(self.llm,'restore_history',None)
            if callable(restore_history):
                await restore_history(self.conversation)
            if self.transcript_repair and self.transcript_handler is not None and final.text.strip():
                # What the user meant when the recogniser misheard it; workflows still decide.
                try:
                    heard = LLMRequest(self.key, f'{turn.turn_id}-repair', final.text, prompt,
                                       self.conversation.history, self.runner.config)
                    meant = await repair_transcript(getattr(self.llm, 'delegate', self.llm), heard,
                                                    turn.audio.context)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # A repair failure never costs the turn: the heard words are used.
                    meant = final.text
                if meant != final.text:
                    final = TranscriptionResult(meant, True, final.language)
            record_transcript=getattr(self.llm,'record_transcript',None)
            if callable(record_transcript):
                try:
                    await record_transcript(turn.turn_id,final.text)
                except Exception as error:
                    log_event(get_logger('orchestrator'),logging.WARNING,'history.user_persist_failed',
                        'User transcript persistence failed',error_type=type(error).__name__,turn_ref=self._ref())
            if self.transcript_handler is not None:
                phase = "router_or_backend"
                token = voice_turn_ref.set(self._ref())
                diagnostic_token = pa01_diagnostic_session_ref.set(self.pa01_session_ref)
                handler_started = time.monotonic()
                trace_event("intent.transcript_handler", "START", started_at=handler_started,
                            request_id=self._ref(), context=self.key, transcript_chars=len(final.text))
                try:
                    if self.voice_deadlines:
                        direct = await turn.audio.context.run(
                            lambda: self.transcript_handler(final.text, turn.audio.context))
                        log_event(get_logger("orchestrator"), logging.INFO, "voice.router",
                                  "Voice router completed", turn_ref=self._ref(),
                                  latency_ms=(time.monotonic() - handler_started) * 1000)
                    else:
                        direct = await self.transcript_handler(final.text, turn.audio.context)
                    trace_event("intent.transcript_handler", "END", started_at=handler_started,
                                request_id=self._ref(), context=self.key,
                                status="handled" if direct is not None else "fallback")
                    if direct is None and os.getenv("PA01_TRACE_DEBUG", "").lower() == "true":
                        log_event(get_logger("pa01_trace"), logging.INFO, "pa01.trace.fallback",
                                  "Transcript handler returned no direct reply; using LLM",
                                  session_id=self.key.session_id)
                        trace_event("chat.fallback", "START", request_id=self._ref(),
                                    context=self.key, route_source="gemma_general_chat",
                                    business_status="handler_returned_no_reply")
                except Exception as error:
                    trace_event("intent.transcript_handler", "ERROR", started_at=handler_started,
                                request_id=self._ref(), context=self.key, error=error)
                    log_event(get_logger("orchestrator"), logging.WARNING, "robot.transcript_handler_failed",
                              "Transcript handler raised", error_type=type(error).__name__,
                              turn_ref=self._ref())
                    raise
                finally:
                    pa01_diagnostic_session_ref.reset(diagnostic_token)
                    voice_turn_ref.reset(token)
            if direct is None and not chat_admitted():
                direct = 'Tôi chưa hiểu rõ. Bạn muốn tôi làm gì?'
                trace_event('chat.admission', 'END', request_id=self._ref(),
                            context=self.key, status='clarification_required')
            if direct is not None:
                class DirectLLM:
                    async def stream(_, request, context):
                        spoken = direct
                        if getattr(turn.audio.context, 'reword_reply', False):
                            # A verified workflow reply, said in the model's own words (or unchanged).
                            spoken = await reword_verified_reply(getattr(owner.llm, 'delegate', owner.llm), request, direct,
                                                                  context, final.text)
                        yield ProviderDelta(spoken)
                        yield ProviderDone(True, 'completed')
                texts = self.runner.stream(DirectLLM(), self.conversation, self.key, turn, final, prompt, turn.audio.context)
            else:
                if self.voice_deadlines:
                    context = turn.audio.context
                    context.deadline = context.response_started_at + (
                        self.chat_playback_seconds if self.chat_runner else self.limits.turn_deadline_seconds)
                runner = self.chat_runner or self.runner
                native_options = ({'tools': self.native_tools, 'tool_handler': self.native_tool_handler,
                                   'tool_choice': self.native_tool_choice}
                                  if self.native_tools else {})
                pending=getattr(turn.audio.context,'native_pending_snapshot',None)
                if pending and self.native_tools and self.native_tool_choice=='required':
                    from app.personal_assistant.tool_registry import native_pending_context
                    import json
                    native_options['pending_context']=json.dumps(native_pending_context(pending),ensure_ascii=False)
                # Server-verified facts for this turn only (for example the day's schedule): data beside the
                # transcript, so the Backend-bound system prompt stays exactly as authorised.
                facts = getattr(turn.audio.context, 'prompt_addendum', None)
                if isinstance(facts, str) and facts.strip() and not native_options.get('pending_context'):
                    native_options = {**native_options, 'pending_context': 'VERIFIED_FACTS:\n' + facts.strip()}
                texts = runner.stream(ObservedLLM(), self.conversation, self.key, turn, final, prompt,
                                      turn.audio.context, **native_options)
            phase = "playback" if direct is not None else "chat_playback"
            response_stream = texts
            async def persisted_texts():
                async for item in response_stream:
                    from app.models.llm import LLMResult
                    if isinstance(item, LLMResult) and item.complete:
                        record = getattr(self.llm, 'record_response', None)
                        if callable(record):
                            try:
                                await record(turn.turn_id, final.text, item.text)
                            except Exception as error:
                                log_event(get_logger('orchestrator'), logging.WARNING,
                                    'history.final_persist_failed', 'Final response persistence failed',
                                    error_type=type(error).__name__, turn_ref=self._ref(),
                                    error_code=getattr(getattr(error, 'code', None), 'value', None),
                                    http_status=getattr(error, 'status', None), reason=getattr(error, 'reason', None))
                    yield item
            texts = persisted_texts()
            diagnostic_token = pa01_diagnostic_session_ref.set(self.pa01_session_ref)
            voice_token = voice_turn_ref.set(self._ref())
            try:
                receipt = await self.playback.play(
                    ObservedTTS(), ObservedOutput(), texts, key=self.key, turn=turn, config=self.tts_config,
                    stream_segments=direct is None and self.chat_runner is not None,
                    segment_chars=self.chat_segment_chars if direct is None else None)
            finally:
                voice_turn_ref.reset(voice_token)
                pa01_diagnostic_session_ref.reset(diagnostic_token)
            ended_at = turn.audio.context.response_started_at
            if ended_at is not None:
                log_event(get_logger("orchestrator"), logging.INFO, "voice.playback_completed",
                          "Device acknowledged playback completion", turn_ref=self._ref(),
                          latency_ms=(time.monotonic() - ended_at) * 1000)
            finish_turn = getattr(self.llm, "finish_turn", None)
            if callable(finish_turn):
                await finish_turn(turn.turn_id, played=True)
            turn_finalized = True
            self._state(SessionState.LISTENING)  # Only scheduler proof can reach here.
        except asyncio.CancelledError as error:
            terminal_error = error
            self._error = self._error or "cancelled"
            if self.state != SessionState.CLOSED:
                self._state(SessionState.ERROR)
        except (AudioError, LLMError, TTSError) as error:
            terminal_error = error
            self._error = self._error or error.code.value
            if error.code in (ErrorCode.DEADLINE_EXCEEDED, 'timeout'):
                log_event(get_logger("orchestrator"), logging.INFO, "voice.deadline",
                          "Voice deadline reached", turn_ref=self._ref(), stage=phase,
                          reason=error.code.value)
            if isinstance(error, TTSError):
                log_event(get_logger("orchestrator"), logging.WARNING, "tts.pipeline_error", "TTS pipeline failed",
                          error_type=error.code.value, stage="playback", turn_ref=self._ref(), exc_info=True)
            if self.state != SessionState.CLOSED:
                self._state(SessionState.ERROR)
        except _Failure as error:
            terminal_error = error
            self._error = self._error or str(error)
            if self.state != SessionState.CLOSED:
                self._state(SessionState.ERROR)
        except Exception as error:
            terminal_error = error
            self._error = self._error or "pipeline_error"
            if self.state != SessionState.CLOSED:
                self._state(SessionState.ERROR)
        finally:
            cleanup_started = time.monotonic()
            trace_event("request.cleanup", "START", started_at=cleanup_started,
                        request_id=self._ref(), context=self.key, state_before=self.state.value)
            def cleanup_failure(error, code):
                nonlocal terminal_error
                if terminal_error is None:
                    terminal_error = error
                if self._error is None:
                    self._error = code
                    if self.state != SessionState.CLOSED:
                        self._state(SessionState.ERROR)

            children = [child for child in (stt, monitor, boundary) if child is not None]
            for child in children:
                if not child.done():
                    child.cancel()
            try:
                await asyncio.gather(*children, return_exceptions=True)
            except (Exception, asyncio.CancelledError) as error:
                cleanup_failure(error, 'turn_cleanup_failed')
            try:
                await turn.aclose()
            except (Exception, asyncio.CancelledError) as error:
                cleanup_failure(error, 'turn_cleanup_failed')
            try:
                self.conversation.release(turn, interrupted=self._error == "aborted")
            except Exception as error:
                cleanup_failure(error, 'conversation_release_failed')
            finish_turn = getattr(self.llm, "finish_turn", None)
            if callable(finish_turn) and not turn_finalized:
                try:
                    await finish_turn(turn.turn_id, played=False)
                except (Exception, asyncio.CancelledError) as error:
                    cleanup_failure(error, 'usage_settlement_failed')
            settle_unused = getattr(self.llm, "settle_unused", None)
            if self._error and callable(settle_unused):
                try:
                    await settle_unused(turn.turn_id)
                except (Exception, asyncio.CancelledError) as error:
                    # Do not retry an ambiguous settlement or fabricate usage.
                    cleanup_failure(error, 'usage_settlement_failed')
            if self._error == "aborted":
                self._state(SessionState.LISTENING)
            self._metrics.total_ms = (time.monotonic() - self._started) * 1000
            for stage, latency in vars(self._metrics).items():
                log_event(get_logger("orchestrator"), logging.INFO, "orchestrator.latency", "Pipeline latency",
                          turn_ref=self._ref(), stage=stage, latency_ms=latency, state=self.state.value)
            if self._error:
                log_event(get_logger("orchestrator"), logging.WARNING, "orchestrator.error", "Pipeline failed",
                          turn_ref=self._ref(), reason=self._error, state=self.state.value)
            trace_event("request.cleanup", "END", started_at=cleanup_started,
                        request_id=self._ref(), context=self.key, state_after=self.state.value)
            request_outcome = ("CANCELLED" if self._error in ("cancelled", "aborted")
                               else "ERROR" if self._error else "END")
            trace_event("voice.request", request_outcome,
                        started_at=self._started, request_id=self._ref(), context=self.key,
                        status=self._error or "completed", error=terminal_error)
        return TurnOutcome(turn.turn_id, self.state, self._error, receipt, self._metrics)
