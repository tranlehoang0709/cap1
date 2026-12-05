import asyncio,copy,json,time,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dotenv import load_dotenv
load_dotenv('.env.local',override=False)
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
OUT=Path('.codex/prompt31l9c1c2-evidence')
async def main():
 OUT.mkdir(exist_ok=True)
 rows=[json.loads(x) for x in Path('.codex/prompt31l9c1c-evidence/raw.jsonl').read_text(encoding='utf-8').splitlines()]
 base=copy.deepcopy(rows[2]['request']);system=base['messages'][0]['content']
 start=system.index('Voice response policy:');native=system.index('- Bạn có các công cụ');identity=system.index('Authenticated voice identity policy:');clock=system.index('Thời điểm hiện tại')
 bounds={'base':(0,start),'voice':(start,native),'native':(native,identity),'identity':(identity,clock),'time':(clock,len(system))}
 cases=[]
 if sys.argv[-1]=='diagnose':
  for name,(a,b) in bounds.items():
   wire=copy.deepcopy(base);wire['messages'][0]['content']=system[:a]+system[b:];cases.append(('remove_'+name,wire))
 else:
  legacy=rows[0]['request']
  for name in ['voice','native','identity']:
   lo,hi=bounds[name];wire=copy.deepcopy(legacy);wire['messages'][0]['content']+='\n'+system[lo:hi];cases.append(('legacy_add_'+name,wire))
  for domain,text in [('memory','B?n nh? g? v? t?i?'),('create','T?o l?ch ?n to?n ng?y 21/12/2026 t? 11:00 ??n 12:00.'),('chat','T?i sao n?n ng? s?m?')]:
   wire=copy.deepcopy(base);wire['tools']=copy.deepcopy(next(x['request']['tools'] for x in rows if x['summary']['case']==('create_9' if domain=='create' else 'calendar_9')))
   wire['messages']=[{'role':'system','content':system},{'role':'user','content':text}];cases.append((domain+'_current_control',wire))
  context=[{'role':'user','content':'L?p k? ho?ch h?c ti?ng Anh trong 10 bu?i, b?t ??u th? Hai tu?n sau.'},{'role':'assistant','content':'B?n mu?n ??t khung th?i gian c? th? cho m?i bu?i h?c kh?ng?'}]
  wire=copy.deepcopy(base);wire['tools']=next(x['request']['tools'] for x in rows if x['summary']['case']=='calendar_9');wire['messages']=[{'role':'system','content':system}]+context+[{'role':'user','content':'Chia l?m ba giai ?o?n h?c n?i, h?c nghe v? h?c vi?t.'}];cases.append(('context_current_control',wire))
 a=LlamaServerAdapter(LocalLLMSettings())
 try:
  async with httpx.AsyncClient(trust_env=False,timeout=90) as c:
   for label,wire in cases:
    packets=[];starttime=time.monotonic()
    async with c.stream('POST',a.settings.base_url+'/chat/completions',headers=a._headers(),json=wire) as r:
     r.raise_for_status()
     async for line in r.aiter_lines():
      if line.startswith('data:') and line[5:].strip()!='[DONE]':packets.append(json.loads(line[5:]))
    choices=[x for p in packets for x in p.get('choices',[])];calls={}
    for ch in choices:
     for part in ch.get('delta',{}).get('tool_calls',[]):
      x=calls.setdefault(part['index'],{'name':'','arguments':''});f=part.get('function',{});x['name']+=f.get('name','');x['arguments']+=f.get('arguments','')
    summary={'case':label,'calls':list(calls.values()),'text':''.join(x.get('delta',{}).get('content') or '' for x in choices),'finish':[x['finish_reason'] for x in choices if x.get('finish_reason')],'total_s':time.monotonic()-starttime}
    with (OUT/'raw.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps({'request':wire,'packets':packets,'summary':summary},ensure_ascii=False)+'\n')
    print(json.dumps(summary,ensure_ascii=False),flush=True)
 finally:await a.aclose()
asyncio.run(main())
