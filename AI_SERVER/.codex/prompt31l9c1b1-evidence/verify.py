import asyncio,json,sys,time,subprocess
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import httpx
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.audio_context import AudioContext
OUT=Path(__file__).parent
def snapshot():
 code="""const m=require('mysql2/promise');(async()=>{const c=await m.createConnection({host:'127.0.0.1',port:43316,user:'p31i2',password:'Isolated-31i2-Only!',database:'aiva_iot_test_31i2',dateStrings:true});let o={};for(const t of ['personal_events','personal_reminders','reminder_deliveries']){const [r]=await c.query('SELECT * FROM '+t+' ORDER BY id');o[t]=r;} console.log(JSON.stringify(o));await c.end()})()"""
 return json.loads(subprocess.check_output(['node.exe','-e',code],cwd=Path.cwd().parent/'BE',text=True,encoding='utf-8'))
async def main():
 d=json.loads(Path('.codex/prompt31l9c1a-evidence/replay-checkpoint.json').read_text());sid=d['grant']['sessionId'];before=snapshot();result={}
 async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False,timeout=20) as c:
  async def token(scope,ctx):
   r=await c.post('/auth/tool-delegations/device',headers={'Authorization':'Bearer '+'c'*43},json={'device_uid':'31i2-owner','credential':'owner'*10,'session_id':sid,'proof_nonce':uuid4().hex,'scope':scope,'expected_owner':'9'});r.raise_for_status();v=r.json();return v.get('access_token') or v.get('delegation_token') or v.get('token')
  a=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=token);ctx=TrustedToolContext('9',sid,sid,device_id='4',dialogue_ready=True)
  reply=await a.execute('event.create',d['args'],ctx,operation_id='op1',request_context=AudioContext(deadline=None))
  assert reply.status=='SUCCESS' and reply.data=={'id':'86','replay':True}
  assert reply.receipt is not None
  receipt=await a.execution_receipt('event.create',d['payload'],ctx,AudioContext(deadline=None));assert receipt['status']=='SUCCESS'
  assert snapshot()==before
  result['replay']={'status':'PASS_INTEGRATION','data':reply.data,'receipt':receipt,'unchanged_events_reminders_deliveries':True}
  payload={**d['payload'],'idempotency_key':'voice-expiry-'+uuid4().hex}
  pending=await a.prepare_confirmation('create',payload,ctx,AudioContext(deadline=None));assert pending and pending['pending_id']
  # Confirm with changed revision before expiry: binding error proves this pending exists and is unused.
  t=await token('event.create',None);headers={'Authorization':'Bearer '+t,'X-AI-Tool-Service':'b'*43};params={'session_id':sid,'device_id':'4','scope':'event.create'}
  r=await c.post('/internal/tool-execution/event-confirm',headers=headers,params=params,json={'pending_id':pending['pending_id'],'payload':{**payload,'title':'wrong revision'}})
  assert r.status_code==409 and 'binding mismatch' in r.text,r.text
  result['expiry']={'prepared':pending,'before_expiry_http':r.status_code,'before_expiry_body':r.json(),'backend_pid_start':None}
  (OUT/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
  expiry=httpx.Response(200) # no TTL override; wait for the real server expiry timestamp
  from datetime import datetime,timezone
  end=datetime.fromisoformat(pending['expires_at'].replace('Z','+00:00')).timestamp()+1
  print('REPLAY PASS; pending exists/binding checked; waiting until '+pending['expires_at'],flush=True)
  while time.time()<end:
   await asyncio.sleep(min(30,end-time.time()))
   print('Waiting for real pending expiry; seconds remaining '+str(max(0,round(end-time.time()))),flush=True)
  t=await token('event.create',None);headers['Authorization']='Bearer '+t
  r=await c.post('/internal/tool-execution/event-confirm',headers=headers,params=params,json={'pending_id':pending['pending_id'],'payload':payload})
  assert r.status_code==409 and 'expired or unavailable' in r.text,r.text
  assert snapshot()==before
  result['expiry'].update(status='PASS_INTEGRATION',after_expiry_http=r.status_code,after_expiry_body=r.json(),unchanged_database=True,grant_not_expired=datetime.fromisoformat(json.loads((OUT/'grant.json').read_text(encoding='utf-8-sig'))[0]['expiresAt']).timestamp()>time.time())
  assert result['expiry']['grant_not_expired']
  (OUT/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print('BOTH PASS',flush=True)
asyncio.run(main())
