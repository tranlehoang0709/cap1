"""Controlled native-tool probes. No workflow execution or mutation."""
import asyncio,json,time,hashlib,shutil,os,sys
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import httpx
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import LLMRequest,ConversationKey
from app.services.live_local import local_voice_prompt
from app.personal_assistant.tool_registry import native_tool_definitions,_NATIVE
from app.services.audio_context import AudioContext

OUT=Path('.codex/prompt31l9b-evidence');OUT.mkdir(parents=True,exist_ok=True)
BEFORE=Path('.codex/prompt31l9b-before');BEFORE.mkdir(exist_ok=True)
FILES=['app/models/llm.py','app/clients/local/llama.py','app/services/llm.py',
 'app/services/live_local.py','app/services/orchestrator.py','app/services/backend_execution.py',
 'app/personal_assistant/tool_registry.py','app/personal_assistant/dialogue.py','tests/test_native_tools_31l9a.py']
MINIMAL=('Bạn là trợ lý hội thoại tiếng Việt có công cụ do Server cấp. Khi cần dữ liệu đã lưu của '
 'người dùng, gọi công cụ phù hợp; đã có quyền đọc, không cần xin phép thêm. '
 'Công cụ ghi chỉ chuẩn bị đề xuất, Server giữ consent và confirmation. '
 'Không bịa dữ liệu hoặc kết quả. Trả lời ngắn, tự nhiên khi không cần công cụ.')
ALL=frozenset(v[0] for v in _NATIVE.values())

