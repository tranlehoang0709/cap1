"""Isolated conversation/tool feasibility probe; never executes generated writes."""
import asyncio
import json
import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from dotenv import load_dotenv
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.personal_assistant.prompt import foundation_chat_prompt
from app.personal_assistant.schema import generation_schema, interpretation_payload, Interpretation
from app.personal_assistant.understanding import guard

ROOT=Path('.codex/prompt31l9-evidence')
CASES=[
 ('chat_food','Hôm nay tôi nên ăn gì?','chat'),
 ('chat_learning','Làm sao để học tiếng Anh hiệu quả?','chat'),
 ('chat_sleep','Tại sao nên ngủ sớm?','chat'),
 ('chat_stress','Tôi cảm thấy công việc khá áp lực.','chat'),
 ('calendar','Hôm nay tôi có bận không?','PA-01.query'),
 ('memory','Dạo này tôi thường dậy lúc 7 giờ.','PA-04.propose'),
 ('task','Phần database tôi làm xong rồi.','PA-10.set_status'),
 ('move','Buổi học ngày mai cho muộn hơn một tiếng.','PA-01.update'),
 ('planning','Sắp xếp giúp tôi thời gian học tiếng Anh.','PA-06.create'),
 ('multi','Cho tôi xem lịch ngày mai và công việc còn dang dở.','multi'),
 ('context','Buổi đó cho muộn hơn một tiếng.','PA-01.update'),
]
INSTRUCTIONS=(
 'Bạn là trợ lý AI hội thoại tự nhiên tiếng Việt. Trả lời trực tiếp các câu hỏi tư vấn, giải thích, tâm sự. '
 'Công cụ business_request dùng để Server đọc dữ liệu cá nhân hoặc chuẩn bị đề xuất nghiệp vụ khi cần. '
 'Không gọi công cụ cho câu hỏi kiến thức hoặc cảm xúc thông thường. '
 'Người dùng đã cấp quyền tra cứu dữ liệu của chính họ. Chỉ ghi dữ liệu sau consent và confirmation của workflow. '
 'Không bịa lịch, Memory, ID hoặc kết quả thực thi. Chưa có kết quả công cụ thì không tuyên bố đã lưu/sửa/xóa. '
 'PA-01=lịch, PA-02=nhắc nhở, PA-04=trí nhớ cá nhân, PA-05=cá nhân hóa, PA-06=kế hoạch, '
 'PA-08=tóm tắt lịch, PA-09=ngữ cảnh, PA-10=công việc, PA-11=ưu tiên, PA-12=tiến độ, '
 'PA-14=xung đột, PA-15=việc chưa xong, PA-18=báo cáo, PA-22=deadline, PA-23=nhiều nghiệp vụ. '
 'action query=đọc, propose=đề xuất ghi thông tin, create=tạo, update=sửa, delete/cancel=hủy, '
 'set_status=đánh dấu hoàn thành/mở lại, entities.status=completed/in_progress. '
 'entities.target_query trích tên hoặc thuộc tính; content trích giá trị hiện tại hoặc thay đổi. '
 'Thời gian chỉ trích raw, Server chuẩn hóa và lookup. Thiếu dữ liệu thì hỏi lại; không tự sinh ID. '
 'Thông tin tạm thời hoặc dự định không phải thông tin hiện tại đã thay đổi. '
 'Một yêu cầu có nhiều ý định dùng nhiều operation, không thực thi trực tiếp.'
)

def projected_schema():
 source=generation_schema(server_operation_ids=True)
 defs=source['$defs'];op=defs['Operation'];entity=defs['Entities']
 fields=('title','target_query','content','category','status','start','end','deadline',
         'reminder_offset_minutes','reminder_action','duration_minutes','goal','reschedule_requested')
 def inline(value):
  if isinstance(value,list):return [inline(v) for v in value]
  if not isinstance(value,dict):return value
  if '$ref' in value:return inline(defs[value['$ref'].rsplit('/',1)[-1]])
  return {k:inline(v) for k,v in value.items() if k not in ('default','title') or k=='title' and isinstance(v,dict)}
 props={k:inline(entity['properties'][k]) for k in fields}
 for name in ('start','end','deadline'):
  props[name]={'type':'object','properties':{'raw':{'type':'string'}},'required':['raw']}
 operation={'type':'object','properties':{'feature':op['properties']['feature'],
     'action':op['properties']['action'],'entities':{'type':'object','properties':props,'additionalProperties':False}},
     'required':['feature','action','entities'],'additionalProperties':False}
 return {'type':'object','properties':{'operations':{'type':'array','items':operation,'minItems':1,'maxItems':4}},
         'required':['operations'],'additionalProperties':False}

