import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.models.audio import AudioError
from app.models.tts import PlaybackScope
from app.services.audio_context import AudioContext
from app.services.orchestrator import SessionState
from app.services.robot_transport import RobotAudioOutput, OPUS_FORMAT
from tests.test_lan_bootstrap import configured, secure_client, hello, PROOF


@pytest.mark.parametrize('failure', ['failed', 'timeout', 'missing'])
def test_failed_playback_then_new_turn_uses_same_authenticated_socket(configured, monkeypatch, failure):
    app, backend = configured
    from app.api import lan_robot
    monkeypatch.setattr('app.services.robot_transport._PLAYBACK_ACK_GRACE_SECONDS', .05)
    def factory(state, ws, session, sid, version):
        output = RobotAudioOutput(ws, sid, version)
        class Orchestrator:
            def __init__(self):
                self.key = session.key
                self.state = SessionState.LISTENING
                self.turn = self.task = None
            def _ref(self): return self.turn.turn_id if self.turn else None
            def start_turn(self, tid):
                self.turn = SimpleNamespace(turn_id=tid)
                self.state = SessionState.SPEAKING
                async def produce():
                    context = AudioContext(deadline=None)
                    scope = PlaybackScope(self.key, tid, tid + '-playback')
                    try:
                        await output.start(scope, OPUS_FORMAT, context)
                        await output.write(SimpleNamespace(scope=scope,
                            chunk=SimpleNamespace(payload=b'fixture-opus')), context)
                        await output.finish(scope, context)
                        await output.wait_playback_complete(scope, context)
                        self.state = SessionState.LISTENING
                    except (AudioError, ValueError):
                        self.state = SessionState.ERROR
                        await output.abort(scope)
                self.task = asyncio.create_task(produce())
            def recover_after_turn_error(self):
                if self.state != SessionState.ERROR: return False
                self.state = SessionState.LISTENING
                self.turn = None
                return True
            async def control(self, *args, **kwargs): self.state = SessionState.CLOSED
        orch = Orchestrator()
        session.bind(orch)
        backend.llm = SimpleNamespace(prepare=AsyncMock())
        return orch, SimpleNamespace(close=Mock()), backend.llm, output
    monkeypatch.setattr(lan_robot, 'create_live_robot', factory)
    with secure_client(app) as client:
        with client.websocket_connect('wss://testserver/ws/robot', headers=PROOF) as ws:
            sid = hello(ws)
            for failed in (True, False):
                ws.send_json({'type':'listen','state':'start','mode':'manual','session_id':sid})
                listening = ws.receive_json()
                assert listening['state'] == 'listening'
                start = ws.receive_json()
                assert start['state'] == 'start'
                binding = {k:start[k] for k in ('session_id','turn_id','playback_id')}
                ws.send_json({**binding,'type':'playback','state':'ready','audio_chunks':0})
                assert ws.receive().get('bytes') is not None
                stop = ws.receive_json()
                assert stop['state'] == 'stop' and stop['audio_chunks'] == 1
                if not failed or failure != 'timeout':
                    ws.send_json({**binding,'type':'playback',
                        'state':'failed' if failed and failure == 'failed' else 'complete',
                        'audio_chunks':0 if failed and failure == 'missing' else 1})
                while True:
                    message = ws.receive_json()
                    if message.get('type') == 'status': break
                    assert message['type'] == 'tts' and message['state'] == 'abort'
                assert message['state'] == ('cancelled' if failed else 'complete')
                assert message['session_id'] == sid
                if failed:
                    # Retired proof cannot complete or poison the next turn.
                    ws.send_json({**binding,'type':'playback','state':'complete','audio_chunks':1})
            ws.send_json({'type':'heartbeat','session_id':sid})
            assert ws.receive_json()['accepted'] is True


@pytest.mark.parametrize('phase', ['before_ready', 'streaming', 'await_complete'])
def test_failed_ack_cancels_only_bound_playback_without_completion_proof(phase):
    async def run():
        output = RobotAudioOutput(SimpleNamespace(send_json=AsyncMock(), send_bytes=AsyncMock()), 's', 1)
        scope = SimpleNamespace(turn_id='t', generation='g')
        context = AudioContext(deadline=None)
        task = asyncio.create_task(output.start(scope, OPUS_FORMAT, context))
        await asyncio.sleep(0)
        binding = {'session_id':'s','turn_id':'t','playback_id':'g'}
        if phase != 'before_ready':
            output.acknowledge({**binding,'state':'ready','audio_chunks':0})
            await task
            if phase == 'await_complete':
                await output.write(SimpleNamespace(scope=scope,chunk=SimpleNamespace(payload=b'packet')),context)
                await output.finish(scope,context)
        assert output.acknowledge({**binding,'state':'failed','audio_chunks':output.count}) is True
        with pytest.raises(AudioError): context.check()
        assert not output.complete.is_set()
        with pytest.raises(AudioError):
            await output.write(SimpleNamespace(scope=scope,chunk=SimpleNamespace(payload=b'late')),context)
        assert output.acknowledge({**binding,'state':'failed','audio_chunks':output.count}) is False
        if phase == 'before_ready':
            with pytest.raises(AudioError): await task
    asyncio.run(run())


