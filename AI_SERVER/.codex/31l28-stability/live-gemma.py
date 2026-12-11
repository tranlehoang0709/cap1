"""Real Gemma/Registry/Runner/Workflow. No Backend credentials or database writes.

Transport authorization is covered separately by ASGI tests. This is not device E2E.
"""
import asyncio,json,sys,time,uuid,statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.audio import AudioMetadata,TranscriptionResult
from app.models.llm import LLMRequest,LLMResult,ProviderDone,ProviderToolCall,Message
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt,handle_local_voice_transcript,handle_native_tool_calls
from app.services.llm import Conversation,LLMRunner
from app.services.turn_input import BoundedAudioInput,HalfDuplexTurn
from app.services.turn_detection import TurnDetector,TurnDetectionConfig,TextRules
from app.personal_assistant.tool_registry import native_tool_definitions,native_pending_context
from tests.test_native_pending_31l10a14 import fixture

OUT=Path(__file__).parent
CAPS=frozenset(('schedule.query','memory.query','task.query','task.unfinished_query','reminder.query',
 'plan.query','report.generate','memory.create','memory.update','memory.delete','event.create','event.update',
 'event.delete','task.create','task.update','reminder.update','plan.create','plan.update','plan.cancel'))
report={'level':'REAL_GEMMA_RUNNER_WORKFLOW; simulated device session/read adapter; NO Backend/MySQL/physical device E2E',
        'mutation_allowed':False,'cases':[],'long_conversation':[]}
if (OUT/'live-gemma.json').exists():
 previous=json.loads((OUT/'live-gemma.json').read_text(encoding='utf-8'))
 if previous.get('long_conversation'):report=previous
