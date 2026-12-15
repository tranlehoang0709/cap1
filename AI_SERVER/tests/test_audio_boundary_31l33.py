"""Endpoint/telemetry regression tests; not physical microphone acceptance."""
import asyncio
from array import array
from types import SimpleNamespace
from unittest.mock import AsyncMock
from app.services.audio_context import AudioContext
from app.services.audio_input import BoundedAudioInput
from app.services.turn_input import HalfDuplexTurn, TurnPhase
from app.services.turn_detection import TurnDetector, TurnDetectionConfig, TextRules
from app.services.robot_transport import RobotAudioOutput, PCM_FORMAT
from app.models.audio import AudioFrame


def test_explicit_lan_stop_keeps_audio_tail_after_server_rms_silence():
    async def run():
        context=AudioContext(deadline=None)
        audio=BoundedAudioInput(PCM_FORMAT.metadata,context,max_frames=8,max_bytes=8*1920)
        detector=TurnDetector(TurnDetectionConfig(2000,300,None,end_on_silence=False),
            TextRules(('.',),('...',)),started_at_ms=0)
        bridge=HalfDuplexTurn('turn',detector,audio,speech_activity=lambda f:any(f.payload),emit=lambda _:None)
        head=AudioFrame(b'\1\0'*960);silence=AudioFrame(b'\0'*1920);tail=AudioFrame(b'\2\0'*960)
        assert bridge.microphone(head,metadata=PCM_FORMAT.metadata,at_ms=0)
        assert bridge.microphone(silence,metadata=PCM_FORMAT.metadata,at_ms=100)
        bridge.tick(2101)
        assert bridge.phase==TurnPhase.LISTENING
        assert bridge.microphone(tail,metadata=PCM_FORMAT.metadata,at_ms=2200)
        assert bridge.end_input(2500)
        assert [await audio.read(),await audio.read(),await audio.read()]==[head,silence,tail]
        assert await audio.read() is None
        await bridge.aclose()
    asyncio.run(run())


def test_p95_exposes_long_gaps_that_a_mean_can_hide():
    out=RobotAudioOutput(SimpleNamespace(send_json=AsyncMock()),'s',1)
    out._frame_gaps=array('f',[60]*90+[180]*10)
    out._frame_gap_count=100;out._frame_gap_sum=7200;out._frame_gap_min=60;out._frame_gap_max=180
    timing=out._frame_timing()
    assert timing['mean_gap_ms']==72 and timing['p95_gap_ms']==180
    assert timing['max_gap_ms']==180 and len(timing['gaps_ms'])==100
