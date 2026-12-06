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
  response=await original_send(client,request,**kwargs)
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
  output=OUT/'native-crud.json'
  if output.exists():
   import shutil
   shutil.copy2(output,output.with_name(output.stem+'-'+stamp+'.json'))
  def save():
   output.write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
  async def native(kind,text,expected,arguments=None):
   request=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,(),LLMSettings(model=config.model.modelCode,max_output_tokens=settings.voice_chat_max_output_tokens,max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True),tools=tools,tool_choice='required')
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
    async for event in provider.stream(request,audio()):
     if isinstance(event,ProviderToolCall):calls.append(event.call)
     if isinstance(event,ProviderDone):row.update(finish_reason=event.reason,usage=repr(event.usage))
   row['calls']=[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls]
   row['result']=await handle_native_tool_calls(request,tuple(calls),audio(),session=session,schedule=backend,calendar_workflow=calendar,planning_flow=flow,voice_session_id=b['websocket_session'],allowed_tools=allowed,proposals=True,controls=True)
   if engine.current:
    row['draft']={'missing':engine.current.allocation.missing,'blockers':engine.current.allocation.blockers,
                  'slots':len(engine.current.allocation.slots),'feasible':engine.current.allocation.feasible}
   row['elapsed_ms']=round((time.monotonic()-start)*1000,2);save();print(json.dumps(row,ensure_ascii=False),flush=True)
   assert len(calls)==1 and calls[0].name==expected,row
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
  if smoke:
   report['level']='Real Gemma Required selection + validation + Backend read/proposal, NO mutation or device E2E'
   try:
    await native('query','Tôi có những kế hoạch nào?','planning_query')
    await native('create','Lập kế hoạch học đàn 3 buổi, mỗi buổi 30 phút, chỉ buổi chiều, từ ngày 28/12/2026 đến ngày 30/12/2026.','plan_create_proposal')
    report['status']='PASS_GEMMA_RUNTIME_PROPOSAL_ONLY' if engine.current and engine.current.allocation.feasible else 'PARTIAL_NATIVE_ARGUMENTS'
   except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error))
   report['http_trace']=backend.http_trace;save();await provider.aclose();return
  if full:
   report['level']='PASS_INTEGRATION only: injected contracts + real dispatcher/Backend/MySQL; synthetic confirmations'
   import subprocess
   def db_evidence(plan_id=None,complete=False):
    env={**os.environ,'TS_NODE_PROJECT':str(ROOT.parent/'BE/tsconfig.json')}
    args=['node',str(OUT/'planning-db-evidence.cjs')]+([str(plan_id)] if plan_id else [])+(['--complete-one'] if complete else [])
    return json.loads(subprocess.check_output(args,cwd=ROOT,env=env,text=True,encoding='utf-8'))
   report['db_before']=db_evidence();save()
   async def confirm(kind,answer='Xác nhận',create=False):
    if not create and answer=='Xác nhận':
     pending=calendar._task_drafts.get(calendar._key(context),{})
     if pending.get('preview',{}).get('conflicting_sessions'):answer='Đồng ý lưu dù trùng lịch'
    ac=audio()
    reply=await flow.handle(answer,ac,tool_context=context,adapter=backend) if create else await calendar.continue_task_creation(answer,context,backend,ac,other_pending=False,planning_engine=engine)
    row={'case':kind,'confirmation':answer,'reply':reply,'business':getattr(ac,'business_result',None)};report['cases'].append(row);save()
    if answer in ('Xác nhận','Đồng ý lưu dù trùng lịch'):assert getattr(ac,'business_result',None) and ac.business_result['status']=='SUCCESS',row
    return row
   if receipt_only:
    try:
     await native('create_fixture',f'Lập kế hoạch {title}, học {title} 2 buổi, mỗi buổi 30 phút, chỉ buổi tối, từ ngày 27/12/2026 đến ngày 29/12/2026','plan_create_proposal',
        {'title':title,'goal':'học '+title,'session_count':2,'duration_minutes':30,
         'start':{'raw':'ngày 27/12/2026'},'end':{'raw':'ngày 29/12/2026'},
         'planning':{'planning_type':'date_range','required_period':'EVENING','required_period_evidence':'chỉ buổi tối'}})
     await confirm('create_execution',create=True)
     report['fixture_plan_id']=engine._saved
     renamed=title+'R'
     await native('rename',f'Đổi tên kế hoạch {title} thành {renamed}','plan_update_proposal',{'target_query':title,'title':renamed})
     pending=calendar._task_drafts[calendar._key(context)]['pending_id']
     await confirm('rename_execution');title=renamed
     args={'pending_id':pending}
     verified=await backend.execution_receipt('plan.update',args,context,audio());assert verified['status']=='SUCCESS',verified
     before=await read(title)
     duplicate=await backend.saved_plan_update('confirm',args,context,audio())
     assert duplicate and duplicate['id']==engine._saved and (await read(title))==before
     report['receipt_before_change']='SUCCESS';report['duplicate_no_mutation']=True
     from dataclasses import replace
     for field,value in [('device_id','7'),('session_id','invalid-fixture-session')]:
      bad=replace(context,**{field:value})
      denied=await backend.execute('plan.query',SimpleNamespace(reference=title),bad,operation_id='op1',request_context=audio())
      assert denied.status!='SUCCESS';report['denied_'+field]=denied.status
     try:
      await client.issue_device_delegation(session._proof,session.key.session_id,uuid.uuid4().hex,'planning.commit',audio(),expected_owner='10')
      raise AssertionError('Wrong owner delegation accepted')
     except Exception as error:
      if isinstance(error,AssertionError):raise
      report['wrong_owner_delegation']=type(error).__name__
     await native('deadline',f'Đổi ngày kết thúc kế hoạch {title} sang ngày 02/01/2027','plan_update_proposal',{'target_query':title,'end':{'raw':'ngày 02/01/2027'}})
     await confirm('deadline_execution')
     stale=await backend.execution_receipt('plan.update',args,context,audio())
     assert stale['status']=='UNKNOWN',stale
     report['receipt_after_date_change']='UNKNOWN'
     await native('cancel',f'Hủy phần còn lại của kế hoạch {title}','plan_delete_proposal',{'target_query':title,'cancel_scope':'remaining','scope_text':'phần còn lại'})
     await confirm('cancel_execution')
     report['db_after']=db_evidence(engine._saved)
     assert report['db_after']['plan']['status']=='cancelled'
     assert report['db_after']['schema_hash']==report['db_before']['schema_hash']
     assert report['db_after']['protected_event_hash']==report['db_before']['protected_event_hash']
     report['status']='PASS_INTEGRATION_RECEIPT_AUTH'
    except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
    report['http_trace']=backend.http_trace;save();await provider.aclose()
    if report['status']=='FAIL':raise SystemExit(1)
    return
   try:
    resume=os.getenv('PLANNING_RESUME_ID')
    if resume:
     plan=next(p for p in (await read(None))['plans'] if p['id']==resume)
     title=plan['title'];report['fixture_plan_id']=resume;report['resumed_existing_fixture']=True
    else:
     text=f'Lập kế hoạch tên {title}, mục tiêu học {title}, tổng cộng 5 buổi, mỗi buổi 45 phút, chỉ buổi tối, từ ngày 30/12/2026 đến ngày 05/01/2027'
     await native('create',text,'plan_create_proposal',{'title':title,'goal':'học '+title,'session_count':5,'duration_minutes':45,
       'start':{'raw':'ngày 30/12/2026'},'end':{'raw':'ngày 05/01/2027'},
       'planning':{'planning_type':'date_range','required_period':'EVENING','required_period_evidence':'chỉ buổi tối'}})
     assert not (await read(title))['plans'],'proposal mutated'
     await confirm('create_execution',create=True)
     plan=(await read(title))['plans'][0];report['fixture_plan_id']=plan['id'];report['create_readback']=plan;save()
     assert (plan['start_date'],plan['end_date'],plan['total_sessions'])==('2026-12-30','2027-01-05',5),plan
     assert len(plan['sessions'])==5 and all(s.get('event_id') for s in plan['sessions'])
     report['progress_integration']=db_evidence(plan['id'],complete=True)
     assert report['progress_integration']['progress']=={'completed':1,'total':5,'percent':20,'replay':True}
     plan=(await read(title))['plans'][0]
     from zoneinfo import ZoneInfo
     occupied=plan['sessions'][2]
     left=datetime.fromisoformat(occupied['starts_at'].replace('Z','+00:00')).astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
     right=datetime.fromisoformat(occupied['ends_at'].replace('Z','+00:00')).astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
     before_conflict=await read(title)
     await native('conflict',f'Đổi buổi thứ 2 của kế hoạch {title} vào ngày {left:%d/%m/%Y} từ {left:%H:%M} đến {right:%H:%M}',
       'plan_update_proposal',{'target_query':title,'session_number':2,'session_evidence':'buổi thứ 2',
         'start':{'raw':f'ngày {left:%d/%m/%Y}'},'end':{'raw':f'{right:%H:%M}'}})
     pending_conflict=calendar._task_drafts[calendar._key(context)]
     assert pending_conflict['preview']['suggest_alternative'] is True
     ac=audio();generic=await calendar.continue_task_creation('Xác nhận',context,backend,ac,other_pending=False,planning_engine=engine)
     assert 'trùng' in generic and (await read(title))==before_conflict
     report['cases'].append({'case':'generic_conflict_consent_rejected','reply':generic,'mutated':False})
     accepted=await confirm('explicit_conflict_execution','Đồng ý lưu dù trùng lịch')
     assert accepted['business'] and accepted['business']['status']=='SUCCESS'
     plan=(await read(title))['plans'][0]
     original=plan['sessions']
     for attr in ('summary','sessions','progress','deadline','next_session','unfinished','completed'):
      await native('query_'+attr,f'Xem kế hoạch {title}','planning_query',{'target_query':title,'attribute':attr})
     await native('decline',f'Đổi tên kế hoạch {title} thành FixtureDeclined','plan_update_proposal',{'target_query':title,'title':'FixtureDeclined'})
     await confirm('declined','Không đồng ý')
     assert (await read(title))['plans'][0]['sessions']==original
     await native('deadline',f'Đổi ngày kết thúc kế hoạch {title} sang ngày 09/01/2027','plan_update_proposal',{'target_query':title,'end':{'raw':'ngày 09/01/2027'}})
     assert (await read(title))['plans'][0]['end_date']=='2027-01-05','proposal mutated'
     await confirm('deadline_execution')
     plan=(await read(title))['plans'][0]
     assert plan['end_date']=='2027-01-09' and plan['sessions']==original,'deadline moved sessions'
     await native('start',f'Đổi ngày bắt đầu kế hoạch {title} sang ngày 31/12/2026','plan_update_proposal',{'target_query':title,'start':{'raw':'ngày 31/12/2026'}})
     await confirm('start_execution')
     shifted=(await read(title))['plans'][0];assert shifted['start_date']=='2026-12-31'
     from datetime import datetime,timedelta
     for old,new in zip(original,shifted['sessions']):
      assert old['event_id']==new['event_id'] and datetime.fromisoformat(new['starts_at'].replace('Z','+00:00'))-datetime.fromisoformat(old['starts_at'].replace('Z','+00:00'))==timedelta(days=0 if old['status']=='completed' else 1)
     new_title=title+'Renamed'
     await native('rename',f'Đổi tên kế hoạch {title} thành {new_title}','plan_update_proposal',{'target_query':title,'title':new_title})
     await confirm('rename_execution');title=new_title
     assert (await read(title))['plans'][0]['sessions']==shifted['sessions']
    single_before=(await read(title))['plans'][0]
    await native('single_session',f'Đổi buổi thứ 3 của kế hoạch {title} vào ngày 03/01/2027 từ 19:00 đến 19:45','plan_update_proposal',
        {'target_query':title,'session_number':3,'session_evidence':'buổi thứ 3','start':{'raw':'ngày 03/01/2027'},'end':{'raw':'19:45'}})
    await confirm('single_session_execution')
    one=(await read(title))['plans'][0]
    assert one['sessions'][2]['starts_at']=='2027-01-03T12:00:00.000Z'
    assert one['sessions'][2]['event_id']==single_before['sessions'][2]['event_id']
    assert [s for i,s in enumerate(one['sessions']) if i!=2]==[s for i,s in enumerate(single_before['sessions']) if i!=2]
    for count in (6,5):
     await native('resize_'+str(count),f'Đổi kế hoạch {title} thành {count} buổi','plan_update_proposal',{'target_query':title,'session_count':count})
     await confirm('resize_execution_'+str(count));changed=(await read(title))['plans'][0]
     assert changed['total_sessions']==count and len(changed['sessions'])==count,changed
    await native('reschedule',f'Sắp xếp lại kế hoạch {title} vào buổi tối','plan_update_proposal',{'target_query':title,'reschedule_requested':True,'preferred_period':'EVENING'})
    await confirm('reschedule_execution')
    await native('cancel_one',f'Hủy buổi thứ 2 của kế hoạch {title}','plan_delete_proposal',{'target_query':title,'session_number':2,'session_evidence':'buổi thứ 2'})
    await confirm('cancel_one_execution')
    remaining=(await read(title))['plans'][0];assert sum(s['status']=='cancelled' for s in remaining['sessions'])==1
    await native('cancel_remaining',f'Hủy phần còn lại của kế hoạch {title}','plan_delete_proposal',{'target_query':title,'cancel_scope':'remaining','scope_text':'phần còn lại'})
    await confirm('cancel_execution');cancelled=(await read(title))['plans'][0]
    assert cancelled['status']=='cancelled' and cancelled['completed_sessions']==1 and cancelled['cancelled_sessions']==4
    report['db_after']=db_evidence(cancelled['id'])
    assert report['db_after']['schema_hash']==report['db_before']['schema_hash']
    assert report['db_after']['protected_event_hash']==report['db_before']['protected_event_hash']
    assert report['db_after']['reminders'] and all(r['status']=='cancelled' for r in report['db_after']['reminders'])
    assert all(d['status'] not in ('pending','failed') for d in report['db_after'].get('deliveries',[]))
    report['cancel_readback']=cancelled;report['status']='PASS_INTEGRATION'
   except Exception as error:
    report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
   report['http_trace']=backend.http_trace;save();await provider.aclose()
   if report['status']=='FAIL':raise SystemExit(1)
   return
  try:
   await native('create',f'Lập kế hoạch {title} 5 buổi, mỗi buổi 45 phút, chỉ buổi tối, từ ngày 10/01/2027 đến ngày 16/01/2027','plan_create_proposal')
   draft=engine.current;report['draft']={'revision':draft.revision,'missing':draft.allocation.missing,'slots':[{'title':s.activity.title,'start':s.interval.start,'end':s.interval.end} for s in draft.allocation.slots]};save()
   assert len(draft.allocation.slots)==5 and draft.allocation.feasible
   assert not (await read(title))['plans'],'proposal must not mutate'
   ac=audio();reply=await flow.handle('Xác nhận',ac,tool_context=context,adapter=backend)
   report['create_execution']={'reply':reply,'status':(ac.business_result or {}).get('status'),'data':(ac.business_result or {}).get('backend')};save()
   assert ac.business_result and ac.business_result['status']=='SUCCESS',reply
   report['plan_id']=engine._saved;save()
   before=await read(title);assert before['plans'][0]['total_sessions']==5 and len(before['plans'][0]['sessions'])==5;report['create_readback']=before;save()
   await native('query',f'Kế hoạch {title} có những buổi thực hiện nào?','planning_query')
   await native('update_deadline',f'Đổi ngày kết thúc kế hoạch {title} sang ngày 20/01/2027','plan_update_proposal')
   assert (await read(title))==before,'update proposal mutated'
   ac=audio();reply=await calendar.continue_task_creation('Xác nhận',context,backend,ac,other_pending=False,planning_engine=engine)
   report['update_execution']={'reply':reply,'status':(ac.business_result or {}).get('status')};save();assert ac.business_result and ac.business_result['status']=='SUCCESS',reply
   after=await read(title);report['update_readback']=after;save()
   assert after['plans'][0]['end_date']=='2027-01-20'
   assert after['plans'][0]['sessions']==before['plans'][0]['sessions'],'deadline moved sessions'
   await native('cancel',f'Hủy phần còn lại của kế hoạch {title}, giữ nguyên các buổi đã hoàn thành','plan_delete_proposal')
   ac=audio();reply=await calendar.continue_task_creation('Xác nhận',context,backend,ac,other_pending=False,planning_engine=engine)
   report['cancel_execution']={'reply':reply,'status':(ac.business_result or {}).get('status')};save();assert ac.business_result and ac.business_result['status']=='SUCCESS',reply
   deleted=await read(title);report['cancel_readback']=deleted;assert deleted['plans'][0]['status']=='cancelled'
   import subprocess
   helper=ROOT/'.codex/prompt31l10d-evidence/planning-db-evidence.cjs'
   report['mysql_readback']=json.loads(subprocess.check_output(['node',str(helper),str(engine._saved)],cwd=ROOT,
       env={**os.environ,'TS_NODE_PROJECT':str(ROOT.parent/'BE/tsconfig.json')},text=True,encoding='utf-8'))
   assert report['mysql_readback']['tables']==37
   assert report['mysql_readback']['plan']['status']=='cancelled'
   report['status']='PASS_NATIVE_BACKEND_INTEGRATION_CORE_CRUD'
  except Exception as error:report.update(status='FAIL',error=type(error).__name__+': '+str(error));print(report['error'],flush=True)
  report['http_trace']=backend.http_trace;save()
 await provider.aclose()
 if report['status'].startswith('FAIL'):raise SystemExit(1)
if __name__=='__main__':asyncio.run(main())
