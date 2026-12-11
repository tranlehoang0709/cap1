"""Read-only reconstruction from captured real requests/results; no model or DB writes."""
import json,sys,html
from dataclasses import replace
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from app.models.llm import ConversationKey
from app.models.backend import DevicePersonalMemoryResult
from app.personal_assistant.planning_context import _memory
from app.personal_assistant.planning_engine import PlanningContext,Interval,allocate,subtract,PERIODS
from app.personal_assistant.planning_semantic import PlanningSemantic,_PlanningDetails
from app.personal_assistant.schema import Analysis,Entities,Interpretation

OUT=Path(__file__).parent;OLD=OUT.parent/'31l24c3-planning-v9'
read=lambda path:json.loads(path.read_text(encoding='utf-8-sig'))
zone=ZoneInfo('Asia/Ho_Chi_Minh')
dt=lambda text:datetime.fromisoformat(text.replace('Z','+00:00'))
interval=lambda row:Interval(dt(row['starts_at']),dt(row['ends_at']))
local=lambda i:{'start':i.start.astimezone(zone).isoformat(),'end':i.end.astimezone(zone).isoformat()}
names={str(row['id']):row['title'] for row in read(OUT/'busy-sql-readback.json')['rows']}
report={'source':'cap1/tichhopv9; application source unchanged in 31L.24C.4','cases':[]}
allocations={}
for label,path,turnid,snapshot in [
    ('Python 84',OLD/'python-success-run.json','MULTI-CONFIRM','draft_before'),
    ('TOEIC 85',OLD/'authenticated-run.json','FULL-CONFIRM','draft_before'),
    ('Live busy control',OUT/'authenticated-run.json','BUSY-CONTROL','draft_after')]:
    run=read(path);turn=next(t for t in run['turns'] if t['id']==turnid)
    captured=turn[snapshot]
    summary=next(b['output'] for b in turn['backend'] if b['path'].endswith('planning-context'))
    memory=next(b['output'] for b in turn['backend'] if b['path'].endswith('personal-memory'))
    facts=_memory(DevicePersonalMemoryResult.model_validate(memory))
    raw=Analysis.model_validate_json(json.dumps(captured['analysis']));op=raw.operations[0]
    op.entities=Entities.model_validate(op.entities.model_dump(exclude_none=True,exclude_defaults=True))
    normalized,schedule=PlanningSemantic.validate_proposal(Interpretation(scope='pa',operations=[op]),
        _PlanningDetails.model_validate(op.planning or {'planning_type':'date_range'}),op.source_text,
        raw.reference_time,raw.timezone,raw.model)
    context=PlanningContext(ConversationKey(run['auth']['owner'],run['auth']['session'],run['auth']['device']),
        busy=tuple(interval(o) for o in summary['occurrences']),tasks=tuple(summary['tasks']),
        plans=tuple(summary['plans']),source_version=summary['version'],**facts)
    result=allocate(normalized.operations[0],schedule,context,reference=raw.reference_time,zone=zone)
    expected=sorted((dt(s['interval']['start']),dt(s['interval']['end'])) for s in captured['slots'])
    actual=sorted((s.interval.start,s.interval.end) for s in result.slots)
    assert actual==expected, 'Reconstruction differs from real draft: '+label
    busy=[{'event_id':o['key'].split('@')[0],'occurrence_key':o['key'],
        'current_sql_title':names.get(o['key'].split('@')[0]),**local(interval(o))} for o in summary['occurrences']]
    slots=[]
    for s in result.slots:
        assert all(s.interval.intersection(b) is None for b in context.busy)
        slots.append({'activity':s.activity.key,**local(s.interval),'duration_minutes':s.duration_minutes,
            'preferred_period_match':s.preference_match,'chosen_from_free_interval':local(s.source_free_interval)})
    entry={'case':label,'source_trace':str(path.relative_to(ROOT)),
        'context_api':'GET /internal/tool-execution/planning-context',
        'raw_context_rows':{k:len(summary[k]) for k in ('events','tasks','plans','occurrences','blockers')},
        'period':local(result.period),'busy_occurrences':busy,'slots':slots,
        'allocation_reconstructed_exactly':True,'overlap_count':0,
        'free_after_allocation':[local(i) for i in result.free],
        'memory':{'endpoint':'POST /internal/devices/personal-memory','item_count':len(memory['items']),
            'habit_count':len(facts['habits']),'preference_count':len(facts['preferences']),
            'wake_time':str(facts['wake_time']) if facts['wake_time'] else None,
            'sleep_time':str(facts['sleep_time']) if facts['sleep_time'] else None,
            'applied_habit':result.applied_habit,'optional_preferences':list(result.optional_preferences),
            'explicit_user_preference':op.entities.preferred_period,
            'partial_daily_bounds_used_as_hard_window':False},
        'missing':list(result.missing),'unscheduled':list(result.unscheduled),'preference_misses':list(result.preference_misses)}
    if label=='Live busy control':
        event645=next(b for b in busy if b['event_id']=='645')
        assert slots and slots[0]['start']==event645['end']
        assert not any(b['method']=='POST' and b['path'].endswith('planning-commit') for b in turn['backend'])
        assert run['sql_before']['plans']==run['sql_after']['plans']
        assert run['sql_before']['tasks']==run['sql_after']['tasks']
        assert run['sql_before']['events']==run['sql_after']['events']
        entry.update(input=turn['input'],native_calls=turn['calls'],reply=turn['reply'],
            total_ms=turn['total_ms'],ttft_ms=turn.get('ttft_ms'),usage=turn.get('usage'),
            mutation=False,confirmation=False,status='PASS_NATIVE_PROPOSAL_ALLOCATION_ONLY',
            existing_python_event645_avoided=True,plan84_85_unchanged=True)
    report['cases'].append(entry)
    allocations[label]=(normalized.operations[0],schedule,context,raw.reference_time)

