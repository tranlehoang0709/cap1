import difflib
import hashlib
import html
import json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET

p=Path(__file__).parent
root=p.parents[1]
read=lambda name:json.loads((p/name).read_text(encoding='utf-8'))
sql=read('sql-readback.json')
python=read('python-success-run.json')
toeic=read('authenticated-run.json')
zone=ZoneInfo('Asia/Ho_Chi_Minh')
date=lambda value:datetime.fromisoformat(value.replace('Z','+00:00'))
checks=[]
conversations=[]
for label,run,plan_id,count,minutes,hour in [('Python',python,84,8,90,14),('TOEIC',toeic,85,6,60,18)]:
    turns=[t for t in run['turns'] if t['id'].startswith('MULTI' if plan_id==84 else 'FULL')]
    confirmation=next(t for t in turns if t.get('fixture_confirmation'))
    plan=next(plan for plan in sql['plans'] if plan['id']==plan_id)
    tasks=[t for t in sql['tasks'] if t['plan_id']==plan_id]
    receipt=next(r for r in sql['receipts'] if str(r['entity_id'])==str(plan_id))
    event_ids={int(i) for i in receipt['event_ids']}
    events=[e for e in sql['events'] if e['id'] in event_ids]
    context=next(b['output'] for b in confirmation['backend'] if b['path'].endswith('planning-context'))
    overlaps=[]
    for e in events:
        start,end=date(e['start_at']),date(e['end_at'])
        for busy in context['occurrences']:
            if start<date(busy['ends_at']) and end>date(busy['starts_at']):
                overlaps.append({'new_event':e['id'],'busy':busy['key']})
    commit=next(r for r in confirmation['adapter_receipts'] if r['tool']=='planning.commit')
    result={'case':label,'level':'PASS_INTEGRATION_REAL_GEMMA_NOT_DEVICE_E2E',
        'plan_id':plan_id,'title':plan['title'],'task_ids':[t['id'] for t in tasks],
        'event_ids':sorted(event_ids),'audit_receipt_id':receipt['id'],
        'owner':run['auth']['owner'],'device':run['auth']['device'],'session':run['auth']['session'],
        'actual_context':{k:len(context[k]) for k in ('events','tasks','plans','occurrences','blockers')},
        'overlaps_with_backend_expanded_busy':overlaps,'initial_progress':[t['progress_percent'] for t in tasks],
        'duration_minutes':minutes,'allocated_local_hours':[date(e['start_at']).astimezone(zone).strftime('%H:%M') for e in events],
        'local_start':date(plan['start_at']).astimezone(zone).isoformat(),
        'local_end_exclusive':date(plan['target_end_at']).astimezone(zone).isoformat(),
        'confirmation':confirmation['input'],'final_response':confirmation['reply'],
        'inferences':sum(t['inference_count'] for t in turns),
        'turn_latencies_ms':[t['total_ms'] for t in turns],
        'binding_matches':str(receipt['device_id'])=='3' and receipt['session_id']==run['auth']['session'],
        'receipt_backend_confirmed':commit['status']=='SUCCESS' and commit['backend_confirmed']}
    assert len(tasks)==len(events)==count and not overlaps and result['binding_matches']
    assert result['receipt_backend_confirmed'] and len({e['id'] for e in events})==count
    assert all((date(e['end_at'])-date(e['start_at'])).total_seconds()==minutes*60 for e in events)
    assert all(date(plan['start_at'])<=date(e['start_at'])<date(e['end_at'])<=date(plan['target_end_at']) for e in events)
    assert all(t['progress_percent']==0 and t['status']=='pending' for t in tasks)
    assert all(date(e['start_at']).astimezone(zone).hour>=hour for e in events)
    checks.append(result)
    for t in turns:
        conversations.append({k:t.get(k) for k in ('id','input','path','calls','normalized','pending_snapshot','draft_before','draft_after','reply','error','inference_count','ttft_ms','usage','gemma_ms','workflow_ms','total_ms')})

changes=[]
for name in ('tool_registry.py','planning_semantic.py','planning_engine.py','planning.py'):
    current=root/'app/personal_assistant'/name
    old=p/'before'/name
    if not old.exists():
        # planning_engine was still unchanged from Git when this milestone began.
        import subprocess
        before=subprocess.check_output(['git','show','HEAD:AI_SERVER/app/personal_assistant/'+name],cwd=root.parent).decode('utf-8')
    else:before=old.read_text(encoding='utf-8')
    after=current.read_text(encoding='utf-8')
    diff=list(difflib.unified_diff(before.splitlines(keepends=True),after.splitlines(keepends=True),fromfile='before/'+name,tofile='after/'+name))
    (p/(name+'.patch')).write_text(''.join(diff),encoding='utf-8')
    changes.append({'file':str(current.relative_to(root.parent)).replace('\\','/'),
        'added':sum(line.startswith('+') and not line.startswith('+++') for line in diff),
        'deleted':sum(line.startswith('-') and not line.startswith('---') for line in diff),
        'sha256':hashlib.sha256(current.read_bytes()).hexdigest()})