@pytest.mark.parametrize('field,value', [('session_id','other'),('turn_id','other'),('playback_id','other')])
def test_failed_ack_with_wrong_binding_cannot_cancel_current_turn(field,value):
    async def run():
        output=RobotAudioOutput(SimpleNamespace(send_json=AsyncMock()),'s',1)
        scope=SimpleNamespace(turn_id='t',generation='g');context=AudioContext(deadline=None)
        start=asyncio.create_task(output.start(scope,OPUS_FORMAT,context))
        await asyncio.sleep(0)
        event={'session_id':'s','turn_id':'t','playback_id':'g','state':'failed','audio_chunks':0}
        event[field]=value
        assert output.acknowledge(event) is False
        context.check()
        assert not output.aborted and not output.complete.is_set()
        context.cancel()
        with pytest.raises(AudioError): await start
    asyncio.run(run())


@pytest.mark.parametrize('chunks',[-1,True,'0',100])
def test_malformed_failed_ack_still_raises_protocol_error(chunks):
    async def run():
        output=RobotAudioOutput(SimpleNamespace(send_json=AsyncMock()),'s',1)
        scope=SimpleNamespace(turn_id='t',generation='g');context=AudioContext(deadline=None)
        start=asyncio.create_task(output.start(scope,OPUS_FORMAT,context))
        await asyncio.sleep(0)
        with pytest.raises(ValueError):
            output.acknowledge({'session_id':'s','turn_id':'t','playback_id':'g',
                                'state':'failed','audio_chunks':chunks})
        context.check()
        context.cancel()
        with pytest.raises(AudioError): await start
    asyncio.run(run())


def test_stt_uses_existing_alignment_hallucination_guard():
    from app.clients.local.stt import LocalSTTAdapter
    from app.core.local_stt_config import LocalSTTSettings
    class Model:
        def transcribe(self, samples, **kwargs):
            assert kwargs['word_timestamps'] is True
            assert kwargs['hallucination_silence_threshold'] == kwargs['vad_parameters']['min_silence_duration_ms']/1000
            assert kwargs['condition_on_previous_text'] is False
            return iter([SimpleNamespace(text='verified speech')]), None
    adapter = LocalSTTAdapter(LocalSTTSettings(_env_file=None))
    adapter._load_sync = lambda: Model()
    assert adapter._transcribe_sync(b'\0\0'*1600) == 'verified speech'


@pytest.mark.parametrize('failure', ['failed', 'abort'])
def test_real_orchestrator_releases_failed_playback_then_completes_next_turn(failure):
    from tests.test_orchestrator import setup, end_input
    from app.models.tts import TTSConfig
    class Socket:
        def __init__(self):
            self.controls=asyncio.Queue()
            self.first_frame=asyncio.Event()
        async def send_json(self,value): await self.controls.put(value)
        async def send_bytes(self,value):
            self.first_frame.set()
            await asyncio.sleep(.01)
    async def run():
        socket=Socket();output=RobotAudioOutput(socket,'s',1)
        items=setup(output=output,seconds=5)
        orch,clock,*_=items
        orch.tts_config=TTSConfig('mock-model','mock-voice','vi',OPUS_FORMAT)
        for index,failed in enumerate((True,False)):
            clock.value=0  # Independent injected turn-relative detector clock.
            items[2].partial.clear()
            task=orch.start_turn('turn-'+str(index))
            await end_input(items)
            while (start:=await socket.controls.get())['state']!='start':pass
            binding={k:start[k] for k in ('session_id','turn_id','playback_id')}
            output.acknowledge({**binding,'state':'ready','audio_chunks':0})
            if failed and failure == 'abort':
                from app.services.orchestrator import Control
                await socket.first_frame.wait()
                assert await orch.control(Control.ABORT,key=orch.key,turn_id=binding['turn_id'])
            else:
                while (stop:=await socket.controls.get())['state']!='stop':pass
                output.acknowledge({**binding,'state':'failed' if failed else 'complete',
                                    'audio_chunks':stop['audio_chunks']})
            result=await asyncio.wait_for(task,2)
            assert not orch.playback._busy and orch.playback.queue.bytes==0
            if failed:
                assert not result.receipt
                if failure == 'abort':
                    assert result.state==SessionState.LISTENING  # Explicit user abort is already recovered.
                else:
                    assert result.state==SessionState.ERROR
                    assert orch.recover_after_turn_error()
            else:
                assert result.state==SessionState.LISTENING and result.receipt
    asyncio.run(asyncio.wait_for(run(), 5))
