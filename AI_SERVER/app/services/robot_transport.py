"""Negotiated development WebSocket output and Opus TTS transport adapters."""

import asyncio
from dataclasses import replace
import io
import wave
import logging
import time
from array import array
import math

from app.models.audio import AudioFrame, AudioMetadata
from app.models.tts import AudioFormat, PlaybackEvidence, TTSConfig, TTSAudioChunk, TTSRequest, TTSError, TTSErrorCode
from app.protocol.audio_framing import FramingConfig, encode_audio_frame
from app.services.opus_codec import CodecError, OpusCodec, PCMOpusFrames, resample_pcm16
from app.services.audio_context import AudioContext
from app.core.logging import get_logger, log_event, pa01_delete_diagnostic, trace_event

logger = get_logger("robot_transport")

OPUS_FORMAT = AudioFormat(AudioMetadata("opus", 16000, 1, 60), "raw")
_PLAYBACK_ACK_GRACE_SECONDS = 2.0
PCM_FORMAT = AudioFormat(AudioMetadata("pcm", 16000, 1, 60, "s16le"), "raw")
GEMINI_PCM_FORMAT = AudioFormat(AudioMetadata("pcm", 24000, 1, 20, "s16le"), "s16le")


class OpusTTSAdapter:
    def __init__(self, delegate):
        self.delegate = delegate

    async def synthesize(self, request, context):
        encoder = PCMOpusFrames(16000, 16000, max_chunk_bytes=4096)
        source = self.delegate.synthesize(replace(request, config=TTSConfig("mock-model", "mock-voice", "vi", PCM_FORMAT)), context)
        sequence = 0
        try:
            async for chunk in source:
                context.check()
                if chunk.audio_format != PCM_FORMAT:
                    raise ValueError("Unexpected PCM source format")
                for packet in encoder.feed(chunk.payload):
                    yield TTSAudioChunk(sequence, packet, OPUS_FORMAT)
                    sequence += 1
            for packet in encoder.finish():
                yield TTSAudioChunk(sequence, packet, OPUS_FORMAT)
        finally:
            try:
                await source.aclose()
            finally:
                encoder.close()


