"""Actual model + existing workflows, synthetic plan only. Never a physical-device E2E claim."""
import asyncio,json,os,sys,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from pydantic import SecretStr
from types import SimpleNamespace
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.models.backend import DeviceProof,Authorization
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall,ProviderToolCall,ProviderDone
from app.core.llm_config import LLMSettings
from app.core.runtime_config import LocalLLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.services.device_auth import AuthorizedSession
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.planning_voice import PlanningVoiceFlow
from app.services.live_local import handle_native_tool_calls,local_voice_prompt
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_registry import native_tool_definitions
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.planning import PlanningEngine
from app.personal_assistant.planning_context import PlanningContextReader
OUT=Path(__file__).parent
def audio():return AudioContext(deadline=time.monotonic()+120)
async def main():
 report={'level':'Gemma + Backend/MySQL integration; automated fixture confirmation, NOT Xiaozhi E2E','cases':[]}
 creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
 b=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
 settings=LocalLLMSettings();provider=LlamaServerAdapter(settings)
 async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as client:
  session=AuthorizedSession(client,DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'));session.key=ConversationKey('9',b['session'],'6')
  session.delegation_token=await session.calendar_delegation('schedule.query',audio());config=await session.resolve(audio())
  context=TrustedToolContext('9',b['session'],b['websocket_session'],device_id='6',delegation_token=session.delegation_token,dialogue_ready=True)
  backend=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
  calendar=CalendarVoiceWorkflow();engine=PlanningEngine(session,PlanningContextReader(backend,planning_context_api=True))
  flow=PlanningVoiceFlow(engine,calendar=calendar)
  allowed={'schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate','event.create','event.update','event.delete','memory.create','memory.update','memory.delete','planning.commit','plan.create','plan.update','plan.cancel'}
  tools=native_tool_definitions(allowed,proposals=True,controls=True)
  prompt=local_voice_prompt(config.profile.systemPrompt or settings.system_prompt,config.userDisplayName,native_tools=True)
  title='FixturePlanning'+uuid.uuid4().hex[:6];report.update(title=title,session=session.key.session_id,catalog=[t['function']['name'] for t in tools])
  def save(): (OUT/'runtime-integration.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
  async def native(kind,text,expected):
   request=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,(),LLMSettings(model=config.model.modelCode,max_output_tokens=settings.voice_chat_max_output_tokens,max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True),tools=tools,tool_choice='required')
   start=time.monotonic();calls=[];row={'case':kind,'input':text,'expected':expected};report['cases'].append(row);save()
   if kind=='create' and os.getenv('PLANNING_FIXTURE_CREATE')=='1':
    row['selection']='INJECTED_CONTRACT_FIXTURE_NOT_NATIVE_PASS'
    calls=[NativeToolCall('fixture','plan_create_proposal',json.dumps({'title':title,'goal':'học Python','session_count':5,'duration_minutes':45,
      'start':{'raw':'ngày 20/12/2026'},'end':{'raw':'ngày 26/12/2026'},
      'planning':{'planning_type':'date_range','required_period':'EVENING','required_period_evidence':'chỉ buổi tối'}},ensure_ascii=False))]
   else:
    async for event in provider.stream(request,audio()):
     if isinstance(event,ProviderToolCall):calls.append(event.call)
     if isinstance(event,ProviderDone):row.update(finish_reason=event.reason,usage=repr(event.usage))
   row['calls']=[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls]
   row['result']=await handle_native_tool_calls(request,tuple(calls),audio(),session=session,schedule=backend,calendar_workflow=calendar,planning_flow=flow,voice_session_id=b['websocket_session'],allowed_tools=allowed,proposals=True,controls=True)
   row['elapsed_ms']=round((time.monotonic()-start)*1000,2);save();print(json.dumps(row,ensure_ascii=False),flush=True)
   assert len(calls)==1 and calls[0].name==expected,row
   return row
  async def read(reference):
   result=await backend.execute('plan.query',SimpleNamespace(reference=reference),context,operation_id='op1',request_context=audio())
   assert result.status=='SUCCESS',result.status
   return result.data
  try:
   await native('create',f'Lập kế hoạch tên {title}, mục tiêu học Python, tổng cộng 5 buổi, mỗi buổi 45 phút, chỉ buổi tối, từ ngày 20/12/2026 đến ngày 26/12/2026','plan_create_proposal')
   draft=engine.current;report['draft']={'revision':draft.revision,'missing':draft.allocation.missing,'slots':[{'title':s.activity.title,'start':s.interval.start,'end':s.interval.end} for s in draft.allocation.slots]};save()
   assert len(draft.allocation.slots)==5 and draft.allocation.feasible
   assert not (await read(title))['plans'],'proposal must not mutate'
   ac=audio();reply=await flow.handle('Xác nhận',ac,tool_context=context,adapter=backend)
   report['create_execution']={'reply':reply,'status':(ac.business_result or {}).get('status'),'data':(ac.business_result or {}).get('backend')};save()
   assert ac.business_result and ac.business_result['status']=='SUCCESS',reply
   report['plan_id']=engine._saved
   before=await read(title);assert before['plans'][0]['total_sessions']==5 and len(before['plans'][0]['sessions'])==5;report['create_readback']=before;save()
   await native('query',f'Kế hoạch {title} có những buổi thực hiện nào?','planning_query')
   await native('update_deadline',f'Đổi ngày kết thúc kế hoạch {title} sang ngày 30/12/2026','plan_update_proposal')
   assert (await read(title))==before,'update proposal mutated'
   ac=audio();reply=await calendar.continue_task_creation('Xác nhận',context,backend,ac,other_pending=False,planning_engine=engine)
   report['update_execution']={'reply':reply,'status':(ac.business_result or {}).get('status')};save();assert ac.business_result and ac.business_result['status']=='SUCCESS',reply
   after=await read(title);report['update_readback']=after;save()
   assert after['plans'][0]['end_date']=='2026-12-30'
   assert after['plans'][0]['sessions']==before['plans'][0]['sessions'],'deadline moved sessions'
   await native('cancel',f'Hủy phần còn lại của kế hoạch {title}, giữ nguyên các buổi đã hoàn thành','plan_delete_proposal')
   ac=audio();reply=await calendar.continue_task_creation('Xác nhận',context,backend,ac,other_pending=False,planning_engine=engine)
   report['cancel_execution']={'reply':reply,'status':(ac.business_result or {}).get('status')};save();assert ac.business_result and ac.business_result['status']=='SUCCESS',reply
   deleted=await read(title);report['cancel_readback']=deleted;assert deleted['plans'][0]['status']=='cancelled'
   report['status']='PASS_NATIVE_BACKEND_INTEGRATION_CORE_CRUD'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
  report['http_trace']=backend.http_trace;save()
 await provider.aclose()
 if report['status'].startswith('FAIL'):raise SystemExit(1)
asyncio.run(main())
