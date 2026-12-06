"""Build the acceptance record from existing evidence. No service/database/model calls."""
from pathlib import Path
from datetime import datetime, timezone
import ast, difflib, hashlib, html, json, re, subprocess

ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).parent
def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(data):return hashlib.sha256(data).hexdigest()
def manifest(folder):
    files=read(folder/'files.json')
    return {name:folder/f'{i}-{Path(name).name}' for i,name in enumerate(files)}

before=manifest(ROOT/'AI_SERVER/.codex/prompt31l10d1-before')
original=manifest(ROOT/'AI_SERVER/.codex/prompt31l10d-before')
new_files=[
 'BE/test/planning-timezone.spec.ts','BE/test/planning-contract.spec.ts','BE/test/planning-receipt.spec.ts','BE/test/planning-query.spec.ts',
 'BE/test/planning-development-authorization.spec.ts','AI_SERVER/tests/test_native_planning_31l10d.py',
 'BE/test/saved-plan-cancellation.spec.ts',
 'AI_SERVER/.codex/prompt31l10d-evidence/runtime-integration.py',
 'AI_SERVER/.codex/prompt31l10d-evidence/planning-db-evidence.cjs',
 'AI_SERVER/.codex/prompt31l10d-evidence/deploy-backend.ps1',
]
files=sorted(set(before)|set(original)|set(new_files))
def baseline(name,snap):
    if name in snap:
        value=snap[name].read_text(encoding='utf-8-sig')
        if snap is before:
            # These late snapshots remain immutable. Reconstruct the start-of-D.1
            # text by reversing only the recorded DTO/RED-test edits made here.
            if name=='BE/src/modules/personal-assistant/dto/personal-assistant.dto.ts':
                value=value.replace("export class AdditionalPlanSessionDto {\n  @IsString() @MinLength(1) @MaxLength(255) title!: string;\n  @IsISO8601() starts_at!: string;\n  @IsISO8601() ends_at!: string;\n}\n\n",'')
                value=value.replace('@ValidateNested({each:true}) @Type(()=>AdditionalPlanSessionDto)\n  additional_sessions?: AdditionalPlanSessionDto[];',
                    '@IsObject({each:true})\n  additional_sessions?: {title:string;starts_at:string;ends_at:string}[];')
            elif name=='BE/src/modules/calendar/tool-execution.dto.ts':
                value=value.replace('SavedPlanSlotDto, AdditionalPlanSessionDto','SavedPlanSlotDto')
                value=value.replace('@ValidateNested({each:true}) @Type(()=>AdditionalPlanSessionDto)\n  additional_sessions?: AdditionalPlanSessionDto[];',
                    '@IsObject({each:true})\n  additional_sessions?: {title:string;starts_at:string;ends_at:string}[];')
            elif name=='AI_SERVER/tests/test_native_planning_31l10d.py':
                value=value.split('\ndef test_reschedule_explicit_period_does_not_require_unrelated_sleep_habits')[0]+'\n'
            elif name=='BE/test/planning-commit.spec.ts':
                result=subprocess.run(['git','show','HEAD:'+name],cwd=ROOT,capture_output=True)
                if result.returncode==0:value=result.stdout.decode('utf-8-sig')
        return value
    result=subprocess.run(['git','show','HEAD:'+name],cwd=ROOT,capture_output=True)
    return result.stdout.decode('utf-8-sig') if result.returncode==0 else ''
def scoped(text,name):
    # Preserve concurrent Memory work in real source/raw diff, exclude it only from Planning attribution.
    if name.endswith('tool_registry.py'):
        text=''.join(line for line in text.splitlines(keepends=True)
            if "description += '. Update only personal information, addressing, or habits." not in line)
    return text