async def main():
 hashes={}
 for name in FILES:
  p=Path(name);saved=BEFORE/name
  saved.parent.mkdir(parents=True,exist_ok=True)
  if not saved.exists():shutil.copy2(p,saved)
  hashes[name]=hashlib.sha256(p.read_bytes()).hexdigest()
 if not (OUT/'initial-hashes.json').exists():
  (OUT/'initial-hashes.json').write_text(json.dumps(hashes,indent=2),encoding='utf-8')
 load_dotenv('.env.local',override=False)
 adapter=LlamaServerAdapter(LocalLLMSettings())
 try:
  model=await adapter.discover_model()
  current_prompt=local_voice_prompt('Bạn là AIVA, trợ lý hội thoại tự nhiên.',None,native_tools=True)
  if os.getenv('ACTUAL_OWNER_PROFILE'):
   async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False,timeout=15) as backend:
    login=await backend.post('/auth/login',json={'email':'owner@example.invalid','password':'Only-Isolated-31i2!'})
    login.raise_for_status();auth={'Authorization':'Bearer '+login.json()['access_token']}
    profile=await backend.get('/user/ai/profile',headers=auth);owner=await backend.get('/users/me',headers=auth)
    profile.raise_for_status();owner.raise_for_status()
    current_prompt=local_voice_prompt(profile.json().get('systemPrompt') or adapter.settings.system_prompt,
        owner.json().get('display_name'),native_tools=True)
  captured=[]
  async def capture(request):
   if request.url.path.endswith('/chat/completions'):
    captured.append(json.loads(request.content))
    raise RuntimeError('DIAGNOSTIC_CAPTURE_ONLY')
  adapter._http().event_hooks['request'].append(capture)
  req=LLMRequest(ConversationKey('synthetic','diagnostic','test-device'),'probe',
   'Hôm nay tôi có bận không?',current_prompt,
   (),LLMSettings(_env_file=None,model=model,max_output_tokens=(adapter.settings.voice_chat_max_output_tokens
     if os.getenv('ACTUAL_OWNER_PROFILE') else 128),voice_chat_streaming=bool(os.getenv('ACTUAL_OWNER_PROFILE'))),
   tools=native_tool_definitions(ALL,proposals=True))
  try:
   async for _ in adapter.stream(req,AudioContext(deadline=time.monotonic()+10)):pass
  except RuntimeError as e:
   if str(e)!='DIAGNOSTIC_CAPTURE_ONLY':raise
  adapter._http().event_hooks['request'].remove(capture)
  payload=captured[0]
  (OUT/(os.getenv('PROVIDER_REQUEST_FILE','actual-provider-request')+'.json')).write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
  async with httpx.AsyncClient(trust_env=False,timeout=75) as client:
   base=adapter.settings.base_url.removesuffix('/v1')
   props=await client.get(base+'/props',headers=adapter._headers());props.raise_for_status()
   data=props.json()
   # /props contains model/template/settings, never save headers or credentials.
   (OUT/'runtime-props.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
   tools=payload['tools'];read=list(native_tool_definitions(ALL,proposals=False))
   one=[t for t in tools if t['function']['name']=='schedule_query']
   small=[t for t in read if t['function']['name'] in ('schedule_query','memory_query','task_query')]
   # Freeze all remaining wire fields, including the Server clock, across A/B.
   system=payload['messages'][0]['content'];suffix=system[system.index('\nLuôn trả lời'):]
   configurations=[('A',one,MINIMAL),('B',one,req.system_prompt),('C',small,MINIMAL),
     ('D',small,req.system_prompt),('E',read,MINIMAL),('F',read,req.system_prompt),
     ('G',tools,MINIMAL),('H',tools,req.system_prompt),('I',tools,req.system_prompt),('J',tools,req.system_prompt)]
   wanted=set(os.getenv('CONFIGS','A,B,C,D,E,F,G,H,I,J').split(','))
   for label,definitions,prompt in configurations:
    if label not in wanted:continue
    messages=[dict(role='system',content=prompt+suffix)]
    if label=='I':messages.extend([dict(role='user',content='Tôi muốn xem lịch trong ngày hôm nay.'),
      dict(role='assistant',content='Tôi sẽ tra cứu dữ liệu lịch của bạn.')])
    if label=='J':messages.extend([dict(role='user',content='Tạo lịch luyện đàn ngày mai.'),
      dict(role='assistant',content='Bản nháp luyện đàn đang thiếu giờ. Bạn muốn bắt đầu lúc mấy giờ?')])
    messages.append(dict(role='user',content=req.transcript))
    wire={**payload,'messages':messages,'tools':definitions}
    row=dict(configuration=label,input=req.transcript,request=wire,tool_count=len(definitions),events=[],calls=[],text='')
    # Count real tokenizer tokens, not character estimates.
    async def tokens(text):
     response=await client.post(base+'/tokenize',headers=adapter._headers(),json={'content':text,'add_special':False})
     response.raise_for_status();return len(response.json()['tokens'])
    row['component_tokens']={k:await tokens(v) for k,v in {
      'system':wire['messages'][0]['content'],'transcript':req.transcript,
      'tools_json':json.dumps(definitions,ensure_ascii=False)}.items()}
    rendered=await client.post(base+'/apply-template',headers=adapter._headers(),json=wire)
    row['template_http']=rendered.status_code
    if rendered.is_success:
     row['rendered']=rendered.json();row['rendered_tokens']=await tokens(row['rendered'].get('prompt',''))
    began=time.monotonic();first=None
    async with client.stream('POST',adapter.settings.base_url+'/chat/completions',headers=adapter._headers(),json=wire) as response:
     row['http']=response.status_code;row['headers_ms']=round((time.monotonic()-began)*1000,2)
     response.raise_for_status()
     async for line in response.aiter_lines():
      if not line.startswith('data:'):continue
      raw=line[5:].strip()
      if raw=='[DONE]':row['done_marker']=True;continue
      event=json.loads(raw);stamp=round((time.monotonic()-began)*1000,2)
      row['events'].append(dict(ms=stamp,data=event))
      if event.get('usage'):row['usage']=event['usage']
      if event.get('timings'):row['timings']=event['timings']
      for choice in event.get('choices',[]):
       delta=choice.get('delta') or {}
       if delta.get('content') or delta.get('tool_calls'):
        if first is None:first=stamp
       row['text']+=delta.get('content') or ''
       row['calls'].extend(delta.get('tool_calls') or [])
       if choice.get('finish_reason'):row['finish_reason']=choice['finish_reason']
    row['first_delta_ms']=first;row['total_ms']=round((time.monotonic()-began)*1000,2)
    with (OUT/(os.getenv('CONTROLLED_RUN','controlled')+'.jsonl')).open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(label,len(definitions),row.get('finish_reason'),len(row['calls']),row['total_ms'],flush=True)
 finally:await adapter.aclose()

if __name__=='__main__':asyncio.run(main())
