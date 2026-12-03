"""ESP32 protocol simulator for /ws/dev-robot (local mode). NOT hardware evidence.

Sequential, one request at a time. Token is read from a file and never printed/logged.
Reuses: app.protocol.audio_framing, app.services.opus_codec.OpusCodec, scripts/robot_mock_client.py protocol.
Usage: python esp32_sim.py <scenario> [...]   scenarios: S1 S2 S3 AUTH RECON
"""
import asyncio, ctypes, json, re, sys, time, wave, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(r'f:\codecapstone\tichhopv5\AI_SERVER')
HERE = Path(__file__).parent
AUDIO = HERE / 'audio'; OUTA = HERE / 'audio_out'; OUTA.mkdir(exist_ok=True)
SERVER_LOG = ROOT / 'logs' / 'ai_server.log'
TOKEN_FILE = Path(r'C:\Users\thmze\AppData\Local\Temp\claude\9ed745e0ebea5474\769863ce-1d16-4ad3-a24a-be4630b2e17c\scratchpad\dev-robot.token')
URL = 'ws://127.0.0.1:8081/ws/dev-robot'
VERSION = 3
MIN_FREE_RAM_GB = 1.5
sys.path.insert(0, str(ROOT)); sys.stdout.reconfigure(encoding='utf-8')
from websockets.asyncio.client import connect
from app.models.audio import AudioFrame
from app.protocol.audio_framing import FramingConfig, encode_audio_frame, validate_audio_frame
from app.services.opus_codec import OpusCodec

TOKEN = TOKEN_FILE.read_text().strip()
_env = (ROOT / '.env.local').read_text(encoding='utf-8')
LLM_KEY = re.search(r'^LOCAL_LLM_API_KEY=(.*)$', _env, re.M).group(1).strip().strip('"\'')


class MS(ctypes.Structure):
    _fields_ = [('l', ctypes.c_ulong), ('ml', ctypes.c_ulong), ('tp', ctypes.c_ulonglong), ('ap', ctypes.c_ulonglong),
                ('tpf', ctypes.c_ulonglong), ('apf', ctypes.c_ulonglong), ('tv', ctypes.c_ulonglong), ('av', ctypes.c_ulonglong), ('x', ctypes.c_ulonglong)]


def free_ram_gb():
    m = MS(); m.l = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); return round(m.ap / 2**30, 2)


def slots():
    r = urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8001/slots', headers={'Authorization': 'Bearer ' + LLM_KEY}), timeout=5)
    d = json.loads(r.read())[0]
    return d['id_task'], d['is_processing']


def guard():
    ram = free_ram_gb()
    if ram < MIN_FREE_RAM_GB:
        raise SystemExit(f'ABORT: free RAM {ram} GB < {MIN_FREE_RAM_GB}')
    return ram


def read_wav(name):
    with wave.open(str(AUDIO / f'{name}.wav'), 'rb') as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        return w.readframes(w.getnframes())


def log_since(offset, t0):
    """Server log events after byte offset (UTC timestamps)."""
    ev = []
    with open(SERVER_LOG, 'rb') as f:
        f.seek(offset); data = f.read().decode('utf-8', 'replace')
    for line in data.splitlines():
        try: d = json.loads(line)
        except Exception: continue
        e = d.get('event', '')
        if e.startswith(('stt.', 'llm.', 'tts.', 'orchestrator.', 'voice.', 'robot.', 'playback.', 'opus.')):
            ts = datetime.fromisoformat(d['timestamp']).timestamp()
            ev.append({'ts': ts, 'event': e, **{k: d[k] for k in ('latency_ms', 'stage', 'reason', 'error_code', 'audio_bytes', 'state') if k in d}})
    return ev


_claims = []


async def rate_gate():
    """Server limits 12 listen.start / 60 s / principal; stay at <= 10."""
    while True:
        now = time.monotonic(); _claims[:] = [c for c in _claims if now - c < 61]
        if len(_claims) < 10: _claims.append(now); return
        await asyncio.sleep(1)


