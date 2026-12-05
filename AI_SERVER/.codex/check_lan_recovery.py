"""Offline route acceptance checks using real orchestrator and mock media only."""
import asyncio
import ast
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as NS
from unittest.mock import patch

from app.api import lan_robot as lan
from app.models.tts import TTSError, TTSErrorCode, PlaybackScope
from app.services.mock_tts import MockAudioOutput
from app.services.orchestrator import Control, SessionState
from app.services.robot_transport import RobotAudioOutput

fixtures = runpy.run_path('tests/test_orchestrator.py')


class Output(MockAudioOutput):
    timeout = False

    @property
    def complete(self):
        return self._confirmed

    def acknowledge(self, event):
        if (self.aborted or not self.scope or event.get('turn_id') != self.scope.turn_id
                or event.get('playback_id') != self.scope.generation):
            return False
        self.confirm_complete(self.scope)
        return True

    async def wait_playback_complete(self, scope, context):
        if self.timeout:
            raise TTSError(TTSErrorCode.TIMEOUT)
        return await super().wait_playback_complete(scope, context)


async def scenario(name, cycles, fail_first=False, cancel_first=False):
    output = Output()
    items = fixtures['setup'](output=output, seconds=10, input_bytes=100)
    orch = items[0]
    orch.defer_stt_until_input_complete = True
    handled = []
    async def direct(text, context):
        handled.append(orch.turn.turn_id)
        return 'Phản hồi từ handler.'
    orch.transcript_handler = direct
    config = NS(provider=NS(code='LOCAL'), model=NS(modelCode='mock'),
                credentialReference=None, credentialScope=None, credentialSource=None)
    class Session:
        key = orch.key
        async def resolve(self, *args, **kwargs): self.config = config
        def start_turn(self, turn_id): orch.start_turn(turn_id)
        def microphone(self, turn_id, audio): orch.microphone(turn_id, audio)
        async def invalidate(self): pass
    session = Session()
    class WS:
        scope = {'scheme': 'ws'}
        client = NS(host='127.0.0.1')
        headers = NS(getlist=lambda key: ['1'] if key == 'protocol-version' else [])
        app = NS(state=NS(runtime='local', backend_settings=NS(mode='integrated', timeout_seconds=1),
            backend_client=object(), robot_slots=asyncio.Semaphore(1),
            gateway_routing=NS(target_for=lambda uid: ('local', 'mock'))))
        def __init__(self):
            self.sent, self.actions, self.turns, self.buffers, self.old_ack = [], [], [], [], None
            self.actions.append('hello')
            for i in range(cycles):
                self.actions.extend(['start', 'check_fresh'])
                if i:
                    self.actions.extend(['old_stop', 'old_ack', 'check_open'])
                self.actions.append('audio')
                if i == 0 and cancel_first:
                    self.actions.extend(['abort', 'old_stop', 'old_ack'])
                else:
                    self.actions.extend(['stop', 'finish_timeout' if i == 0 and fail_first else 'finish_ack'])
                    self.actions.extend(['old_stop', 'old_ack'])
                if i == 0 and fail_first:
                    self.actions.append('orphan_audio')
            self.actions.append('disconnect')
        async def accept(self): pass
        async def close(self, code): raise AssertionError(('unexpected close', code))
        async def send_json(self, event): self.sent.append(event)
        async def receive(self):
            while True:
                action = self.actions.pop(0)
                event = {'session_id': self.sid}
                if action == 'hello':
                    event = {'type': 'hello', 'transport': 'websocket', 'version': 1,
                        'audio_params': lan.AUDIO_PARAMS,
                        'features': {'aiva_half_duplex_v1': True, 'aiva_lan_v1': True}}
                elif action == 'start':
                    event.update(type='listen', state='start', mode='manual')
                elif action == 'check_fresh':
                    assert orch.accepting_input
                    self.turns.append(orch.turn.turn_id)
                    self.buffers.append(orch.turn.audio)
                    assert orch.turn.audio.buffered_frames == 0
                    output.finished.clear()  # Await this turn's mock playback, not the previous event.
                    continue
                elif action == 'check_open':
                    assert orch.accepting_input and orch.turn.audio.buffered_frames == 0
                    continue
                elif action in ('audio', 'orphan_audio'):
                    return {'type': 'websocket.receive', 'bytes': b'speech'}
                elif action == 'stop':
                    event.update(type='listen', state='stop')
                elif action == 'old_stop':
                    event.update(type='listen', state='stop')
                    if orch.accepting_input:
                        event['turn_id'] = self.turns[0]
                elif action == 'old_ack':
                    event.update(self.old_ack or {'type': 'playback', 'state': 'complete',
                        'turn_id': self.turns[0], 'playback_id': 'old', 'audio_chunks': 1})
                elif action == 'abort':
                    event.update(type='abort', turn_id=orch.turn.turn_id)
                elif action.startswith('finish_'):
                    output.timeout = action == 'finish_timeout'
                    await asyncio.wait_for(output.finished.wait(), 2)
                    self.old_ack = dict(event, type='playback', state='complete',
                        turn_id=output.scope.turn_id, playback_id=output.scope.generation,
                        audio_chunks=len(output.delivered))
                    if output.timeout:
                        await asyncio.wait_for(orch.task, 2)
                        assert orch.state == SessionState.ERROR
                        event.update(type='listen', state='stop')
                        output.timeout = False
                    else:
                        event.update(self.old_ack)
                elif action == 'disconnect':
                    return {'type': 'websocket.disconnect', 'code': 1000}
                else: raise AssertionError(action)
                return {'type': 'websocket.receive', 'text': json.dumps(event)}
    ws = WS()
    ws.sid = 'not-yet-admitted'
    async def authorize(*args): return session
    class Codec:
        closed = False
        def decode(self, data): return data
        def close(self): self.closed = True
    codec = Codec()
    def factory(state, websocket, owner, sid, version):
        ws.sid = sid
        return orch, codec, items[3], output
    logs = []
    try:
        with (patch.object(lan, 'authorize_device', authorize), patch.object(lan, 'device_proof', lambda h: NS(deviceUid='isolated')),
              patch.object(lan, 'create_local_robot', factory), patch.object(lan, 'log_event', lambda *a, **kw: logs.append((a[2], kw)))):
            await asyncio.wait_for(lan.robot(ws), 5)
        assert codec.closed and ws.app.state.robot_slots._value == 1
        listening = [r for r in ws.sent if r.get('type') == 'status' and r.get('state') == 'listening']
        assert [r['turn_id'] for r in listening] == ws.turns
        assert len(set(ws.turns)) == cycles and len({id(b) for b in ws.buffers}) == cycles
        stops = [kw for event, kw in logs if event == 'robot.ws.listen_stop']
        assert all(r['audio_frames'] == 1 for r in stops), stops
        assert len(stops) == cycles - int(cancel_first)
        terminals = [r for r in ws.sent if r.get('type') == 'status' and r.get('state') in ('complete', 'cancelled')]
        assert len(terminals) == cycles
        assert terminals[0]['state'] == ('cancelled' if fail_first or cancel_first else 'complete')
        assert len(handled) == cycles - int(cancel_first) and len(set(handled)) == len(handled)
        print(name + ': PASS; fresh turns/buffers, per-turn frames=1, terminals=' + str([r['state'] for r in terminals]))
    finally:
        if orch.task and not orch.task.done():
            await orch.control(Control.REVOKE, key=orch.key, turn_id=orch.turn.turn_id)


