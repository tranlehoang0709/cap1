"""OFF by default, private development-only Xiaozhi gateway. Backend DEFERRED."""

import asyncio
import anyio
import hashlib
import hmac
import ipaddress
import json
import math
import struct
import time
import logging
from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.models.audio import AudioError, AudioFrame
from app.models.llm import ConversationKey, ProviderDelta, ProviderDone
from app.models.tts import PlaybackLimits, TTSConfig
from app.models.backend import DeviceProof
from app.protocol.audio_framing import FramingConfig, validate_audio_frame
from app.services.mock_llm import MockLLMAdapter
from app.services.mock_stt import MockStreamingSTT
from app.services.mock_tts import MockTTS
from app.services.opus_codec import CodecError, OpusCodec
from app.services.orchestrator import AIOrchestrator, Control, OrchestrationLimits, SessionState
from app.services.robot_transport import WavOpusTTSAdapter, OPUS_FORMAT, PCM_FORMAT, OpusTTSAdapter, RobotAudioOutput
from app.services.turn_detection import TextRules, TurnDetectionConfig, pcm_speech_active
from app.services.audio_context import AudioContext
from app.services.device_auth import authorize_device, validate_local_device_credential
from app.clients.backend import BackendError
from pydantic import ValidationError
from app.core.logging import get_logger, log_event, trace_event

router = APIRouter()
logger = get_logger("robot_websocket")


# AIVA_LOCAL_AUTO_LISTEN_V1
# AIVA_LOCAL_AUTO_RMS_V2
LOCAL_AUTO_RMS_THRESHOLD = 1500

class LocalAutoListenBoundary:
    """Bounded automatic end of a local half-duplex audio turn."""

    def __init__(self, silence_ms=2000, frame_ms=60):
        self.silence_frames = (
            silence_ms + frame_ms - 1
        ) // frame_ms

        self.voice_frames = 0
        self.quiet_frames = 0
        self.heard_speech = False
        self.finished = False
        self.rms_window = []

    def feed(self, active):
        if self.finished:
            return False

        if active:
            self.voice_frames += 1
            self.quiet_frames = 0

            if self.voice_frames >= 3:
                self.heard_speech = True

            return False

        self.voice_frames = 0

        if not self.heard_speech:
            return False

        self.quiet_frames += 1

        if self.quiet_frames >= self.silence_frames:
            self.finished = True
            return True

        return False


# AIVA_LOCAL_SILERO_V3
class LocalAutoSileroBoundary(LocalAutoListenBoundary):
    """Offline voice detection with bounded rolling context."""

    def __init__(self, silence_ms=2000):
        super().__init__(
            silence_ms=silence_ms,
            frame_ms=32
        )

        import numpy as np
        from faster_whisper.vad import get_vad_model

        self.np = np
        self.model = get_vad_model()

        self.pcm = bytearray()
        self.pending_frames = 0

        self.last_probability = 0.0
        self.max_probability = 0.0

    async def feed_pcm(self, payload):
        if self.finished:
            return False

        if len(payload) != 1920:
            raise ValueError("Invalid VAD PCM frame")

        self.pcm.extend(payload)
        self.pending_frames += 1

        # Keep at most 24 Opus frames = 1.44 seconds.
        if len(self.pcm) > 46080:
            del self.pcm[:-46080]

        # Evaluate every 8 frames = 480 milliseconds.
        if self.pending_frames < 8:
            return None

        self.pending_frames = 0

        audio = (
            self.np.frombuffer(
                self.pcm,
                dtype="<i2"
            ).astype(self.np.float32) / 32768.0
        )

        probabilities = await asyncio.to_thread(
            self.model,
            audio
        )

        probabilities = self.np.asarray(
            probabilities
        ).reshape(-1)

        if (
            len(probabilities) != len(audio) // 512
            or not self.np.isfinite(probabilities).all()
        ):
            raise ValueError("Invalid Silero VAD output")

        # Only process the newest 480 ms.
        recent = probabilities[-15:]

        self.max_probability = float(recent.max())
        self.last_probability = float(recent[-1])

        ended = False

        for probability in recent:
            threshold = (
                0.35
                if self.heard_speech
                else 0.50
            )

            if self.feed(
                float(probability) >= threshold
            ):
                ended = True
                break

        return ended


