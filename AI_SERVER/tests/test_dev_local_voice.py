"""Local voice mode on /ws/dev-robot: fake local models, native Opus, no Backend."""
import asyncio
import math
import struct
import time
from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect
from fastapi.testclient import TestClient

from app.api.robot_websocket import LocalAutoListenBoundary, LocalAutoSileroBoundary
from app.core.robot_config import RobotSettings
from app.core.runtime_config import LocalLLMSettings
from app.models.audio import AudioFrame
from app.models.llm import ConversationKey, ProviderDelta, ProviderDone
from app.protocol.audio_framing import FramingConfig, encode_audio_frame
from app.services.audio_context import AudioContext
from app.services.live_local import create_dev_local_robot
from app.services.mock_stt import MockStreamingSTT
from app.services.mock_tts import MockTTS
from app.services.opus_codec import OpusCodec
from app.services.robot_transport import OpusTTSAdapter
from tests.test_robot_gateway import configured, drain, headers, hello


class FakeLLM:
    closed = 0

    def __init__(self, settings=None):
        pass

    async def stream(self, request, context):
        yield ProviderDelta('{}')
        yield ProviderDone(True, 'completed')

    async def aclose(self):
        FakeLLM.closed += 1


class FakeTTS(OpusTTSAdapter):
    settings = SimpleNamespace(model='fixture-tts', max_text_chars=200)

    def __init__(self):
        pcm = struct.pack('<960h', *(int(3000 * math.sin(i * .17)) for i in range(960)))
        self.spoken = []
        super().__init__(MockTTS(((pcm, pcm),)))

    async def load(self):
        pass

    def synthesize(self, request, context):
        self.spoken.append(request.text)
        return super().synthesize(request, context)


def run_turns(*texts):
    async def run():
        orch = create_dev_local_robot(
            ConversationKey('user', 'session', 'device'), SimpleNamespace(),
            RobotSettings(_env_file=None), llm=FakeLLM(), llm_settings=LocalLLMSettings(),
            stt=object(), tts=FakeTTS(), session_id='session', speech_activity=lambda frame: False)
        replies = []
        for text in texts:
            context = AudioContext(deadline=time.monotonic() + 20)
            context.response_started_at = time.monotonic()
            replies.append(await orch.transcript_handler(text, context))
        return orch, replies
    return asyncio.run(run())


def test_dev_turns_use_v9_business_rules_and_never_claim_persistence():
    orch, replies = run_turns(
        'lịch ngày mai của tôi có gì', 'tạo lịch họp nhóm ngày mai từ 9 giờ đến 10 giờ sáng',
        'đồng ý')
    assert orch.require_chat_admission and orch.reminder_adapter.base_url == ''
    assert replies[0] == 'Phiên xác thực lịch chưa sẵn sàng.'
    assert all(reply and not reply.startswith('Đã ') for reply in replies)


def test_dev_memory_asks_consent_then_reports_nothing_saved():
    _, replies = run_turns('nhớ giúp tôi là tôi thích uống trà', 'đồng ý',
                           'sở thích của tôi là gì')
    assert 'đồng ý' in replies[0].casefold()
    assert 'đã lưu' not in replies[1].casefold() and 'đã ghi nhớ' not in replies[1].casefold()
    assert replies[2] == 'Tôi chưa thể tra cứu thông tin đã lưu lúc này.'


def local_app(monkeypatch, transcript, **options):
    tts = FakeTTS()
    monkeypatch.setenv('LOCAL_LLM_API_KEY', 'fixture-local-key')

    class FakeSTT(MockStreamingSTT):
        def __init__(self):
            super().__init__(transcript)

        async def load(self):
            pass

    monkeypatch.setattr('app.clients.local.stt.LocalSTTAdapter', FakeSTT)
    monkeypatch.setattr('app.clients.local.voice.LocalTTSAdapter', lambda: tts)
    monkeypatch.setattr('app.clients.local.llama.LlamaServerAdapter', FakeLLM)
    return configured(monkeypatch, ai_mode='local', **options), tts


