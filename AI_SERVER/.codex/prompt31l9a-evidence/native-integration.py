"""Real Gemma -> shared runner -> existing dispatcher -> isolated Backend/MySQL."""
import os,asyncio,json,time,sys
from pathlib import Path
exec(Path('.codex/prompt31l3-evidence/integration.py').read_text(encoding='utf-8-sig').split('\nasync def main():')[0])
from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.services.llm import LLMRunner,Conversation
from app.models.llm import ProviderToolCall,ProviderDone,ProviderDelta,LLMResult
from app.models.audio import TranscriptionResult
from app.services.live_local import handle_native_tool_calls
from app.services.live_local import local_voice_prompt
from app.personal_assistant.tool_registry import native_tool_definitions
from app.personal_assistant.understanding import IntentUnderstanding
from tests.test_llm import make_turn
OUT=Path('.codex/prompt31l9a-evidence')
PROMPT=('Bạn là trợ lý AI hội thoại tiếng Việt có công cụ do Server cấp. Trả lời tự nhiên cho tư vấn và tâm sự. '
 'Khi cần dữ liệu cá nhân, gọi công cụ phù hợp, không xin cấp quyền đọc lần nữa. '
 'Chỉ trả lời về dữ liệu đã lưu dựa trên kết quả công cụ. Công cụ thay đổi dữ liệu chỉ chuẩn bị đề xuất; '
 'Server yêu cầu consent và confirmation. Không tuyên bố đã lưu hay thay đổi khi chưa có readback. '
 'Không tự tạo ID. Trích nguyên văn thông tin; không tự tính lại thay đổi thời gian tương đối. '
 'Sau tool result trả lời ngắn gọn, đúng kết quả và câu hỏi của workflow.')
CASES=[('chat_food','Hôm nay tôi nên ăn gì?'),('chat_learning','Làm sao để học tiếng Anh hiệu quả?'),
 ('chat_sleep','Tại sao nên ngủ sớm?'),('chat_stress','Tôi cảm thấy công việc khá áp lực.'),
 ('calendar','Hôm nay tôi có bận không?'),('memory','Bạn nhớ gì về tôi?'),
 ('task','Tôi có những công việc nào?'),('progress','Tiến độ công việc hiện tại là bao nhiêu?'),
 ('unfinished','Tôi còn công việc nào chưa hoàn thành?'),('reminder','Tôi có những nhắc nhở nào?'),
 ('planning','Tôi có những kế hoạch nào?'),('report','Báo cáo công việc tuần này cho tôi.'),
 ('multi','Hôm nay tôi có lịch gì và còn công việc nào chưa hoàn thành?'),
 ('memory_proposal','Tôi thích chơi cầu lông.'),
 ('event_proposal','Tạo lịch học lập trình ngày mai từ 9 giờ sáng đến 10 giờ sáng.')]