def save(): (OUT/'live-gemma.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

async def main():
 settings=LocalLLMSettings();provider=LlamaServerAdapter(settings)
 cfg=LLMSettings(_env_file=None,model='ggml-org/gemma-4-e4b-it-GGUF:Q4_0',max_output_tokens=settings.voice_chat_max_output_tokens,
                 max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True)
 prompt=local_voice_prompt(settings.system_prompt,'',native_tools=True)
 report['settings']={'context':settings.max_context_tokens,'output_tokens':cfg.max_output_tokens,
                     'model':cfg.model,'tool_catalog':len(native_tool_definitions(CAPS,proposals=True,controls=True)),
                     'profile':'Existing foundation Conversation Profile via local_voice_prompt; not fetched Backend personal profile'}
 try:
  flow,session,ctx,adapter=await fixture()
  conversation=Conversation(session.key,max_turns=16,max_history_chars=16000)
  runner=LLMRunner(cfg)
  for i in range(len(report['long_conversation']),105):
   # Real model calls for every turn. No forced business tool and no mutations.
   text=f'Lượt trò chuyện {i+1}: hãy nói một lời chúc ngắn trong một câu, không cần truy cập dữ liệu cá nhân.'
   audio=AudioContext(deadline=time.monotonic()+settings.timeout_seconds)
   inp=BoundedAudioInput(AudioMetadata('pcm',16000,1,20,'s16le'),audio,max_frames=1,max_bytes=640)
   turn=HalfDuplexTurn(uuid.uuid4().hex,TurnDetector(TurnDetectionConfig(700,300,15000),TextRules(('.',),()),started_at_ms=0),
                      inp,speech_activity=lambda _:False,emit=lambda _:None)
   turn.end_input(0)
   # General Chat should not be held hostage by the existing unrelated draft.
   tools=native_tool_definitions(CAPS,proposals=True,controls=True)
   selected=[]
   async def handler(req,calls,context):
    selected.extend({'name':c.name,'arguments':json.loads(c.arguments)} for c in calls)
    assert all(c.name in ('conversation_reply','clarification_request','unsupported_request') for c in calls),'General Chat selected business tool'
    return await handle_native_tool_calls(req,calls,context,session=session,schedule=adapter,
       calendar_workflow=flow,voice_session_id='ws',allowed_tools=CAPS,proposals=True,controls=True)
   started=time.monotonic();first=None;final=None
   try:
    async for event in runner.stream(provider,conversation,session.key,turn,TranscriptionResult(text,True),prompt,audio,
                                     tools=tools,tool_handler=handler,tool_choice='required'):
     if first is None:first=(time.monotonic()-started)*1000
     if isinstance(event,LLMResult):final=event
    assert final is not None and final.complete
   finally:
    await turn.aclose();conversation.release(turn)
   report['long_conversation'].append({'turn':i+1,'tools':selected,'reply':final.text,
      'first_output_ms':first,'total_ms':(time.monotonic()-started)*1000,'history_messages':len(conversation.history)})
   assert len(conversation.history)<=16*4+16*4  # bounded complete tool turns, not unbounded transcript accumulation
   save()
   if (i+1)%10==0:print(json.dumps({'real_gemma_turns':i+1,'last_ms':report['long_conversation'][-1]['total_ms']}),flush=True)
  for label,text in [
   ('cancel','Tôi muốn bỏ đề xuất đang soạn, chuyển sang chuyện khác.'),
   ('cancel_full_context','Thôi đừng lưu bản nháp này nữa, tôi đổi ý rồi.'),
   ('edit','Giữ đề xuất này nhưng đổi tên thành buổi đọc truyện.'),
   ('read_proposal','Bạn đọc lại nội dung đề xuất đang chờ giúp tôi.'),
  ]:
   if any(c['case']==label for c in report['cases']):continue
   flow,session,ctx,adapter=await fixture()
   if label.startswith('cancel'):
    flow._drafts[flow._key(ctx)]={'operation':'create','state':'COLLECTING_INFO','title':'đọc sách',
                                'created':flow._now(),'timezone':flow.timezone}
   audio=AudioContext(deadline=time.monotonic()+settings.timeout_seconds)
   started=time.monotonic()
   direct=await handle_local_voice_transcript(session,text,audio,adapter,flow,'ws',native_mode=True,native_required=True)
   assert direct is None, 'Natural pending decision should reach shared Required tool selection'
   snap=audio.native_pending_snapshot;tools=native_tool_definitions(CAPS,proposals=True,controls=True,pending=snap)
   history=tuple(Message('user' if j%2==0 else 'assistant','Nội dung trò chuyện trước đó. '*40) for j in range(210)) if label=='cancel_full_context' else ()
   req=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,history,cfg,tools=tools,tool_choice='required',
                  pending_context=json.dumps(native_pending_context(snap),ensure_ascii=False))
   calls=[];done=None;first=None
   async for e in provider.stream(req,audio):
    if first is None:first=(time.monotonic()-started)*1000
    if isinstance(e,ProviderToolCall):calls.append(e.call)
    elif isinstance(e,ProviderDone):done=e
   before=list(adapter.calls)
   result=await handle_native_tool_calls(req,tuple(calls),audio,session=session,schedule=adapter,
      calendar_workflow=flow,voice_session_id='ws',allowed_tools=CAPS,proposals=True,controls=True)
   cleared=flow.stop_snapshot(ctx,'calendar') is None
   report['cases'].append({'case':label,'input':text,'calls':[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls],
      'result':result,'cleared':cleared,'first_output_ms':first,'total_ms':(time.monotonic()-started)*1000,
      'finish':done.reason if done else None,'usage':str(done.usage) if done else None,'history_input_messages':len(history)})
   save()
   assert calls and calls[0].name=='pending_response'
   if label.startswith('cancel'):assert cleared and adapter.calls==before
   print(json.dumps({'case':label,'cleared':cleared,'calls':[c.name for c in calls]},ensure_ascii=False),flush=True)
  times=[r['total_ms'] for r in report['long_conversation']]
  report['summary']={'real_gemma_turns':len(times),'median_ms':statistics.median(times),'p95_ms':sorted(times)[int(len(times)*.95)-1],
                     'status':'PASS_GEMMA_RUNTIME_NOT_DEVICE_E2E'};save()
 finally:await provider.aclose();save()

asyncio.run(main())
