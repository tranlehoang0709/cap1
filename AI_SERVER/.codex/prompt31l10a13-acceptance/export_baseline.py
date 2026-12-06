import hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).parent
pointer=json.loads((ROOT/'.codex/prompt31l9b2-evidence/active-capture.json').read_text())
rows=[json.loads(line) for line in Path(pointer['file']).read_text(encoding='utf-8-sig').splitlines()]
readback=json.loads((OUT/'mysql-readback.json').read_text())
event=next(e for e in readback['deviceEvents'] if e['id']==90)
receipt=next((key,value) for key,value in event['voice_mutation_receipts'].items()
    if value['status']=='committed' and value['device_id']=='6' and value['user_id']=='9'
    and value['session_id']=='7743fd32ef8b4bfbb83b5cdff6ca49a2')
assert event['start_at']=='2026-12-06 06:00:00' and event['end_at']=='2026-12-06 07:00:00'
index=next(i for i,r in enumerate(rows) if r.get('turn_id')=='a78d9f9da9ce4aa2b968941e980e4cf6')
window=[]
for r in rows[index:]:
    if window and r.get('stage')=='native.turn':break
    window.append(r)
request=next(r['body'] for r in window if r.get('stage')=='native.request')
validation=next(r for r in window if r.get('stage')=='native.validation')
assert request['tool_choice']=='required' and validation['status']=='accepted'
assert validation['tool']=='event_create_proposal'
schema=next(t for t in request['tools'] if t['function']['name']==validation['tool'])
baseline={'status':'PASS_REQUIRED_NATIVE_E2E_SINGLE_CREATE','verified_at':readback['time'],
 'scope':'Calendar single CREATE on authenticated development Xiaozhi. Reusable mechanism, not blanket domain acceptance.',
 'source_manifest':'../../.codex/prompt31l10a13-evidence/changes.json',
 'request':{'user_transcript':rows[index]['transcript'],'parameters':{k:v for k,v in request.items() if k not in ('messages','tools')},
    'system_prompt_sha256':hashlib.sha256(request['messages'][0]['content'].encode()).hexdigest(),
    'tools_count':len(request['tools']),'tool_names':[t['function']['name'] for t in request['tools']], 'schema':schema},
 'raw_call':{'name':validation['tool'],'arguments':validation['arguments']},'validation':'accepted',
 'user_confirmation':{'transcript':'Hello? Xác nhận.','time':'2026-12-05T04:45:56.398195+00:00',
    'pending_revision_session_binding':'Verified by existing Backend confirmation and committed receipt; proof not exported'},
 'execution':{'event':event,'receipt_key':receipt[0],'receipt':receipt[1],
    'backend_create':'SUCCESS','schedule_readback':'SUCCESS','terminal_response':'Đã lưu lịch.'},
 'canonical_mechanism':['Provider required + existing Registry catalog with conversation choices',
    'Runner assembles native fragments; Registry validates and grounds against user evidence',
    'Semantic Bridge/dispatcher enters existing Calendar workflow; conflict check and Backend pending',
    'Only real user confirmation executes pending/revision under scoped device/session authorization',
    'One Backend event.create, receipt and readback, then terminal Server response; no second narration inference'],
 'limits':['Three safety xfails remain outside identified execution path.',
    'No production write authority or other domain mutation is granted by this baseline.',
    'Three unclear STT confirmation attempts timed out safely before clear confirmation succeeded.',
    'Recurring CREATE and multi-turn missing-field device acceptance are recorded separately.']}
target=ROOT/'docs/native-tool-calling/required-runtime-baseline.json'
target.write_text(json.dumps(baseline,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
method_path=ROOT/'docs/native-tool-calling/verified-method.json'
method=json.loads(method_path.read_text(encoding='utf-8-sig'))
method['runtime_required_baseline']={'artifact':target.name,'status':baseline['status'],'event_id':90,
    'same_shared_provider_registry_bridge_workflow':True,'blanket_business_acceptance':False}
method_path.write_text(json.dumps(method,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'baseline':str(target),'status':baseline['status'],'event':90}))
