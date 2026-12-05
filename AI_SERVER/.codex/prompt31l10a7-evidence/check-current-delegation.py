import asyncio,importlib.util,json,os,time
from pathlib import Path
import httpx
from pydantic import SecretStr
root=Path(__file__).resolve().parents[2]
os.environ['CALENDAR_CREATE_TEST_CONFIG']=str(root/'config/native-development.json')
spec=importlib.util.spec_from_file_location('guard_probe',root/'.codex/prompt31l9b2-evidence/start_isolated.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.models.backend import DeviceProof,Authorization
from app.models.llm import ConversationKey
from app.services.device_auth import AuthorizedSession
from app.services.audio_context import AudioContext
b=json.loads((root/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text());creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
m.CREATE_SESSIONS.add(b['session']);httpx.AsyncClient.send=m.guarded_send
async def check():
 async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as client:
  session=AuthorizedSession(client,DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'))
  session.key=ConversationKey('9',b['session'],'6')
  token=await session.calendar_delegation('event.create',AudioContext(deadline=time.monotonic()+10))
  body={'confirmed':True,'confirmation_proof':'x'*43,'allow_conflict':False,'conflict_version':'a'*64,'idempotency_key':'non-mutating-check','title':'Authorization check only','starts_at':'2027-01-20T07:00:00+07:00','ends_at':'2027-01-20T08:00:00+07:00','timezone':'Asia/Ho_Chi_Minh'}
  async with httpx.AsyncClient() as guard_client:
   response=await guard_client.post('http://127.0.0.1:43000/internal/tool-execution/event-create',params={'scope':'event.create','device_id':'6','session_id':b['session']},json=body,headers={'Authorization':'Bearer '+token,'X-AI-Tool-Service':'b'*43})
  assert response.status_code==403 and response.json().get('message')=='Confirmation proof mismatch'
  result={'scope_guard_passed_then_invalid_proof_rejected':True,'ai_guard_and_python_delegation':'PASS','session':b['session'],'owner':'9','device':'6','token_received':bool(token),'mutation_executed':False}
  (Path(__file__).parent/'runtime-current-delegation.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
asyncio.run(check())
