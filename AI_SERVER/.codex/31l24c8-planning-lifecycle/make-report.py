import json,html,hashlib
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
p=Path(__file__).parent;root=p.parents[1]
read=lambda name:json.loads((p/name).read_text(encoding='utf-8-sig'))
native=read('authenticated-run.json');direct=read('direct-workflow-run.json');final=read('sql-readback.json')
plan_id=int(native['scenarios'][0]['execution']['plan_id'])
initial=native['sql_before'];created=native['sql_after']
plan=next(x for x in final['plans'] if x['id']==plan_id)
tasks=[t for t in final['tasks'] if t['plan_id']==plan_id]
ids={int(t['result']['pa06_event_id']) for t in tasks}
events=[e for e in final['events'] if e['id'] in ids]
receipt=next(r for r in final['receipts'] if str(r['entity_id'])==str(plan_id))
assert len(tasks)==len(ids)==3 and plan['status']=='completed'
assert all(t['status']=='completed' and t['progress_percent']==100 for t in tasks)
for field in ('plans','tasks','events','receipts'):
    protected={x['id'] for x in initial[field]}
    assert [x for x in final[field] if x['id'] in protected]==initial[field], 'Old data changed: '+field
lookup={t['id']:t for t in direct['turns']}
progress=[]
for key in ('DIRECT-PROGRESS-INITIAL','DIRECT-PROGRESS-ONE','DIRECT-PROGRESS-DUPLICATE','DIRECT-PROGRESS-2','DIRECT-PROGRESS-3'):
    turn=lookup[key];rows=[t for t in turn['mysql_after']['tasks'] if t['plan_id']==plan_id]
    complete=sum(t['status']=='completed' for t in rows)
    progress.append({'turn':key,'completed':complete,'total':len(rows),'percent':int(complete*100/len(rows)+0.5),'reply':turn['reply']})
assert [s['percent'] for s in progress]==[0,33,33,67,100]
first=lookup['DIRECT-COMPLETE-1-CONFIRM'];duplicate=lookup['DIRECT-DUPLICATE-1-CONFIRM']
task_id=min(t['id'] for t in tasks)
assert next(t for t in first['mysql_after']['tasks'] if t['id']==task_id)==next(t for t in duplicate['mysql_after']['tasks'] if t['id']==task_id)
duplicate_response=next(b['output'] for b in duplicate['backend'] if b['path'].endswith('tasks/update-confirm'))
assert duplicate_response['already_completed'] is True
warnings=[r for r in created['reminders'] if r['title'].startswith(f'[PA-06:deadline:{plan_id}:')]
assert sorted(r['advance_minutes'] for r in warnings)==[1440,4320]
assert all(r['status']=='scheduled' for r in warnings)
assert all(r['status']=='cancelled' for r in final['reminders'])
assert all(d['status']=='cancelled' and d['attempt_count']==0 for d in final['deliveries'])
adjust=lookup['DIRECT-ADJUST-CONFIRM'];adjusted=next(x for x in adjust['mysql_after']['plans'] if x['id']==plan_id)
old=next(x for x in adjust['mysql_before']['plans'] if x['id']==plan_id)
dt=lambda s:datetime.fromisoformat(s.replace('Z','+00:00'))
assert dt(adjusted['target_end_at'])-dt(old['target_end_at'])==timedelta(days=2)
report_rows=final['weekly_report_sql']['rows'];completed=sum(t['status']=='completed' for t in report_rows)
assert len(report_rows)==6 and completed==2
assert final['elapsed_unfinished_fixture_sessions']==[]

matrix=[]
def case(name,status,level,reason,source,turns=()):
    matrix.append({'business':name,'status':status,'level':level,'evidence':reason,'source':source,'turns':list(turns)})
case('Create plan and linked sessions','PASS','PASS_NATIVE_INTEGRATION','Real Gemma create, supplement, user-authorized test confirmation, Backend201 and audit receipt; 3 task/event pairs.',
     'AI_SERVER/app/personal_assistant/planning.py:391',['LIFECYCLE-CREATE','USER-BEDTIME','LIFECYCLE-CONFIRM'])
case('Natural-language session completion','FAIL','NATIVE_RUNTIME','Gemma selected task_update_proposal with completed status; Registry operation is update, but handler only maps set_status to complete. No mutation.',
     'AI_SERVER/app/personal_assistant/tool_registry.py:_NATIVE; AI_SERVER/app/services/calendar_voice.py:2357',['COMPLETE-NATURAL'])