def symbols(text,name,changed):
    if name.endswith('.py'):
        result=[]
        class Visitor(ast.NodeVisitor):
            def __init__(self):self.stack=[]
            def visit_ClassDef(self,node):
                self.stack.append(node.name);self.generic_visit(node);self.stack.pop()
            def visit_FunctionDef(self,node):
                end=getattr(node,'end_lineno',node.lineno)
                if any(node.lineno<=line<=end for line in changed):result.append({'function':'.'.join([*self.stack,node.name]),'line':node.lineno})
                self.stack.append(node.name);self.generic_visit(node);self.stack.pop()
            visit_AsyncFunctionDef=visit_FunctionDef
        Visitor().visit(ast.parse(text));return result
    declarations=[]
    pattern=re.compile(r'^\s*(?:(?:export|private|public|static|async)\s+)*(?:function\s+)?([A-Za-z_]\w*)\s*\(')
    rows=text.splitlines()
    for i,line in enumerate(rows,1):
        found=pattern.match(line)
        if found and found[1] not in {'if','for','while','switch','catch','return','it','describe','expect','param'}:
            declarations.append({'function':found[1],'line':i})
        declaration=re.match(r'^\s*export\s+(?:class|const)\s+(\w+)',line)
        if declaration:declarations.append({'function':declaration[1],'line':i})
    return [d for index,d in enumerate(declarations) if any(d['line']<=line<(
        declarations[index+1]['line'] if index+1<len(declarations) else len(rows)+1) for line in changed)]
def diff(scope,snap):
    patch=[];raw=[];records=[]
    for name in sorted(set(snap)|set(new_files)):
        path=ROOT/name
        if not path.is_file():continue
        old=baseline(name,snap);current=path.read_text(encoding='utf-8-sig')
        if old==current:continue
        raw.extend(difflib.unified_diff(old.splitlines(True),current.splitlines(True),fromfile='before/'+name,tofile='after/'+name))
        left,right=scoped(old,name),scoped(current,name)
        if left==right:continue
        changes=list(difflib.unified_diff(left.splitlines(True),right.splitlines(True),fromfile='before/'+name,tofile='after/'+name))
        patch.extend(changes)
        opcodes=difflib.SequenceMatcher(a=left.splitlines(),b=right.splitlines()).get_opcodes()
        lines={i+1 for tag,a,b,c,d in opcodes if tag!='equal' for i in range(c,d)}
        kind='test' if '/test' in name or name.endswith('.spec.ts') else 'operations' if '/.codex/' in name else 'policy' if name=='AGENTS.md' else 'production'
        records.append({'file':name,'kind':kind,'added':sum(l.startswith('+') and not l.startswith('+++') for l in changes),
          'deleted':sum(l.startswith('-') and not l.startswith('---') for l in changes),
          'first_changed_line':min(lines,default=1),'functions':symbols(current,name,lines),
          'sha256':sha(path.read_bytes()),'baseline':'snapshot' if name in snap else 'HEAD or new file'})
    (OUT/(scope+'.patch')).write_text(''.join(patch),encoding='utf-8')
    (OUT/(scope+'-worktree.patch')).write_text(''.join(raw),encoding='utf-8')
    return records

changes=diff('31l10d1',before)
cumulative=diff('31l10d-cumulative',original)
all_runs=[]
for path in OUT.glob('runtime-integration-31l10d1*.json'):
    run=read(path)
    all_runs.append({'file':path.name,'fixture':run.get('fixture_plan_id'),'status':run.get('status'),
        'cases':len(run.get('cases',[])),'run':run})