class WavOpusTTSAdapter:
    """Convert provider WAV output to negotiated 16 kHz mono 60 ms Opus."""
    def __init__(self, delegate, source_config: TTSConfig, *, max_wav_bytes: int = 5_000_000,
                 use_stream: bool = False):
        if not isinstance(source_config, TTSConfig) or source_config.audio_format.data_format != "wav":
            raise TTSError(TTSErrorCode.INVALID_INPUT)
        if type(max_wav_bytes) is not int or not 0 < max_wav_bytes <= 19_000_000:
            raise TTSError(TTSErrorCode.INVALID_INPUT)
        self.delegate, self.source_config, self.max_wav_bytes = delegate, source_config, max_wav_bytes
        self.use_stream = bool(use_stream)

    async def synthesize(self, request: TTSRequest, context):
        if request.config.audio_format != OPUS_FORMAT:
            raise TTSError(TTSErrorCode.INVALID_INPUT)
        source_request = replace(request, config=self.source_config)
        pcm_stream = getattr(self.delegate, "stream_pcm", None)
        if self.use_stream and callable(pcm_stream):
            source = pcm_stream(source_request, context)
            encoder = None
            sequence = input_sequence = total_bytes = 0
            try:
                encoder = PCMOpusFrames(24000, 16000, max_chunk_bytes=65536)
                async for chunk in source:
                    context.check()
                    if (not isinstance(chunk, TTSAudioChunk) or chunk.sequence != input_sequence
                            or chunk.audio_format != GEMINI_PCM_FORMAT):
                        raise TTSError(TTSErrorCode.INVALID_AUDIO)
                    input_sequence += 1
                    total_bytes += len(chunk.payload)
                    if total_bytes > self.max_wav_bytes:
                        raise TTSError(TTSErrorCode.LIMIT)
                    for packet in encoder.feed(chunk.payload):
                        yield TTSAudioChunk(sequence, packet, OPUS_FORMAT)
                        sequence += 1
                if input_sequence == 0:
                    raise TTSError(TTSErrorCode.INVALID_AUDIO)
                for packet in encoder.finish():
                    yield TTSAudioChunk(sequence, packet, OPUS_FORMAT)
                    sequence += 1
                if sequence == 0:
                    raise TTSError(TTSErrorCode.INVALID_AUDIO)
            except (TTSError, GeneratorExit):
                raise
            except CodecError as error:
                if "libopus unavailable" in str(error):
                    raise TTSError(TTSErrorCode.CODEC_UNAVAILABLE) from None
                raise TTSError(TTSErrorCode.INVALID_AUDIO) from None
            except Exception:
                raise TTSError(TTSErrorCode.OUTPUT_ERROR) from None
            finally:
                try:
                    await source.aclose()
                finally:
                    if encoder is not None:
                        encoder.close()
            return

        source = self.delegate.synthesize(source_request, context)
        encoder = None
        try:
            wav_bytes = bytearray()
            sequence = 0
            async for chunk in source:
                context.check()
                if not isinstance(chunk, TTSAudioChunk) or chunk.sequence != sequence or chunk.audio_format != self.source_config.audio_format:
                    raise TTSError(TTSErrorCode.INVALID_AUDIO)
                sequence += 1
                if len(wav_bytes) + len(chunk.payload) > self.max_wav_bytes:
                    raise TTSError(TTSErrorCode.LIMIT)
                wav_bytes.extend(chunk.payload)
            if not wav_bytes:
                raise TTSError(TTSErrorCode.INVALID_AUDIO)
            try:
                with wave.open(io.BytesIO(wav_bytes), "rb") as audio:
                    if (audio.getnchannels() != 1 or audio.getframerate() != 24000
                            or audio.getsampwidth() != 2 or audio.getcomptype() != "NONE"):
                        raise ValueError
                    pcm = audio.readframes(audio.getnframes())
                    if not pcm or len(pcm) % 2:
                        raise ValueError
            except Exception:
                raise TTSError(TTSErrorCode.INVALID_AUDIO) from None

            try:
                encoder = OpusCodec(16000, 60)
            except CodecError as error:
                if "libopus unavailable" in str(error):
                    raise TTSError(TTSErrorCode.CODEC_UNAVAILABLE) from None
                raise TTSError(TTSErrorCode.OUTPUT_ERROR) from None
            source_frame_bytes = 24000 * 60 // 1000 * 2
            sequence = 0
            for offset in range(0, len(pcm), source_frame_bytes):
                context.check()
                frame = pcm[offset:offset + source_frame_bytes]
                if len(frame) < source_frame_bytes:
                    frame += b"\x00" * (source_frame_bytes - len(frame))
                converted = resample_pcm16(frame, 24000, 16000)
                packet = encoder.encode(converted)
                yield TTSAudioChunk(sequence, packet, OPUS_FORMAT)
                sequence += 1
        except (TTSError, GeneratorExit):
            raise
        except Exception:
            raise TTSError(TTSErrorCode.OUTPUT_ERROR) from None
        finally:
            try:
                await source.aclose()
            finally:
                if encoder is not None:
                    encoder.close()


# Compatibility name retained for existing Gemini-specific callers/tests.
GeminiOpusTTSAdapter = WavOpusTTSAdapter


