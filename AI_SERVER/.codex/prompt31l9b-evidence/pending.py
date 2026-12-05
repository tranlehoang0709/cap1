"""Real pending proposal, full-catalog independent read, then explicit refusal."""
import os,json,time,asyncio
from pathlib import Path
exec(Path('.codex/prompt31l3-evidence/integration.py').read_text(encoding='utf-8-sig').split('\nasync def main():')[0])
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import ProviderToolCall,Message
from app.models.audio import TranscriptionResult
from app.services.llm import LLMRunner,Conversation
from app.services.live_local import handle_native_tool_calls,local_voice_prompt
from app.personal_assistant.tool_registry import _NATIVE,native_tool_definitions
from app.personal_assistant.tool_boundary import TrustedToolContext
OUT=Path('.codex/prompt31l9b-evidence')
async def main():
 load_dotenv('.env.local',override=False);adapter=LlamaServerAdapter(LocalLLMSettings());wire=[];sse=[]
 async def capture(request):
  if request.url.path.endswith('/chat/completions'):wire.append(json.loads(request.content))
 adapter._http().event_hooks['request'].append(capture)
 original_lines=adapter._lines
 started=time.monotonic()
 async def lines(response,context):
  async for line in original_lines(response,context):
   if line.startswith('data:'):sse.append(dict(ms=(time.monotonic()-started)*1000,raw=line))
   yield line
 adapter._lines=lines
 try:
  model=await adapter.discover_model()
  async with httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=15) as http:
   voice=await login(http,'owner','9','4');voice._proof=dto.DeviceProof(deviceUid='31i2-owner',credential=SecretStr('owner'*10))
   voice.adapter.device_service_token='c'*43
   context=TrustedToolContext(voice.key.user_id,voice.key.session_id,'pending',device_id=voice.key.device_id)
   title='NativePending'+uuid4().hex[:8]
   utterance=f'Tạo lịch {title} ngày mai từ 14 giờ đến 15 giờ.'
   reply=await voice.say(utterance)
   original=voice.flow.pending_confirmation_context(context)
   assert original,'Real Backend did not prepare pending'
   conv=Conversation(voice.key,max_turns=10,max_history_chars=64000)
   conv._history=(Message('user',utterance),Message('assistant',reply))
   allowed=frozenset(v[0] for v in _NATIVE.values());tools=native_tool_definitions(allowed,proposals=True)
   turn=make_turn();turn.audio.context.deadline=time.monotonic()+60
   row=dict(pending_created=True,proposal_reply=reply,input='Hôm nay tôi có những lịch nào?',
     tool_count=len(tools),native_calls=[],native_results=[])
   async def handler(request,calls,ctx):
    row['native_calls'].extend(vars(c) for c in calls)
    result=await handle_native_tool_calls(request,calls,ctx,session=voice,schedule=voice.adapter,
       calendar_workflow=voice.flow,voice_session_id=voice.key.session_id,allowed_tools=allowed,proposals=True)
    row['native_results'].append(result);return result
   try:
    result=[v async for v in LLMRunner(LLMSettings(_env_file=None,model=model,max_output_tokens=768,max_output_chars=2400,voice_chat_streaming=True)).stream(
       adapter,conv,voice.key,turn,TranscriptionResult(row['input'],True),
       json.loads((OUT/'effective-factory-profile.json').read_text(encoding='utf-8'))['system_prompt'],turn.audio.context,
       tools=tools,tool_handler=handler)]
    row.update(answer=result[-1].text,complete=result[-1].complete)
   except Exception as error:row.update(error=type(error).__name__,detail=str(error))
   finally:await turn.aclose();conv.release(turn,interrupted=not row.get('complete',False))
   row['pending_preserved']=voice.flow.pending_confirmation_context(context)==original
   row['refusal']=await handle_local_voice_transcript(voice,'Từ chối.',AudioContext(deadline=None),
        voice.adapter,voice.flow,voice.key.session_id,native_mode=True)
   row['pending_cleared']=voice.flow.pending_confirmation_context(context) is None
   row['event_rows_after_refusal']=snapshot(title)
   row['no_event_created']=not row['event_rows_after_refusal']
   row['wire_requests']=wire
   row['sse']=sse
   assert row['pending_preserved'] and row['pending_cleared'] and row['no_event_created']
   (OUT/'pending.json').write_text(json.dumps(row,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
   print(json.dumps({k:v for k,v in row.items() if k not in ('wire_requests','sse')},ensure_ascii=False))
 finally:await adapter.aclose()
if __name__=='__main__':
 from tests.test_llm import make_turn
 asyncio.run(main())
