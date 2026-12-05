import asyncio, json, time
from pathlib import Path
from dotenv import load_dotenv
import httpx
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.personal_assistant.schema import generation_schema
from app.personal_assistant.prompt import foundation_chat_prompt

ROOT=Path('.codex/prompt31l9-evidence')

async def main():
 load_dotenv('.env.local',override=False)
 adapter=LlamaServerAdapter(LocalLLMSettings())
 try:
  model=await adapter.discover_model()
  async with httpx.AsyncClient(trust_env=False,timeout=30) as client:
   r=await client.get(adapter.settings.base_url.removesuffix('/v1')+'/props',headers=adapter._headers())
   props=r.json() if r.is_success else {}
   template=props.get('chat_template','')
   (ROOT/'chat-template.txt').write_text(template,encoding='utf-8')
   metadata=dict(model=model,props_http=r.status_code,props_keys=list(props),
     template_chars=len(template),tool_markers={k:k in template for k in ('tools','tool_calls','function','tool_response')},
     build_info=props.get('build_info'),
     generation={k:v for k,v in props.get('default_generation_settings',{}).items()
                 if k in ('n_ctx','n_predict','temperature','top_p','top_k','seed')})
   (ROOT/'runtime.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
   print(json.dumps(metadata,ensure_ascii=False),flush=True)
   schema=generation_schema(server_operation_ids=True)
   tool={'type':'function','function':{'name':'business_request',
      'description':'Yêu cầu Server tra cứu hoặc chuẩn bị nghiệp vụ cá nhân. Chưa thực thi ghi; cần consent và confirmation.',
      'parameters':schema}}
   payload=dict(model=model,messages=[{'role':'system','content':
      'Bạn là trợ lý hội thoại tiếng Việt. Trả lời tự nhiên các câu hỏi thông thường. '
      'Dùng business_request khi cần dữ liệu lịch, trí nhớ, công việc, nhắc nhở hoặc kế hoạch của người dùng. '
      'Không tự bịa dữ liệu cá nhân, ID hay kết quả thực thi. Chưa ghi dữ liệu khi chưa có xác nhận. '
      'Lịch là PA-01, trí nhớ PA-04, công việc PA-10, nhắc nhở PA-02, kế hoạch PA-06. '
      'Tra cứu dùng action query; dữ liệu người dùng nói nằm trong entities.'},
      {'role':'user','content':'Hôm nay tôi có bận không?'}],tools=[tool],tool_choice='auto',
      stream=False,max_tokens=160,temperature=adapter.settings.chat_temperature,
      top_p=adapter.settings.top_p,top_k=adapter.settings.top_k,chat_template_kwargs={'enable_thinking':False})
   start=time.monotonic()
   try:
    async with asyncio.timeout(30):
     response=await client.post(adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=payload)
     value=response.json()
     row=dict(method='native',input='Hôm nay tôi có bận không?',http=response.status_code,
       elapsed_ms=(time.monotonic()-start)*1000,response=value)
   except Exception as e:row=dict(method='native',error=type(e).__name__,elapsed_ms=(time.monotonic()-start)*1000)
   (ROOT/'native-first.json').write_text(json.dumps(row,ensure_ascii=False,indent=2),encoding='utf-8')
   print(json.dumps(row,ensure_ascii=False)[:3500],flush=True)
 finally:await adapter.aclose()

asyncio.run(main())
