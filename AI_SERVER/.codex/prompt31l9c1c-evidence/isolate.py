import asyncio,copy,json,time,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dotenv import load_dotenv
load_dotenv('.env.local',override=False)
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
OUT=Path('.codex/prompt31l9c1c1-evidence')
async def main():
 OUT.mkdir(exist_ok=True)
 rows=[json.loads(x) for x in Path('.codex/prompt31l9c1c-evidence/raw.jsonl').read_text(encoding='utf-8').splitlines()]
 base=rows[0]['request'];current=rows[2]['request'];text=base['messages'][-1]['content']
 pointer=json.loads(Path('.codex/prompt31l9b2-evidence/active-capture.json').read_text())
 captures=[json.loads(x) for x in Path(pointer['file']).read_text(encoding='utf-8').splitlines()]
 wire=[x['body'] for x in captures if x.get('stage')=='native.request']
 history=wire[1]['messages'][1:-1]
 cases=[]
 def add(label,**updates):
  b=copy.deepcopy(base);b.update(updates);cases.append((label,b))
 add('budget_only_768',max_tokens=768)
 add('schema_only_new',tools=current['tools'])
 add('system_only_current',messages=[current['messages'][0],{'role':'user','content':text}])
 add('history_only_actual',messages=[base['messages'][0]]+history+[{'role':'user','content':text}])
 add('current_reverse_system_old',tools=current['tools'],max_tokens=768)
 add('system_current_budget768',messages=[current['messages'][0],{'role':'user','content':text}],max_tokens=768)
 add('system_current_schema_new_budget128',messages=[current['messages'][0],{'role':'user','content':text}],tools=current['tools'])
 add('reverse_to_old_baseline')
 adapter=LlamaServerAdapter(LocalLLMSettings())
 async with httpx.AsyncClient(trust_env=False,timeout=90) as c:
  props=await c.get(adapter.settings.base_url.rsplit('/v1',1)[0]+'/props');props.raise_for_status();p=props.json();old=json.loads(Path('.codex/prompt31l9c1c-evidence/props.json').read_text())
  for key in ['build_info','model_path','chat_template','total_slots']:assert p[key]==old[key],key
  (OUT/'runtime-comparison.json').write_text(json.dumps({'unchanged':['build_info','model_path','chat_template','total_slots'],'history_messages':history},ensure_ascii=False,indent=2),encoding='utf-8')
  for label,b in cases:
   packets=[];started=time.monotonic();first=None
   async with c.stream('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=b) as r:
    r.raise_for_status()
    async for line in r.aiter_lines():
     if not line.startswith('data:') or line[5:].strip()=='[DONE]':continue
     packet=json.loads(line[5:]);packets.append(packet)
     if first is None and any(x.get('delta',{}).get('content') or x.get('delta',{}).get('tool_calls') for x in packet.get('choices',[])):first=time.monotonic()-started
   choices=[x for p in packets for x in p.get('choices',[])];calls={}
   for ch in choices:
    for part in ch.get('delta',{}).get('tool_calls',[]):
     x=calls.setdefault(part['index'],{'name':'','arguments':''});f=part.get('function',{});x['name']+=f.get('name','');x['arguments']+=f.get('arguments','')
   s={'case':label,'calls':list(calls.values()),'text':''.join(x.get('delta',{}).get('content') or '' for x in choices),'finish':[x['finish_reason'] for x in choices if x.get('finish_reason')],'ttft_s':first,'total_s':time.monotonic()-started}
   with (OUT/'raw.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps({'request':b,'packets':packets,'summary':s},ensure_ascii=False)+'\n')
   print(json.dumps(s,ensure_ascii=False),flush=True)
 await adapter.aclose()
asyncio.run(main())
