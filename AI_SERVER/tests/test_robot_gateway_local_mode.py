"""Local Gemma/Whisper/Piper robot gateway branch: mocked adapters, no live models."""
import json
import math
import struct
import pytest
from fastapi.testclient import TestClient
from app.core.robot_config import RobotSettings
from app.models.audio import AudioFrame
from app.protocol.audio_framing import FramingConfig, encode_audio_frame
from app.services.opus_codec import OpusCodec

from tests.test_robot_gateway import configured, hello


def test_local_ai_mode_constructs_without_error():
    settings = RobotSettings(enabled=True, token="fixture-development-token-1234567890",
                              energy_threshold=100, ai_mode="local")
    assert settings.ai_mode == "local"


def _patch_local_adapters(monkeypatch, *, stt_error=None, tts_error=None):
    import app.clients.local.llama as llama_module
    import app.clients.local.stt as stt_module
    import app.clients.local.voice as voice_module
    from app.models.llm import ProviderDelta, ProviderDone

    class FakeLLM:
        def __init__(self, _settings):
            pass

        async def stream(self, request, context, *, response_schema=None, enable_thinking=False):
            yield ProviderDelta("Xin chào. ")
            yield ProviderDelta("Đây là Local test.")
            yield ProviderDone(True, "completed")

    class FakeSTT:
        def __init__(self, _settings=None, **_kwargs):
            pass

        async def load(self, context=None):
            if stt_error is not None:
                raise stt_error

        async def transcribe(self, audio, context):
            from app.models.audio import TranscriptionResult
            while True:
                frame = await context.run(audio.read)
                if frame is None:
                    break
            yield TranscriptionResult("Xin chào.", True, "vi")

    pcm = struct.pack("<960h", *(int(3000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(960)))

    class FakeTTS:
        def __init__(self, _settings=None, **_kwargs):
            pass

        async def load(self, context=None):
            if tts_error is not None:
                raise tts_error

        async def synthesize(self, request, context):
            from app.models.tts import TTSAudioChunk
            from app.services.robot_transport import OPUS_FORMAT
            codec = OpusCodec(16000, 60)
            try:
                yield TTSAudioChunk(0, codec.encode(pcm), OPUS_FORMAT)
                yield TTSAudioChunk(1, codec.encode(pcm), OPUS_FORMAT)
            finally:
                codec.close()

    monkeypatch.setattr(llama_module, "LlamaServerAdapter", FakeLLM)
    monkeypatch.setattr(stt_module, "LocalSTTAdapter", FakeSTT)
    monkeypatch.setattr(voice_module, "LocalTTSAdapter", FakeTTS)


def _local_headers():
    uid, credential = "fixture-local-sd2", "A" * 43
    return uid, credential, {
        "Device-Uid": uid, "Device-Credential": credential,
        "Protocol-Version": "1", "Device-Id": "fixture-device", "Client-Id": "fixture-client",
    }


def _configure_local(monkeypatch):
    uid, credential, ws_headers = _local_headers()
    monkeypatch.setenv("AI_SERVER_ROBOT_LOCAL_DEVICE_CREDENTIALS", json.dumps({uid: credential}))
    monkeypatch.setenv("LOCAL_LLM_API_KEY", "fixture-local-llm-key")
    app = configured(monkeypatch, ai_mode="local", allowed_networks='["127.0.0.0/8"]')
    return app, ws_headers


def test_standalone_lan_admits_turn_with_local_ai_mode(monkeypatch):
    _patch_local_adapters(monkeypatch)
    app, ws_headers = _configure_local(monkeypatch)
    with TestClient(app, base_url="https://testserver", client=("127.0.0.1", 1234)) as client:
        with client.websocket_connect("wss://testserver/ws/robot", headers=ws_headers) as ws:
            session = hello(ws)
            ws.send_json({"type": "listen", "state": "start", "mode": "manual", "session_id": session})
            admitted = ws.receive_json()
            assert admitted["type"] == "status"
            assert admitted["state"] == "listening"
            assert admitted["session_id"] == session
            assert admitted["turn_id"]


def test_local_full_turn_round_trip(monkeypatch):
    _patch_local_adapters(monkeypatch)
    app, ws_headers = _configure_local(monkeypatch)
    with TestClient(app, base_url="https://testserver", client=("127.0.0.1", 1234)) as client:
        with client.websocket_connect("wss://testserver/ws/robot", headers=ws_headers) as ws:
            session = hello(ws)
            ws.send_json({"type": "listen", "state": "start", "mode": "manual", "session_id": session})
            admitted = ws.receive_json()
            turn_id = admitted["turn_id"]
            codec = OpusCodec(16000, 60)
            try:
                pcm = struct.pack("<960h", *(int(4000 * math.sin(i * .15)) for i in range(960)))
                ws.send_bytes(encode_audio_frame(AudioFrame(codec.encode(pcm), 0), FramingConfig(1, 4096)))
            finally:
                codec.close()
            ws.send_json({"type": "listen", "state": "stop", "session_id": session})
            processing = ws.receive_json()
            assert processing["type"] == "status" and processing["state"] == "processing"
            assert processing["turn_id"] == turn_id
            start = ws.receive_json()
            assert start["type"] == "tts" and start["state"] == "start" and start["turn_id"] == turn_id
            proof = {k: start[k] for k in ("session_id", "turn_id", "playback_id")}
            ws.send_json(proof | {"type": "playback", "state": "ready", "audio_chunks": 0})
            count = 0
            while True:
                item = ws.receive()
                if item.get("bytes") is not None:
                    count += 1
                else:
                    stop = json.loads(item["text"])
                    assert stop["state"] == "stop" and stop["audio_chunks"] == count
                    break
            ws.send_json(proof | {"type": "playback", "state": "complete", "audio_chunks": count})
            completed = ws.receive_json()
            assert completed["type"] == "status" and completed["state"] == "complete"


def test_missing_local_llm_api_key_fails_closed(monkeypatch):
    _patch_local_adapters(monkeypatch)
    uid, credential, ws_headers = _local_headers()
    monkeypatch.setenv("AI_SERVER_ROBOT_LOCAL_DEVICE_CREDENTIALS", json.dumps({uid: credential}))
    monkeypatch.delenv("LOCAL_LLM_API_KEY", raising=False)
    app = configured(monkeypatch, ai_mode="local", allowed_networks='["127.0.0.0/8"]')
    with TestClient(app, base_url="https://testserver", client=("127.0.0.1", 1234)) as client:
        with client.websocket_connect("wss://testserver/ws/robot", headers=ws_headers) as ws:
            session = hello(ws)
            ws.send_json({"type": "listen", "state": "start", "mode": "manual", "session_id": session})
            closed = ws.receive()
            assert closed["type"] == "websocket.close"


def test_missing_piper_voice_fails_closed(monkeypatch):
    _patch_local_adapters(monkeypatch, tts_error=FileNotFoundError("local_tts_model_missing"))
    app, ws_headers = _configure_local(monkeypatch)
    with TestClient(app, base_url="https://testserver", client=("127.0.0.1", 1234)) as client:
        with client.websocket_connect("wss://testserver/ws/robot", headers=ws_headers) as ws:
            session = hello(ws)
            ws.send_json({"type": "listen", "state": "start", "mode": "manual", "session_id": session})
            closed = ws.receive()
            assert closed["type"] == "websocket.close"


def test_local_stt_initialization_failure_fails_closed(monkeypatch):
    _patch_local_adapters(monkeypatch, stt_error=RuntimeError("stt_unavailable"))
    app, ws_headers = _configure_local(monkeypatch)
    with TestClient(app, base_url="https://testserver", client=("127.0.0.1", 1234)) as client:
        with client.websocket_connect("wss://testserver/ws/robot", headers=ws_headers) as ws:
            session = hello(ws)
            ws.send_json({"type": "listen", "state": "start", "mode": "manual", "session_id": session})
            closed = ws.receive()
            assert closed["type"] == "websocket.close"
