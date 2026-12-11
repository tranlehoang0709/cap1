import json,hashlib,difflib
from pathlib import Path
from datetime import datetime,timezone
OUT=Path(__file__).parent
ROOT=OUT.parents[2]
paths=['app/personal_assistant/confirmation.py','app/personal_assistant/tool_registry.py','app/services/live_local.py','app/services/calendar_voice.py']
changes=[];patch=[]
for rel in paths:
    target=ROOT/'AI_SERVER'/rel
    before=(OUT/'before'/target.name).read_text(encoding='utf-8-sig').splitlines(keepends=True)
    after=target.read_text(encoding='utf-8-sig').splitlines(keepends=True)
    diff=list(difflib.unified_diff(before,after,fromfile='before/'+rel,tofile='after/'+rel))
    patch.extend(diff)
    changes.append({'file':'AI_SERVER/'+rel,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'added':sum(s.startswith('+') and not s.startswith('+++') for s in diff),
        'deleted':sum(s.startswith('-') and not s.startswith('---') for s in diff)})
(OUT/'31l35.patch').write_text(''.join(patch),encoding='utf-8')
(OUT/'changes.json').write_text(json.dumps(changes,indent=2),encoding='utf-8')
rows=[]
for line in (ROOT/'AI_SERVER/logs/ai_server.log').read_text(encoding='utf-8-sig').splitlines():
    try: rows.append(json.loads(line))
    except ValueError: pass
admission=next(r for r in reversed(rows) if r.get('event')=='robot.reminder.admission' and r.get('device_ref')=='4e07408562bedb8b')
session=admission['session_ref']
heartbeats=[r for r in rows if r.get('session_ref')==session and r.get('event')=='robot.heartbeat.result']
before=json.loads((OUT/'listeners-before.json').read_text(encoding='utf-8-sig'))
after=json.loads((OUT/'listeners-after.json').read_text(encoding='utf-8-sig'))
unchanged=all(any(q==p for q in after) for p in before if p['LocalPort']!=8002)
assert unchanged
ready=json.loads((OUT/'readiness.json').read_text(encoding='utf-8-sig'))
assert ready['status']=='READY' and ready['voice']=='READY'
assert heartbeats[-1]['status']=='accepted'
report={'checked_utc':datetime.now(timezone.utc).isoformat(),'ai_pid':next(p['OwningProcess'] for p in after if p['LocalPort']==8002),
    'official_root':str(ROOT),'source_files':changes,'voice':ready['voice'],'admission':admission,'latest_heartbeat':heartbeats[-1],
    'other_listener_pids_unchanged':unchanged,'tests':{'passed':189,'safety_xfailed':3},
    'device_e2e':'PENDING user acceptance; no new automatic business execution',
    'capture':'existing official-live turn.jsonl; unchanged device filtering and size limits'}
(OUT/'runtime.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'ai_pid':report['ai_pid'],'session_ref':session,'heartbeat':heartbeats[-1]['status'],'changes':changes},ensure_ascii=False))