def parse_message(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate key")
            result[key] = value
        return result
    result = json.loads(text, object_pairs_hook=unique)
    if not isinstance(result, dict):
        raise ValueError("JSON object required")
    return result


def validate_timestamp_order(version, frame, previous):
    """Check v2 sender-clock ordering while allowing uint32 millisecond wrap."""
    if version != 2:
        return previous
    current = frame.timestamp_ms
    if type(current) is not int or not 0 <= current <= 0xffffffff:
        raise ValueError("Invalid audio timestamp")
    if previous is not None:
        delta = (current - previous) & 0xffffffff
        if delta == 0 or delta >= 0x80000000:
            raise ValueError("Out-of-order audio timestamp")
    return current


@router.websocket("/ws/dev-robot")
async def robot_endpoint(ws: WebSocket):
    connection_ref = ws.headers.get("x-connection-id") or f"{ws.client.host if ws.client else 'unknown'}:{ws.client.port if ws.client else 0}"
    orch = None
    async def close_server(code, reason=None):
        close_started = time.monotonic()
        trace_event("websocket.server_close", "START", started_at=close_started,
                    request_id=connection_ref, context=orch.key if orch else None, close_code=code)
        try:
            await ws.close(code=code, reason=reason)
        except Exception as error:
            trace_event("websocket.server_close", "ERROR", started_at=close_started,
                        request_id=connection_ref, context=orch.key if orch else None,
                        close_code=code, error=error)
            raise
        trace_event("websocket.server_close", "END", started_at=close_started,
                    request_id=connection_ref, context=orch.key if orch else None,
                    close_code=code, status="server_initiated")
    log_event(logger, logging.INFO, "robot.websocket.connect", "Robot WebSocket request received", session_id=connection_ref)
    if ws.app.state.backend_settings.mode == "integrated":
        # Authenticate and resolve policy before accepting or reading any audio.
        # No mock fallback is reachable in this branch.
        client = ws.app.state.backend_client
        uids, credentials = ws.headers.getlist("device-uid"), ws.headers.getlist("device-credential")
        if client is None or len(uids) != 1 or len(credentials) != 1:
            await close_server(code=1008)
            return
        context = AudioContext(deadline=time.monotonic() + ws.app.state.backend_settings.timeout_seconds)
        try:
            proof = DeviceProof(deviceUid=uids[0], credential=credentials[0])
            session = await authorize_device(client, proof, context)
            await session.resolve(context)
        except ValidationError:
            await close_server(code=1008)
            return
        except BackendError as error:
            # Do not disclose Backend response bodies, credential details, or policy data.
            await close_server(code=1013 if error.status == 429 or error.status is None or error.status >= 500 else 1008)
            return
        await ws.accept()
        await ws.send_json({"type": "error", "code": "AI_PIPELINE_UNAVAILABLE"})
        await close_server(code=1013, reason="AI media pipeline is not configured")
        return
    settings = ws.app.state.robot_settings
    try:
        peer = ipaddress.ip_address(ws.client.host)
        permitted = any(peer in ipaddress.ip_network(n) for n in settings.allowed_networks)
    except (ValueError, AttributeError):
        permitted = False
    standalone_lan = ws.url.path == "/ws/robot" and ws.app.state.backend_settings.mode == "development-mock"
    if standalone_lan:
        uids, credentials = ws.headers.getlist("device-uid"), ws.headers.getlist("device-credential")
        if (ws.scope.get("scheme") != "wss" or len(uids) != 1 or len(credentials) != 1
            or not validate_local_device_credential(settings.local_device_credentials, uids[0], credentials[0])):
            await close_server(code=1008)
            return
        local_principal = hashlib.sha256((uids[0] + ":" + credentials[0]).encode("utf-8")).hexdigest()
        local_device_uid = uids[0]
    else:
        auth = ws.headers.getlist("authorization")
        expected = "Bearer " + (settings.token.get_secret_value() if settings.token else "")
        if len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), expected.encode()):
            await close_server(code=1008)
            return
        local_principal = hashlib.sha256(auth[0].encode("utf-8")).hexdigest()
        local_device_uid = None
    if (not settings.enabled or not permitted or ws.app.state.robot_slots.locked()):
        await close_server(code=1008)
        return
    await ws.app.state.robot_slots.acquire()
    codec = None
    try:
        await ws.accept()
        log_event(logger, logging.INFO, "robot.websocket.accepted", "Robot WebSocket handshake accepted", session_id=connection_ref)
        versions = ws.headers.getlist("protocol-version")
        if len(versions) != 1 or versions[0] not in ("1", "2", "3"):
            raise ValueError("Explicit version required")
        version = int(versions[0])
        first = await asyncio.wait_for(ws.receive(), 5)
        if first["type"] == "websocket.disconnect":
            trace_event("websocket.connection", "DISCONNECTED", request_id=connection_ref,
                        close_code=first.get("code"), status="peer_disconnect_before_hello")
            return
        hello_text = first.get("text")
        if not isinstance(hello_text, str):
            raise ValueError("Text hello required")
        if len(hello_text.encode("utf-8")) > 4096:
            raise ValueError("Hello too large")
        hello = parse_message(hello_text)
        if (hello.get("type") != "hello" or hello.get("transport") != "websocket"
            or type(hello.get("version")) is not int or hello["version"] != version
            or hello.get("audio_params") != {"format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60}
            or not isinstance(hello.get("features"), dict) or hello["features"].get("aiva_half_duplex_v1") is not True):
            raise ValueError("Unsupported hello/profile")
        # Header identifiers are metadata, NEVER Backend-authenticated identity.
        if any(len(ws.headers.getlist(n)) != 1 or not 1 <= len(ws.headers[n]) <= 128 for n in ("device-id", "client-id")):
            raise ValueError("Missing device metadata")
        session_id = uuid4().hex
        log_event(logger, logging.INFO, "robot.session.started", "Robot audio session started", session_id=session_id, device_ref=local_device_uid)
        codec = OpusCodec(16000, 60)
        output = RobotAudioOutput(ws, session_id, version)
        audio_frames = 0
        def energy(frame):
            return pcm_speech_active(frame, settings.energy_threshold)
        if settings.ai_mode == "gemini":
            if ws.app.state.backend_settings.mode != "development-mock":
                raise ValueError("Gemini robot runtime requires explicit development-mock Backend mode")
            from app.clients.provider_factory import create_llm_adapter
            from app.clients.stt_factory import create_gemini_stt_adapter
            from app.clients.tts_factory import create_gemini_tts_adapter
            from app.clients.gemini_tts import WAV_FORMAT
            from app.core.llm_config import LLMSettings
            from app.core.provider_config import LLMProviderSettings
            from app.core.stt_config import GeminiSTTSettings
            from app.core.tts_config import GeminiTTSSettings
            from app.services.llm import LLMRunner
            from app.services.voice_response_policy import voice_system_prompt

            provider = LLMProviderSettings()
            if provider.provider != "gemini":
                raise ValueError("Explicit Gemini provider required; no fallback")
            stt_settings, tts_settings = GeminiSTTSettings(), GeminiTTSSettings()
            stt = create_gemini_stt_adapter(stt_settings)
            llm, llm_model = create_llm_adapter(provider)
            tts = create_gemini_tts_adapter(tts_settings)
            llm_settings = LLMSettings(model=llm_model)
            source_tts_config = TTSConfig(tts.model, tts.voice, "vi-VN", WAV_FORMAT)
            runtime_tts = WavOpusTTSAdapter(tts, source_tts_config,
                                               max_wav_bytes=settings.max_output_audio_bytes)
            max_frames = (settings.max_turn_duration_ms + 59) // 60
            runtime_limits = OrchestrationLimits(settings.deadline_seconds, .02, max_frames,
                max_frames * 1920, 16, 16000)
            orch = AIOrchestrator(
                ConversationKey(f"local-gateway:{local_principal}", session_id, local_device_uid or ws.headers["device-id"]),
                stt=stt, llm=llm, tts=runtime_tts, output=output,
                llm_runner=LLMRunner(llm_settings), input_metadata=PCM_FORMAT.metadata,
                turn_config=TurnDetectionConfig(settings.min_silence_ms, settings.transcript_stability_ms,
                                                settings.max_turn_duration_ms),
                language_rules=TextRules((".", "?", "!"), ("...", "và", "nhưng", "ừm")),
                speech_activity=energy, tts_config=TTSConfig(tts.model, tts.voice, "vi-VN", OPUS_FORMAT),
                playback_limits=PlaybackLimits(2, 4096, 1275, 8, 500, 16), limits=runtime_limits,
                system_prompt=voice_system_prompt("AIVA voice assistant."),
                defer_stt_until_input_complete=True)
        elif settings.ai_mode == "openai":
            if ws.app.state.backend_settings.mode != "development-mock":
                raise ValueError("OpenAI robot runtime requires explicit local development mode")
            from app.clients.openai_voice import OpenAISTTAdapter, OpenAITTSAdapter, WAV_FORMAT
            from app.clients.provider_factory import create_llm_adapter
            from app.core.llm_config import LLMSettings
            from app.core.openai_audio_config import OpenAIAudioSettings
            from app.core.provider_config import LLMProviderSettings
            from app.services.llm import LLMRunner
            from app.services.voice_response_policy import voice_system_prompt

            provider = LLMProviderSettings()
            if provider.provider != "openai" or provider.openai_api_key is None:
                raise ValueError("Explicit OpenAI provider and server API key required")
            api_key = provider.openai_api_key.get_secret_value()
            audio_settings = OpenAIAudioSettings()
            stt = OpenAISTTAdapter(api_key=api_key, model=audio_settings.stt_model,
                max_audio_bytes=audio_settings.max_audio_bytes,
                max_duration_seconds=settings.max_turn_duration_ms / 1000,
                timeout_seconds=audio_settings.timeout_seconds)
            llm, llm_model = create_llm_adapter(provider)
            tts = OpenAITTSAdapter(api_key=api_key, model=audio_settings.tts_model,
                voice=audio_settings.tts_voice, max_audio_bytes=audio_settings.max_output_audio_bytes,
                timeout_seconds=audio_settings.timeout_seconds)
            llm_settings = LLMSettings(model=llm_model)
            source_tts_config = TTSConfig(tts.model, tts.voice, "vi-VN", WAV_FORMAT)
            runtime_tts = WavOpusTTSAdapter(tts, source_tts_config,
                max_wav_bytes=settings.max_output_audio_bytes)
            max_frames = (settings.max_turn_duration_ms + 59) // 60
            runtime_limits = OrchestrationLimits(settings.deadline_seconds, .02, max_frames,
                max_frames * 1920, 16, 16000)
            orch = AIOrchestrator(
                ConversationKey(f"local-gateway:{local_principal}", session_id, local_device_uid or ws.headers["device-id"]),
                stt=stt, llm=llm, tts=runtime_tts, output=output,
                llm_runner=LLMRunner(llm_settings), input_metadata=PCM_FORMAT.metadata,
                turn_config=TurnDetectionConfig(settings.min_silence_ms, settings.transcript_stability_ms,
                                                settings.max_turn_duration_ms),
                language_rules=TextRules((".", "?", "!"), ("...", "và", "nhưng", "ừm")),
                speech_activity=energy, tts_config=TTSConfig(tts.model, tts.voice, "vi-VN", OPUS_FORMAT),
                playback_limits=PlaybackLimits(2, 4096, 1275, 8, 500, 16), limits=runtime_limits,
                system_prompt=voice_system_prompt("AIVA voice assistant."),
                defer_stt_until_input_complete=True)
        elif settings.ai_mode == "local":
            if ws.app.state.backend_settings.mode != "development-mock":
                raise ValueError("Local robot runtime requires explicit development-mock Backend mode")
            from app.clients.local.llama import LlamaServerAdapter
            from app.clients.local.stt import LocalSTTAdapter
            from app.clients.local.voice import LocalTTSAdapter
            from app.core.runtime_config import LocalLLMSettings
            from app.core.local_stt_config import LocalSTTSettings
            from app.core.local_tts_config import LocalTTSSettings
            from app.core.llm_config import LLMSettings
            from app.services.llm import LLMRunner
            from app.services.voice_response_policy import voice_system_prompt

            local_llm_settings = LocalLLMSettings()
            if (local_llm_settings.api_key is None
                    or not local_llm_settings.api_key.get_secret_value().strip()):
                raise ValueError("Local LLM API key required")
            local_stt_settings = LocalSTTSettings()
            local_tts_settings = LocalTTSSettings()
            llm = LlamaServerAdapter(local_llm_settings)
            stt = LocalSTTAdapter(local_stt_settings)
            tts = LocalTTSAdapter(local_tts_settings)
            # Fail closed here rather than lazily inside the turn: a missing
            # STT model or Piper voice artifact must never fall back to mock.
            await stt.load()
            await tts.load()
            llm_settings = LLMSettings(model="aiva-local-gemma")
            max_frames = (settings.max_turn_duration_ms + 59) // 60
            runtime_limits = OrchestrationLimits(settings.deadline_seconds, .02, max_frames,
                max_frames * 1920, 16, 16000)
            # Hybrid Router (reused from live_local). No Backend in development-mock:
            # BackendScheduleAdapter without URL/token/delegation reports unavailable.
            from types import SimpleNamespace
            from app.personal_assistant.backend_schedule import BackendScheduleAdapter
            from app.personal_assistant.understanding import IntentUnderstanding
            from app.services.calendar_voice import CalendarVoiceWorkflow
            from app.services.live_local import make_local_transcript_handler
            dev_key = ConversationKey(f"local-gateway:{local_principal}", session_id,
                                      local_device_uid or ws.headers["device-id"])
            dev_session = SimpleNamespace(key=dev_key, delegation_token=None, _proof=None,
                                          valid=True, orchestrator=None)
            from app.services.live_local import local_voice_prompt
            dev_prompt = local_voice_prompt(local_llm_settings.system_prompt, None)
            dev_schedule = BackendScheduleAdapter("", "", timeout_seconds=1)
            dev_calendar = CalendarVoiceWorkflow(schedule_query_only=True)  # writes stay disabled
            dev_understanding = IntentUnderstanding(
                llm, timeout_seconds=getattr(local_llm_settings, "timeout_seconds", 15.0))

            def dev_set_prompt(text):
                orch.prompt = text
            dev_handler = make_local_transcript_handler(
                dev_session, session_id, dev_schedule, dev_calendar, dev_understanding,
                None, None, None, lambda: orch, dev_prompt, dev_set_prompt)
            orch = AIOrchestrator(
                dev_key,
                stt=stt, llm=llm, tts=tts, output=output,
                llm_runner=LLMRunner(llm_settings), input_metadata=PCM_FORMAT.metadata,
                turn_config=TurnDetectionConfig(settings.min_silence_ms, settings.transcript_stability_ms,
                                                settings.max_turn_duration_ms),
                language_rules=TextRules((".", "?", "!"), ("...", "và", "nhưng", "ừm")),
                speech_activity=energy, tts_config=TTSConfig("aiva-local-gemma-tts", "vi_VN-vais1000-medium",
                                                              "vi-VN", OPUS_FORMAT),
                playback_limits=PlaybackLimits(2, 4096, 1275, 8, 500, 16), limits=runtime_limits,
                system_prompt=dev_prompt,
                defer_stt_until_input_complete=True, transcript_handler=dev_handler)
            dev_session.orchestrator = orch
        else:
            # Mock ASR/LLM/TTS only. Tone is not synthesized speech or Cloud success.
            pcm = struct.pack("<960h", *(int(3000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(960)))
            orch = AIOrchestrator(ConversationKey("local-development", session_id, uuid4().hex),
                stt=MockStreamingSTT("Xin chào."),
                llm=MockLLMAdapter((ProviderDelta("Xin chào. "), ProviderDelta("Đây là thử nghiệm."), ProviderDone(True, "completed"))),
                tts=OpusTTSAdapter(MockTTS(((pcm,), (pcm,)))), output=output, llm_runner=ws.app.state.robot_llm_runner,
                input_metadata=PCM_FORMAT.metadata, turn_config=TurnDetectionConfig(settings.min_silence_ms, settings.transcript_stability_ms, settings.max_turn_duration_ms),
                language_rules=TextRules((".", "?", "!"), ("...", "và", "nhưng", "ừm")), speech_activity=energy,
                tts_config=TTSConfig("mock-model", "mock-voice", "vi", OPUS_FORMAT),
                playback_limits=PlaybackLimits(2, 4096, 2048, 4, 500, 16),
                limits=OrchestrationLimits(settings.deadline_seconds, .02, 32, 61440, 16, 16000),
                system_prompt="Trả lời bằng tiếng Việt.")
        features = {"aiva_half_duplex_v1": True}
        if standalone_lan:
            features["aiva_lan_v1"] = True
        await output.json({"type": "hello", "version": version, "transport": "websocket", "session_id": session_id,
            "features": features,
            "audio_params": {"format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60}})
        framing = FramingConfig(version, 4096 - framing_header(version))
        last_audio_timestamp = None

        allow_local_auto = (
            settings.ai_mode == "local"
            and ws.url.path == "/ws/dev-robot"
            and not standalone_lan
            and version == 1
        )

        auto_boundary = None
        auto_turn = False

        while True:
            if orch.state == SessionState.ERROR:
                # A provider failure belongs to this turn, not the
                # authenticated WebSocket session.  Recover to idle/listening
                # so the robot can try the next wake-word without reconnecting.
                if settings.ai_mode == "mock":
                    break
                if orch.task is not None and not orch.task.done():
                    await orch.task
                if allow_local_auto and auto_turn:
                    auto_boundary = None

                    log_event(
                        logger,
                        logging.WARNING,
                        "robot.listen.auto.failed",
                        "Closing failed automatic voice turn",
                        session_id=session_id
                    )

                    await close_server(
                        code=1000,
                        reason="Voice turn ended; retry"
                    )

                    return

                if orch.recover_after_turn_error():
                    await ws.send_json({"type": "status", "state": "listening",
                        "session_id": session_id, "reason": "turn_failed_retry_allowed"})
                    continue
                break
            if orch.state == SessionState.CLOSED:
                break
            try:
                message = await asyncio.wait_for(ws.receive(), 1)
            except TimeoutError:
                continue
            if message["type"] == "websocket.disconnect":
                trace_event("websocket.connection", "DISCONNECTED", context=orch.key if orch else None,
                            request_id=connection_ref, close_code=message.get("code"),
                            status="peer_disconnect")
                return
            if message.get("text") is not None and len(message["text"].encode("utf-8")) > 4096:
                raise ValueError("Control message too large")
            if message.get("bytes") is not None:
                # Drop busy mic BEFORE packet parsing/Opus decoding/VAD/STT.
                if not orch.accepting_input:
                    continue
                audio = validate_audio_frame(message["bytes"], framing)
                audio_frames += 1
                if audio_frames == 1 or audio_frames % 50 == 0:
                    log_event(logger, logging.INFO, "robot.audio.opus_input", "Opus audio input received", session_id=session_id, frame_count=audio_frames)
                last_audio_timestamp = validate_timestamp_order(version, audio, last_audio_timestamp)
                pcm_frame = AudioFrame(
                    codec.decode(audio.payload)
                )

                current_turn = orch.turn.turn_id

                accepted = orch.microphone(
                    current_turn,
                    pcm_frame
                )

                if (
                    accepted
                    and auto_boundary is not None
                    and orch.accepting_input
                ):
                    heard_before = auto_boundary.heard_speech

                    end_of_speech = await auto_boundary.feed_pcm(
                        pcm_frame.payload
                    )

                    if end_of_speech is not None:
                        log_event(
                            logger,
                            logging.INFO,
                            "robot.listen.auto.vad",
                            (
                                f"prob_max={auto_boundary.max_probability:.3f} "
                                f"prob_last={auto_boundary.last_probability:.3f} "
                                f"heard={int(auto_boundary.heard_speech)} "
                                f"quiet_ms={auto_boundary.quiet_frames * 32}"
                            ),
                            session_id=session_id,
                            turn_ref=current_turn
                        )

                    if (
                        auto_boundary.heard_speech
                        and not heard_before
                    ):
                        log_event(
                            logger,
                            logging.INFO,
                            "robot.listen.auto.speech",
                            "Speech detected",
                            session_id=session_id,
                            turn_ref=current_turn
                        )

                    if end_of_speech:
                        if orch.stop_input(current_turn):
                            log_event(
                                logger,
                                logging.INFO,
                                "robot.listen.auto.stop",
                                "Automatic silence boundary reached",
                                session_id=session_id,
                                turn_ref=current_turn
                            )

                            await output.json({
                                "type": "status",
                                "state": "processing",
                                "session_id": session_id,
                                "turn_id": current_turn
                            })

                        auto_boundary = None

                continue
            control = parse_message(message.get("text", ""))
            if control.get("session_id") != session_id:
                raise ValueError("Wrong session")
            kind = control.get("type")
            if kind == "heartbeat":
                await ws.send_json({"type": "heartbeat", "session_id": session_id, "accepted": True})
            elif kind == "playback":
                log_event(logger, logging.INFO, "robot.playback.ack", "Playback acknowledgement received", session_id=session_id, ack_state=control.get("state"))
                output.acknowledge(control)
            elif kind == "listen" and control.get("state") == "start":
                if control.get("mode") not in ("auto", "manual"):
                    raise ValueError("Realtime/barge-in disabled")
                listen_mode = control.get("mode")

                if (
                    settings.ai_mode != "mock"
                    and listen_mode != "manual"
                    and not (
                        allow_local_auto
                        and listen_mode == "auto"
                    )
                ):
                    raise ValueError(
                        "Cloud voice runtime requires an explicit listen.stop boundary"
                    )
                if settings.ai_mode != "mock" and not ws.app.state.robot_rate_limit.claim(local_principal):
                    await ws.send_json({"type": "error", "code": "RATE_LIMITED"})
                    await close_server(code=1013, reason="Local gateway turn limit exceeded")
                    return
                if orch.task is not None and output.complete.is_set():
                    await orch.task
                if orch.state != SessionState.LISTENING or (orch.task is not None and not orch.task.done()):
                    raise ValueError("Busy turn")
                turn_id = uuid4().hex
                orch.start_turn(turn_id)

                auto_boundary = (
                    LocalAutoSileroBoundary(
                        silence_ms=max(
                            2000,
                            settings.min_silence_ms
                        )
                    )
                    if allow_local_auto and listen_mode == "auto"
                    else None
                )

                auto_turn = auto_boundary is not None

                if auto_boundary is not None:
                    log_event(
                        logger,
                        logging.INFO,
                        "robot.listen.auto.enabled",
                        "Local automatic listening enabled",
                        session_id=session_id,
                        turn_ref=turn_id
                    )

                log_event(logger, logging.INFO, "robot.listen.start", "Listening turn started", session_id=session_id, turn_ref=turn_id)
                last_audio_timestamp = None
                # SD2 half-duplex firmware gates microphone transmission on
                # this scoped admission ACK in both LAN and WIFI_INTERNET
                # modes.  Previously this was restricted to standalone_lan,
                # leaving integrated/Funnel sessions stuck in LISTENING with
                # zero audio frames.
                await ws.send_json({"type": "status", "state": "listening",
                    "session_id": session_id, "turn_id": turn_id})
            elif kind == "listen" and control.get("state") == "stop":
                auto_boundary = None

                if orch.turn is not None:
                    turn_id = orch.turn.turn_id
                    if orch.stop_input(turn_id):
                        log_event(logger, logging.INFO, "robot.listen.stop", "Listening turn stopped", session_id=session_id, turn_ref=turn_id)
                        await ws.send_json({"type": "status", "state": "processing",
                            "session_id": session_id, "turn_id": turn_id})
            elif kind == "listen" and control.get("state") == "detect":
                pass  # Wake-word text is metadata, never a transcript/identity.
            elif kind == "abort":
                turn_id = control.get("turn_id")
                if not isinstance(turn_id, str) or not turn_id:
                    raise ValueError("Turn-scoped abort required")
                accepted = await orch.control(Control.ABORT, key=orch.key, turn_id=turn_id)
                await ws.send_json({"type": "status", "state": "cancelled" if accepted else "abort_ignored",
                    "session_id": session_id, "turn_id": turn_id})
            else:
                raise ValueError("Unsupported control")
        await close_server(code=1000)
    except WebSocketDisconnect as error:
        trace_event("websocket.connection", "DISCONNECTED", context=orch.key if orch else None,
                    request_id=connection_ref, close_code=getattr(error, "code", None), status="peer_disconnect")
        log_event(logger, logging.INFO, "robot.websocket.disconnect", "Robot WebSocket disconnected", session_id=connection_ref)
    except CodecError as error:
        trace_event("websocket.codec", "ERROR", request_id=connection_ref, error=error)
        log_event(logger, logging.ERROR, "robot.opus.error", "Opus codec failure", session_id=connection_ref, error_code="OPUS_CODEC_ERROR", stage="opus")
        try:
            await ws.send_json({"type": "error", "code": "OPUS_CODEC_UNAVAILABLE" if "libopus unavailable" in str(error) else "OPUS_CODEC_ERROR"})
            await close_server(code=1013)
        except Exception:
            pass
    except (AudioError, ValueError, TimeoutError) as error:
        trace_event("websocket.protocol", "ERROR", request_id=connection_ref, error=error)
        log_event(logger, logging.WARNING, "robot.protocol.error", "Robot protocol operation failed", session_id=connection_ref, error_code="PROTOCOL_ERROR", stage="websocket")
        try:
            await close_server(code=1008)
        except RuntimeError:
            pass
    except Exception as error:
        trace_event("websocket.connection", "ERROR", request_id=connection_ref, error=error)
        log_event(logger, logging.ERROR, "robot.websocket.error", "Unexpected robot WebSocket failure", session_id=connection_ref, error_code="INTERNAL_ERROR", stage="websocket", exc_info=True)
        # Normalize unexpected transport/native errors without logging payloads.
        try:
            await close_server(code=1011)
        except Exception:
            pass
    finally:
        trace_event("websocket.connection", "CLOSED", context=orch.key if orch else None,
                    request_id=connection_ref, status="handler_finished")
        try:
            with anyio.CancelScope(shield=True):
                if orch is not None and orch.turn is not None:
                    await orch.control(Control.DISCONNECT, key=orch.key, turn_id=orch.turn.turn_id)
        finally:
            if codec is not None:
                codec.close()
            ws.app.state.robot_slots.release()
            log_event(logger, logging.INFO, "robot.websocket.closed", "Robot WebSocket handler finished", session_id=connection_ref)


def framing_header(version):
    return {1: 0, 2: 16, 3: 4}[version]
