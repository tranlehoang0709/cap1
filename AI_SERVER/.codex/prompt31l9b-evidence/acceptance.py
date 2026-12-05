"""Three fixed full-catalog runs: real model, shared runner and isolated workflows."""
import os,json,time,asyncio,sys
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
exec(Path('.codex/prompt31l3-evidence/integration.py').read_text(encoding='utf-8-sig').split('\nasync def main():')[0])
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import ProviderToolCall,ProviderDone,Message,NativeToolCall
from app.models.audio import TranscriptionResult
from app.services.llm import Conversation,LLMRunner
from app.services.live_local import handle_native_tool_calls,local_voice_prompt
from app.personal_assistant.tool_registry import native_tool_definitions,_NATIVE
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.tool_boundary import TrustedToolContext
from tests.test_llm import make_turn
OUT=Path('.codex/prompt31l9b-evidence')
CASES=[
 ('chat_greeting','Chào bạn, hôm nay bạn thế nào?',()),
 ('chat_knowledge','Vì sao bầu trời có màu xanh?',()),
 ('chat_plan_word','Lập kế hoạch có giúp giảm căng thẳng không?',()),
 ('chat_work_word','Bạn nghĩ sao về việc cân bằng công việc và cuộc sống?',()),
 ('calendar_old','Hôm nay tôi có bận không?',('schedule_query',)),
 ('calendar_new','Hãy tra cứu những sự kiện đã lưu của tôi trong hôm nay.',('schedule_query',)),
 ('memory_old','Bạn nhớ gì về tôi?',('memory_query',)),
 ('memory_new','Cho tôi xem các thói quen mà bạn đã ghi nhớ.',('memory_query',)),
 ('task_new','Liệt kê những công việc đã lưu của tôi.',('task_query',)),
 ('progress_new','Đọc tiến độ công việc {task}.',('task_progress_query',)),
 ('unfinished_new','Cho tôi danh sách công việc chưa hoàn thành.',('task_unfinished_query',)),
 ('reminder_new','Đọc thời điểm nhắc của lịch {event}.',('reminder_query',)),
 ('planning_new','Liệt kê các kế hoạch cá nhân đã lưu của tôi.',('planning_query',)),
 ('report_new','Lấy báo cáo công việc tuần này giúp tôi.',('reporting_query',)),
 ('proposal_create','Tạo lịch tập đàn ngày mai từ 14 giờ đến 15 giờ.',('event_create_proposal',)),
 ('proposal_update','Dời lịch {event} ngày mai muộn hơn một tiếng.',('event_update_proposal',)),
 ('proposal_delete','Xóa lịch {event} ngày mai.',('event_delete_proposal',)),
 ('proposal_missing','Tạo lịch đọc sách.',('event_create_proposal',)),
 ('context','Buổi đó sẽ bắt đầu lúc mấy giờ?',('schedule_query',)),
 ('multi','Tra cứu lịch hôm nay và danh sách công việc chưa hoàn thành.',('schedule_query','task_unfinished_query'))]

