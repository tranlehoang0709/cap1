"""Snapshot-relative review artifacts; no application or database mutation."""
import ast,difflib,hashlib,json
from pathlib import Path

root=Path.cwd();before=root/'.codex/prompt31l9a-before';out=root/'.codex/prompt31l9a-evidence'
rows=[];patch=[]
for saved in sorted((before/'app').rglob('*.py')):
    rel=saved.relative_to(before);current=root/rel
    old=saved.read_text(encoding='utf-8-sig').splitlines(True)
    new=current.read_text(encoding='utf-8-sig').splitlines(True)
    if old==new:continue
    compile(current.read_bytes(),str(current),'exec')
    hunks=[];added=deleted=0
    for tag,i,j,k,l in difflib.SequenceMatcher(a=old,b=new,autojunk=False).get_opcodes():
        if tag=='equal':continue
        added+=l-k;deleted+=j-i
        hunks.append(dict(old_start=i+1,old_lines=j-i,new_start=k+1,new_lines=l-k))
    functions=[]
    for n in ast.walk(ast.parse(''.join(new))):
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and any(
                h['new_start']<=n.end_lineno and h['new_start']+max(h['new_lines'],1)>n.lineno for h in hunks):
            functions.append(dict(name=n.name,line=n.lineno,end=n.end_lineno))
    rows.append(dict(path='AI_SERVER/'+rel.as_posix(),kind='production',added=added,deleted=deleted,
        functions=functions,hunks=hunks,sha256=hashlib.sha256(current.read_bytes()).hexdigest()))
    patch.extend(difflib.unified_diff(old,new,fromfile='a/AI_SERVER/'+rel.as_posix(),tofile='b/AI_SERVER/'+rel.as_posix()))
test=root/'tests/test_native_tools_31l9a.py';new=test.read_text(encoding='utf-8-sig').splitlines(True)
rows.append(dict(path='AI_SERVER/tests/test_native_tools_31l9a.py',kind='test',added=len(new),deleted=0))
patch.extend(difflib.unified_diff([],new,fromfile='/dev/null',tofile='b/AI_SERVER/tests/test_native_tools_31l9a.py'))
(out/'prompt31l9a.diff').write_text(''.join(patch),encoding='utf-8')
(out/'changes.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')

def log(path):
    raw=Path(path).read_bytes()
    return raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig',errors='replace')
def failures(text):return {line.split(' - ')[0] for line in text.splitlines() if line.startswith('FAILED ')}
reference=failures(log(root/'.codex/prompt31l8a-evidence/regression-final.log'))
actual=failures(log(out/'regression-final.log'))
comparison=dict(reference_failed=len(reference),current_failed=len(actual),
    new_failures=sorted(actual-reference),resolved=sorted(reference-actual))
assert len(reference)==len(actual)==65 and not comparison['new_failures']
(out/'regression-comparison.json').write_text(json.dumps(comparison,indent=2),encoding='utf-8')
totals={kind:dict(added=sum(row['added'] for row in rows if row['kind']==kind),
                  deleted=sum(row['deleted'] for row in rows if row['kind']==kind))
        for kind in ('production','test')}
report=dict(prompt='31L.9A',status='FAIL_FULL_ACCEPTANCE_PARTIAL_INFRASTRUCTURE_DELIVERY',
    production_native_enabled=False,production_restarted=False,modified_files=rows,line_totals=totals,
    tests=dict(regression_passed=833,baseline_failed=65,new_failures=[],
        chat_provider_backend_client_native_passed=126,native_new_passed=29,
        backend_passed=92,typescript_exit=0,isolated_database_tables=37),
    acceptance=[
        dict(id='NT-01',criterion='Provider contract, tool fragments, finish_reason and JSON validation',status='PASS_TEST'),
        dict(id='NT-02',criterion='Bounded tool rounds, duplicate prevention, timeout/cancellation and quota continuation',status='PASS_TEST'),
        dict(id='NT-03',criterion='Registry capability scope and existing semantic/workflow bridge',status='PASS_TEST'),
        dict(id='NT-04',criterion='Real Gemma, seeded Calendar read, Backend and final streamed answer',
             status='PASS_ISOLATED_SINGLE_TOOL',evidence='native-seeded-calendar.jsonl',
             limitation='One allowed native tool with proven diagnostic system instruction; not full-catalog production acceptance'),
        dict(id='NT-05',criterion='General Chat with complete native tool catalog',status='PARTIAL',
             evidence=['native-integration.jsonl','native-final-chat-report.jsonl'],
             limitation='No spurious tools; two initial long answers reached the existing token cap'),
        dict(id='NT-06',criterion='Automatic selection across all read and proposal tools',status='FAIL',
             evidence=['native-final.jsonl','native-final-chat-report.jsonl','native-proposal-final.jsonl']),
        dict(id='NT-07',criterion='Native write only prepares existing pending/confirmation',status='PASS_TEST_NOT_NATIVE_RUNTIME'),
        dict(id='NT-08',criterion='Native multi-turn context, PA-23 and confirmed mutation end-to-end',status='NOT_TESTED_END_TO_END')],
    findings=[
        'Quota adapter originally rejected the second generation in the same turn. Continuation now consumes only issued tool calls and obtains a new quota admission.',
        'Guard hydration marked default fields as patch fields. Native bridge now restores sparse validated entities before workflow entry.',
        'Calendar native read without temporal evidence entered legacy title extraction and treated an interrogative phrase as a title. Reused the verified temporal-window adapter.',
        'Model title capitalization is grounded back to the original contiguous quote; no transcript repair or invented value.',
        'Full native profile often generates a clarification instead of tool_calls. There is no Backend request on these turns. The exact contributing prompt/catalog factor is not isolated.',
        'Do not treat the initial reporting probe success as acceptance of the final full native profile; final reporting still asked again.'],
    limitations=[
        'No production restart or Xiaozhi native runtime acceptance.',
        'Real native pipeline used LLMRunner and existing workflow with real Gemma/Backend/MySQL; the live quota continuation has focused fixture tests, not a complete real-quota end-to-end run.',
        'Write proposals use authoritative Server reply; tool result is retained in conversation history, without a second model generation that could rewrite consent.',
        'Multiple native writes do not execute as a new chain: pending owns the slot; remaining calls are explicitly not executed. Existing direct PA-23 remains unchanged.',
        'No model, timeout, firmware, production configuration, database schema or real user data changes.'],
    review=dict(snapshot='.codex/prompt31l9a-before',diff='.codex/prompt31l9a-evidence/prompt31l9a.diff',
                scope='Only this prompt relative to its snapshot; accumulated Git changes are preserved.'))
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(totals=totals,files=len(rows),regression=comparison),indent=2))
