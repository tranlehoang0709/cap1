"""Opt-in private-LAN N16R8 development runtime; existing gateways unchanged."""
import asyncio
import hmac
import ipaddress
import json
import logging
import os
import struct
import time
import httpx
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from app.clients.local.llama import LlamaServerAdapter, LocalLLMError
from app.clients.local.stt import LocalSTTAdapter
from app.clients.local.voice import LocalTTSAdapter, OPUS_FORMAT
from app.core.runtime_config import LocalLLMSettings
from app.core.local_stt_config import LocalSTTSettings
from app.core.local_tts_config import LocalTTSSettings
from app.core.llm_config import LLMSettings
from app.models.audio import AudioFrame
from app.models.llm import ConversationKey
from app.models.llm import ProviderDelta, ProviderDone, Usage, LLMError, LLMErrorCode
from app.models.tts import PlaybackLimits, TTSConfig
from app.services.llm import LLMRunner
from app.services.opus_codec import OpusCodec
from app.services.orchestrator import AIOrchestrator, Control, OrchestrationLimits, SessionState
from app.services.robot_transport import PCM_FORMAT, RobotAudioOutput
from app.services.turn_detection import TextRules, TurnDetectionConfig
from app.protocol.audio_framing import FramingConfig, validate_audio_frame
from app.services.n16r8_personal import PersonalBackend, PersonalDialogue, PersonalLLM

logger = logging.getLogger("n16r8_local")

async def close_failed_voice_turn(ws):
    # Firmware's existing audio-channel-closed callback returns it to idle.
    # Recovering only the server state left the actual device in Listening.
    await ws.close(code=1011, reason='voice_turn_failed')


class CpuSTTSettings(LocalSTTSettings):
    # Separate opt-in profile: the original CUDA settings remain unchanged.
    device: Literal["cpu"] = "cpu"
    compute_type: Literal["int8"] = "int8"


class N16R8STTAdapter(LocalSTTAdapter):
    async def transcribe(self, audio, context):
        async for result in super().transcribe(audio, context):
            if os.environ.get("N16R8_DEBUG_TEXT") == "1":
                logger.warning("STT nghe được: %s", json.dumps(result.text[:2000], ensure_ascii=False))
            yield result


def select_model(data, selected):
    if selected not in [item.get("id") for item in data if isinstance(item, dict)]:
        raise LocalLLMError("configured_ollama_model_missing")
    return selected


class N16R8OllamaAdapter(LlamaServerAdapter):
    async def stream(self, request, context, **kwargs):
        messages = [{"role": "system", "content": request.system_prompt}]
        messages.extend({"role": item.role, "content": item.text} for item in request.history)
        messages.append({"role": "user", "content": request.transcript +
                         "\nChỉ trả lời bằng tiếng Việt, không dùng tiếng Trung hoặc tiếng Anh."})
        payload = {"model": await self.discover_model(), "messages": messages,
                   "stream": True, "think": False,
                   "options": {"num_ctx": 2048, "num_predict": 256}}
        response = None
        answer = ""
        try:
            outgoing = self._http().build_request("POST",
                self.settings.base_url.removesuffix("/v1") + "/api/chat", json=payload)
            response = await context.run(lambda: self._http().send(outgoing, stream=True))
            response.raise_for_status()
            async for line in self._lines(response, context):
                if not line:
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise LLMError(LLMErrorCode.PROVIDER_ERROR)
                text = event.get("message", {}).get("content", "")
                if text:
                    answer = (answer + text)[:4000]
                    yield ProviderDelta(text)
                if event.get("done"):
                    if os.environ.get("N16R8_DEBUG_TEXT") == "1":
                        logger.warning("Gemma trả lời: %s", json.dumps(answer, ensure_ascii=False))
                    complete = event.get("done_reason") == "stop"
                    inputs, outputs = event.get("prompt_eval_count", 0), event.get("eval_count", 0)
                    yield ProviderDone(complete, "completed" if complete else "token_limit",
                                       Usage(inputs, outputs, inputs + outputs))
                    return
            raise LLMError(LLMErrorCode.INVALID_STREAM)
        except httpx.HTTPError:
            raise LLMError(LLMErrorCode.PROVIDER_ERROR) from None
        finally:
            if response is not None:
                await response.aclose()

    async def discover_model(self):
        if self._model_id is None:
            async with self._model_lock:
                if self._model_id is None:
                    response = await self._http().get(self.settings.base_url + "/models", headers=self._headers())
                    response.raise_for_status()
                    self._model_id = select_model(response.json()["data"],
                        os.environ.get("N16R8_OLLAMA_MODEL", "llama3.2:latest"))
        return self._model_id


def authorized(client, bearer, token, network, tunnel_loopback=False):
    try:
        peer = ipaddress.ip_address(client)
        return ((peer in ipaddress.ip_network(network) or (tunnel_loopback and peer.is_loopback))
                and len(token) >= 43 and hmac.compare_digest(bearer, "Bearer " + token))
    except (ValueError, TypeError):
        return False


