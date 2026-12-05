"""Read-only environment/auth checks. Never print credentials or headers."""
import asyncio,hashlib,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local',override=False)
import httpx
from app.core.robot_config import RobotSettings
from app.core.runtime_config import LocalLLMSettings
from app.clients.local.llama import LlamaServerAdapter
OUT=Path(__file__).parent
async def main():
 result={'backend_origin':'http://127.0.0.1:43000','device_authorization':[]}
 async with httpx.AsyncClient(timeout=15,trust_env=False) as h:
  for name,url in [('isolated_backend','http://127.0.0.1:43000/health'),('production_backend','http://127.0.0.1:3000/health'),('production_ai','http://127.0.0.1:8002/ready'),('production_gateway','http://127.0.0.1:8081/')]:
   try:r=await h.get(url);result[name]={'http':r.status_code}
   except httpx.HTTPError as e:result[name]={'error':type(e).__name__}
  llm=LlamaServerAdapter(LocalLLMSettings())
  try:result['gemma_model']=await llm.discover_model()
  finally:await llm.aclose()
  credentials=RobotSettings().local_device_credentials
  r=await h.post('http://127.0.0.1:43000/internal/devices/authorize',headers={'Authorization':'Bearer '+'c'*43},
      json={'deviceUid':'31i2-owner','credential':'owner'*10})
  result['known_fixture_authorization']={'http':r.status_code}
  for uid,credential in credentials.items():
   r=await h.post('http://127.0.0.1:43000/internal/devices/authorize',headers={'Authorization':'Bearer '+'c'*43},
       json={'deviceUid':uid,'credential':credential.get_secret_value()})
   row={'device_uid_ref':hashlib.sha256(uid.encode()).hexdigest()[:16],'http':r.status_code}
   if r.status_code==200:
    body=r.json();row.update(owner_id=body.get('ownerUserId'),device_id=body.get('deviceId'))
   result['device_authorization'].append(row)
  result['configured_device_count']=len(credentials)
  from websockets.asyncio.client import connect
  for uid,credential in credentials.items():
   try:
    async with connect('ws://127.0.0.1:48002/ws/robot',additional_headers={
       'Device-Uid':uid,'Device-Credential':credential.get_secret_value(),'Protocol-Version':'1'},open_timeout=10):
     result['isolated_ws']={'unexpected_accept':True}
   except Exception as e:
    response=getattr(e,'response',None)
    result['isolated_ws']={'error':type(e).__name__,'http':getattr(response,'status_code',None)}
  r=await h.post('http://127.0.0.1:43000/auth/login',json={'email':'owner@example.invalid','password':'Only-Isolated-31i2!'})
  r.raise_for_status();token=r.json()['access_token']
  p=await h.get('http://127.0.0.1:43000/user/ai/profile',headers={'Authorization':'Bearer '+token});p.raise_for_status()
  result['test_profile']={k:p.json().get(k) for k in ('preferredProviderId','preferredLlmModelId')}
  r=await h.post('http://127.0.0.1:43000/internal/ai/resolve-config',headers={'Authorization':'Bearer '+'d'*43},json={'userId':'9','deviceId':'4'})
  result['resolve_config']={'http':r.status_code}
 (OUT/'preflight.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(result,ensure_ascii=False,indent=2))
asyncio.run(main())
