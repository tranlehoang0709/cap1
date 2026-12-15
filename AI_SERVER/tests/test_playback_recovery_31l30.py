import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.models.audio import AudioError
from app.models.llm import ConversationKey
from app.models.tts import PlaybackScope
from app.services.audio_context import AudioContext
from app.services.robot_transport import RobotAudioOutput


def output_fixture(count=100):
    out = RobotAudioOutput(SimpleNamespace(send_json=AsyncMock(), send_bytes=AsyncMock()), 's', 1)
    out.scope = PlaybackScope(ConversationKey('owner', 'device', 'session'), 't', 'g')
    out.count, out.finished = count, True
    out.progress_enabled = True
    out._playback_context = AudioContext(deadline=None)
    binding = dict(session_id='s', turn_id='t', playback_id='g')
    return out, binding


def test_queue_progress_is_not_completion_and_duplicate_does_not_extend_wait():
    out, b = output_fixture()
    assert out.acknowledge({**b, 'state': 'progress', 'audio_chunks': 100, 'played_chunks': 70})
    assert out.played_chunks == 70 and not out.complete.is_set()
    assert not out.acknowledge({**b, 'state': 'progress', 'audio_chunks': 100, 'played_chunks': 70})
    with pytest.raises(ValueError):
        out.acknowledge({**b, 'state': 'progress', 'audio_chunks': 100, 'played_chunks': 101})
    assert not out.acknowledge({**b, 'turn_id': 'old', 'state': 'complete', 'audio_chunks': 100})


def test_missing_frames_cancels_playback_instead_of_closing_valid_transport():
    out, b = output_fixture()
    assert out.acknowledge({**b, 'state': 'complete', 'audio_chunks': 99})
    assert out.aborted and not out.complete.is_set()
    with pytest.raises(AudioError):
        out._playback_context.check()


def test_progress_wait_uses_remaining_audio_and_parent_deadline(monkeypatch):
    async def run():
        out, b = output_fixture(50)
        import app.services.robot_transport as transport
        monkeypatch.setattr(transport, '_PLAYBACK_ACK_GRACE_SECONDS', .03)
        context = AudioContext(deadline=asyncio.get_running_loop().time() + 1)
        task = asyncio.create_task(out.wait_playback_complete(out.scope, context))
        await asyncio.sleep(.06)  # Beyond old fixed grace; queued media remains.
        assert not task.done()
        out.acknowledge({**b, 'state': 'progress', 'audio_chunks': 50, 'played_chunks': 49})
        await asyncio.sleep(.01)
        out.acknowledge({**b, 'state': 'complete', 'audio_chunks': 50})
        evidence = await task
        assert evidence.completed
        out, _ = output_fixture(1000)
        with pytest.raises(AudioError):
            await out.wait_playback_complete(out.scope, AudioContext(deadline=asyncio.get_running_loop().time() + .01))
    asyncio.run(run())