case('Task selection in required pending','FAIL','NATIVE_RUNTIME','Số3/2/1 became pending_response kind confirm instead of selection. No Backend-prepared task proposal existed; guard prevented execution. Existing direct selection route was not reached.',
     'AI_SERVER/app/services/live_local.py:1220; AI_SERVER/app/personal_assistant/tool_registry.py:404; AI_SERVER/app/services/calendar_voice.py:2790',
     ['COMPLETE-EXPLICIT-SELECT','COMPLETE-SESSION-2-SELECT','COMPLETE-SESSION-3-SELECT'])
case('Natural-language partial result','FAIL','NATIVE_RUNTIME','Tôi đã làm được một nửa... selected plan_update_proposal and did not update a session result. Safe invariant: no task was falsely completed.',
     'AI_SERVER/app/personal_assistant/tool_registry.py:_NATIVE',['PARTIAL-RESULT'])
case('Numeric/structured session-result write tool','MISSING','TOOL_EXPOSURE','task.update_progress exists as a NOT_IMPLEMENTED internal spec; absent from native tools. Backend Website partial/status/progress update code exists but was not called as a substitute.',
     'AI_SERVER/app/personal_assistant/tool_registry.py:134; BE/src/modules/personal-assistant/personal-assistant.service.ts:439')
case('Plan progress query by natural wording','FAIL','NATIVE_RUNTIME','Initial query selected plan_update_proposal; later queries selected task_progress_query and requested an individual task. No plan-level progress reply.',
     'AI_SERVER/app/services/planning_voice.py:149; AI_SERVER/app/services/calendar_voice.py:4543',['QUERY-INITIAL','QUERY-AFTER-FIRST'])
case('Complete each owned task through existing Direct workflow','PASS','PASS_DIRECT_INTEGRATION','Fresh session, readback IDs, list selection, prepare, confirmation, update-confirm200 and receipt for tasks352–354. Not Native E2E.',
     'AI_SERVER/app/services/calendar_voice.py:2330; BE/src/modules/personal-assistant/personal-assistant.service.ts:564',
     ['DIRECT-COMPLETE-1-CONFIRM','DIRECT-COMPLETE-2-CONFIRM','DIRECT-COMPLETE-3-CONFIRM'])
case('Progress0/33/67/100','PASS','PASS_DIRECT_INTEGRATION','SQL snapshots and real Backend progress responses agree. Distinct completed sessions count; denominator remains3.',
     'BE/src/modules/personal-assistant/personal-assistant.repository.ts:979',[s['turn'] for s in progress])
case('Duplicate completion does not increment twice','PASS','PASS_DIRECT_INTEGRATION','Second completion of task352 returned already_completed=true. Task record including completed_at/updated_at remained identical; plan stayed1/3=33%.',
     'BE/src/modules/personal-assistant/personal-assistant.service.ts:588',['DIRECT-DUPLICATE-1-CONFIRM','DIRECT-PROGRESS-DUPLICATE'])
case('Auto-complete goal after all sessions','PASS','PASS_DIRECT_INTEGRATION','Third completion changed plan87 active→completed; 3/3=100%, no separate plan-status mutation.',
     'BE/src/modules/personal-assistant/personal-assistant.repository.ts:1228',['DIRECT-COMPLETE-3-CONFIRM','DIRECT-PROGRESS-3'])
case('Natural-language plan adjustment','FAIL','NATIVE_RUNTIME','Plan end-date change selected task_update_proposal, so plan was not adjusted by Native.',
     'AI_SERVER/app/personal_assistant/tool_registry.py:_NATIVE',['ADJUST-DEADLINE'])
case('Adjust plan through existing Direct workflow','PASS','PASS_DIRECT_INTEGRATION','End date17/12→19/12 confirmed via plan-update-confirm200. Same plan/task/event IDs and first completed result preserved.',
     'AI_SERVER/app/services/calendar_voice.py:2152',['DIRECT-ADJUST','DIRECT-ADJUST-CONFIRM'])
case('Deadline3-day/1-day scheduling','PASS','REAL_MYSQL_SCHEDULE_ONLY','Plan reminders1784/1785 at4320/1440 minutes before deadline; WEB+VOICE delivery rows exist. Later task warning rows prove real background sweep ran.',
     'BE/src/modules/calendar/deadline-warning.ts:11; BE/src/modules/calendar/deadline-warning.ts:52')