class Sim:
    def __init__(self, token=TOKEN, device='sim-esp32-001'):
        self.token = token; self.device = device; self.ws = None; self.codec = OpusCodec(16000, 60)
        self.frames = FramingConfig(VERSION, 4096 - 4)

    async def open(self):
        h = {'Authorization': 'Bearer ' + self.token, 'Protocol-Version': str(VERSION), 'Device-Id': self.device, 'Client-Id': 'sim-client-001'}
        t = time.time()
        self.ws = await connect(URL, additional_headers=h, compression=None, ping_interval=None, max_size=65536)
        await self.ws.send(json.dumps(dict(type='hello', version=VERSION, transport='websocket', features={'aiva_half_duplex_v1': True},
                                           audio_params=dict(format='opus', sample_rate=16000, channels=1, frame_duration=60))))
        hello = json.loads(await asyncio.wait_for(self.ws.recv(), 10))
        self.session = hello['session_id']; self.connect_ms = round((time.time() - t) * 1000)
        return hello

    async def close(self):
        if self.ws: await self.ws.close()
        self.codec.close()

    async def recv(self, timeout):
        m = await asyncio.wait_for(self.ws.recv(), timeout)
        return time.time(), m

    async def turn(self, label, wav_name, expected_text, timeout=120):
        ram0 = guard(); await rate_gate()
        task0, _ = slots(); off = SERVER_LOG.stat().st_size
        pcm = read_wav(wav_name); r = {'label': label, 'wav': wav_name, 'expected': expected_text, 'session': self.session,
                                       'ram_free_before_gb': ram0, 'slots_id_task_before': task0, 'msgs': []}
        ws = self.ws; sid = self.session
        await ws.send(json.dumps(dict(type='listen', state='start', mode='manual', session_id=sid)))
        r['t_listen_start'] = time.time()
        while True:
            t, m = await self.recv(15); j = json.loads(m); r['msgs'].append((t, j))
            if j.get('type') == 'status' and j.get('state') == 'listening': r['t_listening'] = t; turn_id = j['turn_id']; break
            if j.get('type') == 'error': r['status'] = 'ERROR_BEFORE_LISTEN'; return r
        # upload Opus 60 ms frames (burst; the ESP32 streams at real time = audio duration)
        r['t_upload_start'] = time.time(); n = 0
        for i in range(0, len(pcm), 1920):
            await ws.send(encode_audio_frame(AudioFrame(self.codec.encode(pcm[i:i + 1920]), 0), self.frames)); n += 1
        r['t_upload_end'] = time.time(); r['frames_sent'] = n; r['audio_seconds'] = len(pcm) / 32000
        await ws.send(json.dumps(dict(type='listen', state='stop', session_id=sid)))
        t_stop = r['t_stop'] = time.time()
        pb = None; chunks = 0; pcm_out = b''; deadline = time.time() + timeout; r['status'] = 'TIMEOUT'
        while time.time() < deadline:
            try: t, m = await self.recv(max(1, deadline - time.time()))
            except TimeoutError: break
            if isinstance(m, bytes):
                if 't_first_audio' not in r: r['t_first_audio'] = t
                pkt = validate_audio_frame(m, FramingConfig(VERSION, 1275)); pcm_out += self.codec.decode(pkt.payload); chunks += 1; r['t_last_audio'] = t; continue
            j = json.loads(m); r['msgs'].append((t, j)); ty, st = j.get('type'), j.get('state')
            if ty == 'status' and st == 'processing': r['t_processing'] = t
            elif ty == 'tts' and st == 'start':
                r['t_tts_start'] = t; pb = {k: j[k] for k in ('session_id', 'turn_id', 'playback_id')}
                # SIMULATED firmware readiness: not physical playback
                await ws.send(json.dumps(pb | dict(type='playback', state='ready', audio_chunks=0)))
            elif ty == 'tts' and st == 'stop':
                r['t_tts_stop'] = t; r['tts_stop_chunks'] = j.get('audio_chunks')
                await ws.send(json.dumps(pb | dict(type='playback', state='complete', audio_chunks=chunks)))
                r['t_complete_sent'] = time.time(); r['status'] = 'OK' if j.get('audio_chunks') == chunks else 'CHUNK_MISMATCH'; break
            elif ty == 'error': r['status'] = 'ERROR:' + str(j.get('code')); break
            elif ty == 'status' and st == 'listening' and 'reason' in j:
                r['status'] = 'TURN_FAILED:' + j['reason']; break
        r['audio_chunks_rx'] = chunks; r['reply_audio_seconds'] = round(len(pcm_out) / 32000, 2)
        if pcm_out:
            with wave.open(str(OUTA / f'{label}.wav'), 'wb') as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm_out)
        # status 'listening' after complete may arrive late; drain briefly then read server log
        await asyncio.sleep(1.5)
        try:
            while True:
                t, m = await self.recv(0.2)
                if not isinstance(m, bytes): r['msgs'].append((t, json.loads(m)))
        except Exception: pass
        r['slots_id_task_after'], _ = slots(); r['gemma_calls_delta_id_task'] = r['slots_id_task_after'] - task0
        r['ram_free_after_gb'] = free_ram_gb()
        ev = log_since(off, t_stop); r['server_events'] = ev
        sev = lambda name: [e for e in ev if e['event'] == name]
        r['stt_ms'] = next((e['latency_ms'] for e in sev('stt.success')), None)
        r['t_stt_end'] = next((e['ts'] for e in sev('stt.success')), None)
        r['llm_first_token_ms'] = next((e['latency_ms'] for e in sev('llm.first_token')), None)
        r['llm_first_token_events'] = len(sev('llm.first_token'))
        r['tts_first_audio_ms'] = next((e['latency_ms'] for e in sev('tts.first_audio')), None)
        r['t_server_tts_first'] = next((e['ts'] for e in sev('tts.first_audio')), None)
        r['server_total_ms'] = next((e['latency_ms'] for e in sev('orchestrator.latency') if e.get('stage') == 'total_ms'), None)
        r['analyzer_calls'] = len(sev('voice.gemma_stream')); r['analyzer_ms'] = [round(e['latency_ms']) for e in sev('voice.gemma_stream')]
        r['server_errors'] = [e for e in ev if e['event'] in ('orchestrator.error', 'llm.runner_error', 'tts.pipeline_error')]
        return r

    async def idle_check_gap(self):
        await asyncio.sleep(1)


