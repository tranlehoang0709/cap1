"""AG-01..04 regressions: deterministic audio timelines, no live providers."""
import asyncio
from dataclasses import replace

import pytest

from app.core.local_stt_config import LocalSTTSettings
from app.models.audio import AudioError, AudioFrame, AudioMetadata, TranscriptionResult
from app.services.audio_context import AudioContext
from app.services.audio_input import BoundedAudioInput
from app.services.turn_detection import Decision, TextRules, TranscriptEvent, TurnDetectionConfig, TurnDetector
from app.services.turn_input import HalfDuplexTurn, TurnPhase


def bridge():
    metadata = AudioMetadata('pcm', 16000, 1, 60, 's16le')
    audio = BoundedAudioInput(metadata, AudioContext(deadline=None), max_frames=20, max_bytes=100)
    events = []
    detector = TurnDetector(TurnDetectionConfig(2000, 300, None, end_on_silence=True),
                            TextRules(('.',), ('...',)), started_at_ms=0)
    turn = HalfDuplexTurn('input', detector, audio,
                          speech_activity=lambda frame: frame.payload == b'speech', emit=events.append)
    return turn, audio, metadata, events


@pytest.mark.parametrize('streaming', [False, True])
def test_silence_uses_end_input_once_with_or_without_transcript(streaming):
    async def run():
        turn, audio, metadata, events = bridge()
        turn.microphone(AudioFrame(b'speech'), metadata=metadata, at_ms=0)
        if streaming:
            turn.transcription(TranscriptEvent(50, TranscriptionResult('Streaming text.', True)))
        turn.microphone(AudioFrame(b'quiet'), metadata=metadata, at_ms=100)
        assert turn.tick(2099) == Decision.WAIT
        assert turn.tick(2100) == Decision.END
        assert turn.phase == TurnPhase.PROCESSING and len(events) == 1
        assert events[0].text == ('Streaming text.' if streaming else '')
        assert events[0].transcript_is_final is streaming
        assert not turn.end_input(2101)
        assert (await audio.read()).payload == b'speech'
        assert (await audio.read()).payload == b'quiet'
        assert await audio.read() is None
        await turn.aclose()
    asyncio.run(run())


def test_resumed_speech_restarts_the_continuous_two_second_silence():
    async def run():
        turn, audio, metadata, events = bridge()
        for at, value in [(0, b'speech'), (100, b'quiet'), (2099, b'speech'), (2300, b'quiet')]:
            assert turn.microphone(AudioFrame(value), metadata=metadata, at_ms=at)
        assert turn.tick(4299) == Decision.WAIT and not events
        assert turn.tick(4300) == Decision.END and len(events) == 1
        await turn.aclose()
    asyncio.run(run())


def test_cancellation_is_one_terminal_input_path():
    async def run():
        turn, audio, metadata, events = bridge()
        cancellations = []
        audio.context.on_cancel(lambda: cancellations.append(True))
        turn.microphone(AudioFrame(b'speech'), metadata=metadata, at_ms=0)
        turn.cancel()
        turn.cancel()
        await turn.aclose()
        assert cancellations == [True] and not events
        assert audio.buffered_bytes == 0 and not turn.end_input(10)
    asyncio.run(run())


def test_long_continuous_speech_has_no_new_wall_clock_cutoff():
    async def run():
        metadata = AudioMetadata('pcm', 16000, 1, 60, 's16le')
        policy = LocalSTTSettings()
        audio = BoundedAudioInput(metadata, AudioContext(deadline=None),
                                  max_frames=2000, max_bytes=policy.pcm_input_limit_bytes)
        events = []
        turn = HalfDuplexTurn('long', TurnDetector(
            TurnDetectionConfig(2000, 300, None, end_on_silence=True),
            TextRules(('.',), ('...',)), started_at_ms=0), audio,
            speech_activity=lambda frame: any(frame.payload), emit=events.append)
        for i in range(1400):
            assert turn.microphone(AudioFrame(b'\1\0' * 960), metadata=metadata, at_ms=i * 60)
        assert not events and not turn.detector.timed_out
        turn.microphone(AudioFrame(b'\0' * 1920), metadata=metadata, at_ms=84000)
        assert turn.tick(85999) == Decision.WAIT
        assert turn.tick(86000) == Decision.END and len(events) == 1
        await turn.aclose()
        assert audio.buffered_bytes == 0
    asyncio.run(run())


def test_ingress_and_stt_share_existing_pcm_safety_limit():
    assert LocalSTTSettings().pcm_input_limit_bytes == 3_840_000
    assert LocalSTTSettings(max_audio_bytes=2000).pcm_input_limit_bytes == 2000
    assert LocalSTTSettings(max_duration_seconds=.12).pcm_input_limit_bytes == 3840


def test_resource_overflow_does_not_start_stt_and_next_turn_has_fresh_buffer():
    from tests.test_orchestrator import setup
    from app.services.orchestrator import Control, SessionState
    async def run():
        orch, _, stt, *_ = setup()
        policy = LocalSTTSettings(max_duration_seconds=.12)
        orch.metadata = AudioMetadata('pcm', 16000, 1, 60, 's16le')
        orch.limits = replace(orch.limits, input_bytes=policy.pcm_input_limit_bytes, input_frames=2)
        orch.turn_config = TurnDetectionConfig(2000, 300, None, end_on_silence=True)
        orch.defer_stt_until_input_complete = True
        orch.vad = lambda frame: True
        task = orch.start_turn('overflow')
        old = orch.turn.audio
        for _ in range(2):
            assert orch.microphone('overflow', AudioFrame(b'\0' * 1920))
        assert not orch.microphone('overflow', AudioFrame(b'\0' * 1920))
        await task
        assert orch.state == SessionState.ERROR and not stt.frames
        assert old.buffered_bytes == old.buffered_frames == 0
        assert orch.recover_after_turn_error()
        task = orch.start_turn('fresh')
        assert orch.turn.audio is not old and orch.accepting_input
        assert not orch.microphone('overflow', AudioFrame(b'old'))
        await orch.control(Control.ABORT, key=orch.key, turn_id='fresh')
        await task
    asyncio.run(run())


def test_stt_rejects_over_policy_pcm_before_model_call(monkeypatch):
    from app.clients.local import stt as module
    monkeypatch.setattr(module, '_models', {})
    def forbidden_model(*args, **kwargs):
        raise AssertionError('Invalid input reached the recognizer')
    async def run():
        policy = LocalSTTSettings(max_duration_seconds=.12)
        metadata = AudioMetadata('pcm', 16000, 1, 60, 's16le')
        context = AudioContext(deadline=None)
        audio = BoundedAudioInput(metadata, context, max_frames=3, max_bytes=5760)
        for _ in range(3): audio.feed(AudioFrame(b'\0' * 1920), metadata=metadata)
        audio.finish()
        adapter = module.LocalSTTAdapter(policy, model_factory=forbidden_model)
        with pytest.raises(AudioError, match='audio_too_large'):
            async for _ in adapter.transcribe(audio, context): pass
        await audio.aclose()
    asyncio.run(run())