case('Reschedule/cancel related warnings','PASS','REAL_MYSQL','Extension cancelled old plan warnings and created1789/1790. Completion cancelled all7 fixture reminders and14 pending deliveries; attempts0.',
     'BE/src/modules/calendar/deadline-warning.ts:52; BE/src/modules/personal-assistant/personal-assistant.repository.ts:1228',['DIRECT-ADJUST-CONFIRM','DIRECT-COMPLETE-3-CONFIRM'])
case('Deadline alert actually delivered at D-3/D-1','MISSING','RUNTIME_EVIDENCE_NOT_IMPLEMENTATION','No due deadline occurred during audit. All fixture alerts were cancelled before due time. Scheduling is PASS, actual WEB/VOICE dispatch/playback is not proven.',
     'BE/src/modules/personal-assistant/reminder-scheduler.service.ts')
case('Three consecutive missed sessions','MISSING','RUNTIME_EVIDENCE_NOT_IMPLEMENTATION','Detection/sweep exists, but fixture sessions are future and then completed. No real three-miss streak. No fake clock, backdating, mock or forced global sweep used.',
     'BE/src/modules/personal-assistant/personal-assistant.repository.ts:474; :552')
case('Task/calendar identity links','PASS','REAL_MYSQL','Tasks352–354 retain result.pa06_event_id→669–671 throughout adjustment and completion. No extra task/event created.',
     'BE/src/modules/calendar/planning-commit.ts:126')
case('Automatic Calendar event completion/status reconciliation','MISSING','NOT_WIRED_IN_OBSERVED_PATH','After all tasks and plan completed, the three linked future events still have status scheduled. No synchronization was observed in completeTask. Whether future slots should be released requires a business decision; not silently counted as PASS.',
     'BE/src/modules/personal-assistant/personal-assistant.service.ts:604')
case('Report consistency','PASS','REAL_GEMMA_READ_AND_DIRECT_READ','Before:6 due tasks in week,0 completed. After:6,2 completed,33%. Only352/353 fall in this week;354 is next week, so plan100% and weekly report33% are consistent. Independent SQL agrees.',
     'BE/src/modules/personal-assistant/personal-assistant.repository.ts:506',['QUERY-REPORT','DIRECT-FINAL-REPORT'])
case('Task deadline date shown in selection list','FAIL','RESPONSE_BUILDER_TIMEZONE','Task353 due2026-12-11T23:30Z is12/12 06:30+07, but _task_details formats UTC date11/12 without conversion. Database time is correct.',
     'AI_SERVER/app/services/calendar_voice.py:2837',['COMPLETE-EXPLICIT','DIRECT-COMPLETE-1'])

turns=[]
def fixture_snapshot(s):
    return {'plan':[x for x in s['plans'] if x['id']==plan_id],
        'tasks':[x for x in s['tasks'] if x['plan_id']==plan_id],
        'events':[x for x in s['events'] if x['id'] in ids],
        'reminders':s.get('reminders',[]),'deliveries':s.get('deliveries',[])}
for mode,run in [('NATIVE',native),('DIRECT_COMPATIBILITY_TEST_ONLY',direct)]:
    for t in run['turns']:
        turns.append({'mode':mode,'id':t['id'],'input':t['input'],'path':t.get('path'),'tool_calls':t.get('calls'),
            'reply':t.get('reply'),'total_ms':t['total_ms'],'ttft_ms':t.get('ttft_ms'),'inferences':t['inference_count'],
            'backend':[b for b in t.get('backend',[]) if 'tool-execution' in b['path']],
            'receipts':t.get('adapter_receipts'), 'task_pending':t.get('task_pending_after'),
            'db_before':fixture_snapshot(t['mysql_before']),'db_after':fixture_snapshot(t['mysql_after'])})