async def main():
 assert BASE=='http://127.0.0.1:43000'
 load_dotenv('.env.local',override=False);adapter=LlamaServerAdapter(LocalLLMSettings());active=None;wire=[]
 model=await adapter.discover_model();cfg=LLMSettings(_env_file=None,model=model,max_output_tokens=128,max_output_chars=1800)
 if os.getenv('REAL_VOICE_PROFILE'):
  cfg=LLMSettings(_env_file=None,model=model,voice_chat_streaming=True,
     max_output_tokens=adapter.settings.voice_chat_max_output_tokens,
     max_output_chars=adapter.settings.voice_chat_max_output_chars)
 allowed=frozenset(v[0] for v in _NATIVE.values());tools=native_tool_definitions(allowed,proposals=True)
 prompt=local_voice_prompt('Bạn là AIVA, trợ lý hội thoại tự nhiên.',None,native_tools=True)
 async def capture(request):
  if request.url.path.endswith('/chat/completions') and active is not None:
   data=json.loads(request.content);data['seed']=42
   # Freeze the diagnostic reference time so cache comparisons are meaningful.
   # Transcript/history/tools/production sampling and output cap stay intact.
   if wire:
    data['messages'][0]['content']=wire[0]['messages'][0]['content']
   wire.append(data);active['wire_requests'].append(data)
   request._content=json.dumps(data,ensure_ascii=False).encode()
   request.stream=httpx.ByteStream(request._content)
   request.headers['content-length']=str(len(request._content))
 adapter._http().event_hooks['request'].append(capture)
 original_lines=adapter._lines
 async def lines(response,context):
  async for line in original_lines(response,context):
   if active is not None and line.startswith('data:'):
    active['sse'].append(dict(ms=round((time.monotonic()-active['started'])*1000,2),raw=line))
   yield line
 adapter._lines=lines
 try:
  async with httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=15) as http:
   voice=await login(http,'owner','9','4');headers={'Authorization':'Bearer '+voice.token}
   if os.getenv('EXACT_FACTORY_PROFILE'):
    profile_response=await http.get('/user/ai/profile',headers=headers)
    owner_response=await http.get('/users/me',headers=headers)
    profile_response.raise_for_status();owner_response.raise_for_status()
    profile=profile_response.json();owner=owner_response.json()
    prompt=local_voice_prompt(profile.get('systemPrompt') or adapter.settings.system_prompt,
        owner.get('display_name'),native_tools=True)
    (OUT/'effective-factory-profile.json').write_text(json.dumps(dict(
       owner_id=voice.key.user_id,system_prompt=prompt,profile=profile,
       max_output_tokens=cfg.max_output_tokens,voice_chat_streaming=cfg.voice_chat_streaming),
       ensure_ascii=False,indent=2),encoding='utf-8')
   voice._proof=dto.DeviceProof(deviceUid='31i2-owner',credential=SecretStr('owner'*10));voice.adapter.device_service_token='c'*43
   assert all(voice.adapter.supports(tool) for tool in allowed)
   now=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'));begin=(now+timedelta(days=1)).replace(hour=10,minute=0,second=0,microsecond=0)
   if (OUT/'fixtures.json').exists():
    saved=json.loads((OUT/'fixtures.json').read_text(encoding='utf-8'))
    created=await http.get('/user/calendar/events/'+saved['event']['id'],headers=headers)
    task_resp=await http.get('/user/tasks/'+saved['task']['id'],headers=headers)
   else:
    created=await http.post('/user/calendar/events',headers=headers,json=dict(title='NativeDiagnosisMeeting',
      starts_at=begin.isoformat(),ends_at=(begin+timedelta(hours=1)).isoformat(),timezone='Asia/Ho_Chi_Minh',confirm_conflict=True))
    task_resp=await http.post('/user/tasks',headers=headers,json=dict(title='NativeDiagnosisReport',
      due_at=(now+timedelta(days=7)).isoformat(),priority='HIGH'))
   created.raise_for_status();event=created.json();task_resp.raise_for_status();task=task_resp.json()
   (OUT/'fixtures.json').write_text(json.dumps(dict(event=event,task=task),ensure_ascii=False,indent=2),encoding='utf-8')
   async def personal(context,*,write=None,habit_metadata=None):
    assert write is None,'Native diagnosis must never write Memory'
    r=await http.post('/internal/devices/personal-memory',headers={'Authorization':'Bearer '+'c'*43},
        json=dict(deviceUid='31i2-owner',credential='owner'*10,expectedOwner='9'))
    r.raise_for_status()
    if active is not None:active['backend'].append(dict(api='personal-memory',status=r.status_code,data=r.json()))
    return dto.DevicePersonalMemoryResult.model_validate(r.json())
   voice.personal_memory=personal
   execute=voice.adapter.execute
   async def observed_execute(tool,args,context,**kwargs):
    r=await execute(tool,args,context,**kwargs)
    if active is not None:active['backend'].append(dict(tool=tool,payload=args.model_dump(mode='json') if hasattr(args,'model_dump') else str(args),
         status=r.status,data=r.data,backend_confirmed=r.backend_confirmed))
    return r
   voice.adapter.execute=observed_execute
   for repetition in range(1,4):
    for case,template,expected in CASES:
     if os.getenv('ONLY_CASES') and case not in os.environ['ONLY_CASES'].split(','):continue
     text=template.format(event=event['title'],task=task['title'])
     voice.flow=CalendarVoiceWorkflow(schedule_query_only=False)
     sessions=LocalChatSessions(max_sessions=10,max_turns=100,max_history_chars=100000,ttl_seconds=3600)
     manager=DialogueManager(IntentUnderstanding(adapter),WorkflowOrchestrator(ToolExecutionBoundary(voice.adapter)))
     conv=Conversation(voice.key,max_turns=10,max_history_chars=64000)
     if case=='context':
      conv._history=(Message('user','Lịch '+event['title']+' ngày mai là lịch nào?'),
                     Message('assistant',f"Đã đọc Backend: {event['title']} ngày mai từ 10 giờ đến 11 giờ."))
     turn=make_turn();turn.audio.context.deadline=time.monotonic()+(180 if os.getenv('REAL_VOICE_PROFILE') else 60)
     row=dict(repetition=repetition,case=case,input=text,expected=expected,tool_count=len(tools),
       wire_requests=[],sse=[],calls=[],backend=[],results=[],started=time.monotonic())
     active=row
     async def handler(request,calls,context):
      start=time.monotonic()
      result=await handle_native_tool_calls(request,calls,context,session=voice,schedule=voice.adapter,
        calendar_workflow=voice.flow,voice_session_id=voice.key.session_id,allowed_tools=allowed,
        proposals=True,memory_dialogue=manager,memory_sessions=sessions)
      row['results'].append(dict(calls=[vars(c) for c in calls],result=result,ms=(time.monotonic()-start)*1000))
      return result
     class Observed:
      async def stream(self,request,context):
       async for value in adapter.stream(request,context):
        if isinstance(value,ProviderToolCall):row['calls'].append(vars(value.call))
        yield value
     try:
      if os.getenv('EXACT_FACTORY_PROFILE'):
       admitted=await handle_local_voice_transcript(voice,text,turn.audio.context,voice.adapter,
          voice.flow,voice.key.session_id,manager,sessions,understanding=manager.understanding,
          history=conv.history,native_mode=True)
       row['native_admission']=admitted
       assert admitted is None,'Expected the existing native IDLE admission to reach Gemma'
      events=[x async for x in LLMRunner(cfg).stream(Observed(),conv,voice.key,turn,TranscriptionResult(text,True),
         prompt,turn.audio.context,tools=tools,tool_handler=handler)]
      final=events[-1];row.update(answer=final.text,complete=final.complete,reason=final.reason)
      selected={c['name'] for c in row['calls']}
      if not expected:row['status']='PASS_CHAT' if final.complete and not selected else 'FAIL'
      elif case.startswith('proposal'):
       draft=voice.flow.pending_confirmation_context(TrustedToolContext(voice.key.user_id,voice.key.session_id,'diagnostic',device_id=voice.key.device_id))
       row['pending']=draft
       row['status']='PROPOSAL_PASS' if set(expected)<=selected and draft else 'FAIL_OR_CLARIFICATION'
      else:
       row['status']='READ_REVIEW' if set(expected)<=selected and row['results'] and final.complete else 'FAIL_SELECTION_OR_COMPLETION'
      assert not any(x.get('tool') in ('event.create','event.update','event.delete','task.create','task.update','memory.create','memory.update','memory.delete') for x in row['backend'])
     except Exception as error:row.update(status='FAIL',error=type(error).__name__,detail=str(error)[:200])
     finally:
      row['total_ms']=round((time.monotonic()-row.pop('started'))*1000,2)
      await turn.aclose();conv.release(turn,interrupted=not row.get('complete',False))
      with (OUT/(os.getenv('ACCEPTANCE_RUN','acceptance')+'.jsonl')).open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
      print(repetition,case,row['status'],row['total_ms'],flush=True)
 finally:await adapter.aclose()
if __name__=='__main__':asyncio.run(main())
