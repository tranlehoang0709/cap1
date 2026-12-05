import asyncio,json,sys,time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dotenv import load_dotenv
load_dotenv('.env.local',override=False)
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey,LLMRequest,Message,ProviderDelta,ProviderDone,ProviderToolCall
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript,local_voice_prompt,handle_native_tool_calls
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_registry import native_tool_definitions
OUT=Path('.codex/prompt31l10a41-evidence')
class Recorded(LlamaServerAdapter):
 count=0;records=[]
 async def stream(self,request,context,**kw):
  if self.count>=8:raise RuntimeError('Eight request diagnostic cap reached')
  self.count+=1;row={'number':self.count,'transcript':request.transcript,'system':request.system_prompt,'history':[{'role':m.role,'text':m.text} for m in request.history],'schema':kw.get('response_schema'),'raw':'','calls':[]};started=time.monotonic();first=None
  try:
   async for e in super().stream(request,context,**kw):
    if first is None and isinstance(e,(ProviderDelta,ProviderToolCall)):first=time.monotonic()-started
    if isinstance(e,ProviderDelta):row['raw']+=e.text
    if isinstance(e,ProviderToolCall):row['calls'].append({'name':e.call.name,'arguments':e.call.arguments})
    if isinstance(e,ProviderDone):row.update(finish=e.reason,complete=e.complete,usage=str(e.usage))
    yield e
  except BaseException as e:row['error']=type(e).__name__;raise
  finally:
   row.update(ttft_s=first,total_s=time.monotonic()-started);self.records.append(row)
   with (OUT/'requests.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
async def main():
 OUT.mkdir(exist_ok=True);a=Recorded(LocalLLMSettings());analysis=IntentUnderstanding(a);turns=[]
 try:
  async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False,timeout=20) as c:
   async def scenario(label,texts):
    sid='real-recovery-'+uuid4().hex;session=SimpleNamespace(valid=True,key=ConversationKey('9',sid,'4'))
    async def token(scope,ctx):
     if scope not in {'schedule.query','event.query','event.check_conflict','event.create'}:return None
     r=await c.post('/auth/tool-delegations/device',headers={'Authorization':'Bearer '+'c'*43},json={'device_uid':'31i2-owner','credential':'owner'*10,'session_id':sid,'proof_nonce':uuid4().hex,'scope':scope,'expected_owner':'9'});r.raise_for_status();v=r.json();return v.get('access_token') or v.get('delegation_token') or v.get('token')
    session.delegation_token=await token('schedule.query',None);schedule=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=token);flow=CalendarVoiceWorkflow();history=[]
    allowed={'schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate'}
    for text in texts:
     before=a.count;started=time.monotonic();row={'scenario':label,'input':text}
     try:
      context=AudioContext(deadline=time.monotonic()+12)
      reply=await handle_local_voice_transcript(session,text,context,schedule,flow,sid,native_mode=True,history=tuple(history),understanding=analysis)
      if reply is None:
       req=LLMRequest(session.key,uuid4().hex,text,local_voice_prompt('Bạn là AIVA.',None,native_tools=True),tuple(history),LLMSettings(),tools=native_tool_definitions(allowed))
       reply=''
       async for event in a.stream(req,AudioContext(deadline=time.monotonic()+45)):
        if isinstance(event,ProviderDelta):reply+=event.text
        if isinstance(event,ProviderToolCall):row['native_call']=event.call.name
      row['reply']=reply;history.extend([Message('user',text),Message('assistant',reply)])
     except Exception as e:row['error']=type(e).__name__+': '+str(e)
     row.update(inference_count=a.count-before,total_s=time.monotonic()-started,drafts=[{k:v for k,v in d.items() if k not in ['confirmation_proof']} for d in flow._drafts.values()],backend_http=schedule.http_trace[:])
     turns.append(row);(OUT/'turns.json').write_text(json.dumps(turns,ensure_ascii=False,indent=2,default=str),encoding='utf-8');print(json.dumps({k:v for k,v in row.items() if k!='drafts'},ensure_ascii=False),flush=True)
   await scenario('runtime_exact',['Hello, tạo lượt học tiếng Anh ngày mai lúc 7 giờ đến 8 giờ sáng.','Hello, hãy thêm nó vào lực của tôi.','Hello, đây là tạo lực, đây là một sự kiện.','Hello Tên của sự kiện là học tiếng Anh'])
   if a.count<8:await scenario('recurring',['Tôi muốn sắp một hoạt động hằng ngày từ ngày 14/12/2026 đến ngày 20/12/2026 từ 06:00 đến 07:00.','Tên lịch là tập thể dục'])
   if a.count<8:await scenario('chat',['Tại sao nên ngủ sớm?'])
 finally:
  await a.aclose();print('TOTAL REQUESTS',a.count,flush=True)
asyncio.run(main())
