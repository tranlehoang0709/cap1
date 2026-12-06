import difflib, html, json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[2]; OUT=Path(__file__).parent
pointer=json.loads((ROOT/'.codex/prompt31l9b2-evidence/active-capture.json').read_text())
raw=[]
for folder in Path(pointer['file']).parents[1].glob('capture-20261205T04*'):
    if folder.name < 'capture-20261205T043748':continue
    if (folder/'turn.jsonl').exists():
        for line in (folder/'turn.jsonl').read_text(encoding='utf-8-sig').splitlines():
            try:raw.append(json.loads(line))
            except ValueError:pass
raw.sort(key=lambda r:r.get('timestamp',''))
logs=[]
for path in [ROOT/'.codex/prompt31l10a13-evidence/runtime.err.log', ROOT/'.codex/prompt31l9b2c-evidence/ai-start.err.log']:
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        try:logs.append(json.loads(line))
        except ValueError:pass
turns=[]
for row in raw:
    stage=row.get('stage','')
    if stage=='native.turn':
        turns.append({'time':row['timestamp'],'session':row.get('dialogue_session_id'),'turn':row['turn_id'],
            'turn_ref':row.get('turn_ref'),'stt':row['transcript'],'native':[], 'responses':[], 'backend':[],
            'confirmation':[], 'playback':[], 'inference':[]})
    if not turns:continue
    turn=turns[-1]
    if stage=='native.request':
        body=row.get('body',{})
        turn['request_summary']={'timestamp':row['timestamp'],'tool_choice':body.get('tool_choice'),'tool_count':len(body.get('tools',[]))}
    elif stage=='native.response':
        packet=row.get('packet',{})
        if not isinstance(packet,dict):continue
        if any(c.get('delta',{}).get('content') or c.get('delta',{}).get('tool_calls') for c in packet.get('choices',[])):
            if 'first_native_delta_ms' not in turn and turn.get('request_summary'):
                turn['first_native_delta_ms']=(datetime.fromisoformat(row['timestamp'])-datetime.fromisoformat(turn['request_summary']['timestamp'])).total_seconds()*1000
        for field in ('usage','timings'):
            if packet.get(field):turn[field]=packet[field]
    elif stage=='native.validation':turn['native'].append({k:row.get(k) for k in ('tool','arguments','status')})
    elif stage=='native.workflow_result':turn['workflow']=row.get('results')
    elif stage=='CP04.pre_tts_response':turn['responses'].append(row.get('text'))
    elif stage=='native.workflow_backend':
        result=row.get('result') or {}
        turn['backend'].append({'tool':row.get('tool'),'status':row.get('status'),
            'backend_confirmed':row.get('backend_confirmed'),'elapsed_ms':row.get('elapsed_ms'),
            'data':{k:result.get(k) for k in ('id','title','starts_at','ends_at','recurrence_rule','replay','total_occurrences','conflicting_occurrences') if k in result}})
    elif stage=='confirmation.direct':turn['confirmation'].append({k:row.get(k) for k in ('result','kind','classification','scope','reason_code') if k in row})
    elif stage in ('native.provider_done','native.provider_error'):
        turn['inference'].append({k:row.get(k) for k in ('stage','elapsed_ms','reason','code','complete') if k in row})
    elif stage.startswith('playback.'):
        turn['playback'].append({k:row.get(k) for k in ('stage','state','status','ack_state','completed','reason_code') if k in row})
for turn in turns:
    matching=[r for r in logs if r.get('turn_ref')==turn['turn_ref']]
    turn['latency']={r['stage']:r.get('latency_ms') for r in matching if r.get('event')=='orchestrator.latency'}
    turn['timed_events']=[{k:r.get(k) for k in ('timestamp','event','elapsed_ms','latency_ms','status') if k in r}
        for r in matching if r.get('event') in ('voice.first_text_segment','voice.first_audio_sent','tts.first_audio',
             'pa01.trace.confirmation.prepare.end','pa01.trace.confirmation.confirm.end','voice.backend_tool')]
