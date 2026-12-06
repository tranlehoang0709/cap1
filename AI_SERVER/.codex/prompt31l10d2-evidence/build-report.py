"""Build scoped evidence; no network, model calls, or database writes."""
import ast
import difflib
import hashlib
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path

OUT=Path(__file__).parent
ROOT=OUT.parents[1]
REPO=ROOT.parent
BEFORE=ROOT/'.codex/prompt31l10d2-before'

def read(name):
    path=OUT/name
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}

def write(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8')

final=read('native-final.json')
resumed=read('native-final-resume.json')
final={**final,'cases':final.get('cases',[])+resumed.get('cases',[]),
       **({'db_after':resumed['db_after']} if 'db_after' in resumed else {})}
prior=read('native-remaining.json')
core=read('native-cancel.json')
python=read('python-targeted.json')
previous=json.loads((BEFORE/'planning-runtime-baseline.json').read_text(encoding='utf-8'))
required={'rename','start_day','session_time','increase','decrease','cancel_session','cancel_remaining'}
accepted={c.get('case') for c in final.get('cases',[]) if c.get('acceptance')=='PASS_NATIVE_EXECUTION'}
completed=required<=accepted and resumed.get('status')=='PASS_NATIVE_BACKEND_MYSQL_CRUD_FINAL_RESUMED'

files=[('AI_SERVER/app/personal_assistant/tool_registry.py','tool_registry.py','production'),
       ('AI_SERVER/app/personal_assistant/planning_semantic.py','planning_semantic.py','production'),
       ('AI_SERVER/app/services/planning_voice.py','planning_voice.py','production'),
       ('AI_SERVER/app/services/calendar_voice.py','calendar_voice.py','production'),
       ('AI_SERVER/tests/test_native_planning_31l10d2.py',None,'test')]
if (BEFORE/'AGENTS.md').exists():files.append(('AGENTS.md','AGENTS.md','policy'))
changes=[];patch=[]
for file,snapshot,kind in files:
    path=REPO/file
    old=(BEFORE/snapshot).read_text(encoding='utf-8') if snapshot else ''
    new=path.read_text(encoding='utf-8')
    matcher=difflib.SequenceMatcher(None,old.splitlines(),new.splitlines(),autojunk=False)
    added=deleted=0;lines=[]
    for tag,i,j,k,l in matcher.get_opcodes():
        if tag!='equal':
            deleted+=j-i;added+=l-k;lines.extend(range(k+1,max(k+2,l+1)))
    functions=[]
    if path.suffix=='.py':
        def visit(node,prefix=''):
            for child in ast.iter_child_nodes(node):
                if isinstance(child,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
                    name=prefix+child.name
                    if not isinstance(child,ast.ClassDef) and any(child.lineno<=n<=child.end_lineno for n in lines):
                        functions.append({'name':name,'line':child.lineno})
                    visit(child,name+'.')
        visit(ast.parse(new.lstrip('\ufeff')))
    changes.append({'file':file,'kind':kind,'added':added,'deleted':deleted,
        'first_changed_line':min(lines) if lines else None,'functions':functions,
        'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    patch.extend(difflib.unified_diff(old.splitlines(keepends=True),new.splitlines(keepends=True),fromfile='a/'+file,tofile='b/'+file))
(OUT/'31l10d2.patch').write_text(''.join(patch),encoding='utf-8')
write('changes.json',changes)

# Count recorded new calls once despite checkpoint/archive copies.
calls={};metrics={}
for path in sorted(OUT.glob('native-*.json')):
    record=json.loads(path.read_text(encoding='utf-8-sig'))
    for item in record.get('raw_inference',[]):metrics[item['request']]=item
    for case in record.get('cases',[]):
        if not case.get('calls') or 'elapsed_ms' not in case or case.get('selection','').startswith('INJECTED'):continue
        identity=json.dumps({k:case.get(k) for k in ('input','calls','elapsed_ms','usage')},ensure_ascii=False,sort_keys=True)
        calls[hashlib.sha256(identity.encode()).hexdigest()]={'evidence':path.name,**case}
timings=[]
for path in OUT.glob('wire-*-sse.txt'):
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith('data:') and line[5:].strip()!='[DONE]':
            payload=json.loads(line[5:])
            if payload.get('timings'):timings.append({'evidence':path.name,**payload['timings']})
selection={'expected_business_tool':0,'clarification':0,'different_tool':0,'validation_error':0}
for case in calls.values():
    names=[c['name'] for c in case['calls']]
    if names==['clarification_request']:selection['clarification']+=1
    elif len(names)==1 and names[0] in case.get('expected','').split('|'):selection['expected_business_tool']+=1
    else:selection['different_tool']+=1
    if any(r.get('status')=='validation_error' for r in case.get('result',[])):selection['validation_error']+=1

executions={c['case']:c for c in final.get('cases',[]) if c.get('case','').endswith('_execution')}
def stage(name):
    result=executions.get(name+'_execution',{})
    accepted=any(c.get('case')==name and c.get('acceptance')=='PASS_NATIVE_EXECUTION' for c in final.get('cases',[]))
    ok=bool(accepted and result.get('business',{}).get('status')=='SUCCESS' and result.get('receipt',{}).get('status')=='SUCCESS')
    return 'PASS_NATIVE_E2E_FIXTURE' if ok else ('FAIL_OR_PENDING' if final.get('status') else 'PENDING')

matrix=[
 {'feature':'CREATE đầy đủ','status':'PASS_NATIVE_E2E_FIXTURE','evidence':'native-crud.json + native-cancel.json + plan15-mysql.json: plan 15, 5 sessions, actual model call, confirmation, committed result/readback'},
 {'feature':'CREATE nhiều lượt + đúng khoảng ngày','status':'PASS_NATIVE_E2E_FIXTURE' if completed or final.get('create_readback',{}).get('end_date')=='2027-02-14' else 'FAIL_OR_PENDING','evidence':'native-final.json: real captured clarification history restored; NEW actual Gemma call, proposal, fixture confirmation and Backend/MySQL. History restoration alone is not an E2E pass.'},
 {'feature':'READ danh sách / buổi / tiến độ / deadline / buổi tiếp theo','status':'PASS_GEMMA_RUNTIME_READ','evidence':'31L.10D.1 list baseline; native-crud-resume.json sessions; native-remaining.json progress/deadline/next_session. A default summary does contain actual progress; next_session is checked separately.'},
 {'feature':'UPDATE deadline, giữ lịch','status':'PASS_NATIVE_E2E_FIXTURE','evidence':'native-crud-resume.json: immediate receipt SUCCESS, end_date=2027-01-20; sessions unchanged'},
 *[{'feature':label,'status':stage(key),'evidence':'native-final.json: '+key+', immediate receipt and field assertions/readback'} for key,label in
    [('rename','UPDATE tên'),('start_day','UPDATE ngày bắt đầu'),('session_time','UPDATE một buổi'),('increase','UPDATE tăng số buổi'),('decrease','UPDATE giảm số buổi'),('cancel_session','DELETE một buổi'),('cancel_remaining','DELETE phần còn lại')]],
 {'feature':'Sắp xếp lại lịch','status':'PASS_NATIVE_E2E_FIXTURE' if any(c.get('case')=='reschedule_execution' and c.get('receipt',{}).get('status')=='SUCCESS' for c in prior.get('cases',[])) else 'FAIL_OR_PENDING','evidence':'native-remaining.json: actual plan_update_proposal, confirmation, receipt and linked session readback'},
 {'feature':'Nhắc 3 ngày/1 ngày; hủy reminder liên quan','status':'PASS_TEST + PASS_INTEGRATION_STORAGE','evidence':'D.1 shared deadline-warning tests/integration; plan15/16/17 reminder/delivery readback. Actual proactive WEB/VOICE delivery NOT TESTED.'},
 {'feature':'3 buổi bỏ lỡ; >30% xung đột; progress/completed preservation','status':'PASS_TEST + REUSED_INTEGRATION','evidence':'D.1 tests and real fixtures 12/14 reused; no Backend rule change in D.2. No invented delivery PASS.'},
 {'feature':'Xiaozhi','status':'XIAOZHI_E2E_PENDING','evidence':'Stopped development services were restored from the workspace after tests. No real-device Planning acceptance or active write-grant READY claim.'}]

protected_before=read('protected-before.json');protected_after=read('protected-after.json')
protection={k:bool(protected_after and protected_before.get(k)==protected_after.get(k)) for k in ('schema_hash','protected_event_hash','protected_plan10_hash')}
final_success=[c['elapsed_ms'] for c in final.get('cases',[]) if 'elapsed_ms' in c and
               (c.get('acceptance')=='PASS_NATIVE_EXECUTION' or c.get('case')=='create')]
totals={kind:{'added':sum(c['added'] for c in changes if c['kind']==kind),
              'deleted':sum(c['deleted'] for c in changes if c['kind']==kind)} for kind in ('production','test','policy')}
count=re.search(r'(\d+) passed',python.get('stdout',''))
report={
 'milestone':'31L.10D.2','recorded_at':datetime.now(timezone.utc).isoformat(),
 'status':'PASS_NATIVE_CORE_CRUD_FIXTURE; XIAOZHI_E2E_PENDING' if completed else 'PARTIAL_NATIVE_PLANNING; XIAOZHI_E2E_PENDING',
 'reuse':'Existing Provider/Required/Registry/Semantic Bridge/Calendar normalization/Planning Engine/saved-plan confirmation/receipt/readback. No new engine/router/classifier.',
 'root_causes':[
  'Native schema exposed internal Temporal (raw/date/time) and allocator schedule structures; now quoted dates and minimal period facts, converted/validated on Server.',
  'Missing model boundaries/counts were not recovered from unambiguous user evidence; one day was incorrectly reused as both range ends.',
  'A repeated range end in deadline shortened the date-range by one day. Only independently verified duplicate range-end evidence is projected back to end; separate deadline remains.',
  'Equivalent target_query/reference_text aliases were treated as conflicts; an explicit reference name required an unnecessary prior read.',
  'Scope/session evidence was required twice. Existing cancellation parser and grounded scope already verify scope/number; quoted clock facts reuse Calendar parser. A quoted query alias is only a lookup candidate; verified totals can be projected out of a paraphrased scope field.',
  'Calendar clarification user-evidence boundary was not used by Planning. It is now shared; assistant statements never become user facts or execution evidence.'
 ],
 'tests':{'python_passed':int(count[1]) if count else None,'python_exit_code':python.get('exit_code'),'safety_xfail':3,
          'backend':'82 PASS / 12 suites + build PASS reused from D.1; no Backend source change or full regression in D.2',
          'python_compile':read('python-compile.json')},
 'acceptance':matrix,'source_totals':totals,'changes':changes,
 'runtime':read('runtime-final-state.json'),
 'authorization':{'scope':'planning.commit only; owner 9/device 6, authenticated session. Finite fixture test batches; no production grant. No manual per-payload bypass.',
                  'final_state':read('grant-revoked.json')},
 'protected_data':{'tables':protected_after.get('tables'),'checks':protection,'before':protected_before,'after':protected_after},
 'native_calls':list(calls.values()),'native_request_count_with_completed_evidence':len(calls),
 'request_stage_counts':selection,
 'final_run':{'initial_status':read('native-final.json').get('status'),'resumed_status':resumed.get('status'),
              'accepted_mutations':sorted(accepted),'evidence':['native-final.json','native-final-resume.json']},
 'stream_metrics':list(metrics.values()),'llama_timings':timings,
 'latency_final_success_ms':{'minimum':min(final_success) if final_success else None,
     'maximum':max(final_success) if final_success else None,
     'scope':'Actual Gemma request through proposal response; confirmation/user wait and physical TTS are excluded. One model inference per decision; Server terminal results are not rephrased by a second inference.'},
 'latency_note':'elapsed_ms includes actual model + adapter/workflow. first_generation_delta_ms is first nonempty native SSE delta, not TTS/playback. Queue not independently measured. Replayed history is identified separately.',
 'remaining_limits':[
  'A recorded incomplete CREATE selected UPDATE incorrectly. No keyword fix, model/system-prompt tuning, or forced function selection was added.',
  'A READ with history copied an old period_text absent from the current question; validator rejected it. Standalone named reads work; this historical scope case remains FAIL.',
  'The original “Giảm kế hoạch ... còn tổng cộng 3 buổi” selected QUERY. The alternative decrease utterance is recorded separately; no retry is counted as success for the original input.',
  'Legacy Calendar parser did not understand the exact minute wording “16 giờ 30 chiều”; no new intent regex/parser was added. Supported HH:MM variant is checked separately.',
  'The existing Engine proposes 30-minute durations labelled đề xuất when duration is absent; this is an existing proposal rule, not a claimed user fact.',
  'Three global text-only safety xfails remain; no comprehensive free-text execution safety claim.',
  'Native fixture acceptance is not physical Xiaozhi E2E; proactive WEB/VOICE not accepted without delivery evidence.'
  ,'Native pending_response planning_arguments has targeted-test evidence; the real multi-turn case used a clarification-history continuation, not that pending patch branch.'
 ],
 'next':'31L.10E is the next scope; do not silently implement Task here. Complete device acceptance separately.'}
write('acceptance.json',report)
baseline={**previous,'milestone':'31L.10D.2','recorded_at':report['recorded_at'],'status':report['status'],
 'previous_baseline':'../../.codex/prompt31l10d2-before/planning-runtime-baseline.json',
 'tests':report['tests'],'acceptance':matrix,'native_d2_evidence':'../../.codex/prompt31l10d2-evidence/acceptance.json',
 'source_sha256':{c['file']:c['sha256'] for c in changes},
 'authorization':report['authorization'],'runtime':report['runtime'],'remaining':report['remaining_limits']}
baseline['native_smoke']={'method':'Required Tool Calling + real Gemma / dispatcher / isolated Backend and MySQL',
    'full_create_plan':'15','final_fixture_plan':final.get('plan_id'),'final_status':report['final_run'],
    'evidence':['../../.codex/prompt31l10d2-evidence/native-final.json','../../.codex/prompt31l10d2-evidence/native-final-resume.json'],
    'history':'A real earlier clarification is restored as conversation history, not as an operation or execution proof; the continuation tool call is newly generated.'}
baseline['fixtures']={**previous.get('fixtures',{}),'plan15':'Actual Native core CRUD; final cancelled.',
    'plan16':'Actual Native continuation CREATE before range-end role fix; later reschedule verified; cleanup via authorized fixture workflow, not counted Native DELETE.',
    'final':{'plan_id':final.get('plan_id'),'status':final.get('status'),'evidence':'native-final.json'}}
(ROOT/'docs/native-tool-calling/planning-runtime-baseline.json').write_text(json.dumps(baseline,ensure_ascii=False,indent=2),encoding='utf-8')
escape=lambda x:html.escape(str(x))
rows=''.join('<tr>'+''.join('<td>'+escape(row.get(k,''))+'</td>' for k in ('feature','status','evidence'))+'</tr>' for row in matrix)
file_rows=''.join('<tr><td>'+escape(c['file'])+'</td><td>'+escape(c['kind'])+'</td><td>+'+str(c['added'])+' / −'+str(c['deleted'])+'</td><td>'+escape(c['functions'])+'</td></tr>' for c in changes)
call_rows=''.join('<tr><td>'+escape(c.get('input'))+'</td><td><pre>'+escape(c.get('calls'))+'</pre></td><td><pre>'+escape(c.get('result'))+'</pre></td><td>'+escape(c.get('elapsed_ms'))+'</td><td>'+escape(c.get('evidence'))+'</td></tr>' for c in calls.values())
body='<!doctype html><html lang="vi"><meta charset="utf-8"><title>31L.10D.2 Native Planning</title><style>body{font:15px system-ui;max-width:1500px;margin:30px auto;padding:20px}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{border:1px solid #bbb;padding:8px;vertical-align:top}pre{white-space:pre-wrap;overflow-wrap:anywhere}th{background:#eee}</style>'
body+='<h1>31L.10D.2 — Native Planning CRUD</h1><p>'+escape(report['status'])+'</p><p>'+escape(report['tests'])+'</p><p>Latency: '+escape(report['latency_final_success_ms'])+'</p>'
body+='<h2>Nguyên nhân và phạm vi sửa</h2><ul>'+''.join('<li>'+escape(s)+'</li>' for s in report['root_causes'])+'</ul>'
body+='<h2>Ma trận</h2><table><tr><th>Nghiệp vụ</th><th>Trạng thái</th><th>Bằng chứng</th></tr>'+rows+'</table>'
body+='<h2>Diff riêng</h2><p>'+escape(totals)+' — <a href="31l10d2.patch">Patch</a> / <a href="acceptance.json">JSON evidence</a></p><table><tr><th>File</th><th>Loại</th><th>Thêm/xóa</th><th>Hàm và dòng</th></tr>'+file_rows+'</table>'
body+='<h2>Hội thoại thử nghiệm nguyên văn</h2><p>Chỉ fixture; có cả lỗi trước sửa. Không tính injected cleanup hoặc phục hồi lịch sử đơn thuần là Native E2E.</p><table><tr><th>Input</th><th>Tool/arguments</th><th>Workflow response</th><th>ms</th><th>Evidence</th></tr>'+call_rows+'</table>'
body+='<h2>Giới hạn còn lại</h2><ul>'+''.join('<li>'+escape(s)+'</li>' for s in report['remaining_limits'])+'</ul><pre>'+escape(report['protected_data'])+'</pre></html>'
(OUT/'report.html').write_text(body,encoding='utf-8')
print(json.dumps({'status':report['status'],'source_totals':totals,'calls':len(calls),'tests':report['tests']},ensure_ascii=False))