def derive(r):
    g = lambda a, b: round((r[b] - r[a]) * 1000) if a in r and b in r else None
    d = {'upload_ms(burst)': g('t_upload_start', 't_upload_end'), 'stop_to_processing_ms': g('t_stop', 't_processing'),
         'stop_to_tts_start_ms': g('t_stop', 't_tts_start'), 'stop_to_first_audio_ms': g('t_stop', 't_first_audio'),
         'stop_to_tts_stop_ms': g('t_stop', 't_tts_stop'), 'listen_to_listening_ms': g('t_listen_start', 't_listening')}
    if r.get('t_stt_end'): d['stop_to_stt_end_ms(log)'] = round((r['t_stt_end'] - r['t_stop']) * 1000)
    if r.get('t_stt_end') and 't_tts_start' in r: d['stt_end_to_tts_start_ms'] = round((r['t_tts_start'] - r['t_stt_end']) * 1000)
    return d


def dump(name, turns):
    out = []
    for r in turns:
        r = dict(r); r['derived'] = derive(r)
        r['msgs'] = [(round(t, 3), j) for t, j in r['msgs']]
        out.append(r)
    (HERE / f'results-{name}.json').write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    for r in out:
        print(f"[{r['label']}] status={r['status']} analyzer={r['analyzer_calls']}{r['analyzer_ms']} llm_ft_events={r['llm_first_token_events']} "
              f"stt={r['stt_ms'] and round(r['stt_ms'])} llm_ft={r['llm_first_token_ms'] and round(r['llm_first_token_ms'])} "
              f"ram={r['ram_free_before_gb']}->{r['ram_free_after_gb']} reply_s={r['reply_audio_seconds']} {r['derived']}")


async def run_session(name, items):
    sim = Sim(); hello = await sim.open(); print(name, 'session', sim.session, 'connect_ms', sim.connect_ms, 'features', hello.get('features'))
    turns = []
    try:
        for label, wav, text in items:
            r = await sim.turn(label, wav, text); turns.append(r)
            if r['status'] not in ('OK',): print('turn not OK', label, r['status'])
            await asyncio.sleep(1)
    finally:
        await sim.close()
    dump(name, turns); return turns


