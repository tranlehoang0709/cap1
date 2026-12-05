"""Registry-backed native tools feasibility. No writes are executed here."""
import asyncio,json,time
from pathlib import Path
import importlib.util
from dotenv import load_dotenv
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.personal_assistant.tool_registry import get_tool
from app.personal_assistant.schema import (Entities,UpdateSelector,UpdateChanges,Operation,
    CalendarUpdateProposal,Interpretation,interpretation_payload)
from app.personal_assistant.understanding import guard
from datetime import datetime
from zoneinfo import ZoneInfo

spec=importlib.util.spec_from_file_location('comparison',Path(__file__).with_name('compare.py'))
comparison=importlib.util.module_from_spec(spec);spec.loader.exec_module(comparison)
ROOT=Path('.codex/prompt31l9-evidence')

def projection(model,fields):
 raw=model.model_json_schema();defs=raw.get('$defs',{})
 def inline(value):
  if isinstance(value,list):return [inline(v) for v in value]
  if not isinstance(value,dict):return value
  if '$ref' in value:return inline(defs[value['$ref'].rsplit('/',1)[-1]])
  if 'anyOf' in value:
   options=[v for v in value['anyOf'] if v.get('type')!='null']
   if len(options)==1:return inline(options[0])
  return {k:inline(v) for k,v in value.items() if k not in ('default','title')}
 return {name:inline(raw['properties'][name]) for name in fields}

def tools():
 entities=projection(Entities,['content','category','target_query','status','goal','duration_minutes','reminder_offset_minutes'])
 schemas={
  'schedule.query':({'query':get_tool('schedule.query').input_model.model_json_schema()['properties']['query']},['query']),
  'memory.create':({k:entities[k] for k in ('content','category')},['content','category']),
  'task.update':({k:entities[k] for k in ('target_query','status','content')},['target_query','status']),
  'event.update':({'target_selector':{'type':'object','properties':projection(UpdateSelector,['title','date_text','time_text'])},
      'changes':{'type':'object','properties':projection(UpdateChanges,['date_text','start_text','end_text','shift_text','title'])}},['target_selector','changes']),
  'planning.commit':({k:entities[k] for k in ('goal','duration_minutes')},[]),
  'reminder.update':({k:entities[k] for k in ('target_query','reminder_offset_minutes')},['target_query','reminder_offset_minutes']),
  'task.unfinished_query':({},[]),
 }
 result=[]
 for tool_id,(properties,required) in schemas.items():
  t=get_tool(tool_id)
  if tool_id=='planning.commit':
   description='Chuẩn bị kế hoạch học tập theo mục tiêu người dùng. Hỏi phần thiếu trước khi lưu.'
  elif tool_id=='memory.create':
   description='Chuẩn bị đề xuất ghi nhớ thông tin cá nhân, sở thích, thói quen hiện tại. Chưa ghi; workflow hỏi consent và lookup bản ghi cũ.'
  elif tool_id=='task.update':description=t.purpose+'. status completed khi người dùng nói đã làm xong; in_progress khi mở lại.'
  else:description=t.purpose
  result.append({'type':'function','function':{'name':tool_id.replace('.','_'),
      'description':description,'parameters':{'type':'object','properties':properties,
          'required':required,'additionalProperties':False}}})
 return result

def convert(name,args,text,model):
 if name=='event_update':
  proposal=CalendarUpdateProposal(intent='calendar.update',entities={},target_selector=args.get('target_selector',{}),
      changes=args.get('changes',{}),ambiguities=[],evidence=[])
  values=[getattr(proposal.target_selector,k) for k in proposal.target_selector.model_fields_set]
  values += [getattr(proposal.changes,k) for k in proposal.changes.model_fields_set]
  if any(v and v.casefold() not in text.casefold() for v in values):raise ValueError('ungrounded_update')
  return {'calendar_update':proposal.model_dump(mode='json')}
 feature,action,entities={
  'schedule_query':('PA-01','query',{}),
  'memory_create':('PA-04','propose',args),
  'task_update':('PA-10','set_status',args),
  'planning_commit':('PA-06','create',args),
  'reminder_update':('PA-02','update',args),
  'task_unfinished_query':('PA-15','query',{}),
 }[name]
 op=Operation(id='op1',intent=text[:300],source_text=text,feature=feature,action=action,entities=entities)
 if any(v and v.casefold() not in text.casefold() for v in (op.entities.content,op.entities.target_query)):
  raise ValueError('ungrounded_entities')
 analysis=guard(Interpretation(scope='pa',operations=[op]),text,datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')),
       'Asia/Ho_Chi_Minh',model)
 return {'analysis':analysis.model_dump(mode='json')}

async def main():
 load_dotenv('.env.local',override=False);a=LlamaServerAdapter(LocalLLMSettings())
 try:
  model=await a.discover_model();definitions=tools()
  (ROOT/'native-registry-tools.json').write_text(json.dumps(definitions,ensure_ascii=False,indent=2),encoding='utf-8')
  prompt=('Bạn là trợ lý AI hội thoại tiếng Việt. Trả lời tự nhiên cho tư vấn, kiến thức, tâm sự. '
    'Các công cụ là năng lực thật do Server cấp: gọi khi cần dữ liệu hoặc chuẩn bị đề xuất nghiệp vụ. '
    'Đã được quyền đọc dữ liệu của chính người dùng, không cần xin phép đọc lần nữa. '
    'Không biết lịch/công việc trước kết quả công cụ. Mọi ghi dữ liệu phải qua proposal, consent/confirmation của Server. '
    'Không tuyên bố đã lưu hoặc sửa khi chưa nhận kết quả. Không sinh ID. Trích đúng thông tin người dùng; '
    'dự định tương lai hoặc thông tin tạm thời không phải thay đổi thói quen hiện tại.')
  async with httpx.AsyncClient(trust_env=False,timeout=35) as c:
   for case,text,expected in comparison.CASES:
    messages=[{'role':'system','content':prompt}]
    if case=='context':messages += [{'role':'user','content':'Ngày mai tôi học lúc nào?'},
      {'role':'assistant','content':'Backend đã xác minh: buổi học tiếng Anh ngày mai 07:00–08:00; người dùng hiện đang nói về buổi này.'}]
    messages.append({'role':'user','content':text})
    payload=dict(model=model,messages=messages,tools=definitions,tool_choice='auto',stream=False,
        max_tokens=192,temperature=a.settings.chat_temperature,top_p=a.settings.top_p,
        top_k=a.settings.top_k,chat_template_kwargs={'enable_thinking':False})
    row=dict(method='native_registry',case=case,input=text,expected=expected,model=model);start=time.monotonic()
    try:
     async with asyncio.timeout(30):
      r=await c.post(a.settings.base_url+'/chat/completions',headers=a._headers(),json=payload)
      row.update(http=r.status_code,response=r.json())
      if r.is_success:
       message=row['response']['choices'][0]['message'];calls=message.get('tool_calls',[])
       row['converted']=[]
       for call in calls:
        args=json.loads(call['function']['arguments']);row['converted'].append(convert(call['function']['name'],args,text,model))
       row['disposition']='tools' if calls else 'chat'
    except Exception as e:row['error']=type(e).__name__+':'+str(e)[:160]
    row['elapsed_ms']=round((time.monotonic()-start)*1000,1)
    with (ROOT/'native-registry.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
    print(case,row['elapsed_ms'],row.get('disposition') or row.get('error') or row.get('http'),flush=True)
 finally:await a.aclose()

if __name__=='__main__':asyncio.run(main())
