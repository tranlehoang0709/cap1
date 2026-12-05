import asyncio,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
import httpx
from pydantic import SecretStr
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey,ProviderToolCall
from app.models.audio import TranscriptionResult
from app.models.backend import DeviceProof,Authorization
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.services.device_auth import AuthorizedSession
from app.services.live_local import local_voice_prompt,handle_native_tool_calls,handle_local_voice_transcript
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.tool_registry import native_tool_definitions
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.services.audio_context import AudioContext
from app.services.llm import LLMRunner,Conversation
from tests.test_llm import make_turn
OUT=Path(__file__).parent
class TapStream(httpx.AsyncByteStream):
 def __init__(self,stream,row):self.stream=stream;self.row=row;self.buffer=b''
 async def __aiter__(self):
  async for chunk in self.stream:
   self.buffer+=chunk
   while b'\n' in self.buffer:
    line,self.buffer=self.buffer.split(b'\n',1)
    if line.startswith(b'data:'):
     try:p=json.loads(line[5:].strip())
     except ValueError:continue
     self.row['packets'].append(p)
     if self.row.get('ttft_s') is None and any(c.get('delta',{}).get('tool_calls') or c.get('delta',{}).get('content') for c in p.get('choices',[])):self.row['ttft_s']=time.monotonic()-self.row['start']
   yield chunk
 async def aclose(self):await self.stream.aclose()
class TapTransport(httpx.AsyncBaseTransport):
 def __init__(self):self.inner=httpx.AsyncHTTPTransport();self.rows=[]
 async def handle_async_request(self,request):
  if request.method=='POST':
   row={'request':json.loads(request.content),'start':time.monotonic(),'packets':[]};self.rows.append(row)
   response=await self.inner.handle_async_request(request);response.stream=TapStream(response.stream,row);return response
  return await self.inner.handle_async_request(request)
 async def aclose(self):await self.inner.aclose()
class ProposalOnly(BackendScheduleAdapter):
 async def execute(self,tool,*args,**kw):
  if tool not in ('event.check_conflict','event.query','schedule.query','assistant.query','task.query','task.unfinished_query','plan.query','report.generate','planning.context'):raise AssertionError('No mutation in verification')
  return await super().execute(tool,*args,**kw)
async def main():
 creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
 settings=LocalLLMSettings();provider=LlamaServerAdapter(settings);tap=TapTransport();provider._client=httpx.AsyncClient(transport=tap,timeout=settings.timeout_seconds,trust_env=False)
 allowed={'schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate','event.create'};tools=native_tool_definitions(allowed,proposals=True,controls=True)
 cases=[('clear_create', 'Tạo lịch ôn đàn ngày 21/12/2026 từ 14:00 đến 15:00.'), ('noisy_stt', 'Hello. Tạo lực ngày mai học triển Anh lúc 7h đến 9h sáng.'), ('recurring', 'Tạo lịch tập yoga từ ngày 21/12/2026 đến ngày 27/12/2026 hằng ngày từ 06:00 đến 07:00.'), ('missing', 'Tạo lịch học nhiếp ảnh.'), ('chat', 'Tôi cảm thấy công việc khá áp lực.'), ('calendar_read', 'Ngày mai tôi có lịch gì?'), ('planning_read', 'Kế hoạch học tiếng Anh của tôi tiến độ thế nào?')]
 results=[]
 async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as backend:
  for index,(name,text) in enumerate(cases):
   b=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
   session=AuthorizedSession(backend,DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'));session.key=ConversationKey('9',b['session'],'6')
   session.delegation_token=await session.calendar_delegation('schedule.query',AudioContext(deadline=time.monotonic()+10))
   config=await session.resolve(AudioContext(deadline=time.monotonic()+10));prompt=local_voice_prompt(config.profile.systemPrompt or settings.system_prompt,config.userDisplayName,native_tools=True)
   flow=CalendarVoiceWorkflow();schedule=ProposalOnly('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
   conv=Conversation(session.key,max_turns=10,max_history_chars=64000);turn=make_turn();calls=[];workflow=[]
   async def handler(request,native_calls,context):
    calls.extend({'name':c.name,'arguments':c.arguments} for c in native_calls)
    r=await handle_native_tool_calls(request,native_calls,context,session=session,schedule=schedule,calendar_workflow=flow,voice_session_id=b['websocket_session'],allowed_tools=allowed,proposals=True,controls=True,history=conv.history)
    workflow.extend(r);return r
   start=time.monotonic();before=len(tap.rows);row={'case':name,'input':text,'calls':calls,'workflow':workflow};events=[]
   try:
    turn.audio.context.deadline=time.monotonic()+settings.timeout_seconds
    events=[e async for e in LLMRunner(LLMSettings(model=config.model.modelCode,max_output_tokens=settings.voice_chat_max_output_tokens,max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True)).stream(provider,conv,session.key,turn,TranscriptionResult(text,True),prompt,turn.audio.context,tools=tools,tool_handler=handler,tool_choice='required')]
    row['reply']=events[-1].text;row['complete']=events[-1].complete
   except Exception as e:row['error']=type(e).__name__;row['error_code']=str(getattr(e,'code',''))
   row.update(elapsed_s=time.monotonic()-start,inferences=len(tap.rows)-before,ttft_s=[r.get('ttft_s') for r in tap.rows[before:]],http_trace=list(schedule.http_trace),drafts=[{k:v for k,v in d.items() if k in ('state','title','starts_at','ends_at','recurrence_rule','pending_id')} for d in flow._drafts.values()])
   await turn.aclose();conv.release(turn)
   if name=='missing':
    begin=time.monotonic();ctx=AudioContext(deadline=time.monotonic()+20)
    row['followup']={'input':'Ngày 22/12/2026 từ 14:00 đến 15:00.'}
    try:
     if flow._drafts:
      row['followup']['reply']=await handle_local_voice_transcript(session,row['followup']['input'],ctx,schedule,flow,b['websocket_session'],history=conv.history,native_mode=True)
      row['followup']['inferences']=0
     else:
      followturn=make_turn('followup');followturn.audio.context.deadline=time.monotonic()+settings.timeout_seconds;before_follow=len(tap.rows)
      followevents=[e async for e in LLMRunner(LLMSettings(model=config.model.modelCode,max_output_tokens=settings.voice_chat_max_output_tokens,max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True)).stream(provider,conv,session.key,followturn,TranscriptionResult(row['followup']['input'],True),prompt,followturn.audio.context,tools=tools,tool_handler=handler,tool_choice='required')]
      row['followup']['reply']=followevents[-1].text;row['followup']['inferences']=len(tap.rows)-before_follow
      await followturn.aclose();conv.release(followturn)
    except Exception as e:row['followup']['error']=type(e).__name__
    row['followup'].update(elapsed_s=time.monotonic()-begin,drafts=[{k:v for k,v in d.items() if k in ('state','title','starts_at','ends_at','recurrence_rule','pending_id')} for d in flow._drafts.values()])
    try:row['decline']=await handle_local_voice_transcript(session,'Từ chối',AudioContext(deadline=time.monotonic()+10),schedule,flow,b['websocket_session'],native_mode=True)
    except Exception as e:row['decline']=type(e).__name__
   results.append(row);(OUT/'live-results-v2.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');(OUT/'live-wire-v2.json').write_text(json.dumps(tap.rows,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(row,ensure_ascii=False),flush=True)
 await provider.aclose()
asyncio.run(main())
