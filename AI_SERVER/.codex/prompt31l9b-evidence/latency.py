"""Real native read pairs; only continuation clock reuse differs between modes."""
import os,json,time,asyncio
from pathlib import Path
exec(Path('.codex/prompt31l3-evidence/integration.py').read_text(encoding='utf-8-sig').split('\nasync def main():')[0])
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import ProviderDone,ProviderToolCall
from app.models.audio import TranscriptionResult
from app.services.llm import LLMRunner,Conversation
from app.services.live_local import handle_native_tool_calls
from app.personal_assistant.tool_registry import _NATIVE,native_tool_definitions
from tests.test_llm import make_turn
OUT=Path('.codex/prompt31l9b-evidence')
async def main():
 load_dotenv('.env.local',override=False);adapter=LlamaServerAdapter(LocalLLMSettings());active=None
 model=await adapter.discover_model();allowed=frozenset(v[0] for v in _NATIVE.values());tools=native_tool_definitions(allowed,proposals=True)
 prompt=('Bạn là trợ lý hội thoại tiếng Việt có công cụ đọc lịch do Server cấp. '
    'Nếu cần lịch của người dùng, gọi công cụ để lấy dữ liệu thực tế, không xin cấp quyền đọc lần nữa. '
    'Sau kết quả công cụ, trả lời ngắn 1–2 câu dựa đúng dữ liệu. Không tự ghi dữ liệu hoặc báo đã lưu.')
 async def hook(request):
  if request.url.path.endswith('/chat/completions'):
   body=json.loads(request.content);body['seed']=42
   active.setdefault('request_starts_ms',[]).append((time.monotonic()-active['started'])*1000)
   if active['mode']=='frozen_clock' and active['requests']:
    body['messages'][0]['content']=active['requests'][0]['messages'][0]['content']
   active['requests'].append(body);request._content=json.dumps(body,ensure_ascii=False).encode()
   request.stream=httpx.ByteStream(request._content);request.headers['content-length']=str(len(request._content))
 adapter._http().event_hooks['request'].append(hook)
 original_lines=adapter._lines
 async def lines(response,context):
  async for line in original_lines(response,context):
   if line.startswith('data:'):
    active['sse'].append(dict(ms=(time.monotonic()-active['started'])*1000,raw=line))
   yield line
 adapter._lines=lines
 try:
  async with httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=15) as http:
   voice=await login(http,'owner','9','4')
   for repetition in range(1,4):
    for mode in os.getenv('LATENCY_MODES','new_clock,frozen_clock').split(','):
     active=dict(repetition=repetition,mode=mode,requests=[],sse=[],results=[],calls=[],started=time.monotonic())
     turn=make_turn();turn.audio.context.deadline=time.monotonic()+90
     conv=Conversation(voice.key,max_turns=10,max_history_chars=64000)
     cfg=LLMSettings(_env_file=None,model=model,max_output_tokens=128,max_output_chars=1800)
     async def handler(request,calls,context):
      start=time.monotonic()
      result=await handle_native_tool_calls(request,calls,context,session=voice,schedule=voice.adapter,
        calendar_workflow=voice.flow,voice_session_id=voice.key.session_id,allowed_tools=allowed,proposals=False)
      active['calls'].extend(vars(c) for c in calls)
      active['results'].append(dict(result=result,ms=(time.monotonic()-start)*1000));return result
     try:
      events=[v async for v in LLMRunner(cfg).stream(adapter,conv,voice.key,turn,
         TranscriptionResult('Hôm nay tôi có bận không?',True),prompt,turn.audio.context,tools=tools,tool_handler=handler)]
      active.update(answer=events[-1].text,complete=events[-1].complete,reason=events[-1].reason)
     except Exception as e:active.update(error=type(e).__name__,detail=str(e))
     finally:
      active['total_ms']=(time.monotonic()-active.pop('started'))*1000
      await turn.aclose();conv.release(turn,interrupted=not active.get('complete',False))
      if mode=='source_reference' and len(active['requests'])==2:
       assert active['requests'][0]['messages'][0]['content']==active['requests'][1]['messages'][0]['content']
      with (OUT/(os.getenv('LATENCY_RUN','latency')+'.jsonl')).open('a',encoding='utf-8') as f:f.write(json.dumps(active,ensure_ascii=False,default=str)+'\n')
      print(repetition,mode,len(active['calls']),active.get('reason') or active.get('detail'),active['total_ms'],flush=True)
 finally:await adapter.aclose()
if __name__=='__main__':asyncio.run(main())