baseline=json.loads((p.parent/'31l24c6-planning-completion/report.json').read_text(encoding='utf-8'))
jp=json.loads((p.parent/'31l24c6-japanese-acceptance/report.json').read_text(encoding='utf-8'))
hashes={x['file']:x['sha256'] for x in baseline['source_changes'] if x.get('sha256') and '/app/' in x['file']}
hashes[jp['minimal_followup_fix']['file']]=jp['minimal_followup_fix']['sha256']
source_checks=[{'file':file,'same_sha256':hashlib.sha256((root.parent/file).read_bytes()).hexdigest()==expected} for file,expected in hashes.items()]
assert all(s['same_sha256'] for s in source_checks)
summary={status:sum(c['status']==status for c in matrix) for status in ('PASS','FAIL','MISSING')}
report={'status':'AUDIT_COMPLETE; BACKEND_DIRECT_LIFECYCLE_PASS; NATIVE_COMPLETION_FAIL',
    'application_diff':'+0/-0','source':'cap1/tichhopv9','database':'aiva_iot:3306','tables':final['tables'],
    'fixture':{'plan':plan,'task_ids':[t['id'] for t in tasks],'event_ids':sorted(ids),'create_audit_receipt':receipt,
        'final_progress_percent':100,'retained_for_website':True},
    'summary':summary,'matrix':matrix,'progress_evidence':progress,
    'warning_before':created['reminders'],'warning_after':final['reminders'],'delivery_after':final['deliveries'],
    'source_unchanged':source_checks,'protected_plans84_85_86':'SQL plan/task/event/create-receipt rows unchanged',
    'turns':turns,'weekly_sql':final['weekly_report_sql'],
    'limits':['No application source/config/prompt/model/database-schema change, no service restart, no regression or mock.',
        'Direct compatibility was invoked only inside the audit runner with native_mode=False/native_required=False. Production Required profile was not changed. Its successes are not Native or device E2E passes.',
        'All mutations used actual authenticated workflow proposals and new test confirmations, scoped to plan87/tasks352–354; no reused proof after reconnect.',
        'Reported completion of future sessions is synthetic authorized fixture input. It proves workflow persistence, not real attendance.',
        'Three-miss and timed warning delivery could not be observed without waiting for real dates; MISSING means evidence absent, not missing Backend code.',
        'Initial create attempt emitted unsupported top-level planning_type and failed before draft. Retained as create-schema-failure.json/SSE. Explicit dates then succeeded; failure not hidden.',
        'Existing two legacy regression failures and three text-only safety xfails were not re-run or reclassified.'],
    'smallest_next_fixes_not_applied':['Map native task completed/reopen status to the existing Task transition workflow.',
        'Reuse existing Direct task ordinal selection in native pending; do not treat an ordinal as confirmation.',
        'Correct plan-level progress/adjustment tool selection and expose only supported result-writing contracts.',
        'Convert task deadline labels to the user timezone.',
        'Decide Calendar behavior after early completion and then verify real timed missed-session/deadline delivery.']}
(p/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
body='<meta charset="utf-8"><title>31L.24C.8 Planning goal completion audit</title><style>body{font:15px system-ui;margin:30px}pre{white-space:pre-wrap;overflow-wrap:anywhere}td,th{border:1px solid #aaa;padding:9px;vertical-align:top}table{border-collapse:collapse;width:100%}</style><h1>Planning lifecycle — audit only</h1><p>Plan87 reached completed/100% via existing Direct workflow. Native natural completion and selection failed. No source changes.</p><p><a href="readback.sql">SQL SELECT</a> · <a href="sql-readback.json">Final SQL</a> · <a href="authenticated-run.json">Native full trace</a> · <a href="direct-workflow-run.json">Direct full trace</a> · <a href="report.json">Report JSON</a></p><h2>Business matrix</h2><table><tr><th>Business</th><th>Status / level</th><th>Evidence / source</th></tr>'
for c in matrix:body+='<tr><td>'+html.escape(c['business'])+'</td><td>'+html.escape(c['status']+' / '+c['level'])+'</td><td>'+html.escape(c['evidence'])+'<br>'+html.escape(c['source'])+'</td></tr>'
body+='</table><h2>Fixture, limits and source verification</h2><pre>'+html.escape(json.dumps({k:v for k,v in report.items() if k not in ('turns','matrix')},ensure_ascii=False,indent=2))+'</pre>'
for t in turns:body+='<h2>'+html.escape(t['mode']+' / '+t['id'])+'</h2><pre>'+html.escape(json.dumps(t,ensure_ascii=False,indent=2))+'</pre>'
(p/'report.html').write_text(body,encoding='utf-8')
print(json.dumps({'fixture_plan':plan_id,'status':plan['status'],'tasks':[t['id'] for t in tasks],'events':sorted(ids),'receipt':receipt['id'],'progress':[x['percent'] for x in progress],'matrix':summary,'source_unchanged':True},ensure_ascii=False))