class RobotAudioOutput:
    def __init__(self, websocket, session_id, version):
        self.ws, self.session_id = websocket, session_id
        self.framing = FramingConfig(version, 1275)
        self.lock = asyncio.Lock()
        self.scope = None
        self.ready = asyncio.Event()
        self.complete = asyncio.Event()
        self.count = 0
        self.finished = False
        self.aborted = False
        self.next_packet_at = 0.0
        self.audio_started = None
        self._playback_context = None
        self.progress_enabled = False
        self.played_chunks = 0
        self._ack_update = asyncio.Event()
        self._last_frame_sent = None
        self._frame_gap_count = 0
        self._frame_gap_sum = self._frame_gap_max = 0.0
        self._frame_gap_min = None
        self._frame_gaps = array('f')

    async def json(self, value):
        started = time.monotonic()
        trace_event("websocket.response_send", "START", started_at=started,
                    request_id=getattr(self.scope, "turn_id", None),
                    status=value.get("type") if isinstance(value, dict) else "control")
        lock_started = time.monotonic()
        trace_event("lock.wait", "START", started_at=lock_started, status="websocket_send")
        acquired = False
        release_started = None
        try:
            trace_event("lock.acquire", "START", started_at=lock_started, status="websocket_send")
            async with self.lock:
                acquired = True
                trace_event("lock.wait", "END", started_at=lock_started, status="websocket_send")
                trace_event("lock.acquire", "END", started_at=lock_started, status="websocket_send")
                try:
                    await self.ws.send_json(value)
                finally:
                    release_started = time.monotonic()
                    trace_event("lock.release", "START", started_at=release_started,
                                status="websocket_send")
            trace_event("websocket.response_send", "END", started_at=started,
                        status=value.get("type") if isinstance(value, dict) else "control")
            if acquired:
                trace_event("lock.release", "END", started_at=release_started,
                            status="websocket_send")
        except asyncio.CancelledError as error:
            trace_event("lock.wait", "CANCELLED", started_at=lock_started, error=error,
                        status="websocket_send")
            if acquired and release_started is not None:
                trace_event("lock.release", "END", started_at=release_started,
                            status="websocket_send")
            trace_event("websocket.response_send", "CANCELLED", started_at=started, error=error)
            raise
        except Exception as error:
            trace_event("lock.wait", "ERROR", started_at=lock_started, error=error,
                        status="websocket_send")
            if acquired and release_started is not None:
                trace_event("lock.release", "END", started_at=release_started,
                            status="websocket_send")
            trace_event("websocket.response_send", "ERROR", started_at=started, error=error)
            raise

    def control(self, state):
        return {"type": "tts", "state": state, "session_id": self.session_id,
                "turn_id": self.scope.turn_id, "playback_id": self.scope.generation}

    async def start(self, scope, audio_format, context):
        started = time.monotonic()
        self.audio_started = started
        trace_event("websocket.audio_response", "START", started_at=started,
                    request_id=getattr(scope, "turn_id", None), status="audio_stream")
        try:
            context.check()
            if audio_format != OPUS_FORMAT:
                raise ValueError("Unsupported negotiated audio")
            self.scope, self.count, self.finished, self.aborted = scope, 0, False, False
            self._playback_context = context
            self.played_chunks = 0
            self._ack_update.clear()
            self._last_frame_sent = None
            self._frame_gap_count = 0
            self._frame_gap_sum = self._frame_gap_max = 0.0
            self._frame_gap_min = None
            self._frame_gaps = array('f')
            self.ready.clear()
            self.complete.clear()
            await self.json(self.control("start"))
            await context.run(self.ready.wait)
            self.next_packet_at = asyncio.get_running_loop().time()
        except asyncio.CancelledError as error:
            trace_event("websocket.audio_response", "CANCELLED", started_at=started,
                        request_id=getattr(scope, "turn_id", None), error=error)
            raise
        except Exception as error:
            trace_event("websocket.audio_response", "ERROR", started_at=started,
                        request_id=getattr(scope, "turn_id", None), error=error)
            raise

    async def write(self, audio, context):
        lock_started = time.monotonic()
        contended = False
        acquired = False
        try:
            context.check()
            if audio.scope != self.scope or self.finished or self.aborted or not self.ready.is_set():
                raise ValueError("Stale audio")
            # Native WebSocket sends can outrun the device's bounded decoder queue.
            # Pace delivery at the negotiated 60 ms frame rate; completion still
            # requires the separate matching hardware playback proof below.
            loop = asyncio.get_running_loop()
            delay = self.next_packet_at - loop.time()
            if delay > 0:
                await context.run(lambda: asyncio.sleep(delay))
            packet = encode_audio_frame(AudioFrame(audio.chunk.payload, (self.count * 60) & 0xffffffff), self.framing)
            contended = self.lock.locked()
            if contended:
                trace_event("lock.wait", "START", started_at=lock_started,
                            request_id=getattr(audio.scope, "turn_id", None), status="audio_send")
            release_started = None
            try:
                if contended:
                    trace_event("lock.acquire", "START", started_at=lock_started,
                                request_id=getattr(audio.scope, "turn_id", None), status="audio_send")
                async with self.lock:
                    acquired = True
                    if contended:
                        trace_event("lock.wait", "END", started_at=lock_started,
                                    request_id=getattr(audio.scope, "turn_id", None), status="audio_send")
                        trace_event("lock.acquire", "END", started_at=lock_started,
                                    request_id=getattr(audio.scope, "turn_id", None), status="audio_send")
                    context.check()
                    if audio.scope != self.scope or self.finished or self.aborted:
                        raise ValueError("Stale audio after transport wait")
                    try:
                        await self.ws.send_bytes(packet)
                        sent_at = loop.time()
                        if self._last_frame_sent is not None:
                            gap = (sent_at - self._last_frame_sent) * 1000
                            self._frame_gap_count += 1
                            self._frame_gap_sum += gap
                            self._frame_gap_max = max(self._frame_gap_max, gap)
                            self._frame_gap_min = gap if self._frame_gap_min is None else min(self._frame_gap_min, gap)
                            if len(self._frame_gaps) < 100000:  # Existing playback protocol frame cap.
                                self._frame_gaps.append(gap)
                        self._last_frame_sent = sent_at
                        # Pace against the media clock, not send completion:
                        # transport overhead must not stretch every audio frame.
                        self.next_packet_at = max(
                            self.next_packet_at + OPUS_FORMAT.metadata.frame_duration_ms / 1000,
                            loop.time())
                    finally:
                        if contended:
                            release_started = time.monotonic()
                            trace_event("lock.release", "START", started_at=release_started,
                                        request_id=getattr(audio.scope, "turn_id", None), status="audio_send")
            finally:
                if acquired and contended and release_started is not None:
                    trace_event("lock.release", "END", started_at=release_started,
                                request_id=getattr(audio.scope, "turn_id", None), status="audio_send")
        except asyncio.CancelledError as error:
            if contended and not acquired:
                trace_event("lock.acquire", "CANCELLED", started_at=lock_started,
                            request_id=getattr(audio.scope, "turn_id", None), error=error,
                            status="audio_send")
                trace_event("lock.wait", "CANCELLED", started_at=lock_started,
                            request_id=getattr(audio.scope, "turn_id", None), error=error,
                            status="audio_send")
            trace_event("websocket.audio_response", "CANCELLED", started_at=self.audio_started,
                        request_id=getattr(audio.scope, "turn_id", None), error=error)
            raise
        except Exception as error:
            if contended and not acquired:
                trace_event("lock.acquire", "ERROR", started_at=lock_started,
                            request_id=getattr(audio.scope, "turn_id", None), error=error,
                            status="audio_send")
                trace_event("lock.wait", "ERROR", started_at=lock_started,
                            request_id=getattr(audio.scope, "turn_id", None), error=error,
                            status="audio_send")
            trace_event("websocket.audio_response", "ERROR", started_at=self.audio_started,
                        request_id=getattr(audio.scope, "turn_id", None), error=error)
            raise
        self.count += 1
        if self.count == 1 or self.count % 25 == 0:
            log_event(logger, logging.INFO, "opus.frame.sent", "Opus playback frame sent", session_id=self.session_id, frame_count=self.count)

    async def finish(self, scope, context):
        context.check()
        if scope != self.scope or self.finished or self.aborted or self.count < 1:
            raise ValueError("Invalid playback finish")
        self.finished = True
        await self.json(self.control("stop") | {"audio_chunks": self.count})
        pa01_delete_diagnostic('playback.stop', generation=scope.generation, audio_frames=self.count,
                               frame_ms=OPUS_FORMAT.metadata.frame_duration_ms,
                               frame_timing=self._frame_timing(),
                               last_frame_at=self.next_packet_at - OPUS_FORMAT.metadata.frame_duration_ms / 1000)
        trace_event("websocket.audio_response", "END", started_at=self.audio_started,
                    request_id=getattr(scope, "turn_id", None),
                    status="frames_sent", audio_frames=self.count)
        log_event(logger, logging.INFO, "playback.ready", "Playback stream finished sending", session_id=self.session_id, audio_frames=self.count, ack_state="ready")

    async def wait_playback_complete(self, scope, context):
        context.check()
        if scope != self.scope or self.aborted:
            raise ValueError("Stale playback wait")
        started = time.monotonic()
        trace_event("websocket.playback_ack", "START", started_at=started,
                    request_id=getattr(scope, "turn_id", None), status="await_complete")
        frame_seconds = OPUS_FORMAT.metadata.frame_duration_ms / 1000
        # Sending the last packet does not mean the device queue has drained.
        # Only monotonic device output progress reduces the remaining media.
        # Legacy peers have no such evidence: the total media is a conservative
        # bound, still capped by the unchanged parent response deadline.
        deadline = started + (self.count - self.played_chunks) * frame_seconds + _PLAYBACK_ACK_GRACE_SECONDS
        try:
            while not self.complete.is_set():
                context.check()
                self._ack_update.clear()
                before = self.played_chunks
                ack = AudioContext(deadline=min(deadline, context.deadline) if context.deadline is not None else deadline)
                unsubscribe = context.on_cancel(ack.cancel)
                try:
                    await ack.run(self._ack_update.wait)
                finally:
                    unsubscribe()
                if self.played_chunks > before:
                    deadline = time.monotonic() + (self.count - self.played_chunks) * frame_seconds + _PLAYBACK_ACK_GRACE_SECONDS
        except asyncio.CancelledError as error:
            trace_event("websocket.playback_ack", "CANCELLED", started_at=started,
                        request_id=getattr(scope, "turn_id", None), error=error)
            raise
        except Exception as error:
            trace_event("websocket.playback_ack", "ERROR", started_at=started,
                        request_id=getattr(scope, "turn_id", None), error=error)
            raise
        finally:
            pa01_delete_diagnostic('playback.ack_wait_end', generation=scope.generation,
                                   received=self.complete.is_set(), aborted=self.aborted,
                                   elapsed_ms=(time.monotonic() - started) * 1000,
                                   deadline=deadline, audio_frames=self.count,
                                   played_chunks=self.played_chunks)
        if scope != self.scope or self.aborted:
            raise ValueError("Stale playback completion")
        context.check()
        trace_event("websocket.playback_ack", "END", started_at=started,
                    request_id=getattr(scope, "turn_id", None), status="complete")
        return PlaybackEvidence(scope, True, "development-firmware-drained-v1")

    def acknowledge(self, message):
        if (self.aborted or self.scope is None or message.get("session_id") != self.session_id
            or message.get("turn_id") != self.scope.turn_id or message.get("playback_id") != self.scope.generation):
            return False  # A delayed ACK for an aborted/previous turn is harmless.
        state = message.get("state")
        if state == 'progress' and self.progress_enabled:
            received, played = message.get('audio_chunks'), message.get('played_chunks')
            if (type(received) is not int or type(played) is not int
                    or not 0 <= played <= received <= self.count + (0 if self.finished else 1)
                    or played < self.played_chunks):
                raise ValueError('Invalid playback progress')
            if played == self.played_chunks:
                return False
            self.played_chunks = played
            self._ack_update.set()
            log_event(logger, logging.INFO, 'playback.progress', 'Device output progress',
                      session_id=self.session_id, audio_frames=received, played_chunks=played)
        elif (state == "ready" and type(message.get("audio_chunks")) is int
            and message["audio_chunks"] == 0 and not self.ready.is_set() and not self.finished):
            self.ready.set()
            log_event(logger, logging.INFO, "playback.ack", "Playback ready acknowledgement accepted", session_id=self.session_id, ack_state="ready")
        elif (state == "complete" and self.finished and not self.complete.is_set()
              and type(message.get("audio_chunks")) is int and message["audio_chunks"] == self.count):
            self.complete.set()
            self._ack_update.set()
            log_event(logger, logging.INFO, "playback.ack", "Playback complete acknowledgement accepted", session_id=self.session_id, ack_state="complete", audio_frames=self.count)
        elif (state in ("failed", "complete") and type(message.get("audio_chunks")) is int
              and (state == 'failed' or self.finished)
              and 0 <= message["audio_chunks"] <= self.count + 1
              and self._playback_context is not None):
            # One packet may have reached the device while send_bytes is still
            # yielding. A matching failure cancels only this turn; it is never
            # completion evidence or a reason to revoke an authenticated socket.
            self.aborted = True
            self._playback_context.cancel()
            log_event(logger, logging.WARNING, "playback.failed",
                      "Device reported playback failure; cancelling current turn",
                      session_id=self.session_id, ack_state="failed",
                      audio_frames=message["audio_chunks"])
        else:
            raise ValueError("Unexpected playback event")
        return True

    def _frame_timing(self):
        # One bounded summary per terminal event, no per-frame log I/O.
        ordered = sorted(self._frame_gaps)
        return {'intervals': self._frame_gap_count, 'min_gap_ms': self._frame_gap_min,
                'max_gap_ms': self._frame_gap_max,
                'p95_gap_ms': ordered[math.ceil(len(ordered) * .95) - 1] if ordered else None,
                'gap_samples': len(ordered),
                'gaps_ms': list(self._frame_gaps),
                'mean_gap_ms': self._frame_gap_sum / self._frame_gap_count if self._frame_gap_count else None}

    async def abort(self, scope):
        if self.scope == scope:
            self.aborted = True
            pa01_delete_diagnostic('playback.stop', generation=scope.generation,
                                   status='aborted', audio_frames=self.count, frame_timing=self._frame_timing())
            await asyncio.wait_for(self.json(self.control("abort")), _PLAYBACK_ACK_GRACE_SECONDS)
