import json,html,hashlib,difflib
from pathlib import Path
from datetime import datetime,time,timedelta
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
p=Path(__file__).parent;root=p.parents[1]
read=lambda name:json.loads((p/name).read_text(encoding='utf-8-sig'))
run=read('authenticated-run.json');before=run['sql_before'];after=run['sql_after']
new=[row for row in after['plans'] if row['id'] not in {x['id'] for x in before['plans']}]
assert len(new)==1
plan=new[0];plan_id=plan['id'];assert plan['user_id']==2 and plan['title'].casefold()=='học tiếng nhật'
tasks=[t for t in after['tasks'] if t['plan_id']==plan_id]
receipts=[r for r in after['receipts'] if str(r['entity_id'])==str(plan_id)]
assert len(tasks)==10 and len(receipts)==1
receipt=receipts[0];ids={int(x) for x in receipt['event_ids']}
events=[e for e in after['events'] if e['id'] in ids]
assert len(events)==len(ids)==10
assert receipt['device_id']=='3' and receipt['session_id']==run['auth']['session']
assert after['tables']==37
confirmation=next(t for t in run['turns'] if t['fixture_confirmation'])
commit=next(b for b in confirmation['backend'] if b['path'].endswith('planning-commit'))
assert commit['status']==201 and str(commit['output']['plan_id'])==str(plan_id)
adapter=next(r for r in confirmation['adapter_receipts'] if r['tool']=='planning.commit')
assert adapter['status']=='SUCCESS' and adapter['backend_confirmed'] and adapter['receipt']
context=next(b['output'] for b in confirmation['backend'] if b['path'].endswith('planning-context'))
dt=lambda value:datetime.fromisoformat(value.replace('Z','+00:00'))
zone=ZoneInfo('Asia/Ho_Chi_Minh');slots=[]
for e in events:
    a,b=dt(e['start_at']),dt(e['end_at']);left,right=a.astimezone(zone),b.astimezone(zone)
    assert (b-a).total_seconds()==3600
    assert left.time()>=time(6)
    assert right.date()==left.date() or (right.date()==left.date()+timedelta(days=1) and right.time()==time(0))
    assert dt(plan['start_at'])<=a<b<=dt(plan['target_end_at'])
    assert all(not (a<dt(o['ends_at']) and b>dt(o['starts_at'])) for o in context['occurrences'])
    slots.append({'event_id':e['id'],'start':left.isoformat(),'end':right.isoformat(),'duration_minutes':60})