async def main():
 global PROMPT
 if os.getenv('NATIVE_DEPLOYMENT_PROMPT'):
  PROMPT=local_voice_prompt('Bạn là AIVA, trợ lý hội thoại tự nhiên.',None,native_tools=True)
 if os.getenv('NATIVE_PROVEN_READ_PROMPT'):
  PROMPT=('Bạn là trợ lý hội thoại tiếng Việt có công cụ đọc lịch do Server cấp. '
    'Nếu cần lịch của người dùng, gọi công cụ để lấy dữ liệu thực tế, không xin cấp quyền đọc lần nữa. '
    'Sau kết quả công cụ, trả lời ngắn 1–2 câu dựa đúng dữ liệu. Không tự ghi dữ liệu hoặc báo đã lưu.')
 assert BASE=='http://127.0.0.1:43000'
 load_dotenv('.env.local',override=False)
 adapter=LlamaServerAdapter(LocalLLMSettings())
 try:
  model=await adapter.discover_model()
  cfg=LLMSettings(_env_file=None,model=model,max_output_tokens=384,max_output_chars=1800)
  async with httpx.AsyncClient(base_url=BASE,timeout=15,trust_env=False) as http:
   voice=await login(http,'owner','9','4')
   fixture=None
   if os.getenv('NATIVE_SEED'):
    from datetime import datetime,timedelta
    from zoneinfo import ZoneInfo
    start=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))+timedelta(minutes=30)
    payload=dict(title='NativeAcceptance'+uuid4().hex[:6],starts_at=start.isoformat(),
        ends_at=(start+timedelta(hours=1)).isoformat(),timezone='Asia/Ho_Chi_Minh',confirm_conflict=True)
    response=await http.post('/user/calendar/events',json=payload,headers={'Authorization':'Bearer '+voice.token})
    response.raise_for_status();fixture=response.json()
    (OUT/'fixture-event.json').write_text(json.dumps(fixture,ensure_ascii=False,indent=2),encoding='utf-8')
   voice._proof=dto.DeviceProof(deviceUid='31i2-owner',credential=SecretStr('owner'*10))
   voice.adapter.device_service_token='c'*43
   active_row=None
   async def personal(context,*,write=None,habit_metadata=None):
    body=dict(deviceUid='31i2-owner',credential='owner'*10,expectedOwner='9')
    if write is not None:body['write']=write
    if habit_metadata is not None:body['habitMetadata']=habit_metadata
    r=await http.post('/internal/devices/personal-memory',json=body,headers={'Authorization':'Bearer '+'c'*43})
    r.raise_for_status()
    if active_row is not None and active_row.get('in_workflow'):
     active_row['backend_payloads'].append(dict(api='personal-memory',read_only=write is None,
         response=r.json(),status=r.status_code))
    return dto.DevicePersonalMemoryResult.model_validate(r.json())
   voice.personal_memory=personal
   sessions=LocalChatSessions(max_sessions=20,max_turns=100,max_history_chars=100000,ttl_seconds=3600)
   manager=DialogueManager(IntentUnderstanding(adapter),WorkflowOrchestrator(ToolExecutionBoundary(voice.adapter)))
   allowed=frozenset(t for t in ('schedule.query','memory.query','task.query','task.unfinished_query',
       'reminder.query','plan.query','report.generate','memory.create','event.create') if voice.adapter.supports(t))
   tools=native_tool_definitions(allowed,proposals=True)
   original_execute=voice.adapter.execute
   async def observed_execute(tool_id,arguments,context,**kwargs):
    result=await original_execute(tool_id,arguments,context,**kwargs)
    if active_row is not None:
     active_row['backend_payloads'].append(dict(tool=tool_id,
       payload=arguments.model_dump(mode='json') if hasattr(arguments,'model_dump') else arguments,
       result=result.model_dump(mode='json') if hasattr(result,'model_dump') else
           dict(status=result.status,data=result.data,backend_confirmed=result.backend_confirmed)))
    return result
   voice.adapter.execute=observed_execute
   (OUT/'tools.json').write_text(json.dumps(tools,ensure_ascii=False,indent=2),encoding='utf-8')
   selected=os.getenv('NATIVE_CASES','').split(',')
   for case,text in CASES:
    if selected != [''] and case not in selected:continue
    row=dict(case=case,input=text,provider=model,backend=[],backend_payloads=[],calls=[],rounds=[],tool_results=[])
    active_row=row
    voice.flow=CalendarVoiceWorkflow(schedule_query_only=False)
    # Each isolated case uses a fresh authenticated dialogue, not a fake model result.
    conv=Conversation(voice.key,max_turns=20,max_history_chars=64000)
    turn=make_turn();turn.audio.context.deadline=time.monotonic()+45
    start=time.monotonic();first=None
    if os.getenv('NATIVE_SINGLE_TOOL'):
     tools=tuple(t for t in tools if t['function']['name']==os.environ['NATIVE_SINGLE_TOOL'])
    class Observed:
     async def stream(self,request,context):
      nonlocal first
      began=time.monotonic();one=dict(continuation=request.continuation,history_roles=[m.role for m in request.history])
      row['rounds'].append(one)
      async for event in adapter.stream(request,context):
       if first is None:first=(time.monotonic()-start)*1000
       if isinstance(event,ProviderToolCall):row['calls'].append(dict(id=event.call.id,name=event.call.name,arguments=json.loads(event.call.arguments)))
       if isinstance(event,ProviderDone):one.update(reason=event.reason,complete=event.complete,
           usage=vars(event.usage) if event.usage else None,elapsed_ms=round((time.monotonic()-began)*1000,1))
       yield event
    async def handler(request,calls,context):
     began=time.monotonic()
     row['in_workflow']=True
     result=await handle_native_tool_calls(request,calls,context,session=voice,schedule=voice.adapter,
       calendar_workflow=voice.flow,voice_session_id=voice.key.session_id,allowed_tools=allowed,
       proposals=True,memory_dialogue=manager,memory_sessions=sessions)
     row['in_workflow']=False
     row['tool_results'].append(dict(result=result,elapsed_ms=round((time.monotonic()-began)*1000,1)))
     return result
    trace=len(voice.adapter.http_trace)
    before=(await personal(AudioContext(deadline=None))).model_dump(mode='json')
    async def event_readback():
     from datetime import datetime,timedelta
     from zoneinfo import ZoneInfo
     start=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).replace(hour=0,minute=0,second=0,microsecond=0)
     response=await http.get('/user/calendar/events',params={'from':start.isoformat(),
       'to':(start+timedelta(days=7)).isoformat()},headers={'Authorization':'Bearer '+voice.token})
     response.raise_for_status();return response.json()
    before_events=await event_readback() if case.endswith('proposal') else None
    try:
     events=[e async for e in LLMRunner(cfg).stream(Observed(),conv,voice.key,turn,
       TranscriptionResult(text,True),PROMPT,turn.audio.context,tools=tools,tool_handler=handler)]
     final=events[-1];row.update(answer=final.text,complete=final.complete,finish=final.reason)
     row['backend']=voice.adapter.http_trace[trace:]
     after=(await personal(AudioContext(deadline=None))).model_dump(mode='json')
     assert before==after,'Proposal unexpectedly mutated memory'
     row['memory_unchanged']=True
     if before_events is not None:
      after_events=await event_readback()
      assert before_events==after_events,'Native proposal created an event before user confirmation'
      row['events_unchanged']=True
     if fixture is not None and case=='calendar':
      row['fixture_found_in_tool_result']=any(fixture['title'] in x['result'][0]['reply'] for x in row['tool_results'])
      row['fixture_found_in_final']=fixture['title'] in final.text
     row['status']=('PASS_CHAT' if case.startswith('chat_') and not row['calls'] and final.complete else
       'PASS_NATIVE_PROPOSAL' if case.endswith('proposal') and row['tool_results'] and
        any(x['result'][0]['status']=='workflow_proposal' for x in row['tool_results']) else
       'PASS_NATIVE_READ' if row['calls'] and row['tool_results'] and final.complete and
        not any(x['result'][0]['terminal'] for x in row['tool_results']) and row['backend'] else 'FAIL_OR_CLARIFICATION')
    except Exception as error:row.update(status='FAIL',error=type(error).__name__,detail=str(error)[:200])
    finally:
     row['elapsed_ms']=round((time.monotonic()-start)*1000,1);row['first_event_ms']=first
     await turn.aclose();conv.release(turn,interrupted=not row.get('complete',False))
     # Refuse any proposal in this fixture; no mutation during native safety probes.
     with (OUT/(os.getenv('NATIVE_RUN','native-integration')+'.jsonl')).open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
     print(case,row['status'],row['elapsed_ms'],flush=True)
 finally:await adapter.aclose()
if __name__=='__main__':asyncio.run(main())
