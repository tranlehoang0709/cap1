"""Real Gemma tool request -> existing read workflow -> isolated Backend -> streamed answer."""
import asyncio,json,os,time
from pathlib import Path
exec(Path(os.environ['AIVA_31K_DIR']).joinpath('dispatcher.py').read_text(encoding='utf-8-sig').split('async def main():')[0])
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.personal_assistant.tool_registry import get_tool
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.schema import Operation,Entities,Temporal
from app.personal_assistant.tool_contracts import QueryArgs
from app.personal_assistant.understanding import quoted_span

async def main():
 load_dotenv('.env.local',override=False)
 a=LlamaServerAdapter(LocalLLMSettings());out=Path('.codex/prompt31l9-evidence')
 try:
  model=await a.discover_model();spec=get_tool('schedule.query');text='Hôm nay tôi có bận không?'
  tool={'type':'function','function':{'name':'schedule_query','description':spec.purpose+
      '. Đọc lịch đã lưu của chính người dùng. Không ghi dữ liệu.',
      'parameters':{'type':'object','properties':{'query':spec.input_model.model_json_schema()['properties']['query']},'required':['query']}}}
  messages=[{'role':'system','content':'Bạn là trợ lý hội thoại tiếng Việt có công cụ đọc lịch do Server cấp. '
      'Nếu cần lịch của người dùng, gọi công cụ để lấy dữ liệu thực tế, không xin cấp quyền đọc lần nữa. '
      'Sau kết quả công cụ, trả lời ngắn 1–2 câu dựa đúng dữ liệu. Không tự ghi dữ liệu hoặc báo đã lưu.'},
      {'role':'user','content':text}]
  started=time.monotonic()
  async with httpx.AsyncClient(trust_env=False,timeout=30) as llm, httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=15) as http:
   model_request=dict(model=model,messages=messages,tools=[tool],tool_choice='auto',stream=False,
       max_tokens=128,temperature=a.settings.chat_temperature,top_p=a.settings.top_p,top_k=a.settings.top_k,
       chat_template_kwargs={'enable_thinking':False})
   response=await llm.post(a.settings.base_url+'/chat/completions',headers=a._headers(),json=model_request)
   response.raise_for_status();packet=response.json();message=packet['choices'][0]['message']
   calls=message.get('tool_calls',[]);assert len(calls)==1,calls
   call=calls[0];assert call['function']['name']=='schedule_query'
   args=json.loads(call['function']['arguments']);assert set(args)=={'query'}
   assert len(args['query'])<=16000
   tool_ms=(time.monotonic()-started)*1000
   voice=await login(http,'owner','9','4')
   context=TrustedToolContext(voice.key.user_id,voice.key.session_id,'native-read',
       device_id=voice.key.device_id,dialogue_ready=True,delegation_token=voice.delegation_token)
   validated=QueryArgs(query=args['query'],timezone=voice.flow.timezone)
   # Existing temporal normalization, not a new intent parser or fabricated command.
   window=voice.flow._pa08_window(voice.flow._fold(validated.query),validated.query,default_today=False)
   assert window,'missing temporal evidence'
   source_window=voice.flow._pa08_window(voice.flow._fold(text),text,default_today=False)
   assert source_window and window[:2]==source_window[:2],'tool dates contradict current utterance'
   raw=text  # evidence is the original utterance; the existing parser owns date normalization
   op=Operation(id='op1',intent=text,source_text=text,feature='PA-08',action='query',
       entities=Entities(start=Temporal(raw=raw)))
   reply=await voice.flow.scoped_read(op,text,context,voice.adapter,AudioContext(deadline=time.monotonic()+15))
   assert ('schedule.query',200) in voice.adapter.http_trace,voice.adapter.http_trace
   assert all('query' in name for name,status in voice.adapter.http_trace)
   tool_result={'verified_readback':reply,'read_only':True,'timezone':voice.flow.timezone}
   followup=messages+[message,{'role':'tool','tool_call_id':call['id'],
       'content':json.dumps(tool_result,ensure_ascii=False)}]
   payload={**model_request,'messages':followup,'stream':True,'stream_options':{'include_usage':True}}
   deltas=[];first=None;finish=None;second_calls=[];answer_start=time.monotonic()
   async with llm.stream('POST',a.settings.base_url+'/chat/completions',headers=a._headers(),json=payload) as stream:
    stream.raise_for_status()
    async for line in stream.aiter_lines():
     if not line.startswith('data:'):continue
     data=line[5:].strip()
     if data=='[DONE]':break
     event=json.loads(data)
     for choice in event.get('choices',[]):
      delta=choice.get('delta') or {}
      if delta.get('content'):
       if first is None:first=(time.monotonic()-answer_start)*1000
       deltas.append(delta['content'])
      if delta.get('tool_calls'):second_calls.extend(delta['tool_calls'])
      if choice.get('finish_reason'):finish=choice['finish_reason']
   answer=''.join(deltas)
   assert answer and not second_calls and finish=='stop',(answer,finish,second_calls)
   result=dict(status='PASS_ISOLATED_REAL_GEMMA_READ_TOOL_AND_STREAM',input=text,model=model,
       function=call['function'],tool_ms=tool_ms,backend_requests=voice.adapter.http_trace,
       tool_result=tool_result,answer=answer,first_answer_token_ms=first,
       answer_ms=(time.monotonic()-answer_start)*1000,total_ms=(time.monotonic()-started)*1000,
       finish=finish,content_deltas=len(deltas),mutations=0,
       note='Direct diagnostic HTTP transport; production provider has not been changed')
   (out/'native-read-integration.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
   print(json.dumps(result,ensure_ascii=False),flush=True)
 finally:await a.aclose()

asyncio.run(main())
