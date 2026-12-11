import json
from pathlib import Path
from datetime import datetime,timedelta,timezone
OUT=Path(__file__).parent;ROOT=OUT.parents[2]
capture=Path.home()/'AppData/Local/AIVA-IoT/native-dev/business-capture/official-live/turn.jsonl'
def read(path):
    result=[]
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        try:result.append(json.loads(line))
        except ValueError:pass
    return result
logs=read(ROOT/'AI_SERVER/logs/ai_server.log')
session='2e5837bf9eb53337';rows=[r for r in read(capture) if r.get('session_ref')==session]
turns=[]
for st in (r for r in rows if r.get('stage')=='CP02.stt_final'):
    turn=st['turn_ref'];trace=[r for r in rows if r.get('turn_ref')==turn]
    events=[r for r in logs if r.get('turn_ref')==turn]
    turns.append({'local_time':datetime.fromisoformat(st['timestamp']).astimezone(timezone(timedelta(hours=7))).isoformat(),
        'turn':turn,'stt':st['text'],'trace':trace,
        'latency':[r for r in events if r.get('event') in ('orchestrator.latency','voice.first_audio_sent','voice.playback_completed')],
        'reply':' '.join(r.get('text','') for r in trace if r.get('stage')=='CP04.pre_tts_response'),
        'calls':[r for r in trace if r.get('stage')=='native.call'],
        'ack':[r for r in trace if r.get('stage')=='playback.ack_wait_end']})
disconnects=[r for r in logs if r.get('session_ref')==session and r.get('event') in ('robot.ws.peer_disconnected','robot.turn.internal_failed','robot.turn.protocol_failed')]
heartbeats=[r for r in logs if r.get('session_ref')==session and r.get('event')=='robot.heartbeat.result']
report={'checked_utc':datetime.now(timezone.utc).isoformat(),'session':session,'turns':turns,'disconnects':disconnects,'heartbeat':heartbeats[-1] if heartbeats else None}
(OUT/'session.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# Latest physical Xiaozhi session review','',f'Session `{session}`; snapshot {report["checked_utc"]}. Read-only; no source/runtime/business mutations.','',
'| Local time UTC+7 | Turn | Verbatim STT | Actual tool/path | Pre-TTS response | Playback complete |','|---|---|---|---|---|---|']
for t in turns:
    lines.append('| '+' | '.join([t['local_time'][11:19],t['turn'],t['stt'].replace('|','/'),', '.join(c['tool'] for c in t['calls']) or 'Direct / handler (see trace)',t['reply'].replace('|','/'),str(all(a.get('received') for a in t['ack'])) if t['ack'] else 'PENDING'])+' |')
lines+=['','SQL/receipt evidence: `readback.json`. Business execution is assessed separately from playback ACK.','',
'Verified: event 684 CREATE then UPDATE on same ID; event 685 weekly CREATE, both committed receipts; reminder 1828 and 1829–1833 use 10-minute lead. Three 30-minute change requests failed; no 30-minute reminder was stored.',
'','Memory/Planning failures reach native calls but return clarification/validation fallback. Exact validation error is not recorded in this capture; do not attribute a specific exception without further evidence.',
'','No session disconnect/internal/protocol error found in the inspected session: '+str(not disconnects)+'.']
(OUT/'report.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps({'turns':len(turns),'complete_acks':sum(bool(t['ack']) and all(a.get('received') for a in t['ack']) for t in turns),'disconnects':len(disconnects),'latest':[{'text':t['stt'],'reply':t['reply']} for t in turns[-4:]]},ensure_ascii=False))
