"""Real Gemma smoke and read-only Backend, before/after runner; no restart."""
import os,json,time,asyncio,importlib.util
from pathlib import Path
exec(Path('.codex/prompt31l3-evidence/integration.py').read_text(encoding='utf-8-sig').split('\nasync def main():')[0])
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import TextChunk
from app.models.audio import TranscriptionResult
from app.services.llm import LLMRunner,Conversation
from app.services.live_local import handle_native_tool_calls
from app.personal_assistant.tool_registry import native_tool_definitions,_NATIVE
from tests.test_llm import make_turn
OUT=Path('.codex/prompt31l9b1-evidence')
async def main():
 load_dotenv('.env.local',override=False)
 adapter=LlamaServerAdapter(LocalLLMSettings());active=None;fixed_system=None
 spec=importlib.util.spec_from_file_location('before_31l9b1',Path('.codex/prompt31l9b1-before/app/services/llm.py'))
 old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
 async def hook(request):
  nonlocal fixed_system
  if request.url.path.endswith('/chat/completions'):
   data=json.loads(request.content);data['seed']=42
   if fixed_system is None:fixed_system=data['messages'][0]['content']
   data['messages'][0]['content']=fixed_system
   active['requests'].append(data)
   request._content=json.dumps(data,ensure_ascii=False).encode();request.stream=httpx.ByteStream(request._content)
   request.headers['content-length']=str(len(request._content))
 adapter._http().event_hooks['request'].append(hook)
 original_lines=adapter._lines
 async def lines(response,context):
  async for line in original_lines(response,context):
   if line.startswith('data:'):active['sse'].append(dict(ms=(time.monotonic()-active['start'])*1000,raw=line))
   yield line
 adapter._lines=lines
 try:
  model=await adapter.discover_model()
  prompt=json.loads(Path('.codex/prompt31l9b-evidence/effective-factory-profile.json').read_text(encoding='utf-8'))['system_prompt']
  async with httpx.AsyncClient(base_url=BASE,timeout=15,trust_env=False) as http:
   assert BASE=='http://127.0.0.1:43000'
   voice=await login(http,'owner','9','4')
   voice._proof=dto.DeviceProof(deviceUid='31i2-owner',credential=SecretStr('owner'*10))
   voice.adapter.device_service_token='c'*43
   exchange=voice.adapter.reminder_exchange
   async def observed(action,payload,*args,**kwargs):
    assert action in ('query','events'),'Read-only smoke'
    r=await exchange(action,payload,*args,**kwargs)
    active['backend'].append(dict(action=action,payload=payload,result=r));return r
   voice.adapter.reminder_exchange=observed
   allowed=frozenset(v[0] for v in _NATIVE.values());tools=native_tool_definitions(allowed,proposals=True)
   for case,text,native in [('general_chat','Vì sao bầu trời có màu xanh?',False),
       ('native_chat','Vì sao bầu trời có màu xanh?',True),
       ('native_reminder','Đọc thời điểm nhắc của lịch NativeDiagnosisMeeting.',True)]:
    for name,runner in [('before',old.LLMRunner),('after',LLMRunner)]:
     active=dict(case=case,runner=name,input=text,requests=[],sse=[],backend=[],calls=[],start=time.monotonic(),chunks=[])
     conv=Conversation(voice.key,max_turns=10,max_history_chars=64000);turn=make_turn(seconds=180)
     async def handler(request,calls,context):
      active['calls'].extend(vars(c) for c in calls)
      r=await handle_native_tool_calls(request,calls,context,session=voice,schedule=voice.adapter,
         calendar_workflow=voice.flow,voice_session_id=voice.key.session_id,allowed_tools=allowed,proposals=True)
      assert all(not x.get('mutated') for x in r)
      active.setdefault('results',[]).append(r);return r
     try:
      async for e in runner(LLMSettings(_env_file=None,model=model,max_output_tokens=768,
             max_output_chars=2400,voice_chat_streaming=True)).stream(adapter,conv,voice.key,turn,
             TranscriptionResult(text,True),prompt,turn.audio.context,tools=tools if native else (),
             tool_handler=handler if native else None):
       if isinstance(e,TextChunk):active['chunks'].append(dict(ms=(time.monotonic()-active['start'])*1000,text=e.text,tts_safe=e.tts_safe))
       else:active.update(answer=e.text,complete=e.complete)
      if case=='native_reminder':
       active['pass']=bool(active['calls'] and active['backend'] and active.get('complete') and
          any(r['action']=='query' and r['result'] is not None and r['result'].get('items')==[] for r in active['backend']))
      else:active['pass']=bool(active.get('complete') and not active['calls'] and active.get('answer'))
     except Exception as e:active.update(error=type(e).__name__,detail=str(e),**{'pass':False})
     finally:
      active['total_ms']=(time.monotonic()-active.pop('start'))*1000
      await turn.aclose();conv.release(turn,interrupted=not active.get('complete',False))
      with (OUT/'smoke.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(active,ensure_ascii=False,default=str)+'\n')
      print(case,name,active['pass'],round(active['total_ms'],2),active.get('answer') or active.get('detail'),flush=True)
 finally:await adapter.aclose()
asyncio.run(main())
