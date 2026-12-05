import asyncio,json
from pathlib import Path
from uuid import uuid4
import httpx
OUT=Path(__file__).parent
async def main():
 d=json.loads((OUT/'replay-checkpoint.json').read_text());sid=d['grant']['sessionId'];result={}
 async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False) as c:
  async def token(owner='9',name='owner'):
   r=await c.post('/auth/tool-delegations/device',headers={'Authorization':'Bearer '+'c'*43},json={'device_uid':'31i2-'+name,'credential':name*10,'session_id':sid,'proof_nonce':uuid4().hex,'scope':'event.create','expected_owner':owner});r.raise_for_status();return (r.json().get('token') or r.json().get('access_token') or r.json().get('delegation_token'))
  d['args'].pop('operation',None)
  t=await token();headers={'Authorization':'Bearer '+t,'X-AI-Tool-Service':'b'*43};params={'session_id':sid,'device_id':'4','scope':'event.create'}
  for case,body in [('replay',d['args']),('missing_confirmation',{**d['args'],'confirmed':False}),('bad_proof',{**d['args'],'confirmation_proof':'x'*43}),('outside_grant',{**d['args'],'title':'Unapproved'})]:
   r=await c.post('/internal/tool-execution/event-create',params=params,headers=headers,json=body)
   result[case]={'http':r.status_code,'body':r.json()}
  print(json.dumps(result),flush=True)
  assert result['replay']['http']==201 and result['replay']['body']=={'id':d['event_id'],'replay':True}
  assert result['missing_confirmation']['http']==400
  assert result['bad_proof']['http']==403 and result['outside_grant']['http']==403
  for owner,name,device in [('9','owner','5'),('10','other','5')]:
   r=await c.post('/auth/tool-delegations/device',headers={'Authorization':'Bearer '+'c'*43},json={'device_uid':'31i2-'+name,'credential':name*10,'session_id':sid,'proof_nonce':uuid4().hex,'scope':'event.query','expected_owner':owner});r.raise_for_status()
   r=await c.get('/internal/tool-execution/event-query',headers={'Authorization':'Bearer '+(r.json().get('token') or r.json().get('access_token') or r.json().get('delegation_token')),'X-AI-Tool-Service':'b'*43},params={'session_id':sid,'device_id':device,'scope':'event.query','event_id':d['event_id']})
   result['read_as_'+owner]={'http':r.status_code,'body':r.json()}
  assert result['read_as_9']['http']==401
  assert result['read_as_10']['body']['items']==[] and result['read_as_10']['body']['target'] is None
 (OUT/'verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))
asyncio.run(main())



