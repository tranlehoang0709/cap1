"""Isolated setup through real auth, pairing, provider and quota APIs."""
import asyncio,json,os,sys
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import httpx
OUT=Path(__file__).parent;PRIVATE=Path(os.environ['TEMP'])/'aiva-31l9b2a'/'credentials.json'
async def main():
 secrets=json.loads(PRIVATE.read_text());audit=[]
 async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False,timeout=20) as c:
  async def call(method,path,token=None,body=None):
   r=await c.request(method,path,headers={'Authorization':'Bearer '+token} if token else {},json=body)
   audit.append({'method':method,'path':path,'http':r.status_code})
   if not r.is_success:
    (OUT/'setup-api.json').write_text(json.dumps(audit,indent=2));raise RuntimeError((method,path,r.status_code,r.text[:200]))
   return r.json()
  a=await call('POST','/auth/login',body={'email':'smoke-admin@example.invalid','password':secrets['adminPassword']});admin=a['access_token']
  u=await call('POST','/auth/login',body={'email':'owner@example.invalid','password':'Only-Isolated-31i2!'});owner=u['access_token']
  providers=await call('GET','/ai/providers',owner);p=next(x for x in providers if x['code']=='LOCAL');pid=str(p['id'])
  models=await call('GET',f'/ai/providers/{pid}/models',owner)
  code='ggml-org/gemma-4-e4b-it-GGUF:Q4_0'
  model=next((m for m in models if m['model_code']==code and m['capability']=='llm'),None)
  if not model:model=await call('POST','/admin/ai/models',admin,{'provider_id':pid,'model_code':code,'capability':'llm','is_enabled':True})
  mid=str(model['id'])
  profile=await call('PATCH','/user/ai/profile',owner,{'preferredProviderId':pid,'preferredLlmModelId':mid})
  policy=await call('GET',f'/admin/ai/quotas/users/9/providers/{pid}',admin)
  if policy.get('mode')!='LIMITED':
   policy=await call('PUT',f'/admin/ai/quotas/users/9/providers/{pid}',admin,{'mode':'LIMITED','expectedPolicyId':policy.get('policyId'),
       'requestsPerMinute':12,'requestsPerDay':200,'tokensPerMonth':'2000000'})
  if not secrets.get('deviceId'):
   device=await call('POST','/devices/admin',admin,{'device_uid':'xiaozhi-isolated-31l9b2a','display_name':'Xiaozhi Isolated Smoke','hardware_model':'ESP32-S3 17AM test binding'})
   did=str(device['id']);code=device['pairing_code']
   request=await call('POST','/user/devices/pairing-requests',owner,{'pairingCode':code})
   approved=await call('POST',f"/admin/pairing-requests/{request['id']}/approve",admin,{'reviewNote':'Isolated native read-only smoke'})
   credential=await call('POST',f'/devices/admin/{did}/credential',admin,{})
   secrets.update(deviceId=did,deviceUid='xiaozhi-isolated-31l9b2a',credential=credential['credential'])
   PRIVATE.write_text(json.dumps(secrets),encoding='utf-8')
  did=secrets['deviceId'];proof={'deviceUid':secrets['deviceUid'],'credential':secrets['credential']}
  auth=await call('POST','/internal/devices/authorize','c'*43,proof)
  assert str(auth['ownerUserId'])=='9' and str(auth['deviceId'])==did
  config=await call('POST','/internal/ai/resolve-config','d'*43,{'userId':'9','deviceId':did})
  assert config['provider']['code']=='LOCAL' and config['model']['modelCode']=='ggml-org/gemma-4-e4b-it-GGUF:Q4_0'
  admission=await call('POST','/internal/ai/authorize-request','e'*43,{'requestId':uuid4().hex,'userId':'9','deviceId':did,'providerId':pid,'modelId':mid,'maxTotalTokens':'100'})
  assert admission['allowed']
  await call('POST','/internal/ai/usage','e'*43,{'requestId':admission['requestId'],'providerId':pid,'status':'cancelled','inputTokens':0,'outputTokens':0,'durationMs':0})
  other=await call('POST','/auth/login',body={'email':'other@example.invalid','password':'Only-Isolated-31i2!'})
  r=await c.get('/user/devices/'+did,headers={'Authorization':'Bearer '+other['access_token']})
  assert r.status_code in (403,404)
  bad=await c.post('/internal/devices/authorize',headers={'Authorization':'Bearer '+'c'*43},json={**proof,'credential':'invalid'*8})
  assert bad.status_code in (401,403)
  summary={'ownerId':'9','deviceId':did,'deviceUid':secrets['deviceUid'],'providerId':pid,'modelId':mid,
    'model':config['model']['modelCode'],'device_auth_http':200,'resolve_config_http':200,'quota_allowed':True,
    'other_owner_http':r.status_code,'invalid_credential_http':bad.status_code,'physical_device_changed':False}
  (OUT/'setup.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
  (OUT/'setup-api.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
  print(json.dumps(summary,indent=2))
asyncio.run(main())