db=json.loads((OUT/'mysql-readback.json').read_text())
events=[e for e in db['deviceEvents'] if e['id']!=89]
single=next((e for e in events if not e.get('recurrence_rule')),None)
series=next((e for e in events if e.get('recurrence_rule')),None)
matrix=[
 {'group':1,'name':'CREATE rõ ràng','direct':'PASS_DIRECT_E2E event89','required':'PASS_REQUIRED_E2E event90' if single else 'PENDING','integration':'PASS_INTEGRATION'},
 {'group':2,'name':'STT sai nhẹ','direct':'STT_LIMITATION','required':'FAIL: repeated confirmation recognition/5s timeout; pending preserved','integration':'PASS_INTEGRATION grounding; not STT repair'},
 {'group':3,'name':'Lịch lặp','direct':'PASS_INTEGRATION event88 / 7 occurrences','required':f'PASS_EXECUTION_E2E event{series["id"]}; title accuracy separately reviewed' if series else 'FAIL_RUNTIME completion: native proposal only, confirmation/reconnect prevented execution','integration':'PASS_INTEGRATION'},
 {'group':4,'name':'Hội thoại nhiều lượt','direct':'PASS_DIRECT_RUNTIME event89 context','required':'FAIL natural confirmation; pending retention within session PASS, old pending not transferred on reconnect','integration':'PASS_INTEGRATION'},
 {'group':5,'name':'Thiếu thông tin / bổ sung draft','direct':'PENDING_RUNTIME','required':'PENDING_RUNTIME missing-field supplementation','integration':'PASS_INTEGRATION: real Backend pending after period-only supplement'},
 {'group':6,'name':'Phủ định và hủy','direct':'PASS_INTEGRATION','required':'PENDING_RUNTIME','integration':'PASS_INTEGRATION real model decision / decline proposal; no mutation'},
 {'group':7,'name':'General Chat','direct':'Preserved; previous manual baseline','required':'PENDING_RUNTIME genuine chat','integration':'PASS_INTEGRATION Gemma conversation_reply'},
 {'group':8,'name':'Calendar SELECT','direct':'PASS_RUNTIME known reads; natural-date variant recheck pending','required':'PENDING_RUNTIME','integration':'PASS_INTEGRATION real Gemma / Backend'},
 {'group':9,'name':'Calendar và Planning','direct':'NOT_TESTED','required':'PENDING_RUNTIME','integration':'PARTIAL: tool selected; requested planning progress response not established'}]
counts={'PASS':sum(r['required'].startswith('PASS') for r in matrix),
        'FAIL':sum(r['required'].startswith('FAIL') for r in matrix),
        'PENDING':sum(r['required'].startswith('PENDING') for r in matrix)}
