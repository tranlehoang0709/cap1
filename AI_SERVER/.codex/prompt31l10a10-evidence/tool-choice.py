import asyncio,copy,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
OUT=Path(__file__).parent
async def main():
 record=next(r for r in json.loads((ROOT/'docs/native-tool-calling/verified-baselines.json').read_text(encoding='utf-8'))['records'] if r['case']=='create_9')
 base=record['request'];adapter=LlamaServerAdapter(LocalLLMSettings());results=[]
 choices=[('required','required'),('named',{'type':'function','function':{'name':'event_create_proposal'}})]
 async with httpx.AsyncClient(timeout=adapter.settings.timeout_seconds,trust_env=False) as client:
  for name,choice in choices:
   body=copy.deepcopy(base);body['tool_choice']=choice
   assert [k for k in body if body[k]!=base.get(k)]==['tool_choice']
   request=client.build_request('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=body)
   actual=json.loads(request.content);(OUT/(name+'-request.json')).write_text(json.dumps(actual,ensure_ascii=False,indent=2),encoding='utf-8')
   row={'case':name,'changed_fields':['tool_choice'],'packets':[],'first_event_s':None};start=time.monotonic()
   try:
    response=await client.send(request,stream=True);row['http']=response.status_code
    try:
     if response.status_code!=200:row['error']=(await response.aread()).decode()[:2000]
     else:
      async for line in response.aiter_lines():
       if not line.startswith('data:'):continue
       text=line[5:].strip()
       if text=='[DONE]':break
       packet=json.loads(text);row['packets'].append(packet)
       if row['first_event_s'] is None and any(c.get('delta',{}).get('content') or c.get('delta',{}).get('tool_calls') for c in packet.get('choices',[])):row['first_event_s']=time.monotonic()-start
    finally:await response.aclose()
   except Exception as e:row['exception']=type(e).__name__
   row['total_s']=time.monotonic()-start;fragments={};content=[];finishes=[]
   for p in row['packets']:
    for c in p.get('choices',[]):
     delta=c.get('delta',{});content.append(delta.get('content') or '')
     if c.get('finish_reason'):finishes.append(c['finish_reason'])
     for f in delta.get('tool_calls',[]):
      call=fragments.setdefault(f.get('index',0),{'name':'','arguments':''});call['name']+=f.get('function',{}).get('name','');call['arguments']+=f.get('function',{}).get('arguments','')
   row.update(text=''.join(content),finish_reason=finishes,calls=list(fragments.values()))
   (OUT/(name+'-raw.json')).write_text(json.dumps(row,ensure_ascii=False,indent=2),encoding='utf-8');results.append({k:v for k,v in row.items() if k!='packets'});(OUT/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(results[-1],ensure_ascii=False),flush=True)
asyncio.run(main())