def create_app():
    token = os.environ["N16R8_DEVICE_TOKEN"]
    network = os.environ.get("N16R8_ALLOWED_NETWORK", "192.168.1.0/24")
    if len(token) < 43 or not ipaddress.ip_network(network).is_private:
        raise ValueError("Private network and a strong device token are required")
    model_dir = Path(os.environ["N16R8_MODELS_DIR"])
    llm = N16R8OllamaAdapter(LocalLLMSettings(base_url="http://127.0.0.1:11434/v1",
        api_key="ollama-local", max_output_tokens=128, timeout_seconds=90))
    def whisper_factory(*args, **kwargs):
        from faster_whisper import WhisperModel
        return WhisperModel(*args, cpu_threads=2, num_workers=1, **kwargs)
    stt = N16R8STTAdapter(CpuSTTSettings(cache_dir=model_dir / "whisper", timeout_seconds=120),
                         model_factory=whisper_factory)
    tts = LocalTTSAdapter(LocalTTSSettings(
        model_path=model_dir / "piper/vi_VN-vais1000-medium.onnx",
        config_path=model_dir / "piper/vi_VN-vais1000-medium.onnx.json"))
    ready = False
    slots = asyncio.Semaphore(1)

    @asynccontextmanager
    async def lifespan(app):
        nonlocal ready
        try:
            await llm.discover_model()
            await stt.load()
            await tts.load()
            ready = True
            yield
        finally:
            ready = False
            await llm.aclose()

    app = FastAPI(title="N16R8 Ollama LAN development", lifespan=lifespan)

    @app.get("/ready")
    async def readiness():
        return {"ready": ready, "runtime": "n16r8-local", "llm": "ollama",
                "stt": "faster-whisper/cpu/int8", "tts": "piper/vi"}

    @app.websocket("/ws/dev-robot")
    async def robot(ws: WebSocket):
        backend = PersonalBackend(os.environ.get('N16R8_BACKEND_URL', 'http://127.0.0.1:3000'),
            os.environ.get('AI_DEVICE_SERVICE_TOKEN', ''),
            ws.headers.get('device-uid',''), ws.headers.get('device-credential',''))
        transport_allowed = authorized(
                ws.client.host if ws.client else "", ws.headers.get("authorization", ""), token, network,
                os.environ.get("N16R8_TUNNEL_LOOPBACK") == "1")
        if ready and not transport_allowed and not slots.locked():
            try:
                await backend.authorize()
                transport_allowed = True
            except (httpx.HTTPError, ConnectionError, ValueError):
                pass
        if not ready or slots.locked() or not transport_allowed:
            await ws.close(1008)
            return
        await slots.acquire()
        orch = codec = dialogue = revalidator = None
        try:
            version = int(ws.headers.get("protocol-version", "0"))
            if version not in (1, 2, 3):
                raise ValueError("Invalid protocol version")
            await ws.accept()
            hello = await asyncio.wait_for(ws.receive_json(), 5)
            audio_params = {"format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60}
            if (hello.get("type") != "hello" or hello.get("transport") != "websocket"
                    or hello.get("version") != version or hello.get("audio_params") != audio_params
                    or hello.get("features", {}).get("aiva_half_duplex_v1") is not True):
                raise ValueError("Unsupported hello")
            session = uuid4().hex
            dialogue = PersonalDialogue(backend)
            personal_llm = PersonalLLM(llm, dialogue)
            output = RobotAudioOutput(ws, session, version, lead_frames=4)
            codec = OpusCodec(16000, 60)
            settings = LLMSettings(model=await llm.discover_model(), max_output_tokens=128)
            orch = AIOrchestrator(ConversationKey("n16r8-local", session, "private-device"),
                stt=stt, llm=personal_llm, tts=tts, output=output, llm_runner=LLMRunner(settings),
                input_metadata=PCM_FORMAT.metadata, turn_config=TurnDetectionConfig(2000, 300, 15000),
                language_rules=TextRules((".", "?", "!"), ("...",)), speech_activity=lambda _: True,
                tts_config=TTSConfig(tts.settings.model, "vais1000", "vi-VN", OPUS_FORMAT),
                playback_limits=PlaybackLimits(2, 4096, 1275, 8, 500, 16),
                limits=OrchestrationLimits(120, .02, 260, 260 * 1920, 16, 16000),
                system_prompt="Bạn là trợ lý AIVA. Trả lời bằng tiếng Việt trong 1 đến 2 câu ngắn. Không liệt kê, không dùng Markdown.",
                defer_stt_until_input_complete=True)
            await output.json({"type": "hello", "version": version, "transport": "websocket",
                "session_id": session, "features": {"aiva_half_duplex_v1": True}, "audio_params": audio_params})
            async def revalidate_open_session():
                while True:
                    await asyncio.sleep(5)
                    if dialogue.binding is None:
                        continue
                    try:
                        owner = await backend.authorize()
                        valid = (owner['ownerUserId'],owner['deviceId']) == dialogue.binding
                    except (httpx.HTTPError, ConnectionError, ValueError, KeyError):
                        valid = False
                    if not valid:
                        dialogue.disconnect()
                        if orch.turn:
                            await orch.control(Control.REVOKE, key=orch.key, turn_id=orch.turn.turn_id)
                        await ws.close(1008)
                        return
            revalidator = asyncio.create_task(revalidate_open_session())
            framing = FramingConfig(version, 4096 - {1: 0, 2: 16, 3: 4}[version])
            started = last_speech = None
            peak_rms = total_frames = voice_frames = 0
            while True:
                if orch.state == SessionState.ERROR:
                    if orch.task and orch.task.done():
                        logger.warning("voice turn failed: reason=%s", orch._error)
                        await close_failed_voice_turn(ws)
                        break
                if orch.accepting_input and started is not None:
                    now = time.monotonic()
                    elapsed = now - started
                    silence = None if last_speech is None else now - last_speech
                    if elapsed > 14 or (elapsed >= 5 and silence is not None and silence > 1.5):
                        logger.warning("voice capture stopped: elapsed=%.2fs peak_rms=%d frames=%d voice_frames=%d reason=%s",
                                    elapsed, peak_rms, total_frames, voice_frames,
                                    "limit" if elapsed > 14 else "silence")
                        orch.stop_input(orch.turn.turn_id)
                        await output.json({"type": "status", "state": "processing",
                            "session_id": session, "turn_id": orch.turn.turn_id})
                        started = None
                try:
                    msg = await asyncio.wait_for(ws.receive(), .1)
                except TimeoutError:
                    continue
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    if not orch.accepting_input:
                        continue
                    packet = validate_audio_frame(msg["bytes"], framing)
                    pcm = codec.decode(packet.payload)
                    samples = struct.unpack("<960h", pcm)
                    # The N16R8 mic's idle RMS is around 800 PCM units. The
                    # old 250 gate treated ambient noise as continuous speech
                    # and delayed every turn until the 14-second hard limit.
                    energy = sum(x*x for x in samples) / 960
                    rms = int(energy**0.5)
                    peak_rms = max(peak_rms, rms)
                    total_frames += 1
                    if energy > 350**2:
                        voice_frames += 1
                        last_speech = time.monotonic()
                    orch.microphone(orch.turn.turn_id, AudioFrame(pcm))
                    continue
                if len(msg.get("text", "").encode()) > 4096:
                    raise ValueError("Control too large")
                control = json.loads(msg.get("text", ""))
                if control.get("session_id") != session:
                    raise ValueError("Wrong session")
                kind = control.get("type")
                if kind == "playback":
                    output.acknowledge(control)
                elif kind == "heartbeat":
                    if dialogue.binding:
                        prior = dialogue.binding
                        try:
                            checked = await dialogue.backend.call('context')
                            valid = (checked['ownerUserId'], checked['deviceId']) == prior
                        except (httpx.HTTPError, ConnectionError, ValueError, KeyError):
                            valid = False
                        if not valid:
                            dialogue.disconnect()
                            await ws.close(1008)
                            break
                    await output.json({"type": "heartbeat", "session_id": session, "accepted": True})
                elif kind == "listen" and control.get("state") == "start":
                    if orch.task and not orch.task.done():
                        if output.complete.is_set():
                            await orch.task
                        else:
                            raise ValueError("Busy turn")
                    orch.start_turn(uuid4().hex)
                    started, last_speech = time.monotonic(), None
                    peak_rms = total_frames = voice_frames = 0
                    await output.json({"type": "status", "state": "listening",
                        "session_id": session, "turn_id": orch.turn.turn_id})
                elif kind == "listen" and control.get("state") == "stop":
                    if orch.turn:
                        orch.stop_input(orch.turn.turn_id)
                elif kind == "listen" and control.get("state") == "detect":
                    pass
                elif kind == "abort":
                    await orch.control(Control.ABORT, key=orch.key, turn_id=control.get("turn_id"))
                else:
                    raise ValueError("Unsupported control")
        except (WebSocketDisconnect, ValueError, TimeoutError):
            pass
        finally:
            if revalidator:
                revalidator.cancel()
                try:
                    await revalidator
                except asyncio.CancelledError:
                    pass
            if dialogue:
                dialogue.disconnect()
            if orch and orch.turn:
                await orch.control(Control.DISCONNECT, key=orch.key, turn_id=orch.turn.turn_id)
            if codec:
                codec.close()
            slots.release()
            try:
                await ws.close()
            except (RuntimeError, WebSocketDisconnect):
                pass
    return app
