import asyncio,json,time,sys
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dotenv import load_dotenv
load_dotenv('.env.local',override=False)
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import LLMRequest,ConversationKey,Message,ProviderDelta,ProviderToolCall,ProviderDone
from app.services.audio_context import AudioContext
from app.personal_assistant.tool_registry import native_tool_definitions,native_tool_analysis
OUT=Path('.codex/prompt31l9c1c3-evidence')
ALLOWED={'schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate','event.create'}
CASES=[('calendar','Hôm nay tôi có bận không?','schedule_query',()),
 ('memory','Bạn nhớ gì về tôi?','memory_query',()),
 ('create','Tạo lịch ôn toán ngày 21/12/2026 từ 11:00 đến 12:00.','event_create_proposal',()),
 ('recurring','Tạo lịch tập thể dục hằng ngày từ ngày 21/12/2026 đến ngày 27/12/2026 từ 06:00 đến 07:00.','event_create_proposal',()),
 ('planning','Tôi có những kế hoạch nào đã lưu?','planning_query',()),
 ('chat','Tại sao nên ngủ sớm?',None,()),
 ('context','Còn ngày mai thì sao?','schedule_query',(Message('user','Hôm nay tôi có lịch gì?'),Message('assistant','Tôi có thể kiểm tra lịch của bạn.'))),
 ('memory_repeat','Bạn biết những thông tin cá nhân nào của tôi?','memory_query',())]
async def main():
 OUT.mkdir(exist_ok=True);adapter=LlamaServerAdapter(LocalLLMSettings());summaries=[]
 policy='Bạn là trợ lý hội thoại tiếng Việt có công cụ do Server cấp. Khi cần dữ liệu đã lưu, gọi công cụ phù hợp để lấy dữ liệu thực tế; không hỏi xin quyền đọc lần nữa. Không biết dữ liệu trước khi có kết quả công cụ. Công cụ tạo chỉ chuẩn bị đề xuất, không ghi dữ liệu. Nếu người dùng chỉ trò chuyện, có thể không gọi công cụ. Không tự tuyên bố đã thực hiện nghiệp vụ.'
 try:
  for label,text,expected,history in CASES:
   now=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'));prompt=policy+'\nThời gian tham chiếu: '+now.isoformat()+', Asia/Ho_Chi_Minh.'
   tools=native_tool_definitions(ALLOWED if label in ('create','recurring') else ALLOWED-{'event.create'},proposals=label in ('create','recurring'))
   request=LLMRequest(ConversationKey('9','tool-profile-probe','4'),label,text,prompt,history,LLMSettings(max_output_tokens=256),tools=tools,reference_time=now)
   row={'case':label,'input':text,'system':prompt,'history':[{'role':m.role,'content':m.text} for m in history],'tools':tools,'tool_choice':'auto','sse':[],'calls':[],'text':''};started=time.monotonic();first=None
   original=adapter._lines
   async def lines(response,context):
    async for line in original(response,context):row['sse'].append(line);yield line
   adapter._lines=lines
   try:
    async for event in adapter.stream(request,AudioContext(deadline=time.monotonic()+75)):
     if first is None and isinstance(event,(ProviderDelta,ProviderToolCall)):first=time.monotonic()-started
     if isinstance(event,ProviderDelta):row['text']+=event.text
     if isinstance(event,ProviderToolCall):
      call={'name':event.call.name,'arguments':json.loads(event.call.arguments)}
      try:
       analysis=native_tool_analysis(event.call,request,ALLOWED,proposals=label in ('create','recurring'));call['validation']='accepted';call['operation']=analysis.operations[0].action
      except Exception as e:call['validation']=type(e).__name__+': '+str(e)
      row['calls'].append(call)
     if isinstance(event,ProviderDone):row.update(finish=event.reason,complete=event.complete,usage=str(event.usage))
   except Exception as e:row['error']=type(e).__name__+': '+str(e)
   finally:adapter._lines=original
   row.update(ttft_s=first,total_s=time.monotonic()-started)
   row['selection_match']=(not row['calls'] if expected is None else len(row['calls'])==1 and row['calls'][0]['name']==expected)
   summary={k:v for k,v in row.items() if k not in ['sse','system','history','tools']};summaries.append(summary)
   with (OUT/'raw.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
   print(json.dumps(summary,ensure_ascii=False),flush=True)
 finally:
  await adapter.aclose();(OUT/'summary.json').write_text(json.dumps(summaries,ensure_ascii=False,indent=2),encoding='utf-8')
asyncio.run(main())