crud=read(OUT/'runtime-integration-31l10d1.json')
assert crud['status']=='PASS_INTEGRATION' and crud['fixture_plan_id']=='14'
successful_previous=next(row for row in all_runs if row['fixture']=='12' and row['status']=='PASS_INTEGRATION')
conflict=next(row for row in all_runs if row['fixture']=='14' and any(c['case']=='explicit_conflict_execution' for c in row['run']['cases']))
receipt=read(OUT/'receipt-auth-31l10d1.json')
smoke=read(OUT/'native-smoke-31l10d1.json')
python=read(OUT/'python-final-31l10d1.json');backend=read(OUT/'backend-final-31l10d1.json')
assert python['exit_code']==backend['return_code']==0
python_pass=int(re.search(r'(\d+) passed',python['stdout'])[1])
backend_pass=int(re.search(r'Tests:\s+(\d+) passed',backend['stderr'])[1])
backend_suites=int(re.search(r'Test Suites:\s+(\d+) passed',backend['stderr'])[1])
listeners={row['LocalPort']:row['OwningProcess'] for row in read(OUT/'runtime-listeners-31l10d1.json')}
assert read(OUT/'grant-revoked-31l10d1.json')['status']=='PASS_GRANT_REVOKED'
matrix=[
 ('D1-01','Timezone','PASS_TEST + PASS_INTEGRATION','Plan 10 now reads 20/12–26/12; no plan/task/event repair writes. DATE literal; timestamps UTC with local inclusive day projection.'),
 ('D1-02','CREATE','PASS_INTEGRATION','Fixtures 12/14: one plan, five linked sessions/events, confirmation, committed receipt and MySQL readback.'),
 ('D1-03','SELECT','PASS_INTEGRATION + PASS_GEMMA_RUNTIME_READ','Seven attributes tested through dispatcher; actual Gemma selected planning_query; follow-up and local-day reads independently verified. Unscheduled task due time is labelled deadline, not event start.'),
 ('D1-04','UPDATE','PASS_INTEGRATION','Rename, deadline-only (unchanged sessions), start-day shift, one-session time change, 5→6→5 sessions, reschedule open sessions.'),
 ('D1-05','DELETE','PASS_INTEGRATION','One-session and remaining-plan cancellation. Completed task/history retained; future linked events/reminders/deliveries cancelled.'),
 ('D1-06','Planning Engine','PASS_TEST + PASS_INTEGRATION','Reuse existing allocator, context reader and conflict workflow; no parallel engine.'),
 ('D1-07','Progress','PASS_TEST + PASS_INTEGRATION','1/5 completed = 20%; duplicate completion unchanged; partial is not complete; moves/cancellation preserve completed history.'),
 ('D1-08','Deadline','PASS_TEST + PASS_INTEGRATION_STORAGE','Shared reminder storage produces 3-day/1-day WEB/VOICE records; deadline change cancels obsolete pending records. Actual proactive delivery NOT TESTED.'),
 ('D1-09','Conflict checking','PASS_TEST + PASS_INTEGRATION','0/20/30/40% snapshots; >30% warning, generic consent denied; explicit overlap acceptance executed in fixture 14.'),
 ('D1-10','Data integrity / receipt','PASS_TEST + PASS_INTEGRATION','Required links/dates/progress/removals checked; stale date/session receipt becomes UNKNOWN; schema and events 89–92 hashes unchanged.'),
 ('D1-11','Authorization','PASS_TEST + PASS_INTEGRATION','Wrong owner/device/session denied; finite test grant revoked; new prepare HTTP 403 after restoration. No production scope opened.'),
 ('D1-12','Multi-turn / context','PASS_TEST + PASS_INTEGRATION_READ_CONTEXT','Sparse native draft patches retain verified fields/activities. Query snapshot survives dispatcher. Ambiguous/missing context asks to select.'),
 ('D1-13','Native CREATE','FAIL_ARGUMENT_VALIDATION_NO_MUTATION','Real tool selected, but raw temporal evidence missing/date malformed; request blocked. This is not a Backend grant failure.'),
 ('D1-14','Xiaozhi','XIAOZHI_E2E_PENDING','No claim of real-device Planning CRUD acceptance in this milestone.'),
 ('D1-15','Personalization / missed sessions','PASS_TEST + READ_INTEGRATION','Existing PlanningContextReader reads consented Memory without writing it; explicit user constraints remain authoritative. Three consecutive misses tested. Memory CRUD device acceptance remains its own dependency.'),
]
latencies=[c['elapsed_ms'] for c in successful_previous['run']['cases'] if 'elapsed_ms' in c]
baseline_doc={
 'milestone':'31L.10D.1','recorded_at':datetime.now(timezone.utc).isoformat(),'business_timezone':'Asia/Ho_Chi_Minh',
 'status':'PLANNING_CRUD_PASS_INTEGRATION; NATIVE_CREATE_NOT_ACCEPTED; XIAOZHI_E2E_PENDING',
 'architecture':{'transport':'existing Provider / LLMRunner / Required Tool Calling',
  'bridge':'existing Registry / Semantic Bridge / grounding / dispatcher',
  'planning':'existing PlanningEngine / PlanningVoiceFlow / saved-plan workflows',
  'backend':'existing PersonalAssistantService / transactions / confirmation / receipt / shared reminder storage',
  'new_engine':False},
 'date_contract':{'date_only':'Literal calendar date, never UTC date projection.',
  'datetime':'UTC timestamps; current plan interval is [start_at,target_end_at).',
  'readback':'start local day; inclusive end day is localDate(target_end_at - 1ms).',
  'utilities':'Calendar recurrence localDate/localDateStart; no repeated +7-hour offsets.'},
 'tests':{'python':{'passed':python_pass,'xfail':3,'failures':0,'evidence':'../../.codex/prompt31l10d-evidence/python-final-31l10d1.json'},
  'backend':{'passed':backend_pass,'failures':0,'suites':backend_suites,'evidence':'../../.codex/prompt31l10d-evidence/backend-final-31l10d1.json'},
  'backend_build':'npm run build, exit 0; no full regression requested/run'},
 'fixtures':{'plan10':'Readback only; starts 2026-12-20, ends 2026-12-26.',
  'plan12':'Full CRUD integration, completed=1, cancelled=4, progress=20%; final cancelled.',
  'plan13':'Receipt/duplicate/owner-device-session tests. Session retired during cleanup; UNKNOWN was not replayed. Fresh service preview/readback cleanup verified cancelled.',
  'plan14':'Actual conflict consent + updated resize/removal/deadline cancellation validation. Resumed with fresh proposals after harness required generic consent on an overlapping shift. Final cancelled; completed session preserved.'},
 'injected_calls':'Fixture integration only. Never label these Native selection or device E2E PASS.',
 'native_smoke':{'requests':2,'selected_correct_tool':2,'valid_arguments_and_workflow':1,
  'query':{'status':'PASS_GEMMA_RUNTIME_READ','tool':'planning_query','latency_ms':48219.25,'prompt_tokens':3924,'completion_tokens':26},
  'create':{'status':'FAIL_VALIDATION_NO_MUTATION','tool':'plan_create_proposal','latency_ms':55457.76,'prompt_tokens':3965,'completion_tokens':106,
    'error':smoke['cases'][-1].get('validation_error')},
  'scope':'Two bounded observations, not general model accuracy; no new prompt/model experiments.',
  'ttft':'NOT RECORDED; Provider tool event completion is not first-token latency.'},
 'latency':{'dispatcher_backend_query_or_proposal_ms_min':min(latencies),'dispatcher_backend_query_or_proposal_ms_max':max(latencies),
  'confirmation_separate_timing':'Not separately recorded; do not infer from TTS/playback.'},
 'authorization':{'test_owner':'9','test_device':'6','scope':'planning.commit','test_grant_minutes':30,
  'current_state':'REVOKED and HTTP 403 verified; original finite config restored. No automatic Calendar/Memory grant extension.',
  'pending':'Never transfer pending/proof to a new session.'},
 'database':{'port':43316,'tables':37,'schema_hash':crud['db_after']['schema_hash'],
  'schema_unchanged':crud['db_before']['schema_hash']==crud['db_after']['schema_hash'],
  'protected_events_89_92_unchanged':crud['db_before']['protected_event_hash']==crud['db_after']['protected_event_hash'],
  'mutations':'Synthetic isolated fixtures only; no production writes or migration.'},
 'runtime':{'ai':{'port':48002,'pid':listeners.get(48002),'final_python_delta_loaded':'NOT ASSERTED; not restarted for final edits'},
  'backend':{'port':43000,'pid':listeners.get(43000),'state':'Restored default configuration after finite integration grant'},
  'gateway':{'port':48081,'pid':listeners.get(48081)},'mysql':{'port':43316,'pid':listeners.get(43316)},'gemma':{'port':8001,'pid':listeners.get(8001)},
  'endpoint_and_credential':'UNCHANGED'},
 'remaining':[
  'Native CREATE arguments still fail in the recorded live case; do not claim natural Planning CREATE acceptance.',
  'Xiaozhi Planning E2E and proactive WEB/VOICE delivery are pending.',
  'Three existing text-only safety xfails remain unresolved.',
  'Only relevant targeted suites ran; historical full-suite baseline counts were not re-audited.',
  'Detailed official Product Backlog workbook not located; this implementation follows the explicit 31L.10D/D.1 requirements and current contracts.'
 ],
 'acceptance':[{'id':i,'feature':f,'status':s,'evidence':e} for i,f,s,e in matrix],
 'next_milestone':'31L.10E - Full Task CRUD & Task Progress; no Task implementation silently included here.',
 'evidence_directory':'AI_SERVER/.codex/prompt31l10d-evidence',
}
(ROOT/'AI_SERVER/docs/native-tool-calling/planning-runtime-baseline.json').write_text(json.dumps(baseline_doc,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'acceptance-31l10d1.json').write_text(json.dumps(baseline_doc,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'changes-31l10d1.json').write_text(json.dumps({'delta':changes,'cumulative':cumulative,
 'note':'Raw worktree patches preserve concurrent Memory description changes. Scoped Planning patches exclude that attribution only. Late DTO/first-RED-test snapshots remain immutable; their starting text is reconstructed by reversing the exact recorded edits in build-report-31l10d1.py. The previously clean Planning commit test uses HEAD as its starting baseline.'},ensure_ascii=False,indent=2),encoding='utf-8')
def esc(s):return html.escape(str(s))
def table(headers,rows):return '<table><thead><tr>'+''.join('<th>'+esc(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table>'
report='''<!doctype html><html lang="vi"><meta charset="utf-8"><title>31L.10D.1 Planning acceptance</title>
<style>body{font:15px system-ui;max-width:1500px;margin:32px auto;padding:0 24px;color:#17212b}table{border-collapse:collapse;width:100%;margin:18px 0}th,td{border:1px solid #ccd4da;padding:10px;text-align:left;vertical-align:top}th{background:#eef2f5}code,pre{white-space:pre-wrap;overflow-wrap:anywhere}.pending{color:#8b4400}a{color:#1456ad}</style>
<h1>31L.10D.1 — Planning CRUD &amp; Timezone</h1>
<p><b>Planning CRUD: PASS_INTEGRATION.</b> Native CREATE: arguments rejected; <span class="pending">XIAOZHI_E2E_PENDING</span>.</p>
<p>PYCOUNT Python PASS, BECOUNT Backend PASS, build PASS; 3 known safety xfails retained. No model/conversation prompt change, schema migration or production write.</p>'''.replace('PYCOUNT',str(python_pass)).replace('BECOUNT',str(backend_pass))
report+=table(['ID','Nghiệp vụ','Mức kiểm chứng','Bằng chứng / giới hạn'],matrix)
report+='<h2>Root cause and implementation</h2><p>Timestamp plan dates were cut as UTC dates. Calendar utilities now project local start/inclusive end consistently. Date-only columns remain literal. Native draft defaults no longer erase verified activities; Planning query no longer loses its read context in dispatcher. Receipt verification now checks local dates and session data; resize verifies removed/new links and retained progress.</p>'
report+='<h2>Gemma thật — không mutation</h2>'+table(['Input group','Tool','Workflow result','Total latency'],[
 ('Planning query','planning_query','PASS_GEMMA_RUNTIME_READ','48.219 s'),
 ('Planning CREATE','plan_create_proposal','FAIL_VALIDATION: missing start.raw, date not ISO','55.458 s')])
report+='<p>2/2 correct selections; 1/2 usable workflows. These two observations do not establish general selection accuracy. TTFT and separate confirmation latency were not recorded.</p>'
report+='<h2>Diff riêng 31L.10D.1</h2>'+table(['File','Loại','Thêm','Xóa','Hàm / line'],[(r['file'],r['kind'],r['added'],r['deleted'],'; '.join(f"{s['function']}:{s['line']}" for s in r['functions'])) for r in changes])
report+='<p>Source snapshots: AI_SERVER/.codex/prompt31l10d-before and prompt31l10d1-before. Raw diff preserves outside-scope Memory edits; scoped diff excludes those from Planning attribution.</p>'
report+='<h2>Runtime / authorization</h2><p>'+esc('; '.join(f'{port}: PID {pid}' for port,pid in listeners.items()))+'. Final AI source deployment is not asserted. The temporary Planning-only grant was revoked and HTTP 403 verified. Endpoint and credential unchanged.</p>'
report+='<h2>Evidence</h2><ul>'+''.join(f'<li><a href="{esc(name)}">{esc(name)}</a></li>' for name in [
 'acceptance-31l10d1.json','changes-31l10d1.json','31l10d1.patch','31l10d-cumulative.patch',
 'python-final-31l10d1.json','backend-final-31l10d1.json','runtime-integration-31l10d1.json',
 successful_previous['file'],conflict['file'],'read-context-31l10d1.json','receipt-auth-31l10d1.json',
 'fixture13-cleanup-31l10d1.json','plan10-readback-31l10d1.json','native-smoke-31l10d1.json','grant-revoked-31l10d1.json'])+'</ul>'
report+='<h2>Remaining limits</h2><ul>'+''.join('<li>'+esc(s)+'</li>' for s in baseline_doc['remaining'])+'</ul></html>'
(OUT/'report-31l10d1.html').write_text(report,encoding='utf-8')
print(json.dumps({'delta_files':len(changes),'production_added':sum(r['added'] for r in changes if r['kind']=='production'),
 'production_deleted':sum(r['deleted'] for r in changes if r['kind']=='production'),
 'report':str(OUT/'report-31l10d1.html')},ensure_ascii=False))
