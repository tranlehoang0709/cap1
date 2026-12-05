"""Bounded one-variable experiments. Auto choice and the same eight tools."""
import asyncio,copy,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local',override=False)
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
OUT=Path(__file__).parent
DESCRIPTION='Đọc thông tin cá nhân, sở thích và thói quen người dùng đã đồng ý lưu trong Backend. Trả về dữ liệu đã xác minh hoặc kết quả rỗng; không cần xin thêm quyền đọc. Không biết dữ liệu có tồn tại cho đến khi công cụ trả kết quả.'
POLICY='Dữ liệu cá nhân đã lưu chỉ được biết sau khi công cụ đọc trả kết quả. Trước khi trả lời về dữ liệu đã lưu, kể cả khẳng định chưa lưu hoặc không có dữ liệu, phải dùng công cụ đọc phù hợp. Nếu công cụ không khả dụng hoặc thất bại, nói chưa thể kiểm tra; không suy đoán tồn tại hay không tồn tại dữ liệu.'
CASES=[('runtime','Hello? Bạn nhớ gì về tôi?'),('summary','Bạn nhớ gì về tôi?'),
       ('preference','Tôi có sở thích gì?'),('profile','Bạn biết những thông tin cá nhân nào của tôi?')]
async def main():
 active=json.loads((ROOT/'.codex/prompt31l9b2-evidence/active-capture.json').read_text())
 source=Path(json.loads((OUT/'private-evidence.json').read_text())['source_trace']) if (OUT/'private-evidence.json').exists() else Path(active['file'])
 rows=[json.loads(x) for x in source.read_text(encoding='utf-8').splitlines()]
 failed=next(r for r in rows if r['stage']=='native.request')['body']
 assert len(failed['tools'])==8 and failed['tool_choice']=='auto'
 original=next(t for t in failed['tools'] if t['function']['name']=='memory_query')
 private=source.parent/'memory-selection-probes';private.mkdir(exist_ok=True)
 (OUT/'private-evidence.json').write_text(json.dumps({'directory':str(private),'source_trace':str(source)},indent=2),encoding='utf-8')
 print('memory schema',json.dumps(original,ensure_ascii=False),flush=True)
 adapter=LlamaServerAdapter(LocalLLMSettings())
 try:
  async with httpx.AsyncClient(trust_env=False,timeout=100) as client:
   for variant in os.getenv('VARIANTS','baseline,description,policy').split(','):
    for case,text in (CASES if variant!='controls' else [('chat','Vì sao nên ngủ sớm?'),('calendar','Ngày mai tôi có lịch gì?')]):
     wire=copy.deepcopy(failed);wire['seed']=42;wire['messages']=[wire['messages'][0],{'role':'user','content':text}]
     if variant=='description':
      next(t for t in wire['tools'] if t['function']['name']=='memory_query')['function']['description']=DESCRIPTION
     if variant=='policy':wire['messages'][0]['content']+='\n'+POLICY
     if variant=='minimal_arguments':
      # The authoritative user text already exists in LLMRequest. Isolate
      # whether irrelevant optional query/date selectors cause clarification.
      next(t for t in wire['tools'] if t['function']['name']=='memory_query')['function']['parameters']={'type':'object','properties':{},'required':[],'additionalProperties':False}
     row={'variant':variant,'case':case,'input':text,'request':wire,'events':[],'calls':[],'text':''}
     started=time.monotonic();first=None
     async with client.stream('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=wire) as response:
      response.raise_for_status()
      async for line in response.aiter_lines():
       if not line.startswith('data:'):continue
       raw=line[5:].strip()
       if raw=='[DONE]':continue
       event=json.loads(raw);ms=(time.monotonic()-started)*1000;row['events'].append({'ms':ms,'packet':event})
       if event.get('usage'):row['usage']=event['usage']
       if event.get('timings'):row['timings']=event['timings']
       for c in event.get('choices',[]):
        delta=c.get('delta',{})
        if first is None and (delta.get('content') or delta.get('tool_calls')):first=ms
        row['text']+=delta.get('content') or ''
        row['calls']+=delta.get('tool_calls') or []
        if c.get('finish_reason'):row['finish_reason']=c['finish_reason']
     row.update(ttft_ms=first,total_ms=(time.monotonic()-started)*1000)
     with (private/'selection.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
     summary={k:v for k,v in row.items() if k not in ('request','events')}
     with (OUT/'selection-summary.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(summary,ensure_ascii=False)+'\n')
     print(variant,case,row.get('finish_reason'),len(row['calls']),round(row['total_ms']),row['text'],flush=True)
 finally:await adapter.aclose()
asyncio.run(main())
