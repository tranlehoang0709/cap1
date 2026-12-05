import asyncio,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from pydantic import SecretStr
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.models.backend import DeviceProof,Authorization
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall
from app.core.llm_config import LLMSettings
from app.services.device_auth import AuthorizedSession
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls
from app.services.audio_context import AudioContext
async def main():
 b=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text());creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
 results=[]
 async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as client:
  session=AuthorizedSession(client,DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'));session.key=ConversationKey('9',b['session'],'6')
  adapter=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
  for repeat in (False,True):
   text='Tạo lịch kiểm thử đàn ngày 07/12/2026 từ 11:00 đến 12:00'+(' hằng ngày đến ngày 13/12/2026' if repeat else '')
   req=LLMRequest(session.key,'integration-'+str(repeat),text,'System',(),LLMSettings());flow=CalendarVoiceWorkflow();start=time.monotonic()
   result=await handle_native_tool_calls(req,(NativeToolCall('integration','event_create_proposal',json.dumps({'title':'kiểm thử đàn'})),),AudioContext(deadline=time.monotonic()+20),session=session,schedule=adapter,calendar_workflow=flow,voice_session_id=b['websocket_session'],allowed_tools={'event.create'},proposals=True)
   results.append({'repeat':repeat,'injected_call':True,'result':result,'drafts':[{k:v for k,v in d.items() if k in ('state','pending_id','title','starts_at','ends_at','recurrence_rule')} for d in flow._drafts.values()],'backend_http':adapter.http_trace,'elapsed_s':time.monotonic()-start})
 (Path(__file__).parent/'backend-proposals.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(results,ensure_ascii=False))
asyncio.run(main())
