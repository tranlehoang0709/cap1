import asyncio,json,os,sys,time
from pathlib import Path
from datetime import datetime,timezone
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));load_dotenv(ROOT/'.env.local')
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import LLMRequest,ProviderToolCall,ProviderDelta,ProviderDone,ConversationKey
from app.personal_assistant.tool_registry import native_tool_definitions
from app.services.audio_context import AudioContext
from app.services.live_local import handle_native_tool_calls, local_voice_prompt
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.services.device_auth import AuthorizedSession
from app.models.backend import DeviceProof,Authorization
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from pydantic import SecretStr
OUT=Path(__file__).parent
async def main():
 old=Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/business-capture/capture-20261205T013758Z-74c9563a/turn.jsonl'
 rows=[json.loads(l) for l in old.read_text(encoding='utf-8').splitlines()]
 body=next(r['body'] for r in rows if r.get('stage')=='native.request')
 allowed={'schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate','event.create'}
 tools=native_tool_definitions(allowed,proposals=True)
 settings=LocalLLMSettings();adapter=LlamaServerAdapter(settings);results=[]
 b=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
 creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
 async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as backend:
  session=AuthorizedSession(backend,DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'))
  session.key=ConversationKey('9',b['session'],'6')
  config=await session.resolve(AudioContext(deadline=time.monotonic()+10))
  # LLMRequest owns the base prompt. Only Provider owns wire language/time additions.
  system=local_voice_prompt(config.profile.systemPrompt or settings.system_prompt,
                           config.userDisplayName,native_tools=True)
  schedule=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
  cases=['Tạo lịch học đàn ngày 07/12/2026 từ 11:00 đến 12:00','Tạo lịch tập yoga ngày 07/12/2026 từ 06:00 đến 07:00 hằng ngày đến ngày 13/12/2026','Làm sao để học tiếng Anh hiệu quả?']
  golden=next(r for r in json.loads((ROOT/'docs/native-tool-calling/verified-baselines.json').read_text())['records'] if r['case']=='create_9')
  for i in range(2):
   text=cases[0]
   tools=tuple(golden['request']['tools']) if i==0 else native_tool_definitions(allowed,proposals=True)
   req=LLMRequest(session.key,'smoke-'+str(i),text,system,(),LLMSettings(model=body['model'],max_output_tokens=body['max_tokens'],max_output_chars=4000,voice_chat_streaming=True),tools=tools)
   start=time.monotonic();first=None;calls=[];textout=[];done=None;error=None
   try:
    async for event in adapter.stream(req,AudioContext(deadline=time.monotonic()+settings.timeout_seconds)):
     if first is None:first=time.monotonic()-start
     if isinstance(event,ProviderToolCall):calls.append(event.call)
     elif isinstance(event,ProviderDelta):textout.append(event.text)
     elif isinstance(event,ProviderDone):done=event.reason
   except Exception as e:error=type(e).__name__
   result={'catalog_version':'proven_create_9' if i==0 else 'current_registry','input':text,'catalog':[t['function']['name'] for t in tools],'calls':[{'name':c.name,'arguments':c.arguments} for c in calls],'finish_reason':done,'text':''.join(textout),'first_event_s':first,'generation_s':time.monotonic()-start,'error':error}
   if calls and all(c.name=='event_create_proposal' for c in calls):
    flow=CalendarVoiceWorkflow()
    result['workflow']=await handle_native_tool_calls(req,tuple(calls),AudioContext(deadline=time.monotonic()+20),session=session,schedule=schedule,calendar_workflow=flow,voice_session_id=b['websocket_session'],allowed_tools=allowed,proposals=True)
    result['drafts']=[{k:v for k,v in d.items() if k in ('state','title','starts_at','ends_at','recurrence_rule','pending_id')} for d in flow._drafts.values()]
   results.append(result);(OUT/'corrected-native-smoke.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False),flush=True)
 await adapter.aclose()
asyncio.run(main())