def validation(row):
 try:
  message=row['response']['choices'][0]['message']
  calls=message.get('tool_calls') or []
  if calls:
   if len(calls)!=1 or calls[0]['function']['name']!='business_request':raise ValueError('Unexpected function')
   raw=calls[0]['function']['arguments'];value=json.loads(raw) if isinstance(raw,str) else raw
  else:
   content=message.get('content') or ''
   row['reply']=content
   if row['method']!='envelope' or not content.lstrip().startswith('{'):
    row['disposition']='chat';return
   value=json.loads(content)
  value.setdefault('scope','pa')
  analysis=guard(Interpretation.model_validate(interpretation_payload(value,row['input'])),row['input'],
     datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')),'Asia/Ho_Chi_Minh',row['model'])
  row['disposition']='tools';row['analysis']=analysis.model_dump(mode='json')
 except Exception as e:row['validation_error']=type(e).__name__+':'+str(e)[:120]

async def main():
 load_dotenv('.env.local',override=False)
 settings=LocalLLMSettings();adapter=LlamaServerAdapter(settings)
 try:
  model=await adapter.discover_model();schema=projected_schema()
  (ROOT/'projected-tool.json').write_text(json.dumps(schema,ensure_ascii=False,indent=2),encoding='utf-8')
  async with httpx.AsyncClient(trust_env=False,timeout=35) as client:
   for method in ('native','envelope','chat_baseline'):
    for case,text,expected in CASES:
     if method=='chat_baseline' and case not in ('chat_food','chat_learning','chat_sleep','chat_stress','calendar','task'):continue
     prompt=INSTRUCTIONS if method!='chat_baseline' else foundation_chat_prompt()
     if method=='envelope':prompt+=(' Khi cần công cụ, chỉ trả Interpretation JSON có scope="pa", '
       'operations gồm feature, action, entities; không sinh id/intent/source_text. Còn lại trả lời hội thoại bình thường.')
     messages=[{'role':'system','content':prompt}]
     if case=='context':messages += [
       {'role':'user','content':'Ngày mai tôi học lúc nào?'},
       {'role':'assistant','content':'Backend đã xác minh: buổi học tiếng Anh ngày mai 07:00–08:00; người dùng hiện đang nói về buổi này.'}]
     messages.append({'role':'user','content':text})
     payload=dict(model=model,messages=messages,stream=False,max_tokens=192,
       temperature=settings.chat_temperature,top_p=settings.top_p,top_k=settings.top_k,
       chat_template_kwargs={'enable_thinking':False})
     if method=='native':payload.update(tools=[{'type':'function','function':{
       'name':'business_request','description':'Server tra cứu hoặc chuẩn bị nghiệp vụ có confirmation, không tự ghi.',
       'parameters':schema}}],tool_choice='auto')
     start=time.monotonic();row=dict(method=method,case=case,input=text,expected=expected,model=model)
     try:
      async with asyncio.timeout(30):
       response=await client.post(settings.base_url+'/chat/completions',headers=adapter._headers(),json=payload)
       row.update(http=response.status_code,response=response.json())
       if response.is_success:validation(row)
     except Exception as e:row['error']=type(e).__name__
     row['elapsed_ms']=round((time.monotonic()-start)*1000,1)
     with (ROOT/'comparison.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
     print(method,case,row['elapsed_ms'],row.get('disposition') or row.get('error') or row.get('validation_error') or row.get('http'),flush=True)
 finally:await adapter.aclose()

if __name__=='__main__':asyncio.run(main())
