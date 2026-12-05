import asyncio,json,time
from pathlib import Path
from dotenv import load_dotenv
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.personal_assistant.tool_registry import get_tool

async def main():
 load_dotenv('.env.local',override=False)
 a=LlamaServerAdapter(LocalLLMSettings())
 try:
  model=await a.discover_model()
  spec=get_tool('schedule.query')
  parameters={'type':'object','properties':{
       'query':spec.input_model.model_json_schema()['properties']['query']},'required':['query']}
  tool={'type':'function','function':{'name':'schedule_query','description':spec.purpose+
       '. Đọc lịch đã lưu của chính người dùng để trả lời họ có bận không. Không ghi dữ liệu.',
       'parameters':parameters}}
  messages=[{'role':'system','content':'Bạn là trợ lý hội thoại tiếng Việt có công cụ đọc lịch đã được Server cấp quyền. '
      'Khi cần lịch cá nhân, hãy gọi công cụ để lấy dữ liệu thực tế; không hỏi xin cấp quyền đọc lần nữa. '
      'Không biết lịch trước khi có kết quả công cụ. Không tự tạo hoặc sửa lịch.'},
      {'role':'user','content':'Hôm nay tôi có bận không?'}]
  async with httpx.AsyncClient(trust_env=False,timeout=35) as c:
   for label,choice,extra in (('auto','auto',[]),('required','required',[]),
       ('consented','auto',[{'role':'assistant','content':'Bạn có muốn tôi kiểm tra lịch hôm nay không?'},
                             {'role':'user','content':'Đồng ý, kiểm tra giúp tôi.'}])):
    start=time.monotonic();row={'case':label,'choice':choice,'tool':'schedule.query'}
    payload=dict(model=model,messages=messages+extra,tools=[tool],tool_choice=choice,stream=False,
      max_tokens=128,temperature=a.settings.chat_temperature,top_p=a.settings.top_p,
      top_k=a.settings.top_k,chat_template_kwargs={'enable_thinking':False})
    try:
     async with asyncio.timeout(30):
      r=await c.post(a.settings.base_url+'/chat/completions',headers=a._headers(),json=payload)
      row.update(http=r.status_code,response=r.json())
    except Exception as e:row['error']=type(e).__name__
    row['elapsed_ms']=round((time.monotonic()-start)*1000,1)
    with Path('.codex/prompt31l9-evidence/native-simple.jsonl').open('a',encoding='utf-8') as f:
     f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(json.dumps(row,ensure_ascii=False)[:2400],flush=True)
 finally:await a.aclose()
asyncio.run(main())