# Additional read-only allocator diagnostics on the SAME real busy context.
# These are not additional Gemma/runtime or mutation acceptance cases.
op,schedule,context,reference=allocations['Live busy control']
large=op.model_copy(deep=True);large.entities.duration_minutes=270
soft=allocate(large,schedule,context,reference=reference,zone=zone)
hard=allocate(large,replace(schedule,required_period='AFTERNOON'),context,reference=reference,zone=zone)
impossible=op.model_copy(deep=True);impossible.entities.duration_minutes=1500
no_fit=allocate(impossible,schedule,context,reference=reference,zone=zone)
assert soft.feasible and soft.preference_misses and not hard.feasible and hard.unscheduled
assert not no_fit.feasible and no_fit.unscheduled
assert all(s.interval.intersection(b) is None for s in soft.slots for b in context.busy)
report['read_only_allocator_diagnostics']={
    'level':'ALLOCATOR_ONLY_WITH_CAPTURED_REAL_BUSY_CONTEXT; not another Gemma E2E test',
    'soft_270_minutes':{'feasible':soft.feasible,'slots':[local(s.interval) for s in soft.slots],
        'preference_misses':list(soft.preference_misses)},
    'hard_afternoon_270_minutes':{'feasible':hard.feasible,'unscheduled':list(hard.unscheduled)},
    'no_1500_minute_contiguous_slot':{'feasible':no_fit.feasible,'unscheduled':list(no_fit.unscheduled)},
    'limitation':'With missing bedtime and explicit preference, current calendar-only branch does not enforce the known wake time. Soft preference fallback can allocate at 00:00. No claim of full lifestyle-aware personalization.'}
report['interpretation']=[
    'Calendar data comes from the authenticated aggregate planning-context API, not a separate Calendar HTTP call. It returns raw master metadata and expanded occurrences; only in-range expanded busy occurrences are subtracted.',
    'Busy titles were not included in historical planning-context responses; displayed titles are annotated from current read-only SQL by matching event IDs.',
    'Allocator subtracts busy windows, enumerates fitting contiguous candidates, ranks preference match then daily load, weekly load and chronological start. Selected intervals are removed before allocating the next session.',
    'Soft preference may fall back outside the preferred period, with a warning. Hard period is intersected with free time; insufficient contiguous time remains unscheduled. Existing PlanningEngine can prepare a conflict alternative when explicitly requested; no automatic overlap is saved.',
    'Memory was read, but no habit matching Python/TOEIC goal was applied and there was no bedtime. Explicit user time-of-day preference took precedence. A habit entry is not automatically converted into a busy Calendar event.',
    'No application changes, old-data mutation, service restart, model change or regression run in this audit. Live control was not confirmed and created no plan/task/event.']
(OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
body='<meta charset="utf-8"><title>31L.24C.4 Planning business logic</title><style>body{font:15px system-ui;margin:30px}pre{white-space:pre-wrap;overflow-wrap:anywhere}td,th{border:1px solid #aaa;padding:8px;vertical-align:top}table{border-collapse:collapse}</style><h1>Planning — lịch bận, giờ trống và Memory</h1><p>Read-only audit + một proposal đối chứng Gemma thật. Không confirmation hoặc mutation.</p>'
for case in report['cases']:
    body+='<h2>'+html.escape(case['case'])+'</h2><h3>Lịch bận đã đọc</h3><table><tr><th>Event</th><th>Tên đối chiếu SQL hiện tại</th><th>Bắt đầu</th><th>Kết thúc</th></tr>'
    for b in case['busy_occurrences']:body+='<tr>'+''.join('<td>'+html.escape(str(b.get(k)))+'</td>' for k in ('event_id','current_sql_title','start','end'))+'</tr>'
    body+='</table><h3>Từng buổi được phân bổ</h3><pre>'+html.escape(json.dumps(case,ensure_ascii=False,indent=2))+'</pre>'
body+='<h2>Khi thiếu giờ trống và giới hạn Personalization</h2><pre>'+html.escape(json.dumps(report['read_only_allocator_diagnostics'],ensure_ascii=False,indent=2))+'</pre><h2>Kết luận và phạm vi bằng chứng</h2><pre>'+html.escape(json.dumps(report['interpretation'],ensure_ascii=False,indent=2))+'</pre>'
(OUT/'report.html').write_text(body,encoding='utf-8')
print(json.dumps({'cases':[{'case':c['case'],'busy':len(c['busy_occurrences']),'slots':len(c['slots']),'overlap':c['overlap_count'],'applied_habit':c['memory']['applied_habit']} for c in report['cases']],
    'control':report['cases'][-1]['reply'],'diagnostics':report['read_only_allocator_diagnostics']},ensure_ascii=False))
