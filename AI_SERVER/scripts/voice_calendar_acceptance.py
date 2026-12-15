"""Real Gemma + official device auth + Calendar workflow. Approved test fixtures only."""
import asyncio,json,os,sys,time,uuid,subprocess,hashlib
from dataclasses import replace
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.core.backend_config import BackendSettings
from app.core.gateway_routing_config import GatewayRoutingSettings
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.models.backend import DeviceProof
from app.models.llm import ConversationKey,LLMRequest,Message,ProviderToolCall,ProviderDelta
from app.services.device_auth import authorize_device
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt,handle_native_tool_calls,handle_local_voice_transcript,_voice_calendar_clarification
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_registry import native_tool_definitions,native_pending_context

VARIED=os.getenv('VOICE_ACCEPT_VARIANTS')=='true'
DOMAIN=os.getenv('VOICE_ACCEPT_DOMAIN','calendar')
TAG=os.getenv('VOICE_ACCEPT_TAG','1215025256')
OUT=ROOT.parent/os.getenv('VOICE_ACCEPT_OUTPUT',
    'artifacts/voice-18-varied' if VARIED else 'artifacts/voice-18-recheck')
OUT.mkdir(exist_ok=True)
if (OUT/'results.json').exists():
 import shutil
 shutil.copyfile(OUT/'results.json',OUT/f'previous-{datetime.now():%Y%m%d-%H%M%S}.json')