assert all(t['progress_percent']==0 and t['status']=='pending' for t in tasks)
oldplans={x['id'] for x in before['plans']}
oldtasks={x['id'] for x in before['tasks']}
oldevents={x['id'] for x in before['events']}
oldreceipts={x['id'] for x in before['receipts']}
assert [x for x in after['plans'] if x['id'] in oldplans]==before['plans']
assert [x for x in after['tasks'] if x['id'] in oldtasks]==before['tasks']
assert [x for x in after['events'] if x['id'] in oldevents]==before['events']
assert [x for x in after['receipts'] if x['id'] in oldreceipts]==before['receipts']
f=root/'app/personal_assistant/tool_registry.py'
previous=(p/'tool_registry-before-pending-clock.py').read_text(encoding='utf-8')
diff=list(difflib.unified_diff(previous.splitlines(keepends=True),f.read_text(encoding='utf-8').splitlines(keepends=True),fromfile='before/tool_registry.py',tofile='after/tool_registry.py'))
(p/'pending-clock.patch').write_text(''.join(diff),encoding='utf-8')
tests=ET.parse(p/'targeted.xml').getroot().find('testsuite').attrib
report={'status':'PASS_INTEGRATION_REAL_GEMMA_WORKFLOW_BACKEND_MYSQL; NOT_XIAOZHI_DEVICE_E2E',
    'runtime':read('runtime.json'),'source_commit':'32e0f084 + recorded uncommitted V9 Planning fixes',
    'request':run['turns'][0]['input'],'bedtime_reply':'00:00','authorization':run['auth'],
    'plan':plan,'task_ids':[t['id'] for t in tasks],'event_ids':sorted(ids),
    'receipt':receipt,'backend_commit_http':commit['status'],'adapter_receipt':adapter['receipt'],
    'readback':{'database':'aiva_iot:3306','tables':37,'count':10,'duration_minutes':60,
        'wake_time':'06:00 from actual Memory','sleep_time':'00:00 supplied for this draft; no Memory write',
        'expanded_busy_occurrences_checked':len(context['occurrences']),'overlaps':0,
        'local_period_start':dt(plan['start_at']).astimezone(zone).isoformat(),
        'local_period_end_exclusive':dt(plan['target_end_at']).astimezone(zone).isoformat(),
        'progress_percent':0,'old_plans_tasks_events_receipts_unchanged':True,'slots':slots},
    'turns':[{'id':t['id'],'input':t['input'],'path':t.get('path'),'calls':t.get('calls'),
        'reply':t.get('reply'),'draft_revision':(t.get('draft_after')or{}).get('revision'),
        'pending_snapshot':t.get('pending_snapshot'),'fixture_confirmation':t['fixture_confirmation'],
        'inference_count':t['inference_count'],'ttft_ms':t.get('ttft_ms'),'gemma_ms':t.get('gemma_ms'),
        'workflow_ms':t.get('workflow_ms'),'total_ms':t['total_ms'],'usage':t.get('usage')} for t in run['turns']],
    'targeted_tests':tests,'full_regression_rerun':False,
    'minimal_followup_fix':{'file':'AI_SERVER/app/personal_assistant/tool_registry.py','function':'native_pending_turn',
        'added':sum(x.startswith('+') and not x.startswith('+++') for x in diff),
        'deleted':sum(x.startswith('-') and not x.startswith('---') for x in diff),
        'reason':'Gemma emitted supplement with no planning_arguments. Trusted pending names a single missing clock field; complete user clock is parsed by existing normalizer. No invented model evidence or confirmation is accepted.',
        'sha256':hashlib.sha256(f.read_bytes()).hexdigest()},
    'preserved':['Official duplicate-goal guard on AI and Backend','Backend source/config/process','Credential, endpoint, model, schema37','Plans84/85 and existing linked task/event/receipt data'],
    'limitations':['Confirmation was the automated test input explicitly authorized in this task, not Xiaozhi spoken confirmation.',
        'Two previously documented legacy regression failures and three unrelated free-text safety xfails were not reclassified; full regression was not rerun.']}
(p/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
body='<meta charset="utf-8"><title>Japanese Planning V9 acceptance</title><style>body{font:15px system-ui;margin:30px}pre{white-space:pre-wrap;overflow-wrap:anywhere}td,th{border:1px solid #aaa;padding:8px}table{border-collapse:collapse}</style><h1>Học tiếng Nhật — PASS_INTEGRATION</h1><p>Gemma thật → Required Tool Calling → workflow → confirmation kiểm thử → Backend201 → MySQL readback. Không phải nghiệm thu giọng nói Xiaozhi.</p><p><a href="readback.sql">SQL SELECT</a> · <a href="sql-readback.json">SQL readback</a> · <a href="authenticated-run.json">Full trace</a> · <a href="report.json">Report JSON</a></p><table><tr><th>Event</th><th>Bắt đầu +07</th><th>Kết thúc +07</th></tr>'
for s in slots:body+='<tr>'+''.join('<td>'+html.escape(str(s[k]))+'</td>' for k in ('event_id','start','end'))+'</tr>'
body+='</table><pre>'+html.escape(json.dumps(report,ensure_ascii=False,indent=2))+'</pre>'
(p/'report.html').write_text(body,encoding='utf-8')
print(json.dumps({'plan':plan_id,'tasks':report['task_ids'],'events':sorted(ids),'receipt':receipt['id'],'count':10,'overlaps':0,'old_data_unchanged':True,'tests':tests},ensure_ascii=False))
