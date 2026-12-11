import json,html,hashlib
from pathlib import Path
p=Path(__file__).parent;root=p.parents[1]
read=lambda path:json.loads(path.read_text(encoding='utf-8-sig'))
run=read(p/'authenticated-run.json');t=run['turns'][0];draft=t.get('draft_after')
assert t['input']=='Lập kế hoạch học TOEIC trong một tháng, tổng cộng 10 buổi, mỗi buổi 60 phút, tự sắp xếp theo lịch rảnh của tôi.'
assert not any(b['path'].endswith('planning-commit') for b in t.get('backend',[]))
assert all(run['sql_before'][k]==run['sql_after'][k] for k in ('plans','tasks','events','receipts'))
previous=read(p.parent/'31l24c3-planning-v9/report.json')
unchanged=[{'file':x['file'],'same_sha256':hashlib.sha256((root.parent/x['file']).read_bytes()).hexdigest()==x['sha256']} for x in previous['fixes'] if x.get('sha256')]
assert all(x['same_sha256'] for x in unchanged)
features=[
    {'question':'1. Calendar API / MySQL','status':'IMPLEMENTED + PREVIOUS_PASS_INTEGRATION; NOT_REACHED_THIS_UTTERANCE',
     'finding':'PlanningContextReader calls authenticated planning.context → GET /internal/tool-execution/planning-context. Backend CalendarRepository SELECTs real personal_events/tasks/plans by owner, expands recurrence/exceptions, returns busy occurrences and a source version. This request had no valid period, so reader returned after Memory; no Calendar HTTP request occurred.',
     'source':['app/personal_assistant/planning_context.py:103','../BE/src/modules/calendar/tool-execution.controller.ts:625','../BE/src/modules/calendar/calendar.repository.ts:137']},
    {'question':'2. Free-time calculation','status':'IMPLEMENTED + VERIFIED_WITH_REAL_CONTEXT',
     'finding':'Half-open aware intervals; merge/subtract busy and forbidden intervals from allowed windows. Required periods/windows intersect availability. Old/cancelled recurrence occurrences are handled by Backend occurrence expansion. No fake Calendar data.',
     'source':['app/personal_assistant/planning_engine.py:38','app/personal_assistant/planning_engine.py:48','app/personal_assistant/planning_engine.py:285']},
    {'question':'3. Memory / habits','status':'READ_IMPLEMENTED_AND_LIVE_PASS; PERSONALIZATION_PARTIAL',
     'finding':'This request really read Memory: wake_time=06:00, sleep_time absent. Four habit items exist. Exact goal-content match is required to pick one activity habit, and explicit user preference overrides it. Existing habit strings are not automatically busy Calendar events. In calendar-only fallback, partial daily bounds can be ignored; prior diagnostic could allocate 00:00–04:30.',
     'source':['app/personal_assistant/planning_context.py:44','app/personal_assistant/planning.py:284','app/personal_assistant/planning_engine.py:292']},
    {'question':'4. Automatic session allocation without exact hours','status':'IMPLEMENTED + PREVIOUS_PASS_INTEGRATION; PARTIAL_THIS_UTTERANCE',
     'finding':'Plan84/85 and previous live busy-control proved allocation without supplied start/end clocks. Current natural one-month request produced a real incomplete draft, zero slots, and clarification rather than automatic 10-session proposal.',
     'source':['app/personal_assistant/planning_engine.py:259','app/personal_assistant/planning_engine.py:398']},
    {'question':'5. Required data','status':'CONDITIONAL_REQUIREMENTS',
     'finding':'A grounded goal/activity and display title (can derive from activity); a resolvable start/end period (or supported deadline/frequency derivation); total count or weekly frequency unless explicit activities supply sessions; timezone from Server; valid owner/device/session. Duration is required by understanding contract for an exact request, but allocator can propose its 30-minute default and mark it proposed. Wake/sleep bounds are required in ordinary lifestyle mode, but explicit allowed windows/periods or the existing preference fallback permit calendar-only allocation. Priority, exact session hours and a separate deadline are not universally required. Saving additionally requires feasible slots, current context/version, authenticated confirmation, authorization and verified receipt/readback.',
     'source':['app/personal_assistant/understanding.py:167','app/personal_assistant/planning_engine.py:187','app/personal_assistant/planning_engine.py:292','app/personal_assistant/planning.py:391']},
    {'question':'6. Allocation algorithm','status':'IMPLEMENTED_GREEDY_HEURISTIC_NOT_GLOBAL_OPTIMIZER',
     'finding':'Create activities; rank priority/deadline; enumerate fitting contiguous candidates; rank preferred-period match, habit-time match, daily load, weekly load, earliest start. Pick minimum, subtract chosen slot, continue. If incomplete, retry with more constrained/longer activities first. This is Python scheduling, not Gemma generating calendar times, and has no global-optimality guarantee.',
     'source':['app/personal_assistant/planning_engine.py:237','app/personal_assistant/planning_engine.py:377','app/personal_assistant/planning_engine.py:409','app/personal_assistant/planning_engine.py:440']},
    {'question':'7. Insufficient availability','status':'IMPLEMENTED_WITH_LIMITATIONS',
     'finding':'Missing data → clarification. Soft preferences can fall back outside preferred hours and warn; hard windows cannot. Incomplete allocation keeps unscheduled sessions and asks to change dates/windows/deadline/duration. Engine may prepare a separately confirmed conflict alternative; >30% conflicts warn. It does not silently save overlaps or auto-extend deadlines. prepare_commit rechecks current context and retained slots. The calendar-only fallback with incomplete habits can choose unsuitable overnight hours.',
     'source':['app/personal_assistant/planning.py:315','app/personal_assistant/planning.py:391','app/personal_assistant/planning.py:517','app/personal_assistant/planning_engine.py:440']},
]
report={'status':'READ_ONLY_AUDIT_COMPLETE; NEW_NATURAL_CASE_PARTIAL_NO_ALLOCATION',
    'source':'E:/learn/AI_Project/cap1; tichhopv9','application_diff':'+0/-0','source_hash_checks':unchanged,
    'auth':run['auth'],'questions':features,
    'real_case':{'input':t['input'],'context_user_history':t['context_user_history'],
        'path':t['path'],'calls':t.get('calls'),'finish_reason':t.get('finish_reason'),
        'normalized':t.get('normalized'),'draft':draft,'reply':t['reply'],
        'backend_business_calls':t.get('backend',[]),'ttft_ms':t.get('ttft_ms'),
        'gemma_ms':t.get('gemma_ms'),'workflow_ms':t.get('workflow_ms'),'total_ms':t['total_ms'],
        'usage':t.get('usage'),'calendar_api_called':any(b['path'].endswith('planning-context') for b in t.get('backend',[])),
        'slot_count':len(draft['slots']) if draft else 0,'confirmation':False,'mutation':False,
        'mysql_comparison':'No new proposed sessions, so busy-vs-proposed comparison is NOT_APPLICABLE, not a PASS. SQL before/after for existing plans84/85/tasks/events/receipts is unchanged.',
        'first_incomplete_boundary':'Real Gemma omitted the user period phrase trong một tháng; arguments contain no period_text/start/end. The original phrase remains in source_text. Workflow retained 10 sessions and 60 minutes, then asked for start/end dates and missing bedtime.',
        'pending_note':'Real PlanningEngine draft revision1 in an authenticated integration runner; no Backend prepared write proof/pending commit and no device E2E claim.'},
    'previous_real_evidence':{'report':'../31l24c4-planning-business/report.html',
        'plan84_busy_occurrences':6,'plan85_busy_occurrences':5,'saved_sessions_checked':14,'overlap_count':0,
        'live_control':'Event645 busy 01/01/2027 14:00–15:30; real Gemma/workflow proposed 15:30–17:00. Not confirmed, no mutation.'},
    'not_proven_or_not_implemented':[
        'Current exact natural request did not resolve a one-month period and did not generate 10 slots.',
        'Full semantic habit matching is not implemented by the inspected exact-content activity-habit selector.',
        'No complete overnight-safety personalization when only one daily habit boundary exists.',
        'No global optimality guarantee; no automatic deadline extension without user instruction.',
        'A separate active TOEIC plan85 already exists; matching_existing_plan guard may block a later same-goal CREATE after missing bounds are supplied. Not reached in this run.'],
    'no_changes':['No application edits, new router/engine, credential changes, service restart, model probe matrix, regression run, confirmation or business mutation.']}
