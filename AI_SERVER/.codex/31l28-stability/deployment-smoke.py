import asyncio,json,sys,time,uuid
from pathlib import Path
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));load_dotenv(ROOT/'.env.local')
from tests.test_native_pending_31l10a14 import fixture
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import LLMRequest,Message,ProviderToolCall,ProviderDone
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt,handle_local_voice_transcript,handle_native_tool_calls
from app.personal_assistant.tool_registry import native_tool_definitions,native_pending_context,native_tool_analysis
OUT=Path(__file__).with_suffix('.json')
async def main():
 s=LocalLLMSettings();p=LlamaServerAdapter(s)
 caps=frozenset(('schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate','memory.create','memory.update','memory.delete','event.create','event.update','event.delete','task.create','task.update','reminder.update','plan.create','plan.update','plan.cancel'))
 cfg=LLMSettings(_env_file=None,model='ggml-org/gemma-4-e4b-it-GGUF:Q4_0',max_output_tokens=s.voice_chat_max_output_tokens,max_output_chars=s.voice_chat_max_output_chars,voice_chat_streaming=True)
 prompt=local_voice_prompt(s.system_prompt,'',native_tools=True)
 flow,session,ctx,adapter=await fixture();history=[];report={'level':'REAL_GEMMA_LOCAL_WORKFLOW; RAM test session, not physical device or Backend E2E','cases':[]}
 try:
  for i,text in enumerate(['Tôi đổi ý rồi, đừng lưu bản nháp này nữa.','Bạn nhớ những thông tin gì về tôi?']):
   audio=AudioContext(deadline=time.monotonic()+s.timeout_seconds)
   direct=await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
   assert direct is None
   snap=audio.native_pending_snapshot
   tools=native_tool_definitions(caps,proposals=True,controls=True,pending=snap)
   req=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,tuple(history),cfg,tools=tools,tool_choice='required',pending_context=json.dumps(native_pending_context(snap),ensure_ascii=False) if snap else None)
   calls=[];done=None;started=time.monotonic();first=None
   async for e in p.stream(req,audio):
    if first is None:first=(time.monotonic()-started)*1000
    if isinstance(e,ProviderToolCall):calls.append(e.call)
    elif isinstance(e,ProviderDone):done=e
   entry={'input':text,'calls':[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls],'total_ms':(time.monotonic()-started)*1000,'first_valid_output_ms':first,'usage':str(done.usage) if done else None,'pending_before':bool(snap)}
   if i==0:
    assert len(calls)==1 and calls[0].name=='pending_response'
    entry['result']=await handle_native_tool_calls(req,tuple(calls),audio,session=session,schedule=adapter,calendar_workflow=flow,voice_session_id='ws',allowed_tools=caps,proposals=True,controls=True)
    entry['pending_after']=flow.stop_snapshot(ctx,'calendar');entry['adapter_calls']=adapter.calls;report['cases'].append(entry);OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');assert flow.stop_snapshot(ctx,'calendar') is None and adapter.calls==['event.check_conflict'];report['cases'].pop()
    history.extend([Message('user',text),Message('assistant',entry['result'][0]['reply'])])
   else:
    assert snap is None and len(calls)==1 and calls[0].name=='memory_query'
    analysis=native_tool_analysis(calls[0],req,caps,proposals=True,controls=True)
    entry['analysis']=analysis.model_dump(mode='json')
    entry['backend_executed']=False
   report['cases'].append(entry)
   OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
  report['status']='PASS_GEMMA_CANCEL_AND_CROSS_DOMAIN_SELECTION_NOT_DEVICE_E2E'
  OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
  print(json.dumps({'status':report['status'],'tools':[c['calls'][0]['name'] for c in report['cases']],'latency_ms':[round(c['total_ms'],1) for c in report['cases']]}))
 finally:await p.aclose()
asyncio.run(main())
