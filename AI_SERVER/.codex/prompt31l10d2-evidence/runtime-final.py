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
 import httpx
 original_send=httpx.AsyncClient.send
 async def traced_send(client,request,**kwargs):
  sent=time.monotonic()
  response=await original_send(client,request,**kwargs)
  if request.url.port==8001 and request.url.path.endswith('/chat/completions'):
   tag='wire-'+uuid.uuid4().hex[:8]
   (OUT/(tag+'-request.json')).write_text(json.dumps(json.loads(request.content),ensure_ascii=False,indent=2),encoding='utf-8')
   metric={'request':tag+'-request.json','sse':tag+'-sse.txt','http_headers_ms':round((time.monotonic()-sent)*1000,2)}
   report.setdefault('raw_inference',[]).append(metric)
   original_lines=response.aiter_lines
   async def lines():
    async for line in original_lines():
     with (OUT/(tag+'-sse.txt')).open('a',encoding='utf-8') as stream:stream.write(line+'\n')
     if line.startswith('data:') and line[5:].strip()!='[DONE]':
      item=json.loads(line[5:])
      delta=(item.get('choices') or [{}])[0].get('delta',{})
      if (delta.get('content') or delta.get('tool_calls') or delta.get('reasoning_content')) and 'first_generation_delta_ms' not in metric:
       metric['first_generation_delta_ms']=round((time.monotonic()-sent)*1000,2)
     yield line
   response.aiter_lines=lines
  if response.status_code>=400:
   await response.aread()
   detail=response.json()
   report.setdefault('http_failures',[]).append({'path':request.url.path,'status':response.status_code,
       'code':detail.get('code'),'message':detail.get('message')})
   print(json.dumps({'http_failure':request.url.path,'status':response.status_code,'detail':response.json()},ensure_ascii=False),flush=True)
  return response
 httpx.AsyncClient.send=traced_send
 report={'level':'Gemma + Backend/MySQL integration; automated fixture confirmation, NOT Xiaozhi E2E','cases':[]}
 from datetime import datetime,timezone
 stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')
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
  full=os.getenv('PLANNING_CRUD_INTEGRATION')=='1'
  smoke=os.getenv('PLANNING_NATIVE_SMOKE')=='1'
  receipt_only=os.getenv('PLANNING_RECEIPT_ONLY')=='1'
  readonly=os.getenv('PLANNING_READ_ONLY_VERIFY')=='1'
  revoke=os.getenv('PLANNING_REVOKE_VERIFY')=='1'
  output=OUT/('grant-revoked-31l10d1.json' if revoke else 'read-context-31l10d1.json' if readonly else 'receipt-auth-31l10d1.json' if receipt_only else 'native-smoke-31l10d1.json' if smoke else 'runtime-integration-31l10d1.json' if full else 'runtime-integration.json')
  output=OUT/'native-final.json'
  if output.exists():
   import shutil
   shutil.copy2(output,output.with_name(output.stem+'-'+stamp+'.json'))
  def save():
   output.write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
  history=[]
  async def native(kind,text,expected,arguments=None):
   from dataclasses import replace
   from app.services.live_local import handle_local_voice_transcript
   from app.personal_assistant.tool_registry import native_pending_context
   from app.models.llm import Message
   ac=audio()
   if engine.current and engine._saved is None:
    await handle_local_voice_transcript(session,text,ac,backend,calendar,b['websocket_session'],planning_flow=flow,native_mode=True,native_required=True,history=tuple(history))
   snapshot=getattr(ac,'native_pending_snapshot',None)
   request=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,tuple(history),LLMSettings(model=config.model.modelCode,max_output_tokens=settings.voice_chat_max_output_tokens,max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True),
       tools=native_tool_definitions(allowed,proposals=True,controls=True,pending=snapshot),tool_choice='required',
       pending_context=json.dumps(native_pending_context(snapshot),ensure_ascii=False) if snapshot else None)

   start=time.monotonic();calls=[];row={'case':kind,'input':text,'expected':expected};report['cases'].append(row);save()
   if arguments is not None:
    row['selection']='INJECTED_CONTRACT_FIXTURE_NOT_NATIVE_PASS'
    calls=[NativeToolCall(uuid.uuid4().hex,expected,json.dumps(arguments,ensure_ascii=False))]
   elif kind=='create' and os.getenv('PLANNING_FIXTURE_CREATE')=='1':
    row['selection']='INJECTED_CONTRACT_FIXTURE_NOT_NATIVE_PASS'
    calls=[NativeToolCall('fixture','plan_create_proposal',json.dumps({'title':title,'goal':'học Python','session_count':5,'duration_minutes':45,
      'start':{'raw':'ngày 20/12/2026'},'end':{'raw':'ngày 26/12/2026'},
      'planning':{'planning_type':'date_range','required_period':'EVENING','required_period_evidence':'chỉ buổi tối'}},ensure_ascii=False))]
   else:
    async for event in provider.stream(request,ac):
     if isinstance(event,ProviderToolCall):calls.append(event.call)
     if isinstance(event,ProviderDone):row.update(finish_reason=event.reason,usage=repr(event.usage))
   row['calls']=[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls]
   row['result']=await handle_native_tool_calls(request,tuple(calls),ac,session=session,schedule=backend,calendar_workflow=calendar,planning_flow=flow,voice_session_id=b['websocket_session'],allowed_tools=allowed,proposals=True,controls=True)
   history.extend([Message('user',text),Message('assistant','',tool_calls=tuple(calls))])
   for call,result in zip(calls,row['result']):history.append(Message('tool',json.dumps(result,ensure_ascii=False),tool_call_id=call.id))
   history[:]=history[-9:]
   if engine.current:
    row['draft']={'missing':engine.current.allocation.missing,'blockers':engine.current.allocation.blockers,
                  'slots':len(engine.current.allocation.slots),'feasible':engine.current.allocation.feasible}
   row['elapsed_ms']=round((time.monotonic()-start)*1000,2);save();print(json.dumps(row,ensure_ascii=False),flush=True)
   assert len(calls)==1 and calls[0].name in expected.split('|'),row
   assert all(r['status']!='validation_error' for r in row['result']),row
   return row
  async def read(reference):
   result=await backend.execute('plan.query',SimpleNamespace(reference=reference),context,operation_id='op1',request_context=audio())
   assert result.status=='SUCCESS',result.status
   return result.data
  if revoke:
   denied=await backend.saved_plan_update('prepare',{'reference':'FixturePlanning66d2bc','title':'ShouldNotPersist'},context,audio())
   assert denied is None and any(e['status']==403 for e in report.get('http_failures',[]))
   report.update(level='Read authorization verification; no mutation',status='PASS_GRANT_REVOKED');save();await provider.aclose();return
  if readonly:
   plan=next(p for p in (await read(None))['plans'] if p['id']=='10');title=plan['title']
   report['level']='PASS_INTEGRATION read-only dispatcher/Backend context; no model or mutation'
   await native('read_name',f'Xem kế hoạch {title}','planning_query',{'target_query':title,'attribute':'summary'})
   follow=await native('read_context','Tiến độ kế hoạch đó là bao nhiêu?','planning_query',{'reference_text':'đó','attribute':'progress'})
   assert title in follow['result'][0]['reply']
   scoped=await native('read_day','Xem các buổi kế hoạch ngày 20/12/2026','planning_query',{'period_text':'ngày 20/12/2026','attribute':'sessions'})
   reply=scoped['result'][0]['reply']
   assert '20/12/2026 18:00' in reply and '21/12/2026 18:00' not in reply,reply
   unchanged=next(p for p in (await read(None))['plans'] if p['id']=='10')
   assert unchanged==plan
   assert (plan['start_date'],plan['end_date'])==('2026-12-20','2026-12-26')
   report['status']='PASS_INTEGRATION_READ_CONTEXT_NO_MUTATION';report['http_trace']=backend.http_trace;save();await provider.aclose();return
  import subprocess
  from datetime import datetime
  from zoneinfo import ZoneInfo
  from app.models.llm import Message
  helper=OUT/'planning-db-evidence.cjs'
  def db(plan_id=None):return json.loads(subprocess.check_output(['node',str(helper)]+([str(plan_id)] if plan_id else []),cwd=ROOT,
       env={**os.environ,'TS_NODE_PROJECT':str(ROOT.parent/'BE/tsconfig.json')},text=True,encoding='utf-8'))
  report['db_before']=db();save()
  async def full():
   return next(p for p in (await read(title))['plans'] if p['id']==engine._saved)
  async def exercise(kind,text,expected,check):
   nonlocal title
   history.clear() # These are independent explicit-name CRUD acceptance cases.
   previous=await full()
   row=await native(kind,text,expected)
   assert all(r['status']!='validation_error' for r in row['result']),row
   pending=calendar._task_drafts[calendar._key(context)]
   assert str(pending['preview']['id'])==engine._saved,'wrong fixture target'
   assert await full()==previous,'proposal mutated'
   answer='Đồng ý lưu dù trùng lịch' if pending.get('preview',{}).get('conflicting_sessions') else 'Xác nhận'
   pending_id=pending['pending_id'];ac=audio()
   reply=await calendar.continue_task_creation(answer,context,backend,ac,other_pending=False,planning_engine=engine)
   receipt=await backend.execution_receipt('plan.update',{'pending_id':pending_id},context,audio())
   after=next(p for p in (await read(None))['plans'] if p['id']==engine._saved);title=after['title']
   after=await full()
   result={'case':kind+'_execution','confirmation':answer,'reply':reply,'business':getattr(ac,'business_result',None),'receipt':receipt,'readback':after}
   report['cases'].append(result);save()
   assert result['business'] and result['business']['status']=='SUCCESS' and receipt['status']=='SUCCESS',result
   assert check(after,previous),result
   row['acceptance']='PASS_NATIVE_EXECUTION';save()
  try:
   candidates=[]
   for path in sorted(OUT.glob('native-multiturn-*.json')):
    item=json.loads(path.read_text(encoding='utf-8'))
    if item.get('cases') and item['cases'][0].get('calls',[{}])[0].get('name')=='clarification_request':candidates.append((path,item))
   seed_path,seed=candidates[-1];first=seed['cases'][0]
   report['restored_real_history']={'evidence':seed_path.name,'input':first['input'],'result':first['result']}
   call=NativeToolCall('restored-clarification','clarification_request',json.dumps(first['calls'][0]['arguments'],ensure_ascii=False))
   history.extend([Message('user',first['input']),Message('assistant','',tool_calls=(call,)),
       Message('tool',json.dumps(first['result'][0],ensure_ascii=False),tool_call_id=call.id)])
   await native('create',f'Vậy lập kế hoạch tên {title} với mục tiêu học tiếng Anh, từ ngày 08/02/2027 đến ngày 14/02/2027.','plan_create_proposal')
   assert engine.current and engine.current.allocation.feasible and len(engine.current.allocation.slots)==3
   fields=engine.current.dialogue.analysis.operations[0].entities
   assert fields.title==title and fields.end.date=='2027-02-14' and fields.deadline is None
   assert fields.session_count==3 and fields.duration_minutes==30
   assert not (await read(title))['plans']
   ac=audio();reply=await flow.handle('Xác nhận',ac,tool_context=context,adapter=backend)
   report['create_execution']={'reply':reply,'business':getattr(ac,'business_result',None)}
   report['plan_id']=engine._saved;save()
   assert ac.business_result and ac.business_result['status']=='SUCCESS',reply
   created=await full();report['create_readback']=created;save()
   assert (created['start_date'],created['end_date'],created['total_sessions'])==('2027-02-08','2027-02-14',3),created
   renamed=title+'Moi'
   await exercise('rename',f'Đổi tên kế hoạch {title} thành {renamed}.','plan_update_proposal',lambda a,b:a['title']==renamed and a['id']==b['id'])
   await exercise('start_day',f'Đổi ngày bắt đầu kế hoạch {title} sang ngày 09/02/2027.','plan_update_proposal',lambda a,b:a['start_date']=='2027-02-09' and a['end_date']=='2027-02-14')
   def verify_time(a,b):
    selected=next(s for s in a['sessions'] if s['session_number']==2)
    left=datetime.fromisoformat(selected['starts_at'].replace('Z','+00:00')).astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    right=datetime.fromisoformat(selected['ends_at'].replace('Z','+00:00')).astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    return left.strftime('%Y-%m-%d %H:%M')=='2027-02-12 16:00' and right.strftime('%H:%M')=='16:30'
   await exercise('session_time',f'Dời buổi thứ 2 của kế hoạch {title} vào ngày 12/02/2027 từ 16:00 đến 16:30.','plan_update_proposal',verify_time)
   await exercise('increase',f'Tăng kế hoạch {title} lên tổng cộng 4 buổi.','plan_update_proposal',lambda a,b:a['total_sessions']==4)
   await exercise('decrease',f'Giảm kế hoạch {title} còn tổng cộng 3 buổi.','plan_update_proposal',lambda a,b:a['total_sessions']==3)
   await exercise('cancel_session',f'Hủy buổi thứ 2 của kế hoạch {title}.','plan_delete_proposal',lambda a,b:next(s for s in a['sessions'] if s['session_number']==2)['status']=='cancelled')
   await exercise('cancel_remaining',f'Hủy phần còn lại của kế hoạch {title}, giữ các buổi đã hoàn thành.','plan_delete_proposal',lambda a,b:a['status']=='cancelled')
   report['db_after']=db(engine._saved)
   for field in ('schema_hash','protected_event_hash','protected_plan10_hash'):assert report['db_after'][field]==report['db_before'][field]
   report['status']='PASS_NATIVE_BACKEND_MYSQL_CRUD_FINAL'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
  report['http_trace']=backend.http_trace;save();await provider.aclose()
if __name__=='__main__':asyncio.run(main())