def send_audio(ws, count=1):
    codec = OpusCodec(16000, 60)
    try:
        pcm = struct.pack('<960h', *(int(4000 * math.sin(i * .15)) for i in range(960)))
        for _ in range(count):
            ws.send_bytes(encode_audio_frame(AudioFrame(codec.encode(pcm), 0),
                                             FramingConfig(1, 4096)))
    finally:
        codec.close()


@pytest.mark.parametrize('mode', ['manual', 'auto'])
def test_local_voice_turn_over_websocket(monkeypatch, mode):
    async def end_after_three(self, payload):
        self.pending_frames += 1
        return self.pending_frames == 3

    monkeypatch.setattr(LocalAutoSileroBoundary, 'feed_pcm', end_after_three)
    app, tts = local_app(monkeypatch, 'lịch ngày mai của tôi có gì')
    before = FakeLLM.closed
    with TestClient(app, client=('127.0.0.1', 1234)) as client:
        with client.websocket_connect('/ws/dev-robot', headers=headers()) as ws:
            session = hello(ws)
            ws.send_json(dict(type='listen', state='start', mode=mode, session_id=session))
            assert ws.receive_json()['state'] == 'listening'
            send_audio(ws, 3)
            if mode == 'manual':
                ws.send_json(dict(type='listen', state='stop', session_id=session))
            assert ws.receive_json()['state'] == 'processing'
            start = ws.receive_json()
            assert start['type'] == 'tts' and start['state'] == 'start'
            drain(ws, start)
    assert tts.spoken == ['Phiên xác thực lịch chưa sẵn sàng.']
    assert FakeLLM.closed == before + 1


def test_local_mode_requires_api_key(monkeypatch):
    app, _ = local_app(monkeypatch, 'xin chào')
    monkeypatch.delenv('LOCAL_LLM_API_KEY')
    with TestClient(app, client=('127.0.0.1', 1234)) as client:
        with client.websocket_connect('/ws/dev-robot', headers=headers()) as ws:
            ws.send_json(dict(type='hello', version=1, transport='websocket',
                              features={'aiva_half_duplex_v1': True},
                              audio_params=dict(format='opus', sample_rate=16000,
                                                channels=1, frame_duration=60)))
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
            assert closed.value.code == 1008


def test_auto_listen_is_limited_to_protocol_one(monkeypatch):
    app, _ = local_app(monkeypatch, 'xin chào')
    with TestClient(app, client=('127.0.0.1', 1234)) as client:
        with client.websocket_connect('/ws/dev-robot', headers=headers(2)) as ws:
            session = hello(ws, 2)
            ws.send_json(dict(type='listen', state='start', mode='auto', session_id=session))
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
            assert closed.value.code == 1008


def test_silence_ends_a_turn_only_after_speech():
    boundary = LocalAutoListenBoundary(silence_ms=120)
    assert not any(boundary.feed(False) for _ in range(10))
    assert not any(boundary.feed(True) for _ in range(3)) and boundary.heard_speech
    assert not boundary.feed(False)
    assert boundary.feed(False)
    assert not boundary.feed(False)


def test_dev_native_chat_matches_robot_defaults_without_any_mutation_tool():
    """Chat is admitted for the model; with no Backend no business write is offered."""
    async def run():
        orch = create_dev_local_robot(
            ConversationKey('user', 'session', 'device'), SimpleNamespace(),
            RobotSettings(_env_file=None), llm=FakeLLM(), llm_settings=LocalLLMSettings(),
            stt=object(), tts=FakeTTS(), session_id='session', speech_activity=lambda frame: False,
            enable_native_tools=True, native_tool_choice='required')
        context = AudioContext(deadline=time.monotonic() + 20)
        context.response_started_at = time.monotonic()
        reply = await orch.transcript_handler('thủ đô của Pháp là gì', context)
        return orch, context, reply

    orch, context, reply = asyncio.run(run())
    assert reply is None and context.general_chat_admission == (orch.key, 'thủ đô của Pháp là gì')
    assert orch.native_tool_handler is not None and orch.native_tool_choice == 'required'
    names = {tool['function']['name'] for tool in orch.native_tools}
    assert names and not [name for name in names if name.endswith('_proposal')]
