import asyncio,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dotenv import load_dotenv
load_dotenv('.env.local',override=False)
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey,LLMRequest,ProviderDelta,ProviderToolCall,ProviderDone
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt
from app.personal_assistant.tool_registry import native_tool_definitions,native_tool_analysis
ALLOWED={'schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate','event.create'}
async def main():
 adapter=LlamaServerAdapter(LocalLLMSettings());rows=[]
 try:
  for text in ['Tạo lịch ôn toán ngày 21/12/2026 từ 11:00 đến 12:00.',
               'Tạo lịch tập thể dục hằng ngày từ ngày 21/12/2026 đến ngày 27/12/2026 từ 06:00 đến 07:00.']:
   req=LLMRequest(ConversationKey('9','fresh-smoke','4'),'smoke',text,
      local_voice_prompt('Bạn là AIVA.',None,native_tools=True),(),LLMSettings(),
      tools=native_tool_definitions(ALLOWED,proposals=True))
   row={'input':text,'tool_choice':req.tool_choice,'catalog':[t['function']['name'] for t in req.tools],'text':'','calls':[]}
   started=time.monotonic();first=None
   async for event in adapter.stream(req,AudioContext(deadline=time.monotonic()+75)):
    if first is None and isinstance(event,(ProviderDelta,ProviderToolCall)):first=time.monotonic()-started
    if isinstance(event,ProviderDelta):row['text']+=event.text
    if isinstance(event,ProviderToolCall):
     item={'name':event.call.name,'arguments':json.loads(event.call.arguments)}
     try:native_tool_analysis(event.call,req,ALLOWED,proposals=True);item['validation']='accepted'
     except Exception as e:item['validation']=type(e).__name__
     row['calls'].append(item)
    if isinstance(event,ProviderDone):row.update(reason=event.reason,complete=event.complete)
   row.update(ttft_seconds=first,total_seconds=time.monotonic()-started,native_e2e=False)
   rows.append(row);print(json.dumps(row,ensure_ascii=False),flush=True)
 finally:
  await adapter.aclose()
  Path(__file__).with_name('smoke.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
asyncio.run(main())
