"""Read-only official HTTP/TLS/source/capture preflight. No business request."""
import hashlib, json, ssl, sys
from datetime import datetime, timezone
from pathlib import Path
import httpx
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
report={'checked_utc':datetime.now(timezone.utc).isoformat(),'health':{},'sources':[]}
for name,url in {'backend':'http://127.0.0.1:3000/health','frontend':'http://127.0.0.1:3100/login',
                 'local':'http://127.0.0.1:8002/ready'}.items():
    with httpx.Client(trust_env=False,timeout=12) as client:
        response=client.get(url)
        report['health'][name]={'url':url,'http':response.status_code}
        if name!='frontend': report['health'][name]['body']=response.json()
        response.raise_for_status()
# Pin the official configured local server certificate as the trust anchor;
# still validate certificate expiry and the configured LAN IP identity.
cert=ROOT/'AI_SERVER/certs-private/server-cert.pem'
context=ssl.create_default_context(cafile=str(cert))
context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
with httpx.Client(verify=context,trust_env=False,timeout=12) as client:
    response=client.get('https://192.168.0.104:8000/health')
    response.raise_for_status()
    report['health']['cloud']={'url':str(response.url),'http':response.status_code,'body':response.json(),
                              'tls':'hostname/expiry verified; pinned official server certificate',
                              'certificate_sha256':hashlib.sha256(cert.read_bytes()).hexdigest()}
for relative in ('AI_SERVER/app/services/robot_transport.py','AI_SERVER/app/services/calendar_voice.py',
                 'AI_SERVER/app/api/lan_robot.py','AI_SERVER/app/core/logging.py',
                 'AI_SERVER/app/personal_assistant/tool_registry.py','AI_SERVER/app/personal_assistant/planning.py',
                 'BE/src/modules/calendar/voice-mutation.ts','BE/dist/modules/calendar/voice-mutation.js'):
    path=ROOT/relative
    report['sources'].append({'file':relative,'exists':path.exists(),
        'sha256':hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None,
        'mtime_utc':datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat() if path.exists() else None})
uart=json.loads((HERE/'uart-capture-state.json').read_text())
report['uart']={k:uart[k] for k in ('pid','status','started_utc','duration_seconds','private_log')}
report['deployment']=json.loads((HERE/'deployment-result.json').read_text())
rows=[]
for line in (ROOT/'AI_SERVER/logs/ai_server.log').read_text(encoding='utf-8').splitlines():
    try: rows.append(json.loads(line))
    except ValueError: pass
admission=next(row for row in reversed(rows) if row.get('event')=='robot.reminder.admission'
               and row.get('device_ref')=='4e07408562bedb8b')
session_ref=admission['session_ref']
pulses=[row for row in rows if row.get('event')=='robot.heartbeat.result'
        and row.get('session_ref')==session_ref and row.get('status')=='accepted']
assert pulses, 'No accepted physical-device heartbeat'
errors=[row for row in rows if row.get('session_ref')==session_ref
        and row.get('event') in ('robot.ws.peer_disconnected','robot.turn.protocol_failed','robot.turn.internal_failed')
        and row['timestamp']>admission['timestamp']]
assert not errors, 'Physical session has disconnected'
report['physical_session']={'session_ref':session_ref,'device_ref':admission['device_ref'],
    'admission':admission,'last_accepted_heartbeat':pulses[-1],'accepted_heartbeat_count':len(pulses),
    'post_admission_disconnects':errors}
report['database']=json.loads((HERE/'mysql-preflight.json').read_text())
report['device']=json.loads((HERE/'device-readback.json').read_text())
report['processes']=json.loads((HERE/'runtime-processes.json').read_text(encoding='utf-8-sig'))
started=next(p['started_utc'] for p in report['processes'] if p['port']==8002)
assert datetime.fromisoformat(admission['timestamp']) >= datetime.fromisoformat(started), 'Handshake precedes AI reload'
assert (datetime.now(timezone.utc)-datetime.fromisoformat(pulses[-1]['timestamp'])).total_seconds()<45, 'Heartbeat is stale'
report['status']='FULL_SYSTEM_READY_FOR_PHYSICAL_ACCEPTANCE_NOT_FUNCTIONAL_PASS'
(HERE/'runtime-final.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'health':{k:v['http'] for k,v in report['health'].items()},'voice':report['health']['local']['body']['voice'],
                  'flash':report['deployment']['status'],'uart':report['uart']['status']}))