async def main():
    await scenario('success + next wake + late controls', 2)
    await scenario('timeout + next wake + late controls + orphan audio', 2, fail_first=True)
    await scenario('cancellation + next wake', 2, cancel_first=True)
    await scenario('five consecutive turns', 5)
    actual = RobotAudioOutput(NS(), 'isolated-session', 1)
    actual.scope = PlaybackScope(items_key := fixtures['setup']()[0].key, 'new-turn', 'new-generation')
    actual.finished, actual.count = True, 2
    stale = {'type': 'playback', 'session_id': 'isolated-session', 'state': 'complete',
             'turn_id': 'old-turn', 'playback_id': 'old-generation', 'audio_chunks': 2}
    assert actual.acknowledge(stale) is False and not actual.complete.is_set()
    stale.update(turn_id='new-turn')
    assert actual.acknowledge(stale) is False and not actual.complete.is_set()
    stale.update(playback_id='new-generation')
    assert actual.acknowledge(stale) is True and actual.complete.is_set()
    print('real RobotAudioOutput: stale turn/generation rejected; matching ACK accepted: PASS')
    ast.parse(Path('app/api/lan_robot.py').read_text(encoding='utf-8'))
    print('AST PASS; all providers/auth/media are offline mocks; no HTTP/database/model calls')


asyncio.run(main())
