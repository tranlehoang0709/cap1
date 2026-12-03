"""Technical regressions only. Offline media and HTTP mocks, no mutation/model."""
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import struct
import time
from unittest.mock import patch

import httpx
import pytest
from pydantic import SecretStr

from app.core.logging import diagnostic_path
from app.models.audio import AudioFrame
from app.models.llm import LLMError, LLMErrorCode, LLMRequest
from app.core.llm_config import LLMSettings
from app.services.audio_context import AudioContext
from app.services.opus_codec import OpusCodec, CodecError
from app.services.turn_detection import TurnDetectionConfig
from tests.test_orchestrator import setup


@pytest.mark.parametrize('name', ['COM3.jsonl', 'com3.wav', 'CON.txt', 'NUL', 'LPT1.log', 'AUX.json'])
def test_reserved_diagnostic_paths_are_rejected(name):
    with pytest.raises(ValueError):
        diagnostic_path(Path('private') / name)
    assert diagnostic_path('private/uart-com3.jsonl').name == 'uart-com3.jsonl'


def test_five_mb_ingress_error_is_visible_and_cleanup_allows_next_turn():
    async def run():
        orch, _, stt, *_ = setup()
        orch.limits = replace(orch.limits, input_bytes=5_000_000, input_frames=2604)
        orch.turn_config = TurnDetectionConfig(2000, 300, None)
        orch.vad = lambda frame: True
        orch.defer_stt_until_input_complete = True
        records = []
        task = orch.start_turn('full')
        old = orch.turn.audio
        with patch('app.services.orchestrator.log_event', lambda *args, **kw: records.append((args[2], kw))):
            for _ in range(2604):
                assert orch.microphone('full', AudioFrame(b'\0' * 1920))
            assert not orch.microphone('full', AudioFrame(b'\0' * 1920))
            await task
        error = next(fields for event, fields in records if event == 'voice.input_error')
        assert error['error_type'] == 'AudioError' and error['error_code'] == 'buffer_full'
        assert error['buffered_frames'] == 2604 and error['buffered_bytes'] == 4_999_680
        assert error['exc_info'][2] is not None
        assert old.buffered_bytes == old.buffered_frames == 0 and not stt.frames
        assert orch.recover_after_turn_error()
        task = orch.start_turn('next')
        assert orch.turn.audio is not old and orch.accepting_input
        from app.services.orchestrator import Control
        await orch.control(Control.ABORT, key=orch.key, turn_id='next')
        await task
    asyncio.run(run())


def test_opus_continuous_encoder_keeps_decoder_prediction_state():
    try:
        codec = OpusCodec(16000, 60)
        fresh = OpusCodec(16000, 60)
    except CodecError as error:
        pytest.skip(str(error))
    try:
        pcm = struct.pack('<960h', *[1000 if i % 20 < 10 else -1000 for i in range(960)])
        for _ in range(8):
            packet = codec.encode(pcm)
            assert codec.decode(packet) == fresh.decode(packet)
    finally:
        codec.close()
        fresh.close()


def test_recovery_deadline_closes_http_stream_and_cancels_reader():
    from app.clients.local.llama import LlamaServerAdapter
    from app.core.runtime_config import LocalLLMSettings
    from app.models.llm import ConversationKey
    class Waiting(httpx.AsyncByteStream):
        closed = False
        cancelled = False
        async def __aiter__(self):
            try:
                await asyncio.Event().wait()
                yield b''
            except asyncio.CancelledError:
                self.cancelled = True
                raise
        async def aclose(self): self.closed = True
    async def run():
        body = Waiting()
        adapter = LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('offline')))
        adapter._model_id = 'mock'
        adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, stream=body)))
        request = LLMRequest(ConversationKey('u', 's', 'd'), 'turn', 'input', 'contract', (),
                             LLMSettings(_env_file=None, model='mock'))
        context = AudioContext(deadline=time.monotonic()+.03)
        with pytest.raises(LLMError) as error:
            async for _ in adapter.stream(request, context, response_schema={'type': 'object'}):
                pass
        assert error.value.code == LLMErrorCode.TIMEOUT
        assert body.closed and body.cancelled
        await adapter.aclose()
    asyncio.run(run())