SCEN = {
    'R1': [('R_A2a', 'A2a', 'Tạo lịch họp nhóm lúc 3 giờ chiều ngày mai'), ('R_A2b', 'A2b', 'Thôi hủy'),
           ('R_A2a_2', 'A2a', 'Tạo lịch họp nhóm lúc 3 giờ chiều ngày mai'), ('R_D1', 'D1', 'không'),
           ('R_A2a_3', 'A2a', 'Tạo lịch họp nhóm lúc 3 giờ chiều ngày mai'), ('R_D2', 'D2', 'đồng ý')],
    'R2': [('R_B1', 'B1', 'Nhắc mình uống thuốc lúc tám giờ tối'), ('R_B3', 'B3', 'Chiều mai mình rảnh không, có gì vướng không nhỉ')],
    'R3': [('R_Q1', 'Q1', 'Tôi thích uống gì'), ('R_Q2', 'Q2', 'Mình hay dậy sớm tập thể dục, nhớ giúp mình điều đó nhé'),
           ('R_Q3', 'Q3', 'Việc nộp báo cáo cuối tháng dời sang thứ sáu nhé')],
    'S1': [('A', 'A', 'Hôm nay tôi có lịch gì'), ('A2a', 'A2a', 'Tạo lịch họp nhóm lúc ba giờ chiều ngày mai'), ('A2b', 'A2b', 'hủy'),
           ('B1', 'B1', 'Nhắc mình uống thuốc lúc tám giờ tối'), ('B2', 'B2', 'Việc nộp báo cáo cuối tháng dời sang thứ sáu nhé'),
           ('B3', 'B3', 'Chiều mai mình rảnh không, có gì vướng không nhỉ'), ('C1', 'C1', 'Xin chào, bạn khỏe không'), ('C2', 'C2', 'Giải thích ngắn về quang hợp')],
    'S2': [('MT1', 'C2', 'Quang hợp là gì'), ('MT2', 'F1', 'Chất nào hấp thụ ánh sáng trong quá trình đó'), ('MT3', 'M3', 'Cảm ơn bạn')],
    'S3': [('NM1', 'M1', 'Tên tôi là Minh'), ('NM2', 'M2', 'Tôi vừa nói tên tôi là gì')],
}


async def auth_test():
    import websockets
    res = {}
    before = SERVER_LOG.stat().st_size
    h = {'Authorization': 'Bearer ' + 'x' * 40, 'Protocol-Version': str(VERSION), 'Device-Id': 'sim-bad', 'Client-Id': 'sim-bad'}
    audio_msgs = 0
    try:
        async with connect(URL, additional_headers=h, compression=None, ping_interval=None) as ws:
            res['handshake'] = 'accepted'
            try:
                await ws.send(json.dumps(dict(type='hello', version=VERSION, transport='websocket', features={'aiva_half_duplex_v1': True},
                                              audio_params=dict(format='opus', sample_rate=16000, channels=1, frame_duration=60))))
                while True:
                    m = await asyncio.wait_for(ws.recv(), 5); audio_msgs += isinstance(m, bytes)
            except Exception as e:
                res['after_accept'] = type(e).__name__ + ' code=' + str(getattr(getattr(e, 'rcvd', None), 'code', None))
    except Exception as e:
        res['handshake'] = type(e).__name__ + ' ' + str(getattr(getattr(e, 'response', None), 'status_code', ''))
    res['binary_audio_frames_received'] = audio_msgs
    res['server_events'] = [e['event'] for e in log_since(before, 0)][:10]
    h2 = dict(h); del h2['Authorization']
    try:
        async with connect(URL, additional_headers=h2, compression=None, ping_interval=None) as ws:
            res['no_auth_handshake'] = 'accepted'
            try: await asyncio.wait_for(ws.recv(), 5)
            except Exception as e: res['no_auth_after'] = type(e).__name__ + ' code=' + str(getattr(getattr(e, 'rcvd', None), 'code', None))
    except Exception as e:
        res['no_auth_handshake'] = type(e).__name__ + ' ' + str(getattr(getattr(e, 'response', None), 'status_code', ''))
    print(json.dumps(res, ensure_ascii=False)); (HERE / 'results-AUTH.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')


async def recon_test():
    turns = []; ids = []
    for i in (1, 2):
        sim = Sim(); await sim.open(); ids.append(sim.session)
        turns.append(await sim.turn(f'RC{i}', 'C1', 'Xin chào, bạn khỏe không'))
        await sim.close(); await asyncio.sleep(2)  # abrupt-ish close then reopen
    print('session ids differ:', ids[0] != ids[1], ids)
    dump('RECON', turns)


async def main(names):
    print('free RAM GB at start:', free_ram_gb(), 'id_task', slots())
    for n in names:
        if n == 'AUTH': await auth_test()
        elif n == 'RECON': await recon_test()
        else: await run_session(n, SCEN[n])
        await asyncio.sleep(2)
    print('free RAM GB at end:', free_ram_gb(), 'id_task', slots())

if __name__ == '__main__':
    asyncio.run(main(sys.argv[1:]))
