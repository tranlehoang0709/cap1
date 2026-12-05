import asyncio,json,sys,time,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dotenv import load_dotenv
load_dotenv('.env.local',override=False)
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.personal_assistant.tool_registry import native_tool_definitions,get_tool
OUT=Path(__file__).parent
async def main():
 a=LlamaServerAdapter(LocalLLMSettings())
 active=json.loads(Path('.codex/prompt31l9b2-evidence/active-capture.json').read_text())
 rows=[json.loads(x) for x in Path(active['file']).read_text(encoding='utf-8').splitlines()]
 current=next(x['body'] for x in rows if x.get('stage')=='native.request')
 oldtool={'type':'function','function':{'name':'schedule_query','description':get_tool('schedule.query').purpose+'. Đọc lịch đã lưu của chính người dùng để trả lời họ có bận không. Không ghi dữ liệu.', 'parameters':{'type':'object','properties':{'query':get_tool('schedule.query').input_model.model_json_schema()['properties']['query']},'required':['query']}}}
 oldsystem='Bạn là trợ lý hội thoại tiếng Việt có công cụ đọc lịch đã được Server cấp quyền. Khi cần lịch cá nhân, hãy gọi công cụ để lấy dữ liệu thực tế; không hỏi xin cấp quyền đọc lần nữa. Không biết lịch trước khi có kết quả công cụ. Không tự tạo hoặc sửa lịch.'
 alltools=list(native_tool_definitions({'schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate','event.create'},proposals=True))
 cases=[]
 base=copy.deepcopy(current);base.update(stream=True,stream_options={'include_usage':True});base['messages']=[{'role':'system','content':oldsystem},{'role':'user','content':'Hôm nay tôi có bận không?'}];base['tools']=[oldtool];base['max_tokens']=128
 cases.append(('legacy_exact_stream',copy.deepcopy(base)))
 b=copy.deepcopy(base);b['stream']=False;b.pop('stream_options',None);cases.append(('legacy_exact_nonstream',b))
 for domain,text,name in [('calendar','Hôm nay tôi có bận không?','schedule_query'),('memory','Bạn nhớ gì về tôi?','memory_query'),('create','Tạo lịch ôn toán ngày 21/12/2026 từ 11:00 đến 12:00.','event_create_proposal')]:
  for size in [1,2,9]:
   b=copy.deepcopy(current);b['messages']=[current['messages'][0],{'role':'user','content':text}]
   chosen=next(t for t in alltools if t['function']['name']==name)
   b['tools']=[chosen] if size==1 else [chosen,next(t for t in alltools if t['function']['name']!=name)] if size==2 else alltools
   cases.append((domain+'_'+str(size),b))
 assert len(cases)==11
 try:
  async with httpx.AsyncClient(trust_env=False,timeout=90) as c:
   props=await c.get(a.settings.base_url.rsplit('/v1',1)[0]+'/props');(OUT/'props.json').write_text(props.text,encoding='utf-8')
   for label,b in cases:
    row={'case':label,'request':b,'packets':[]};start=time.monotonic();first=None
    if b.get('stream'):
     async with c.stream('POST',a.settings.base_url+'/chat/completions',headers=a._headers(),json=b) as r:
      r.raise_for_status()
      async for line in r.aiter_lines():
       if not line.startswith('data:'):continue
       raw=line[5:].strip()
       if raw=='[DONE]':continue
       p=json.loads(raw);row['packets'].append(p)
       if first is None and any(x.get('delta',{}).get('content') or x.get('delta',{}).get('tool_calls') for x in p.get('choices',[])):first=time.monotonic()-start
    else:
     r=await c.post(a.settings.base_url+'/chat/completions',headers=a._headers(),json=b);r.raise_for_status();row['packets']=[r.json()]
    choices=[x for p in row['packets'] for x in p.get('choices',[])];calls=[x.get('delta',x.get('message',{})).get('tool_calls') for x in choices];text=''.join(x.get('delta',x.get('message',{})).get('content') or '' for x in choices)
    summary={'case':label,'tool_fragments':sum(bool(x) for x in calls),'text':text,'finish':[x['finish_reason'] for x in choices if x.get('finish_reason')],'ttft_s':first,'total_s':time.monotonic()-start}
    row['summary']=summary
    with (OUT/'raw.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(json.dumps(summary,ensure_ascii=False),flush=True)
 finally:await a.aclose()
asyncio.run(main())