report={'level':'REAL_GEMMA_WORKFLOW_BACKEND; approved automated fixture confirmation; not physical Xiaozhi','cases':[]}
def source_hashes():
 paths=[p for folder,pattern in ((ROOT/'app','*.py'),(ROOT.parent/'BE/src','*.ts')) for p in sorted(folder.rglob(pattern))]
 paths.append(Path(__file__).resolve())
 if os.getenv('VOICE_ACCEPT_CASE_FILE'):paths.append(ROOT.parent/os.environ['VOICE_ACCEPT_CASE_FILE'])
 return {str(p.relative_to(ROOT.parent)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
def save(): (OUT/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
def context():return AudioContext(deadline=time.monotonic()+60)
def readback():
 result=subprocess.run(['node','--env-file=.env','-e',"""
 const e=process.env;(async()=>{const c=await require('mysql2/promise').createConnection({host:e.DB_HOST,user:e.DB_USER,password:e.DB_PASSWORD,database:e.DB_NAME,port:+e.DB_PORT,dateStrings:true});
 if(e.DB_NAME!=='aiva_iot'||+e.DB_PORT!==3306)throw Error('Wrong DB');
 const r=(await c.execute("select id,user_id,title,start_at,end_at,timezone,voice_mutation_receipts from personal_events where user_id=2 and title like ? order by id",['%'+process.argv[1]+'%']))[0];console.log(JSON.stringify(r));await c.end()})()
 """,TAG],cwd=ROOT.parent/'BE',capture_output=True,text=True,encoding='utf8',check=True)
 return json.loads(result.stdout)

def planning_readback(title):
 result=subprocess.run(['node','--env-file=.env','-e',"""
 const e=process.env;(async()=>{const c=await require('mysql2/promise').createConnection({host:e.DB_HOST,user:e.DB_USER,password:e.DB_PASSWORD,database:e.DB_NAME,port:+e.DB_PORT,dateStrings:true});
 if(e.DB_NAME!=='aiva_iot'||+e.DB_PORT!==3306)throw Error('Wrong DB');
 const title=process.argv[1];const out={};
 out.plans=(await c.execute('select * from personal_plans where user_id=2 and title=?',[title]))[0];
 const ids=out.plans.map(x=>x.id);
 out.tasks=[];out.events=[];out.receipts=[];
 for(const id of ids){
 out.tasks.push(...(await c.execute('select * from personal_tasks where user_id=2 and plan_id=?',[id]))[0]);
 out.events.push(...(await c.execute("select e.* from personal_events e join personal_tasks t on cast(json_unquote(json_extract(t.result,'$.pa06_event_id')) as unsigned)=e.id and t.user_id=e.user_id where t.user_id=2 and t.plan_id=?",[id]))[0]);
 out.receipts.push(...(await c.execute("select id,action,entity_id,metadata from audit_logs where actor_user_id=2 and entity_id=? and action='pa06.plan.commit'",[id]))[0]);}
 console.log(JSON.stringify(out));await c.end()})()
 """,title],cwd=ROOT.parent/'BE',capture_output=True,text=True,encoding='utf8',check=True)
 return json.loads(result.stdout)

def memory_readback(content):
 result=subprocess.run(['node','--env-file=.env','-e',"""
 const e=process.env;(async()=>{const c=await require('mysql2/promise').createConnection({host:e.DB_HOST,user:e.DB_USER,password:e.DB_PASSWORD,database:e.DB_NAME,port:+e.DB_PORT,dateStrings:true});
 if(e.DB_NAME!=='aiva_iot'||+e.DB_PORT!==3306)throw Error('Wrong DB');
 const fuzzy=process.argv[2]==='true';
 console.log(JSON.stringify((await c.execute('select * from personal_memories where user_id=2 and content '+(fuzzy?'like concat(\'%\',?,\'%\')':'=?')+' and deleted_at is null',[process.argv[1]]))[0]));await c.end()})()
 """,content,os.getenv('VOICE_ACCEPT_MEMORY_READLIKE','false')],cwd=ROOT.parent/'BE',capture_output=True,text=True,encoding='utf8',check=True)
 return json.loads(result.stdout)

def reminder_readback(message):
 result=subprocess.run(['node','--env-file=.env','-e',"""
 const e=process.env;(async()=>{const c=await require('mysql2/promise').createConnection({host:e.DB_HOST,user:e.DB_USER,password:e.DB_PASSWORD,database:e.DB_NAME,port:+e.DB_PORT,dateStrings:true});
 if(e.DB_NAME!=='aiva_iot'||+e.DB_PORT!==3306)throw Error('Wrong DB');
 const rows=(await c.execute('select *,title as message from personal_reminders where user_id=2 and title=?',[process.argv[1]]))[0];
 for(const row of rows)row.deliveries=(await c.execute('select * from reminder_deliveries where reminder_id=?',[row.id]))[0];
 console.log(JSON.stringify(rows));await c.end()})()
 """,message],cwd=ROOT.parent/'BE',capture_output=True,text=True,encoding='utf8',check=True)
 return json.loads(result.stdout)

async def main():
 frozen=source_hashes();report['source_before']=frozen
 case_file=os.getenv('VOICE_ACCEPT_CASE_FILE')
 supplied_cases=json.loads((ROOT.parent/case_file).read_text(encoding='utf8')) if case_file else {}
 metadata=json.loads((ROOT/'.codex/31l24c2-planning-v9/current-proof-metadata.json').read_text())
 proof=json.loads(Path(metadata['private_file']).read_text())
 settings=BackendSettings()
 assert settings.url.rstrip('/')=='http://127.0.0.1:3000'
 async with settings.create_client() as client:
  session=await authorize_device(client,DeviceProof(deviceUid=proof['deviceUid'],credential=proof['credential']),context(),expected_device_id='3')
  assert session.key.user_id=='2'
  pid,mid=GatewayRoutingSettings().target_for(proof['deviceUid'])
  config=await session.resolve(context(),provider_id=pid,model_id=mid)
  llms=LocalLLMSettings(); provider=LlamaServerAdapter(llms)
  original_stream=provider.stream
  async def traced_stream(request,ctx,**kwargs):
   started=time.monotonic();record={'structured':bool(kwargs.get('response_schema')),'text':''}
   row.setdefault('inferences',[]).append(record)
   async for event in original_stream(request,ctx,**kwargs):
    if isinstance(event,(ProviderDelta,ProviderToolCall)):
     record.setdefault('ttft_ms',round((time.monotonic()-started)*1000))
    if isinstance(event,ProviderDelta) and record['structured']:
     record['text']+=event.text
    if getattr(event,'usage',None):
     record['usage']={'input_tokens':event.usage.input_tokens,'output_tokens':event.usage.output_tokens}
    yield event
   record['ms']=round((time.monotonic()-started)*1000);save()
  provider.stream=traced_stream
  adapter=BackendScheduleAdapter(settings.url,os.environ['AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN'],timeout_seconds=settings.timeout_seconds,
    delegation_provider=session.calendar_delegation,device_service_token=settings.device_token.get_secret_value())
  original_execute=adapter.execute
  async def traced_execute(tool,*args,**kwargs):
   result=await original_execute(tool,*args,**kwargs)
   row.setdefault('receipts',[]).append(dict(tool=tool,status=result.status,
      backend_confirmed=result.backend_confirmed,receipt=result.receipt,http_status=adapter.last_http_status))
   return result
  adapter.execute=traced_execute
  original_reminder=adapter.reminder_exchange
  async def traced_reminder(action,*args,**kwargs):
   result=await original_reminder(action,*args,**kwargs)
   row.setdefault('reminder_exchanges',[]).append({'action':action,'response':result})
   save()
   return result
  adapter.reminder_exchange=traced_reminder
  original_receipt=adapter.execution_receipt
  async def traced_receipt(*args,**kwargs):
   result=await original_receipt(*args,**kwargs)
   row.setdefault('execution_receipts',[]).append({'scope':args[0],'response':result})
   save()
   return result
  adapter.execution_receipt=traced_receipt
  caps=frozenset(t for t in (
        'schedule.query', 'memory.query', 'task.query', 'task.unfinished_query',
        'reminder.query', 'plan.query', 'report.generate', 'memory.create',
        'memory.update', 'memory.delete', 'event.create', 'event.update', 'event.delete',
        'task.create', 'task.update', 'reminder.create', 'reminder.update', 'reminder.delete',
        'plan.create', 'plan.update', 'plan.cancel')
        if adapter.supports(t))
  prompt=local_voice_prompt(config.profile.systemPrompt,config.userDisplayName,native_tools=True)
  cfg=LLMSettings(_env_file=None,model=config.model.modelCode,voice_chat_streaming=True,max_output_tokens=llms.voice_chat_max_output_tokens,max_output_chars=llms.voice_chat_max_output_chars)
  tag=TAG
  report['tag']=tag
  base=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date()+timedelta(
      days=int(os.getenv('VOICE_ACCEPT_START_DAYS',str(35 if VARIED else 20))))
  report['sql_before']=readback()
  from app.personal_assistant import tool_registry
  original_analysis=tool_registry.native_tool_analysis
  def traced_analysis(*args,**kwargs):
   try:
    answer=original_analysis(*args,**kwargs)
    row.setdefault('validated',[]).append(answer.model_dump(mode='json'))
    return answer
   except Exception as error:
    row.setdefault('validation_errors',[]).append(type(error).__name__+': '+str(error))
    raise
  tool_registry.native_tool_analysis=traced_analysis
  # Reuse the six committed full cases. Never create the same baseline twice.
  groups=(('full',) if DOMAIN=='reminder' else
          ('conflict',) if DOMAIN=='planning' and os.getenv('VOICE_ACCEPT_CONFLICT')=='true' else
          ('full','clarify') if DOMAIN in ('planning','memory') else
          ('full','clarify','conflict') if VARIED else ('clarify','conflict'))
  if DOMAIN=='planning' and os.getenv('VOICE_ACCEPT_GROUPS'):
   groups=tuple(g for g in ('full','clarify','conflict') if g in os.environ['VOICE_ACCEPT_GROUPS'].split(','))
  for group in groups:
   selected_groups=os.getenv('VOICE_ACCEPT_GROUPS')
   if selected_groups and group not in selected_groups.split(','):continue
   for i in range(6):
    only=os.getenv('VOICE_ACCEPT_CASES')
    if only and str(i+1) not in only.split(','):
     continue
    day=base+timedelta(days=i)
    title=f'Chạy bộ nghiệm thu {tag} {group} {i+1}'
    if group=='full':
     turns=[f'Tạo lịch tên "{title}" ngày {day:%d/%m/%Y} từ 5 giờ đến 6 giờ sáng.']
    elif group=='clarify':
     turns=[f'Tôi muốn tạo lịch tên "{title}".',f'Ngày {day:%d/%m/%Y}.','Từ 7 giờ sáng.','Đến 8 giờ sáng.']
    else:
     turns=[f'Tạo lịch tên "{title}" ngày {day:%d/%m/%Y} từ 5 giờ đến 6 giờ sáng.']
    correction='Đổi sang từ 9 giờ đến 10 giờ sáng cùng ngày.'
    if VARIED:
     activities=('đọc báo','đạp xe','tập yoga','học đàn','đi bộ','luyện nghe')
     title=f'{activities[i]} nghiệm thu {tag} {group} {i+1}'
     openings=(
      f'Tạo lịch có tên "{title}" ngày {day:%d/%m/%Y} từ 5 giờ đến 6 giờ sáng.',
      f'Đặt lịch "{title}" ngày {day:%d/%m/%Y}, 05:00 đến 06:00.',
      f'Tôi muốn thêm sự kiện "{title}", ngày {day:%d/%m/%Y}, từ năm giờ tới sáu giờ sáng.',
      f'Giúp tôi tạo lịch "{title}" vào ngày {day:%d/%m/%Y}, bắt đầu 5 giờ sáng, kết thúc 6 giờ sáng.',
      f'Ngày {day:%d/%m/%Y}, lên lịch "{title}" từ 5g đến 6g sáng.',
      f'Thêm vào lịch của tôi "{title}" ngày {day:%d/%m/%Y}, từ 5 giờ sáng trong một tiếng.')
     starts=('Từ 7 giờ sáng.','Bắt đầu lúc 07:00.','Bảy giờ sáng nhé.','Lúc 7 giờ sáng.','Từ 7g sáng.','Bắt đầu 7 giờ sáng.')
     ends=('Đến 8 giờ sáng.','Kết thúc lúc 08:00.','Tám giờ sáng thì xong.','Một tiếng nhé.','Đến 8g sáng.','Kết thúc 8 giờ sáng.')
     turns=([f'Tôi muốn tạo lịch "{title}".',f'Ngày {day:%d/%m/%Y}.',starts[i],ends[i]] if group=='clarify' else [openings[i]])
     correction=('Đổi sang từ 9 giờ đến 10 giờ sáng cùng ngày.',
      'Dời sang 09:00 đến 10:00, giữ nguyên ngày.',
      'Cho tôi chuyển sang từ chín giờ đến mười giờ sáng hôm đó.',
      'Sửa giờ bắt đầu thành 9 giờ sáng và kết thúc 10 giờ sáng.',
      'Chuyển buổi đó sang từ 9g đến 10g sáng, ngày không đổi.',
      'Đổi thành từ 9 giờ đến 10 giờ sáng nhé.')[i]
    custom=supplied_cases.get(f'{group}-{i+1}',{})
    if custom:
     title=custom['title'];turns=custom['turns'];correction=custom.get('correction',correction)
     if custom.get('expected_day'):day=datetime.fromisoformat(custom['expected_day']).date()
    row={'group':group,'title':title,'turns':[],'status':'PENDING'};report['cases'].append(row);save()
    calendar=CalendarVoiceWorkflow();history=[]
    from app.personal_assistant.dialogue import DialogueManager
    from app.personal_assistant.understanding import IntentUnderstanding
    from app.personal_assistant.workflow import WorkflowOrchestrator
    from app.personal_assistant.workflow_store import WorkflowStore
    from app.personal_assistant.tool_boundary import ToolExecutionBoundary
    from app.services.local_chat import LocalChatSessions
    memory_sessions=LocalChatSessions(max_sessions=llms.max_sessions,max_turns=llms.max_turns,
        max_history_chars=llms.max_context_tokens*4,ttl_seconds=llms.session_ttl_seconds)
    memory_dialogue=DialogueManager(IntentUnderstanding(provider),
        WorkflowOrchestrator(boundary=ToolExecutionBoundary(adapter),store=WorkflowStore()))
    from app.personal_assistant.planning import PlanningEngine
    from app.personal_assistant.planning_context import PlanningContextReader
    from app.personal_assistant.planning_semantic import PlanningSemantic
    from app.services.planning_voice import PlanningVoiceFlow
    engine=PlanningEngine(session,PlanningContextReader(adapter,planning_context_api=True),
        PlanningSemantic(IntentUnderstanding(provider)))
    planning_flow=PlanningVoiceFlow(engine,calendar=calendar)
    if DOMAIN=='memory':
     title=f'{("đọc truyện","chơi cờ","uống trà","nghe nhạc","đi bộ","vẽ tranh")[i]} nghiệm thu {tag} {group} {i+1}'
     row['title']=title
     turns=([f'Nhớ giúp tôi một sở thích. ',f'Tôi thích {title}.'] if group=='clarify'
       else [f'Tôi thích {title}, lưu sở thích này giúp tôi.'])
    if DOMAIN=='planning':
     original_native=planning_flow._native_operation
     async def traced_native(*args,**kwargs):
      try:return await original_native(*args,**kwargs)
      except Exception as error:
       import traceback
       row.setdefault('workflow_errors',[]).append(traceback.format_exc(limit=5))
       raise
     planning_flow._native_operation=traced_native
     title=f'Học {("Python","TOEIC","tiếng Nhật","đàn","chạy bộ","ôn tập")[i]} nghiệm thu {tag} {group} {i+1}'
     row['title']=title
     end=day+timedelta(days=3)
     if group=='clarify':
      turns=[f'Lập kế hoạch tên "{title}" cho tôi.',
        f'Từ ngày {day:%d/%m/%Y} đến ngày {end:%d/%m/%Y}.',
        'Tổng cộng 2 buổi.','Mỗi buổi 30 phút, ưu tiên buổi chiều.']
     else:
      turns=[f'Lập kế hoạch tên "{title}", từ ngày {day:%d/%m/%Y} đến ngày {end:%d/%m/%Y}, '
        'tổng cộng 2 buổi, mỗi buổi 30 phút, ưu tiên buổi chiều.']
     # No inferred sleep bounds. These are explicit fixture scheduling facts.
     turns += ['Tôi thức dậy lúc 6 giờ sáng và đi ngủ lúc 23 giờ.']
     if group=='conflict':
      end=day
      turns=[f'Lập kế hoạch tên "{title}" trong ngày {day:%d/%m/%Y}, tổng cộng 2 buổi, '
        'mỗi buổi 30 phút, chỉ xếp từ 5 giờ đến 6 giờ sáng. Tôi thức dậy lúc 4 giờ sáng và đi ngủ lúc 23 giờ.']
    if DOMAIN=='reminder':
     title=f'Uống nước nghiệm thu {tag} {i+1}'
     row['title']=title
     turns=[f'Nhắc tôi "{title}" ngày {day:%d/%m/%Y} lúc 15:30.']
    if custom and DOMAIN=='memory':
     title=custom['title'];row['title']=title;turns=custom['turns']
    async def turn(text,confirmation=False):
     ac=context();started=time.monotonic()
     if planning_flow and engine.current:
      row.setdefault('planning_before',[]).append(dict(input=text,
        window=str(engine.current.schedule.required_window),conflicting=engine.current.conflicting_sessions))
     # Exercise Native selection for new requests. Use the real pre-native
     # dispatcher only for a pending draft or its explicit confirmation.
     reply=None
     has_memory_pending=await memory_sessions.pending(session.key.user_id,session.key.session_id,device_id=session.key.device_id)
     if calendar._drafts or calendar._task_drafts or calendar.reminders._pending or has_memory_pending or confirmation or DOMAIN=='memory' or (planning_flow and engine.current):
      reply=await handle_local_voice_transcript(session,text,ac,adapter,calendar,session.key.session_id,
         native_mode=True,native_required=True,history=tuple(history),planning_flow=planning_flow,
         memory_dialogue=memory_dialogue,memory_sessions=memory_sessions)
     if reply is not None:
      history.extend([Message('user',text),Message('assistant',reply)])
      result={'input':text,'path':'approved_fixture_confirmation' if confirmation else 'runtime_pre_native','reply':reply}
     else:
      snapshot=getattr(ac,'native_pending_snapshot',None)
      tools=tuple(native_tool_definitions(caps,proposals=True,controls=True,pending=snapshot,voice_dialogue=not snapshot))
      req=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,tuple(history),cfg,tools=tools,tool_choice='required',
        pending_context=json.dumps(native_pending_context(snapshot),ensure_ascii=False) if snapshot else None)
      all_calls=[];all_results=[]
      for round_index in range(2):
       calls=[]
       async for e in provider.stream(req,ac):
        if isinstance(e,ProviderToolCall):calls.append(e.call)
       row.setdefault('raw_calls',[]).append(dict(input=text,calls=[
        dict(name=c.name,arguments=json.loads(c.arguments)) for c in calls]))
       save()
       assert len(calls)==1
       clarification=None if snapshot else _voice_calendar_clarification(req,calls[0],calendar)
       if clarification is not None:
        results=[clarification]
       else:
        results=await handle_native_tool_calls(req,tuple(calls),ac,session=session,schedule=adapter,calendar_workflow=calendar,
         voice_session_id=session.key.session_id,allowed_tools=caps,proposals=True,history=tuple(history),controls=True,
         planning_flow=planning_flow,memory_dialogue=memory_dialogue,memory_sessions=memory_sessions)
       all_calls.extend(calls);all_results.extend(results)
       if not req.continuation:history.append(Message('user',text))
       history.append(Message('assistant','',tool_calls=tuple(calls)))
       history.extend(Message('tool',json.dumps(r,ensure_ascii=False),tool_call_id=c.id) for c,r in zip(calls,results))
       if any(r.get('terminal') for r in results):break
       req=replace(req,history=tuple(history),continuation=True)
      reply=' '.join(r.get('reply','') for r in results)
      history.append(Message('assistant',reply))
      result={'input':text,'calls':[{'name':c.name,'arguments':json.loads(c.arguments)} for c in all_calls],'results':all_results,'reply':reply,
        'pending_state':snapshot.get('state') if snapshot else None}
     result['ms']=round((time.monotonic()-started)*1000)
     result['backend_http_trace']=list(adapter.http_trace)
     if adapter.last_http_status and adapter.last_http_status>=400:
      from app.core.logging import redact_sensitive
      try:result['backend_error']=redact_sensitive(json.loads(adapter.last_error or '{}'))
      except json.JSONDecodeError:result['backend_error']={'status':adapter.last_http_status}
     if getattr(ac,'business_result',None):result['business_result']=ac.business_result
     row['turns'].append(result);save()
     return reply
    async def lifecycle(rb):
     key=(session.key.user_id,session.key.device_id,session.key.session_id)
     fixture_tasks=sorted(rb['tasks'],key=lambda t:(t.get('step_order') or 0,int(t['id'])))
     task_ids={str(t['id']) for t in fixture_tasks}
     row['lifecycle']=[]
     for number,task in enumerate(fixture_tasks,1):
      if task['status']=='completed':continue
      await turn(f'Tôi đã hoàn thành buổi thứ {number} của kế hoạch "{title}".')
      td=calendar._task_drafts.get(key)
      if td and td.get('selection'):
       choices=td['selection'][2]
       if not all(str(t['id']) in task_ids for t in choices):
        row['status']='FAIL_LIFECYCLE_OWNER_TARGET';break
       index=next((n for n,t in enumerate(choices,1) if str(t['id'])==str(task['id'])),None)
       if index is not None:await turn(f'Số {index}')
      td=calendar._task_drafts.get(key);args=td.get('args') if td else None
      if not args or str(args.target_id)!=str(task['id']) or args.changes.transition!='complete':
       row['status']='FAIL_LIFECYCLE_COMPLETION_PENDING';break
      before=planning_readback(title)
      if next(t for t in before['tasks'] if str(t['id'])==str(task['id']))['status']=='completed':
       row['status']='FAIL_LIFECYCLE_PREMATURE_COMPLETION';break
      await turn('Đồng ý.',confirmation=True)
      after=planning_readback(title);row['lifecycle'].append(after)
      plan=after['plans'][0]
      if (sum(t['status']=='completed' for t in after['tasks'])!=number
          or len(after['tasks'])!=len(fixture_tasks)):
       row['status']='FAIL_LIFECYCLE_PROGRESS';break
     if row['status']=='PASS_INTEGRATION':
      final=planning_readback(title);row['lifecycle_final']=final
      if final['plans'][0]['status']!='completed' or any(float(t['progress_percent'])!=100 for t in final['tasks']):
       row['status']='FAIL_LIFECYCLE_PLAN_NOT_COMPLETED'
      else:row['status']='PASS_PLANNING_COMPLETION_INTEGRATION'
     if row['status']=='PASS_PLANNING_COMPLETION_INTEGRATION' and os.getenv('VOICE_ACCEPT_LIFECYCLE_AUDIT')=='true':
      progress=await turn(f'Tiến độ kế hoạch "{title}" là bao nhiêu?')
      row['progress_reply_verified']='100%' in progress
      await turn(f'Tôi đã hoàn thành buổi thứ 1 của kế hoạch "{title}".')
      td=calendar._task_drafts.get(key);args=td.get('args') if td else None
      if args:
       if str(args.target_id)!=str(fixture_tasks[0]['id']) or args.changes.transition!='complete':
        row['status']='FAIL_DUPLICATE_TARGET';return
       await turn('Đồng ý.',confirmation=True)
      duplicate=planning_readback(title);row['duplicate_readback']=duplicate
      row['duplicate_progress_verified']=(sum(t['status']=='completed' for t in duplicate['tasks'])==len(fixture_tasks)
        and duplicate['plans'][0]['status']=='completed')
      if not row['progress_reply_verified'] or not row['duplicate_progress_verified']:
       row['status']='FAIL_LIFECYCLE_PROGRESS_QUERY_OR_DUPLICATE'
    async def edit_fixture(rb):
     key=(session.key.user_id,session.key.device_id,session.key.session_id)
     mode=os.getenv('VOICE_ACCEPT_PLAN_EDIT')
     if mode in ('resize-up','resize-down'):
      target=3 if mode=='resize-up' else 2
      await turn(f'Đổi tổng số buổi của kế hoạch "{title}" thành {target} buổi, giữ nguyên thời lượng mỗi buổi.')
      draft=calendar._task_drafts.get(key);row['edit_proposal']=draft
      if (not draft or not draft.get('pending_id') or not draft.get('preview')
          or str(draft['preview'].get('id'))!=str(rb['plans'][0]['id'])
          or draft.get('saved_plan',{}).get('total_sessions')!=target):
       row['status']='FAIL_PLAN_RESIZE_PENDING';return
      await turn('Đồng ý.',confirmation=True)
      after=planning_readback(title);row['edit_readback']=after
      active=[t for t in after['tasks'] if not t.get('deleted_at') and t['status']!='cancelled']
      row['status']='PASS_PLAN_RESIZE_INTEGRATION' if len(active)==target else 'FAIL_PLAN_RESIZE_READBACK'
      return
     if mode=='extend':
      old_end=datetime.fromisoformat(rb['plans'][0]['target_end_at']).replace(tzinfo=ZoneInfo('UTC'))
      target=(old_end-timedelta(microseconds=1)).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()+timedelta(days=2)
      await turn(f'Gia hạn ngày kết thúc của kế hoạch "{title}" đến ngày {target:%d/%m/%Y}.')
      draft=calendar._task_drafts.get(key);row['edit_proposal']=draft
      if (not draft or not draft.get('pending_id') or not draft.get('preview')
          or str(draft['preview'].get('id'))!=str(rb['plans'][0]['id'])
          or draft.get('saved_plan',{}).get('end_date')!=str(target)):
       row['status']='FAIL_PLAN_EXTEND_PENDING';return
      await turn('Đồng ý.',confirmation=True)
      after=planning_readback(title);row['edit_readback']=after
      actual=datetime.fromisoformat(after['plans'][0]['target_end_at']).replace(tzinfo=ZoneInfo('UTC'))
      row['status']=('PASS_PLAN_EXTEND_INTEGRATION' if (actual-timedelta(microseconds=1)).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()==target
       and [t['id'] for t in after['tasks']]==[t['id'] for t in rb['tasks']]
       and [(e['id'],e['start_at'],e['end_at']) for e in after['events']]==[(e['id'],e['start_at'],e['end_at']) for e in rb['events']]
       else 'FAIL_PLAN_EXTEND_READBACK')
      return
     if mode in ('cancel-session','cancel-remaining'):
      scope='session' if mode=='cancel-session' else 'remaining'
      text=(f'Hủy riêng buổi thứ 2 của kế hoạch "{title}".' if scope=='session' else
            f'Hủy phần còn lại của kế hoạch "{title}".')
      await turn(text)
      draft=calendar._task_drafts.get(key);row['edit_proposal']=draft
      if (not draft or not draft.get('pending_id') or not draft.get('preview')
          or str(draft['preview'].get('id'))!=str(rb['plans'][0]['id'])
          or draft.get('saved_plan',{}).get('cancel_scope')!=scope
          or (scope=='session' and draft['saved_plan'].get('session_number')!=2)):
       row['status']='FAIL_PLAN_CANCEL_PENDING';return
      await turn('Đồng ý.',confirmation=True)
      after=planning_readback(title);row['edit_readback']=after
      tasks=sorted(after['tasks'],key=lambda t:(t.get('step_order') or 0,int(t['id'])))
      ok=(tasks[1]['status']=='cancelled' and tasks[0]['status']!='cancelled' if scope=='session'
          else all(t['status']=='cancelled' for t in tasks) and after['plans'][0]['status']=='cancelled')
      row['status']='PASS_PLAN_CANCEL_INTEGRATION' if ok else 'FAIL_PLAN_CANCEL_READBACK'
      return
     first=sorted(rb['events'],key=lambda e:e['start_at'])[0]
     date=datetime.fromisoformat(first['start_at']).replace(tzinfo=ZoneInfo('UTC')).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()
     await turn(f'Dời riêng buổi thứ 1 của kế hoạch "{title}" sang ngày {date:%d/%m/%Y} từ 20:00 đến 20:30.')
     draft=calendar._task_drafts.get(key)
     row['edit_proposal']=draft
     if (not draft or not draft.get('pending_id') or not draft.get('preview')
         or str(draft['preview'].get('id'))!=str(rb['plans'][0]['id'])
         or draft.get('saved_plan',{}).get('session_number')!=1):
      row['status']='FAIL_PLAN_EDIT_PENDING';return
     expected=f'{date}T20:00:00+07:00'
     wanted=draft['saved_plan'].get('starts_at')
     if not wanted or datetime.fromisoformat(wanted)!=datetime.fromisoformat(expected):
      row['status']='FAIL_PLAN_EDIT_PAYLOAD';return
     await turn('Đồng ý.',confirmation=True)
     after=planning_readback(title);row['edit_readback']=after
     expected_utc=datetime.fromisoformat(expected).astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%d %H:%M:%S')
     row['status']=('PASS_PLAN_MOVE_INTEGRATION' if any(e['start_at']==expected_utc for e in after['events'])
       and {str(t['id']) for t in after['tasks']}=={str(t['id']) for t in rb['tasks']}
       and len(after['events'])==len(rb['events']) else 'FAIL_PLAN_MOVE_READBACK')
    try:
     existing=(reminder_readback(title) if DOMAIN=='reminder' else
       planning_readback(title)['plans'] if DOMAIN=='planning' else
       memory_readback(title) if DOMAIN=='memory' else [r for r in readback() if r['title']==title])
     if existing:
      if DOMAIN=='planning' and os.getenv('VOICE_ACCEPT_PLAN_EDIT') in ('true','extend','resize-up','resize-down','cancel-session','cancel-remaining'):
       rb=planning_readback(title);row['readback']=rb
       await edit_fixture(rb);save();continue
      if DOMAIN=='planning' and os.getenv('VOICE_ACCEPT_PLAN_LIFECYCLE')=='true':
       rb=planning_readback(title);row['readback']=rb;row['status']='PASS_INTEGRATION'
       await lifecycle(rb);save();continue
      if DOMAIN=='planning' and os.getenv('VOICE_ACCEPT_READ_EXISTING')=='true':
       rb=planning_readback(title);row['readback']=rb
       reply=await turn(f'Đọc đầy đủ ngày và giờ từng buổi của kế hoạch "{title}" đã lưu.')
       row['status']=('PASS_SAVED_READ_INTEGRATION' if rb['events'] and all(
        datetime.fromisoformat(e['start_at']).replace(tzinfo=ZoneInfo('UTC')).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%d/%m/%Y %H:%M') in reply
        for e in rb['events']) else 'FAIL_SAVED_READ_INTEGRATION')
       save();continue
      if DOMAIN=='reminder':
       from app.personal_assistant.tool_boundary import TrustedToolContext
       trusted=TrustedToolContext(session.key.user_id,session.key.session_id,'fixture',device_id=session.key.device_id,dialogue_ready=True)
       row['saved_api_readback']=await adapter.reminder_exchange('query',{},trusted,context())
      row['status']='SKIP_ALREADY_SAVED';continue
     for text in turns: await turn(text)
     if DOMAIN=='reminder':
      pending=next(iter(calendar.reminders._pending.values()),None)
      row['pending']=dict(pending) if pending else None
      row['http_trace']=list(adapter.http_trace)
      expected=f'{day}T15:30:00+07:00'
      if not pending or not pending.get('standalone') or pending.get('message')!=title or pending.get('remind_at')!=expected:
       row['status']='FAIL_REMINDER_PENDING';save();continue
      await turn('Đồng ý.',confirmation=True)
      rb=reminder_readback(title);row['readback']=rb
      expected_utc=datetime.fromisoformat(expected).astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%d %H:%M:%S')
      row['status']=('PASS_INTEGRATION' if len(rb)==1 and rb[0]['event_id'] is None
        and rb[0]['remind_at']==expected_utc and rb[0]['deliveries']
        and not calendar.reminders._pending else 'FAIL_REMINDER_READBACK')
      if row['status']=='PASS_INTEGRATION' and os.getenv('VOICE_ACCEPT_CRUD')=='true':
       queried_reply=await turn(f'Xem nhắc nhở "{title}".')
       row['read_verified']=title in queried_reply and '15:30' in queried_reply
       await turn(f'Đổi nhắc nhở "{title}" sang ngày {day:%d/%m/%Y} lúc 16:30.')
       changed=next(iter(calendar.reminders._pending.values()),None)
       if not changed or changed.get('change_action')!='update' or str(changed.get('row',{}).get('id'))!=str(rb[0]['id']):
        row['status']='FAIL_REMINDER_UPDATE_PENDING';save();continue
       if changed.get('preview',{}).get('remind_at')!=f'{day}T09:30:00.000Z':
        row['status']='FAIL_REMINDER_UPDATE_PREVIEW';save();continue
       await turn('Đồng ý.',confirmation=True)
       row['updated_readback']=reminder_readback(title)
       if row['updated_readback'][0]['remind_at']!=f'{day} 09:30:00':
        row['status']='FAIL_REMINDER_UPDATE_READBACK';save();continue
       await turn(f'Xóa nhắc nhở "{title}".')
       deleting=next(iter(calendar.reminders._pending.values()),None)
       if not deleting or deleting.get('change_action')!='delete' or str(deleting.get('row',{}).get('id'))!=str(rb[0]['id']):
        row['status']='FAIL_REMINDER_DELETE_PENDING';save();continue
       await turn('Đồng ý.',confirmation=True)
       row['deleted_readback']=reminder_readback(title)
       row['status']=('FAIL_REMINDER_READ' if not row['read_verified'] else
        'PASS_INTEGRATION_CRUD' if row['deleted_readback'][0]['status']=='cancelled' and not calendar.reminders._pending else 'FAIL_REMINDER_DELETE_READBACK')
      save();print(group,i+1,row['status'],flush=True);continue
     if DOMAIN=='memory':
      pending=await memory_sessions.pending(session.key.user_id,session.key.session_id,device_id=session.key.device_id)
      row['pending']=pending.model_dump(mode='json') if pending else None
      if not pending or title not in str(pending.model_dump()):
       row['status']='FAIL_MEMORY_PENDING';save();continue
      await turn(custom.get('confirmation','Đồng ý.'),confirmation=True)
      rb=memory_readback(title);row['readback']=rb
      receipt=any(r['backend_confirmed'] and r['receipt'] and r['status']=='SUCCESS'
        for r in row.get('receipts',[]))
      row['status']='PASS_INTEGRATION' if len(rb)==1 and rb[0]['consented_at'] and receipt else 'FAIL_MEMORY_READBACK'
      if row['status']=='PASS_INTEGRATION' and custom.get('habit_time'):
       if str(rb[0].get('habit_time'))!=custom['habit_time'] or rb[0].get('habit_frequency')!=custom['habit_frequency']:
        row['status']='FAIL_MEMORY_STRUCTURED_HABIT'
      save();print(group,i+1,row['status'],flush=True);continue
     if DOMAIN=='planning':
      if group=='conflict':
       first=engine.current
       row['blocked_allocation']=bool(first and (not first.allocation.feasible
           or (first.conflict_proposal is not None and first.conflicting_sessions>0)))
       if not row['blocked_allocation']:
        row['status']='FAIL_EXPECTED_BUSY_WINDOW';save();continue
       await turn('Bỏ yêu cầu chỉ xếp từ 5 giờ đến 6 giờ sáng, đổi sang buổi chiều cùng ngày. Giữ 2 buổi, mỗi buổi 30 phút.')
      draft=engine.current
      if group=='conflict' and draft and draft.conflict_proposal is not None:
       row['status']='FAIL_CONFLICT_NOT_RESOLVED';save();continue
      if not draft or not draft.allocation.feasible or draft.allocation.missing or len(draft.allocation.slots)!=2:
       row['status']='FAIL_PLANNING_DRAFT'
       row['missing']=list(draft.allocation.missing) if draft else None
       save();continue
      entity=draft.dialogue.analysis.operations[0].entities
      period=draft.allocation.period
      if (not period or period.start.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()!=day
          or (period.end-timedelta(microseconds=1)).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()!=end):
       row['status']='FAIL_PLANNING_PERIOD';row['actual_period']=str(period);save();continue
      if (entity.title != title or entity.session_count != 2
          or any(s.activity.duration_minutes != 30 or not (day <= s.interval.start.astimezone(
              ZoneInfo('Asia/Ho_Chi_Minh')).date() <= end) for s in draft.allocation.slots)):
       row['status']='FAIL_PLANNING_PAYLOAD';save();continue
      row['proposal_slots']=[{'start':str(s.interval.start),'end':str(s.interval.end)} for s in draft.allocation.slots]
      if os.getenv('VOICE_ACCEPT_PLAN_DETAILS')=='true':
       revision=draft.revision
       detail=await turn('Đọc đầy đủ ngày và giờ từng buổi trong bản nháp kế hoạch này cho tôi.')
       row['draft_detail_verified']=all(s.interval.start.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%d/%m/%Y %H:%M') in detail
          and s.interval.end.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%H:%M') in detail for s in draft.allocation.slots)
       if not row['draft_detail_verified'] or engine.current.revision!=revision:
        row['status']='FAIL_PLANNING_DRAFT_DETAIL';save();continue
      await turn('Đồng ý lưu.',confirmation=True)
      rb=planning_readback(title);row['readback']=rb
      def stamp(v):
       return datetime.fromisoformat(str(v)).astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%d %H:%M:%S')
      expected_slots=sorted((stamp(s.interval.start),stamp(s.interval.end)) for s in draft.allocation.slots)
      actual_slots=sorted((e['start_at'],e['end_at']) for e in rb['events'])
      row['status']=('PASS_INTEGRATION' if len(rb['plans'])==1 and len(rb['tasks'])==2
          and len(rb['events'])==2 and rb['receipts'] and engine._saved
          and expected_slots==actual_slots else 'FAIL_PLANNING_READBACK')
      if row['status']=='PASS_INTEGRATION' and os.getenv('VOICE_ACCEPT_PLAN_DETAILS')=='true':
       saved_detail=await turn(f'Đọc đầy đủ ngày và giờ từng buổi của kế hoạch "{title}" đã lưu.')
       row['saved_detail_verified']=all(s.interval.start.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%d/%m/%Y %H:%M') in saved_detail
          and s.interval.end.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%H:%M') in saved_detail for s in draft.allocation.slots)
       if not row['saved_detail_verified']:row['status']='FAIL_PLANNING_SAVED_DETAIL'
      if row['status']=='PASS_INTEGRATION' and os.getenv('VOICE_ACCEPT_PLAN_LIFECYCLE')=='true':
       await lifecycle(rb)
      save();print(group,i+1,row['status'],flush=True);continue
     drafts=list(calendar._drafts.values())
     if group=='conflict':
      if not drafts or drafts[0].get('state')!='WAITING_CONFLICT_CONFIRMATION':
       row['status']='FAIL_NO_CONFLICT';save();continue
      if custom.get('conflict_question'):
       identity=lambda d:{k:d.get(k) for k in ('title','starts_at','ends_at','pending_id','state')}
       before=identity(drafts[0])
       answer=await turn(custom['conflict_question'])
       busy=custom['busy_title']
       row['conflict_detail_verified']=(busy in answer and any(t in answer for t in ('5 giờ','05:00'))
         and any(t in answer for t in ('6 giờ','06:00')))
       row['query_preserved_pending']=bool(calendar._drafts and identity(next(iter(calendar._drafts.values())))==before)
       if not row['conflict_detail_verified'] or not row['query_preserved_pending']:
        row['status']='FAIL_CONFLICT_DETAIL_OR_DRAFT';save();continue
      await turn(correction)
     drafts=list(calendar._drafts.values())
     if not drafts or drafts[0].get('state')!='WAITING_CONFIRMATION':
      row['status']='FAIL_NO_PENDING';save();continue
     d=drafts[0]
     expected=9 if group=='conflict' else 7 if group=='clarify' else 5
     if d.get('title')!=title or d.get('starts_at')!=f'{day}T{expected:02}:00:00+07:00' or d.get('ends_at')!=f'{day}T{expected+1:02}:00:00+07:00':
      row['status']='FAIL_PAYLOAD';save();continue
     row['verified_proposal']={k:d.get(k) for k in ('title','starts_at','ends_at','state')}
     await turn('Đồng ý lưu.',confirmation=True)
     matches=[r for r in readback() if r['title']==title]
     row['readback']=matches
     expected_start=datetime.fromisoformat(d['starts_at']).astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%d %H:%M:%S')
     expected_end=datetime.fromisoformat(d['ends_at']).astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%d %H:%M:%S')
     row['status']=('PASS_INTEGRATION' if len(matches)==1 and matches[0]['start_at']==expected_start
        and matches[0]['end_at']==expected_end and matches[0]['voice_mutation_receipts'] else 'FAIL_SQL_READBACK')
    except Exception as e:row.update(status='FAIL',error=type(e).__name__+': '+str(e)[:200],
      error_status=getattr(e,'status',None),error_reason=getattr(e,'reason',None))
    save();print(group,i+1,row['status'],flush=True)
  report['sql_after']=readback();report['source_after']=source_hashes()
  report['source_frozen']=frozen==report['source_after'];save()
  tool_registry.native_tool_analysis=original_analysis
  await provider.aclose()
if __name__=='__main__':
 asyncio.run(main())
