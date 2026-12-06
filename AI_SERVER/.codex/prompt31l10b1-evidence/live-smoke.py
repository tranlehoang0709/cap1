import asyncio,json,os,sys,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from pydantic import SecretStr
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.models.backend import DeviceProof,Authorization
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall,ProviderToolCall,ProviderDone
from app.core.llm_config import LLMSettings
from app.core.runtime_config import LocalLLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.services.device_auth import AuthorizedSession
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls,local_voice_prompt
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_registry import native_tool_definitions
from app.personal_assistant.tool_boundary import TrustedToolContext
from types import SimpleNamespace
OUT=Path(__file__).parent
def audio():return AudioContext(deadline=time.monotonic()+120)
async def main():
 creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
 b=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
 settings=LocalLLMSettings();provider=LlamaServerAdapter(settings)
 results=[]
 async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as client:
  session=AuthorizedSession(client,DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'));session.key=ConversationKey('9',b['session'],'6')
  session.delegation_token=await session.calendar_delegation('schedule.query',audio())
  config=await session.resolve(audio())
  context=TrustedToolContext('9',b['session'],b['websocket_session'],device_id='6',delegation_token=session.delegation_token,dialogue_ready=True)
  backend=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
  allowed={'schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate','event.create','event.update','event.delete'}
  tools=native_tool_definitions(allowed,proposals=True,controls=True)
  fixture_id='95'  # Existing synthetic fixture from the first live smoke, never user data.
  data=await backend.execute('event.query',SimpleNamespace(event_id=fixture_id),context,operation_id='op1',request_context=audio())
  target=data.data['target'];assert target['title'].startswith('FixtureThoai') and not target['deleted_at']
  title=target['title']
  # A new workflow avoids inheriting the optional Reminder offer from fixture setup.
  prompt=local_voice_prompt(config.profile.systemPrompt or settings.system_prompt,config.userDisplayName,native_tools=True)
  cases=[('update',f'Sửa lịch {title} ngày 25/12/2026 thành 9 giờ đến 10 giờ sáng','event_update_proposal'),
         ('delete',f'Xóa lịch {title} ngày 25/12/2026','event_delete_proposal')]
  for kind,text,expected in cases:
   request=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,(),LLMSettings(model=config.model.modelCode,max_output_tokens=settings.voice_chat_max_output_tokens,max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True),tools=tools,tool_choice='required')
   start=time.monotonic();calls=[];row={'case':kind,'transcript':text,'expected':expected,'fixture_id':fixture_id,'catalog':[t['function']['name'] for t in tools]}
   try:
    async for event in provider.stream(request,audio()):
     if isinstance(event,ProviderToolCall):calls.append(event.call)
     if isinstance(event,ProviderDone):row.update(finish_reason=event.reason,usage=event.usage.__dict__ if event.usage and hasattr(event.usage,'__dict__') else str(event.usage))
    row['calls']=[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls]
    flow=CalendarVoiceWorkflow()
    result=await handle_native_tool_calls(request,tuple(calls),audio(),session=session,schedule=backend,calendar_workflow=flow,voice_session_id=b['websocket_session'],allowed_tools=allowed,proposals=True,controls=True)
    row['workflow']=result;row['states']=[d['state'] for d in flow._drafts.values()]
    row['selection_pass']=len(calls)==1 and calls[0].name==expected
    row['proposal_pass']=bool(row['states']) and row['states'][0] in ('WAITING_CONFIRMATION','WAITING_CONFLICT_CONFIRMATION') if kind!='chat' else not row['states']
    if row['proposal_pass'] and kind!='chat':
     draft=flow._drafts[flow._key(context)]
     assert str(draft['payload']['event_id'])==fixture_id
     if draft['state']=='WAITING_CONFIRMATION':
      ac=audio();row['fixture_confirmation_reply']=await flow.handle('Xác nhận',context,backend,ac)
      row['execution_status']=ac.business_result['status'];row['execution_result']=ac.business_result.get('backend')
      read=await backend.execute('event.query',SimpleNamespace(event_id=fixture_id),context,operation_id='op1',request_context=audio())
      row['readback']=read.data
     else:row['decline']=await flow.handle('Từ chối',context,backend,audio())
   except Exception as error:row['error']=type(error).__name__+': '+str(error)
   row['elapsed_ms']=round((time.monotonic()-start)*1000,2);results.append(row)
   (OUT/'live-smoke-result.json').write_text(json.dumps(results,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
   print(json.dumps(row,ensure_ascii=False),flush=True)
 await provider.aclose()
asyncio.run(main())
