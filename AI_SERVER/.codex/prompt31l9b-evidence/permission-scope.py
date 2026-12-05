"""Only qualify the DB-access prohibition; full catalog and all other fields stay fixed."""
import asyncio,json,time,copy
from pathlib import Path
import httpx
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
OUT=Path('.codex/prompt31l9b-evidence')
async def main():
 load_dotenv('.env.local',override=False);adapter=LlamaServerAdapter(LocalLLMSettings())
 rows=[json.loads(s) for s in (OUT/'acceptance-factory-final.jsonl').read_text(encoding='utf-8').splitlines()]
 cases=['calendar_old','memory_old','task_new','progress_new','unfinished_new','reminder_new',
        'planning_new','report_new','chat_knowledge','chat_plan_word']
 chosen={r['case']:r for r in rows if r['repetition']==1}
 try:
  async with httpx.AsyncClient(trust_env=False,timeout=90) as client:
   for mode in ('before','direct_only'):
    for case in cases:
     wire=copy.deepcopy(chosen[case]['wire_requests'][0])
     if mode=='direct_only':
      old='truy cập cơ sở dữ liệu hoặc tuyên bố'
      new='truy cập trực tiếp cơ sở dữ liệu hoặc tuyên bố'
      assert old in wire['messages'][0]['content']
      wire['messages'][0]['content']=wire['messages'][0]['content'].replace(old,new,1)
     row=dict(mode=mode,case=case,request=wire,events=[],text='',calls=[]);start=time.monotonic()
     async with client.stream('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=wire) as response:
      response.raise_for_status()
      async for line in response.aiter_lines():
       if not line.startswith('data:') or line[5:].strip()=='[DONE]':continue
       packet=json.loads(line[5:].strip());row['events'].append(dict(ms=(time.monotonic()-start)*1000,data=packet))
       if packet.get('usage'):row['usage']=packet['usage']
       if packet.get('timings'):row['timings']=packet['timings']
       for choice in packet.get('choices',[]):
        d=choice.get('delta') or {};row['text']+=d.get('content') or '';row['calls'].extend(d.get('tool_calls') or [])
        if choice.get('finish_reason'):row['finish_reason']=choice['finish_reason']
     row['total_ms']=(time.monotonic()-start)*1000
     with (OUT/'permission-scope.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
     names=[v.get('function',{}).get('name') for v in row['calls'] if v.get('function',{}).get('name')]
     print(mode,case,row['finish_reason'],names,flush=True)
 finally:await adapter.aclose()
if __name__=='__main__':asyncio.run(main())