(p/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
body='<meta charset="utf-8"><title>Planning V9 business audit</title><style>body{font:15px system-ui;margin:30px}pre{white-space:pre-wrap;overflow-wrap:anywhere}td,th{border:1px solid #aaa;padding:9px;vertical-align:top}table{border-collapse:collapse}</style><h1>Planning V9 — audit read-only</h1><p>Ca tự nhiên: đúng tool, draft thiếu ngày và giờ ngủ; chưa phân bổ 10 buổi. Không mutation.</p><p><a href="NATURAL-MONTH-AUDIT-live-request.json">Request Gemma thật</a> · <a href="NATURAL-MONTH-AUDIT-live-sse.txt">Raw SSE</a> · <a href="authenticated-run.json">Toàn bộ trace</a> · <a href="sql-readback.json">SQL readback</a></p><table><tr><th>Câu hỏi</th><th>Trạng thái</th><th>Kết quả</th></tr>'
for f in features:body+='<tr>'+''.join('<td>'+html.escape(f[k])+'</td>' for k in ('question','status','finding'))+'</tr>'
body+='</table><h2>Trace ca thật và phạm vi bằng chứng</h2><pre>'+html.escape(json.dumps({k:v for k,v in report.items() if k!='questions'},ensure_ascii=False,indent=2))+'</pre>'
(p/'report.html').write_text(body,encoding='utf-8')
print(json.dumps({'case_status':report['status'],'reply':t['reply'],'slot_count':report['real_case']['slot_count'],
    'backend_calls':[b['path'] for b in t.get('backend',[])],'source_unchanged':all(x['same_sha256'] for x in unchanged)},ensure_ascii=False))
