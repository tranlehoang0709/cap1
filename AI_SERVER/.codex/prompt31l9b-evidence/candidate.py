"""Prompt wording and cache dependence probes; production remains unchanged."""
import asyncio,json,time,copy
from pathlib import Path
import httpx
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
OUT=Path('.codex/prompt31l9b-evidence')
POLICY=('Bạn có các công cụ nghiệp vụ do Server cấp. Nếu cần dữ liệu đã lưu của người dùng, '
 'gọi công cụ phù hợp để lấy dữ liệu thực tế, không xin cấp quyền đọc lần nữa. '
 'Sau kết quả công cụ, trả lời ngắn gọn dựa đúng dữ liệu. Công cụ ghi chỉ chuẩn bị đề xuất; '
 'Server giữ consent, confirmation và việc ghi dữ liệu. Không tự ghi hoặc báo đã lưu. '
 'Với câu hỏi kiến thức hoặc trò chuyện, trả lời tự nhiên mà không cần công cụ.\n')
async def main():
 load_dotenv('.env.local',override=False);adapter=LlamaServerAdapter(LocalLLMSettings())
 original=json.loads((OUT/'actual-provider-request.json').read_text(encoding='utf-8'));original['seed']=42
 ablations=[json.loads(s) for s in (OUT/'acceptance.jsonl').read_text(encoding='utf-8').splitlines()]
 variants=[]
 value=copy.deepcopy(original);s=value['messages'][0]['content'];begin=s.index('- Bạn có các công cụ');end=s.index('\nAuthenticated voice identity policy:',begin)
 value['messages'][0]['content']=s[:begin]+POLICY+s[end:]
 for i in range(3):variants.append((f'policy_{i+1}',copy.deepcopy(value)))
 saved=next(r for r in ablations if r['repetition']==1 and r['case']=='planning_new')['wire_requests'][-1]
 for i in range(3):
  for cache in (True,False):
   item=copy.deepcopy(saved);item['cache_prompt']=cache;variants.append((f'cache_{cache}_{i+1}',item))
 try:
  async with httpx.AsyncClient(trust_env=False,timeout=75) as c:
   for name,payload in variants:
    row=dict(variant=name,request=payload,events=[],text='',calls=[]);start=time.monotonic()
    async with c.stream('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=payload) as response:
     response.raise_for_status()
     async for line in response.aiter_lines():
      if not line.startswith('data:') or line[5:].strip()=='[DONE]':continue
      packet=json.loads(line[5:].strip());row['events'].append(dict(ms=(time.monotonic()-start)*1000,data=packet))
      if packet.get('usage'):row['usage']=packet['usage']
      if packet.get('timings'):row['timings']=packet['timings']
      for choice in packet.get('choices',[]):
       delta=choice.get('delta') or {};row['text']+=delta.get('content') or '';row['calls'].extend(delta.get('tool_calls') or [])
       if choice.get('finish_reason'):row['finish_reason']=choice['finish_reason']
    row['total_ms']=(time.monotonic()-start)*1000
    with (OUT/'candidate.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(name,row['finish_reason'],len(row['calls']),row['total_ms'],flush=True)
 finally:await adapter.aclose()
if __name__=='__main__':asyncio.run(main())
