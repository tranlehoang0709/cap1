"""One-variable prompt/schema/continuation comparisons using captured real requests."""
import asyncio,json,time,copy
from pathlib import Path
import httpx
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
OUT=Path('.codex/prompt31l9b-evidence')
async def main():
 load_dotenv('.env.local',override=False);adapter=LlamaServerAdapter(LocalLLMSettings())
 rows=[json.loads(s) for s in (OUT/'acceptance.jsonl').read_text(encoding='utf-8').splitlines()]
 first={r['case']:r for r in rows if r['repetition']==1}
 ablations=[json.loads(s) for s in (OUT/'ablation.jsonl').read_text(encoding='utf-8').splitlines()]
 proven=next(r['request'] for r in ablations if r['variant']=='K5_proven_read_instruction')
 full=json.loads((OUT/'actual-provider-request.json').read_text(encoding='utf-8'))['messages'][0]['content']
 voice=full.split('Voice response policy:\n',1)[1].split('- Bạn có các công cụ',1)[0]
 identity=full.split('Authenticated voice identity policy:',1)[1].split('\nLuôn trả lời',1)[0]
 variants=[]
 for name,extra in [('P0_proven',''),('P1_voice_policy',voice),('P2_identity_policy',identity)]:
  value=copy.deepcopy(proven);value['messages'][0]['content']+='\n'+extra;variants.append((name,value))
 for name,drop in [('S0_progress_schema',False),('S1_progress_omit_unused_query',True)]:
  value=copy.deepcopy(first['progress_new']['wire_requests'][0])
  if drop:
   for t in value['tools']:t['function']['parameters']['properties'].pop('query',None)
  variants.append((name,value))
 for name,plain in [('R0_result_json',False),('R1_result_text',True)]:
  value=copy.deepcopy(first['planning_new']['wire_requests'][-1])
  if plain:value['messages'][-1]['content']=json.loads(value['messages'][-1]['content'])['reply']
  variants.append((name,value))
 try:
  async with httpx.AsyncClient(trust_env=False,timeout=75) as client:
   for name,wire in variants:
    row=dict(variant=name,request=wire,events=[],text='',calls=[]);start=time.monotonic()
    async with client.stream('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=wire) as response:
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
    with (OUT/'focused.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(name,row['finish_reason'],len(row['calls']),row['total_ms'],flush=True)
 finally:await adapter.aclose()
if __name__=='__main__':asyncio.run(main())