report={'status':'FAIL_FINAL_ACCEPTANCE_WITH_SINGLE_REQUIRED_E2E_PASS',
    'runtime_state':'BLOCKED_NO_LISTENERS; restore command aborted; no restart claimed',
    'runtime_last_capture_pid':pointer['pid'],'source_verified_loaded_pid':22372,
    'source_test_evidence':'128 PASS, 3 unchanged xfail; no full regression rerun',
    'source_readiness':json.loads((OUT/'readiness.json').read_text(encoding='utf-8-sig')),
    'delivery_unsupported':{'cause':'Development ReadOnlyAdapter.supports excludes reminder.delivery; READ_TOOLS only plus scoped event.create',
        'source':['app/api/lan_robot.py:182','app/api/lan_robot.py:183','.codex/prompt31l9b2-evidence/start_isolated.py:146'],
        'scope':'VOICE reminder background consumer disabled; regular TTS playback and Calendar CREATE unaffected. WEB delivery not tested here.',
        'firmware_notify_capable':True,'https_origin_valid':True,'changed':False},
    'events':events,'database_readback_at':db['time'],'database_tables':db['tableCount'],'turns':turns,'matrix':matrix,'required_runtime_group_counts':counts,
    'verified_failures':[
        {'issue':'Correct transcript Hello? Xác nhận yêu cầu. classified OTHER; semantic confirmation timed out around 5 seconds',
         'source':['app/personal_assistant/confirmation.py:141','app/services/live_local.py:1692','app/personal_assistant/dialogue.py:125'],
         'not_fixed':'Acceptance scope preserves existing confirmation mechanism.'},
        {'issue':'Peer disconnect close 1000 at 11:49:16 +07, reconnect at 11:49:21; later confirmation had no current pending',
         'cause':'Peer close verified; physical/network cause not established. No old proof migration is permitted.'},
        {'issue':'After reconnect model selected schedule_query for a new requested CREATE; later query grounding rejected.',
         'source':['app/personal_assistant/tool_registry.py:256','app/services/live_local.py:2080'],
         'not_fixed':'No prompt, tool selection, parser or architecture change in acceptance.'}],
    'counts_note':'Nine groups, not nine independent test cases. PASS levels are kept separate; no proposal counted as mutation.',
    'limits':['Three text-only safety xfails remain.', 'No agent-created event or agent confirmation.',
              'Tool mis-selection of the subscribe transcript as Memory query is recorded, not counted as General Chat PASS.',
              'No changes to model, prompt, tool-calling architecture, Backend or application source in final acceptance.',
              'No fresh DB readback possible after environment stopped; latest successful snapshot time is explicit.',
              'First capture reached its 20-turn limit; later process has a separate capture. No missing turn was invented.']}
(OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
table='<table><tr><th>UTC+7 / Turn</th><th>STT nguyên văn</th><th>Tool</th><th>Phản hồi nguyên văn</th></tr>'
for t in turns:
    stamp=datetime.fromisoformat(t['time']).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%H:%M:%S')
    table+='<tr><td>'+stamp+'<br>'+html.escape(t['turn'])+'</td><td>'+html.escape(t['stt'])+'</td><td>'+html.escape(json.dumps(t['native'],ensure_ascii=False))+'</td><td>'+html.escape(' '.join(t['responses']) or 'Không có trong capture')+'</td></tr>'
table+='</table><h2>Ma trận 9 nhóm</h2><table><tr><th>Nhóm</th><th>Direct</th><th>Required runtime</th><th>Integration</th></tr>'
for m in matrix:table+='<tr>'+''.join('<td>'+html.escape(str(m[k]))+'</td>' for k in ('name','direct','required','integration'))+'</tr>'
table+='</table>'
page='<!doctype html><meta charset="utf-8"><title>Final acceptance 31L.10A.13</title><style>body{font:16px system-ui;margin:30px;background:#161616;color:#eee}td,th{border:1px solid #555;padding:9px;vertical-align:top}table{border-collapse:collapse;width:100%}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>Final runtime acceptance 31L.10A.13</h1><p>Required Native lịch đơn: '+('PASS E2E event90' if single else 'PENDING')+'. Lịch lặp: '+('Có execution; xem bằng chứng và độ chính xác title.' if series else 'PENDING mutation.')+'</p>'+table+'<h2>Evidence</h2><pre>'+html.escape(json.dumps(report,ensure_ascii=False,indent=2))+'</pre>'
(OUT/'report.html').write_text(page,encoding='utf-8')
patches=[]
for filename,path in [('AGENTS.md',ROOT.parent/'AGENTS.md'),('verified-method.json',ROOT/'docs/native-tool-calling/verified-method.json')]:
    old=(OUT/'before'/filename).read_text(encoding='utf-8-sig');new=path.read_text(encoding='utf-8-sig')
    patches.extend(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='before/'+filename,tofile='after/'+filename))
new=ROOT/'docs/native-tool-calling/required-runtime-baseline.json'
patches.extend(difflib.unified_diff([],new.read_text(encoding='utf-8').splitlines(True),fromfile='/dev/null',tofile=str(new.relative_to(ROOT))))
(OUT/'documentation.diff').write_text(''.join(patches),encoding='utf-8')
print(json.dumps({'turns':len(turns),'events':[e['id'] for e in events],'required_runtime_groups':counts}))
