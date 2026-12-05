import asyncio,json,time,copy,os
from pathlib import Path
import httpx
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
OUT=Path('.codex/prompt31l9b-evidence')
DESCRIPTIONS={
 'schedule_query':'Read saved calendar events for the authenticated user. Search by event name and date when provided.',
 'memory_query':'Read remembered personal facts, preferences and habits. Without filters, read all saved memories.',
 'task_query':'Read saved tasks, their due dates, status and priority. No filter means list tasks.',
 'task_progress_query':'Read completion progress of a saved task or plan. Ask which task only if the target is ambiguous.',
 'task_unfinished_query':'Read unfinished tasks and missed plan sessions for the authenticated user.',
 'reminder_query':'Read saved calendar reminders, actual reminder times and enabled status.',
 'planning_query':'Read saved personal plans. This is not calendar search or general planning advice.',
 'reporting_query':'Read a task completion summary report for the period stated by the user.'}
async def main():
 load_dotenv('.env.local',override=False);adapter=LlamaServerAdapter(LocalLLMSettings())
 wire=json.loads((OUT/'actual-provider-request.json').read_text(encoding='utf-8'));wire['seed']=42
 variants=[]
 for name in ['K0_control','K1_no_json_prohibition','K2_distinct_read_descriptions','K3_require_query','K4_omit_query','K5_proven_read_instruction']:
  value=copy.deepcopy(wire)
  if name=='K1_no_json_prohibition':value['messages'][0]['content']=value['messages'][0]['content'].replace('Không xuất Markdown hoặc JSON.','Không xuất Markdown hoặc JSON trong nội dung nói; arguments chỉ gửi qua tool_calls.')
  if name=='K2_distinct_read_descriptions':
   for t in value['tools']:
    if t['function']['name'] in DESCRIPTIONS:t['function']['description']=DESCRIPTIONS[t['function']['name']]
  if name=='K3_require_query':
   for t in value['tools']:t['function']['parameters']['required']=['query']
  if name=='K4_omit_query':
   for t in value['tools']:t['function']['parameters']['properties'].pop('query')
  if name=='K5_proven_read_instruction':
   suffix=value['messages'][0]['content'].split('\nLuôn trả lời',1)[1]
   value['messages'][0]['content']=('Bạn là trợ lý hội thoại tiếng Việt có công cụ đọc lịch do Server cấp. '
      'Nếu cần lịch của người dùng, gọi công cụ để lấy dữ liệu thực tế, không xin cấp quyền đọc lần nữa. '
      'Sau kết quả công cụ, trả lời ngắn 1–2 câu dựa đúng dữ liệu. Không tự ghi dữ liệu hoặc báo đã lưu.\nLuôn trả lời'+suffix)
  variants.append((name,value))
 try:
  async with httpx.AsyncClient(trust_env=False,timeout=75) as client:
   for name,value in variants:
    row=dict(variant=name,request=value,events=[],text='',calls=[]);start=time.monotonic()
    async with client.stream('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=value) as response:
     response.raise_for_status()
     async for line in response.aiter_lines():
      if not line.startswith('data:') or line[5:].strip()=='[DONE]':continue
      packet=json.loads(line[5:].strip());ms=round((time.monotonic()-start)*1000,2)
      row['events'].append(dict(ms=ms,data=packet))
      if packet.get('usage'):row['usage']=packet['usage']
      if packet.get('timings'):row['timings']=packet['timings']
      for c in packet.get('choices',[]):
       d=c.get('delta') or {};row['text']+=d.get('content') or '';row['calls'].extend(d.get('tool_calls') or [])
       if c.get('finish_reason'):row['finish_reason']=c['finish_reason']
    row['total_ms']=round((time.monotonic()-start)*1000,2)
    with (OUT/'ablation.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(name,row['finish_reason'],len(row['calls']),row['total_ms'],flush=True)
 finally:await adapter.aclose()
if __name__=='__main__':asyncio.run(main())
