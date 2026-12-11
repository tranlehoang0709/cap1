import json,html,difflib,hashlib
from pathlib import Path
from datetime import datetime,time,timedelta
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
p=Path(__file__).parent;root=p.parents[1]
read=lambda name:json.loads((p/name).read_text(encoding='utf-8-sig'))
run=read('authenticated-run.json');zone=ZoneInfo('Asia/Ho_Chi_Minh')
parse=lambda s:datetime.fromisoformat(s.replace('Z','+00:00'))
proposal=next(t for t in run['turns'] if t['id']=='USER-BEDTIME')
confirmation=next(t for t in run['turns'] if t['id']=='TOEIC-CONFIRM')
slots=proposal['draft_after']['slots']
assert len(slots)==10
context=next(b['output'] for b in proposal['backend'] if b['path'].endswith('planning-context'))
verified=[]
for slot in slots:
    a=parse(slot['interval']['start']);b=parse(slot['interval']['end']);left=a.astimezone(zone);right=b.astimezone(zone)
    assert (b-a).total_seconds()==3600
    assert left.time()>=time(6)
    assert right.date()==left.date() or (right.date()==left.date()+timedelta(days=1) and right.time()==time(0))
    assert all(not (a<parse(o['ends_at']) and b>parse(o['starts_at'])) for o in context['occurrences'])
    verified.append({'start':left.isoformat(),'end':right.isoformat(),'duration_minutes':60})
commit=next(b for b in confirmation['backend'] if b['path'].endswith('planning-commit'))
assert commit['status']==409 and commit['output']['message']=='A matching active plan already exists'
assert all(run['sql_before'][k]==run['sql_after'][k] for k in ('plans','tasks','events','receipts'))
changes=[]
for relative in ('app/personal_assistant/planning_engine.py','app/personal_assistant/planning_semantic.py','app/personal_assistant/tool_registry.py','app/services/live_local.py','tests/test_planning_v9_31l24c3.py'):
    f=root/relative;before=(p/'before'/f.name).read_text(encoding='utf-8');after=f.read_text(encoding='utf-8')
    diff=list(difflib.unified_diff(before.splitlines(keepends=True),after.splitlines(keepends=True),fromfile='before/'+relative,tofile='after/'+relative))
    (p/(f.name+'.patch')).write_text(''.join(diff),encoding='utf-8')
    changes.append({'file':'AI_SERVER/'+relative,'added':sum(x.startswith('+') and not x.startswith('+++') for x in diff),'deleted':sum(x.startswith('-') and not x.startswith('---') for x in diff),'sha256':hashlib.sha256(f.read_bytes()).hexdigest()})
test=root/'tests/test_planning_v9_31l24c6.py'
changes.append({'file':'AI_SERVER/tests/test_planning_v9_31l24c6.py','added':len(test.read_text(encoding='utf-8').splitlines()),'deleted':0,'new_cases':28})
tests=ET.parse(p/'regression-official-guard.xml').getroot().find('testsuite').attrib
report={'status':'IMPLEMENTED_AND_TARGETED_TESTED; SAVE_BLOCKED_BY_EXISTING_GOAL_POLICY',
    'source':'E:/learn/AI_Project/cap1; tichhopv9','authorization':run['auth'],
    'implemented':['Original Planning date normalizer recovers relative day/week/calendar-month duration even if native arguments omit it or label planning subtype goal/daily. Calendar month is [reference date, same day next month), clamped to valid month length.',
        'Allocator no longer erases known wake/sleep bounds. A soft time-of-day preference cannot open a 24-hour awake window. Missing required bounds are clarified. Explicit windows still intersect every known bound.',
        'Existing Planning clock reader supports midnight evidence including the user reply 12g tối; noon remains distinct.',
        'Pending clock-only supplementation is bound to the single missing habit field, keeps original user evidence and rejects mismatched/negated/unknown-field data. Dispatcher reuses Planning clock normalization.',
        'Registry normalizes plan_type alias to the existing nested contract, rejecting conflicts; grounds selectors before title promotion and separates a Calendar lookup selector from an explicit plan name.'],
    'memory':{'wake':'06:00','source':'real Backend Memory','sleep':'00:00','sleep_source':'user reply 12g tối in this chat, applied only to the test draft','memory_written':False,
        'habit_vs_preference_tests':'Habit entries supply daily bounds; preference items do not. Conflicting wake habits stay unresolved. Full semantic activity-habit matching was not added.'},
    'live_evidence':{'request':run['turns'][0]['input'],'turns':[{'id':t['id'],'input':t['input'],'path':t.get('path'),'calls':t.get('calls'),'reply':t.get('reply'),'usage':t.get('usage'),'ttft_ms':t.get('ttft_ms'),'total_ms':t.get('total_ms')} for t in run['turns']],
        'draft_revision':proposal['draft_after']['revision'],'verified_slots':verified,'busy_occurrence_count':len(context['occurrences']),'overlaps':0,
        'confirmation_kind':'automated approved fixture confirmation; not Xiaozhi voice consent',
        'commit_http':409,'backend_message':commit['output']['message'],'new_plan_ids':[],'new_task_ids':[],'new_event_ids':[],'new_receipt':None,
        'plans84_85_unchanged':True,'mysql_tables':run['sql_after']['tables']},
    'duplicate_policy_decision_pending':{'current_rule':'Both AI and Backend prohibit another active plan with the same goal, regardless of date range. Plan85 already has học TOEIC.',
        'diagnostic':'A scope-aware allocator check temporarily allowed the 10-session draft; Backend still correctly enforced its unchanged rule. No insert occurred. The allocator change was restored to the official rule before final regression.',
        'choices':['Approve matching goal only when period scope is also identical, with matching Backend change and tests.','Keep the current rule and supply a distinct new test goal.'],
        'proposed_code_saved_not_applied':'proposed-duplicate-scope.txt; proposed-duplicate-scope-tests.txt'},
    'source_changes':changes,'targeted_tests':tests,
    'baseline_failures':['Legacy pending duration test expects exception, current V9 returns empty patch for unsupported duration.','Legacy frequency test expects exception, current V9 drops unsupported frequency and retains grounded total.'],
    'changed_test_criterion':'Only the old 24C.3 soft-preference-with-missing-bedtime expectation was updated because 24C.6 explicitly forbids that unsafe behavior. Before snapshot and new negative tests retained.',
    'runtime':'Not reloaded in 24C.6 while the business duplicate-policy decision is pending. Authenticated runner imported and tested edited source. Backend, credentials, model and schema unchanged.',
    'safety':'No PASS_XIAOZHI_E2E or complete CREATE PASS claimed; no new mutation receipt/readback exists. Three unrelated text-only safety xfails remain unresolved.'}
(p/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
body='<meta charset="utf-8"><title>31L.24C.6 Planning completion</title><style>body{font:15px system-ui;margin:30px}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>Planning V9 — code/test complete; save blocked by duplicate-goal policy</h1><p>10/10 slots verified, 06:00–00:00, no overlaps. Backend rejected commit409 because active plan85 has the same goal. No new data. Official duplicate guard restored; user decision pending.</p><p><a href="authenticated-run.json">Full real trace</a> · <a href="sql-readback.json">SQL readback</a> · <a href="readback.sql">SQL SELECT</a> · <a href="report.json">Report JSON</a></p><pre>'+html.escape(json.dumps(report,ensure_ascii=False,indent=2))+'</pre>'
(p/'report.html').write_text(body,encoding='utf-8')
print(json.dumps({'slots':len(verified),'overlaps':0,'commit':commit['status'],'new_records':False,'tests':tests,'changes':changes},ensure_ascii=False))