changes.append({'file':'AI_SERVER/tests/test_planning_v9_31l24c3.py','added':len((root/'tests/test_planning_v9_31l24c3.py').read_text(encoding='utf-8').splitlines()),'deleted':0,'new_tests':8})
tests=ET.parse(p/'regression-checked.xml').getroot().find('testsuite').attrib
report={'status':'TWO_NATURAL_CASES_PASS_INTEGRATION; NOT_XIAOZHI_E2E','database':'aiva_iot:3306','tables':sql['tables'],
    'context_before_fix':read('context-before-fix.json'),
    'context_root_cause':'Provider character-based preflight overestimated 8339 > 8192, before HTTP. Rendered prompt is 5724 tokens and llama.cpp capacity is 16384. Pending duplicated tool schemas; scoped existing catalog removes unrelated mutation schemas without raising limits.',
    'title_root_cause':'Raw model sometimes abbreviated names or added category/decorations. Registry preferred shorter target_query over a fuller quoted query; draft display used goal. Full grounded query is retained; unsupported decorations may be dropped only in favor of another validated user-grounded alias; distinct supplied titles are preserved.',
    'fixes':changes,
    'business_results':checks,'conversations':conversations,
    'tests':tests,
    'baseline_failures':[
        'test_required_pending_planning_patch_reuses_native_grounding_and_cannot_patch_other_domains: expects exception; V9 returns no operation/patch for invented 300 minutes. Unchanged legacy test remains FAIL.',
        'test_sparse_contract_still_rejects_invented_or_unquoted_facts[args1]: expects exception; ungrounded weekly frequency is removed while preserving grounded total. Unchanged legacy test remains FAIL.'],
    'limitations':['Automated approved test consent, not user/device voice confirmation; no PASS_XIAOZHI_E2E claim.',
        'Named period hai tuần tới is interpreted as the upcoming 14-day rolling window including reference date; full bounds are recorded above.',
        'Stored titles preserve original user casing (học TOEIC / học Python).',
        'Pending Planning catalog retains reads, conversation controls and Planning create; unrelated mutation tools are omitted until that pending is resolved.',
        'Initial runner substitution error reran old approved fixture and created plan 83; disclosed immediately, retained, and excluded from TOEIC/Python acceptance.',
        'General Chat profile, model, credentials, Backend and schema unchanged. Three previously tracked free-text safety xfails were not reclassified or resolved here.'],
    'runtime':json.loads((p/'runtime.json').read_text(encoding='utf-8-sig'))}
(p/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
body='<meta charset="utf-8"><title>31L.24C.3 Planning V9</title><style>body{font:15px system-ui;margin:30px}pre{white-space:pre-wrap;overflow-wrap:anywhere}td,th{border:1px solid #aaa;padding:9px;vertical-align:top}table{border-collapse:collapse}</style><h1>Planning V9 — 2 ca tự nhiên PASS_INTEGRATION</h1><p>Gemma thật → Required tools → workflow → confirmation kiểm thử → Backend → MySQL. Chưa phải nghiệm thu Xiaozhi.</p><p><a href="readback.sql">SQL SELECT</a> · <a href="sql-readback.json">SQL readback</a> · <a href="report.json">Full JSON</a></p><table><tr><th>Ca</th><th>Plan</th><th>Task</th><th>Event</th><th>Receipt</th></tr>'
for c in checks:body+=f"<tr><td>{c['case']}</td><td>{c['plan_id']}</td><td>{c['task_ids']}</td><td>{c['event_ids']}</td><td>{c['audit_receipt_id']}</td></tr>"
body+='</table><h2>Nguyên nhân, bản sửa, kiểm thử và giới hạn</h2><pre>'+html.escape(json.dumps({k:v for k,v in report.items() if k!='conversations'},ensure_ascii=False,indent=2))+'</pre>'
for turn in conversations:body+='<h2>'+turn['id']+'</h2><pre>'+html.escape(json.dumps(turn,ensure_ascii=False,indent=2))+'</pre>'
(p/'report.html').write_text(body,encoding='utf-8')
print(json.dumps({'checks':[{'plan':c['plan_id'],'tasks':c['task_ids'],'events':c['event_ids'],'receipt':c['audit_receipt_id'],'overlaps':len(c['overlaps_with_backend_expanded_busy'])} for c in checks],'changes':changes,'tests':tests},ensure_ascii=False))
