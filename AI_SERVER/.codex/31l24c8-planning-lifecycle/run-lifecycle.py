"""Official V9 Native Planning acceptance with real auth, synthetic approved fixture consent."""
import asyncio,json,os,sys,time,uuid,subprocess
from dataclasses import asdict,is_dataclass
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
import httpx
from app.core.backend_config import BackendSettings
from app.core.gateway_routing_config import GatewayRoutingSettings
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.models.backend import DeviceProof
from app.models.llm import ConversationKey,LLMRequest,Message,ProviderToolCall,ProviderDone,ProviderDelta
from app.services.device_auth import authorize_device
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt,handle_native_tool_calls,handle_local_voice_transcript
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.planning_voice import PlanningVoiceFlow
from app.personal_assistant.planning import PlanningEngine
from app.personal_assistant.planning_context import PlanningContextReader
from app.personal_assistant.planning_semantic import PlanningSemantic
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_registry import native_tool_definitions,native_pending_context
from app.personal_assistant import tool_registry,understanding
OUT=Path(__file__).parent
from datetime import timedelta
from zoneinfo import ZoneInfo
_start=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date()+timedelta(days=1)
_end=_start+timedelta(days=6)
CONTROL_TEXT=f'Lập kế hoạch luyện nghe tiếng Hàn từ ngày {_start:%d/%m/%Y} đến ngày {_end:%d/%m/%Y}, tổng cộng 3 buổi, mỗi buổi 30 phút, tự sắp xếp theo lịch rảnh của tôi.'
def safe(v):
    if is_dataclass(v):v=asdict(v)
    if hasattr(v,'model_dump'):v=v.model_dump(mode='json')
    if isinstance(v,dict):return {k:('[REDACTED]' if any(w in k.lower() for w in ('credential','password','secret','proof','authorization','delegation_token')) else safe(x)) for k,x in v.items()}
    if isinstance(v,(list,tuple)):return [safe(x) for x in v]
    return v
def ac(seconds=30):return AudioContext(deadline=time.monotonic()+seconds)
def sql():
    r=subprocess.run(['node',str(OUT/'sql-readback.cjs')],cwd=ROOT.parent,capture_output=True,text=True,encoding='utf-8')
    if r.returncode:raise RuntimeError('Read-only SQL helper failed: '+r.stderr[:300])
    return json.loads((OUT/'sql-readback.json').read_text())
report={'started_at':datetime.now(timezone.utc).isoformat(),'source':'cap1/tichhopv9','level':'REAL_GEMMA_WORKFLOW_BACKEND_MYSQL; synthetic approved fixture consent; NOT Xiaozhi voice E2E','turns':[],'scenarios':[]}
current=None
def save(): (OUT/'authenticated-run.json').write_text(json.dumps(safe(report),ensure_ascii=False,indent=2,default=str),encoding='utf-8')
original_send=httpx.AsyncClient.send
async def send(self,request,*args,**kwargs):
    start=time.monotonic();response=await original_send(self,request,*args,**kwargs)
    if request.url.port==3000:
        await response.aread()
        try:result=response.json()
        except ValueError:result=None
        try:body=json.loads(request.content) if request.content else None
        except ValueError:body=None
        record={'method':request.method,'path':request.url.path,'status':response.status_code,'input':safe(body),'output':safe(result),'ms':round((time.monotonic()-start)*1000,2)}
        if current is not None:current.setdefault('backend',[]).append(record)
        else:report.setdefault('preflight_http',[]).append(record)
    if request.url.port==8001 and request.url.path.endswith('/chat/completions') and current is not None:
        row=current;body=json.loads(request.content);row['inference_count']=row.get('inference_count',0)+1
        (OUT/(row['id']+'-live-request.json')).write_text(json.dumps(safe(body),ensure_ascii=False,indent=2),encoding='utf-8')
        original_lines=response.aiter_lines
        async def lines():
            with (OUT/(row['id']+'-live-sse.txt')).open('w',encoding='utf-8') as f:
                async for line in original_lines():
                    f.write(line+'\n');f.flush()
                    if line.startswith('data: ') and line!='data: [DONE]':
                        try:
                            delta=json.loads(line[6:]).get('choices',[{}])[0].get('delta',{})
                            if delta.get('content') or delta.get('tool_calls'):row.setdefault('ttft_ms',round((time.monotonic()-start)*1000,2))
                        except (ValueError,IndexError):pass
                    yield line
        response.aiter_lines=lines
    return response
httpx.AsyncClient.send=send
original_analysis=tool_registry.native_tool_analysis
def analysis(*args,**kwargs):
    start=time.monotonic()
    try:
        result=original_analysis(*args,**kwargs)
        if current is not None:current.setdefault('normalized',[]).append(safe(result))
        return result
    except Exception as e:
        if current is not None:current.setdefault('validation_errors',[]).append(type(e).__name__+': '+str(e))
        raise
    finally:
        if current is not None:current['grounding_validation_ms']=current.get('grounding_validation_ms',0)+(time.monotonic()-start)*1000
tool_registry.native_tool_analysis=analysis

async def main():
    global current
    metadata=json.loads((OUT.parent/'31l24c2-planning-v9'/'current-proof-metadata.json').read_text());proof=json.loads(Path(metadata['private_file']).read_text())
    settings=BackendSettings();assert settings.url.rstrip('/')=='http://127.0.0.1:3000'
    report['sql_before']=sql()
    assert not any(row['title'].casefold()=='luyện nghe tiếng hàn' for row in report['sql_before']['plans']), 'Lifecycle fixture already exists; no duplicate creation'
    async with settings.create_client() as client:
        session=await authorize_device(client,DeviceProof(deviceUid=proof['deviceUid'],credential=proof['credential']),ac(),expected_device_id='3')
        assert session.key.user_id=='2'
        pid,mid=GatewayRoutingSettings().target_for(proof['deviceUid']);config=await session.resolve(ac(),provider_id=pid,model_id=mid);assert config.provider.code=='LOCAL'
        report['auth']={'owner':session.key.user_id,'device':session.key.device_id,'session':session.key.session_id,'source':'approved current-device NVS','credential_changed':False}
        llm_settings=LocalLLMSettings();provider=LlamaServerAdapter(llm_settings)
        schedule=BackendScheduleAdapter(settings.url,os.getenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN',''),timeout_seconds=settings.timeout_seconds,
            delegation_provider=session.calendar_delegation,device_service_token=settings.device_token.get_secret_value())
        original_execute=schedule.execute
        async def execute(tool,*args,**kwargs):
            result=await original_execute(tool,*args,**kwargs)
            if current is not None:current.setdefault('adapter_receipts',[]).append({'tool':tool,'status':result.status,'backend_confirmed':result.backend_confirmed,'receipt':safe(result.receipt),'data':safe(result.data)})
            return result
        schedule.execute=execute
        caps=frozenset(t for t in ('schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate',
            'memory.create','memory.update','memory.delete','event.create','event.update','event.delete','task.create','task.update','reminder.update','plan.create','plan.update','plan.cancel') if schedule.supports(t))
        calendar=CalendarVoiceWorkflow(schedule_query_only=os.getenv('CALENDAR_VOICE_WRITES_ENABLED')!='true')
        if calendar.schedule_query_only:caps-= {'event.create','event.update','event.delete'}
        prompt=local_voice_prompt(config.profile.systemPrompt or llm_settings.system_prompt,config.userDisplayName,native_tools=True)
        engine=PlanningEngine(session,PlanningContextReader(schedule,planning_context_api=True),PlanningSemantic(provider))
        flow=PlanningVoiceFlow(engine,calendar=calendar);history=[]
        def draft():
            d=engine.current
            if d is None:return None
            return {'revision':d.revision,'analysis':safe(d.dialogue.analysis),'confirmation':d.dialogue.confirmation,
                'missing':list(d.allocation.missing),'blockers':list(d.allocation.blockers),'feasible':d.allocation.feasible,'slots':safe(d.allocation.slots),'free_after_allocation':safe(d.allocation.free),'preference_misses':safe(d.allocation.preference_misses),'applied_habit':d.allocation.applied_habit,'schedule':safe(d.schedule),'saved_id':engine._saved,
                'pending_commit_present':engine._pending_commit is not None}
        async def turn(case_id,text,*,fixture_confirmation=False):
            nonlocal history
            global current
            row={'id':case_id,'input':text,'context_user_history':[m.text for m in history if m.role=='user'],
                'draft_before':draft(),'fixture_confirmation':fixture_confirmation,'mysql_before':sql(),'inference_count':0}
            report['turns'].append(row);current=row;save();start=time.monotonic();context=ac(llm_settings.timeout_seconds);reply=None
            try:
                reply=await handle_local_voice_transcript(session,text,context,schedule,calendar,session.key.session_id,
                    planning_flow=flow,history=tuple(history),native_mode=True,native_required=True)
                if reply is None:
                    snapshot=getattr(context,'native_pending_snapshot',None);row['pending_snapshot']=safe(snapshot)
                    request=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,tuple(history),
                        LLMSettings(_env_file=None,model=config.model.modelCode,max_output_tokens=llm_settings.voice_chat_max_output_tokens,max_output_chars=llm_settings.voice_chat_max_output_chars,voice_chat_streaming=True),
                        tools=native_tool_definitions(caps,proposals=True,controls=True,pending=snapshot),tool_choice='required',
                        pending_context=json.dumps(native_pending_context(snapshot),ensure_ascii=False) if snapshot else None)
                    calls=[];llm_start=time.monotonic()
                    async for event in provider.stream(request,context):
                        if isinstance(event,ProviderToolCall):calls.append(event.call)
                        elif isinstance(event,ProviderDone):row['finish_reason']=event.reason;row['usage']=str(event.usage)
                    row['gemma_ms']=round((time.monotonic()-llm_start)*1000,2);row['calls']=[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls]
                    workflow_start=time.monotonic()
                    results=await handle_native_tool_calls(request,tuple(calls),context,session=session,schedule=schedule,calendar_workflow=calendar,
                        voice_session_id=session.key.session_id,allowed_tools=caps,proposals=True,planning_flow=flow,history=tuple(history),controls=True)
                    row['workflow_ms']=round((time.monotonic()-workflow_start)*1000,2);row['results']=safe(results)
                    reply=' '.join(str(r.get('reply') or '') for r in results)
                    history.extend([Message('user',text),Message('assistant','',tool_calls=tuple(calls))])
                    history.extend(Message('tool',json.dumps(result,ensure_ascii=False,default=str),tool_call_id=call.id) for call,result in zip(calls,results))
                    row['path']='REQUIRED_NATIVE'
                else:history.append(Message('user',text));row['path']='DIRECT_PENDING_CONTROL'
                history.append(Message('assistant',reply));row['reply']=reply;row['status']='RECORDED'
            except Exception as error:
                row['status']='ERROR';row['error']=type(error).__name__+': '+str(error)
                tb=error.__traceback__
                while tb:
                    if tb.tb_frame.f_code.co_filename.endswith('llama.py'):
                        loc=tb.tb_frame.f_locals
                        if 'approximate_tokens' in loc:
                            row['context_diagnostic']={'file':tb.tb_frame.f_code.co_filename,'line':tb.tb_lineno,'estimated_tokens_with_output':loc['approximate_tokens'],'limit':provider.settings.max_context_tokens,'max_output_tokens':request.config.max_output_tokens,'messages':loc.get('messages'),'tools':request.tools}
                    tb=tb.tb_next
            row['draft_after']=draft();row['mysql_after']=sql();row['total_ms']=round((time.monotonic()-start)*1000,2);save();current=None
            row['task_pending_after']=safe(calendar._task_drafts.get((session.key.user_id,session.key.device_id,session.key.session_id)))
            save()
            print(json.dumps({k:row.get(k) for k in ('id','path','calls','reply','status','error','total_ms')},ensure_ascii=False),flush=True)
            return row
        async def confirm_if_exact(label,expected_title,count,duration):
            d=engine.current
            if d is None:return {'status':'FAIL_NO_DRAFT'}
            e=d.dialogue.analysis.operations[0].entities
            if (not d.allocation.feasible or d.allocation.missing or (e.title or e.goal or '').casefold()!=expected_title.casefold() or e.session_count!=count
                    or any(s.activity.duration_minutes!=duration for s in d.allocation.slots)):
                return {'status':'NOT_CONFIRMED_INCOMPLETE_OR_MISMATCHED_PROPOSAL','actual':draft()}
            result=await turn(label+'-CONFIRM','Đồng ý lưu.',fixture_confirmation=True)
            if engine._saved is None:return {'status':'FAIL_NO_VERIFIED_SAVE','confirmation_turn':result['id']}
            snapshot=sql();p=next((p for p in snapshot['plans'] if str(p['id'])==str(engine._saved)),None)
            tasks=[t for t in snapshot['tasks'] if str(t['plan_id'])==str(engine._saved)]
            receipt=any(r['tool']=='planning.commit' and r['status']=='SUCCESS' and r['backend_confirmed'] and r['receipt'] for r in result.get('adapter_receipts',[]))
            return {'status':'PASS_NATIVE_E2E_FIXTURE' if p and len(tasks)==count and receipt else 'FAIL_UNVERIFIED_READBACK',
                    'plan_id':str(engine._saved),'task_ids':[str(t['id']) for t in tasks],'receipt_verified':receipt,'readback':snapshot}
        try:
            await turn('LIFECYCLE-CREATE',CONTROL_TEXT)
            if engine.current is not None and 'sleep_time' in engine.current.allocation.missing:
                await turn('USER-BEDTIME','00:00')
            d=engine.current
            if d is not None and d.allocation.feasible and len(d.allocation.slots)==3:
                from zoneinfo import ZoneInfo
                from datetime import timedelta,time as clock_time
                zone=ZoneInfo('Asia/Ho_Chi_Minh')
                assert d.schedule.sleep_time==clock_time(0),'User midnight bedtime was not retained'
                latest=report['turns'][-1]
                summary=next(b['output'] for b in latest['backend'] if b['path'].endswith('planning-context'))
                for slot in d.allocation.slots:
                    a=slot.interval.start.astimezone(zone);b=slot.interval.end.astimezone(zone)
                    assert a.time()>=clock_time(6),'Before the real Memory wake time'
                    assert (b.date()==a.date() or (b.date()==a.date()+timedelta(days=1) and b.time()==clock_time(0))), 'Outside awake window'
                    for busy in summary['occurrences']:
                        left=datetime.fromisoformat(busy['starts_at'].replace('Z','+00:00'));right=datetime.fromisoformat(busy['ends_at'].replace('Z','+00:00'))
                        assert not (slot.interval.start<right and slot.interval.end>left),'Busy overlap'
                report['safety_before_confirmation']={'slots':3,'duration_minutes':30,'wake_time':'06:00','user_bedtime':'00:00','overlaps':0,'automatic_fixture_confirmation_authorized_by_task':True}
                report['scenarios'].append({'name':'LIFECYCLE-CREATE','execution':await confirm_if_exact('LIFECYCLE','luyện nghe tiếng Hàn',3,30)})
                if engine._saved is not None:
                    fixture_id=str(engine._saved)
                    fixture_rows=[t for t in sql()['tasks'] if str(t['plan_id'])==fixture_id]
                    fixture_tasks={str(t['id']) for t in fixture_rows}
                    key=(session.key.user_id,session.key.device_id,session.key.session_id)
                    async def clear_proposal(label):
                        if calendar._task_drafts.get(key):await turn(label,'Không đồng ý.')
                    async def complete_task(label,target):
                        td=calendar._task_drafts.get(key)
                        if td and td.get('selection'):
                            choices=td['selection'][2]
                            assert all(str(item['id']) in fixture_tasks for item in choices),'Selection includes old user task'
                            index=next((i for i,item in enumerate(choices,1) if str(item['id'])==target),None)
                            if index is not None:await turn(label+'-SELECT',f'Số {index}')
                        td=calendar._task_drafts.get(key)
                        args=td.get('args') if td else None
                        if args is not None:
                            assert str(args.target_id)==target and target in fixture_tasks,'Wrong task target'
                            assert args.changes.transition=='complete','Unexpected task proposal'
                            return await turn(label+'-CONFIRM','Đồng ý.')
                        return None
                    await turn('QUERY-INITIAL','Tiến độ kế hoạch luyện nghe tiếng Hàn là bao nhiêu?')
                    await turn('PARTIAL-RESULT','Tôi đã làm được một nửa buổi đầu tiên của kế hoạch luyện nghe tiếng Hàn.')
                    await clear_proposal('DECLINE-PARTIAL-PROPOSAL')
                    first=str(fixture_rows[0]['id'])
                    await turn('COMPLETE-NATURAL','Tôi đã hoàn thành buổi đầu tiên của kế hoạch luyện nghe tiếng Hàn.')
                    await complete_task('COMPLETE-NATURAL',first)
                    fresh=next(t for t in sql()['tasks'] if str(t['id'])==first)
                    if fresh['status']!='completed':
                        await clear_proposal('DECLINE-UNRESOLVED-COMPLETE')
                        await turn('COMPLETE-EXPLICIT','Hoàn thành công việc luyện nghe tiếng Hàn.')
                        await complete_task('COMPLETE-EXPLICIT',first)
                    await turn('QUERY-AFTER-FIRST','Tiến độ kế hoạch luyện nghe tiếng Hàn là bao nhiêu?')
                    await clear_proposal('DECLINE-BEFORE-ADJUSTMENT')
                    new_end=(datetime.fromisoformat(d.dialogue.analysis.operations[0].entities.end.date)+timedelta(days=2)).strftime('%d/%m/%Y')
                    await turn('ADJUST-DEADLINE',f'Đổi ngày kết thúc kế hoạch luyện nghe tiếng Hàn sang ngày {new_end}.')
                    td=calendar._task_drafts.get(key)
                    if td and td.get('pending_id') and td.get('preview'):
                        assert str(td['preview']['id'])==fixture_id,'Wrong plan adjustment'
                        await turn('ADJUST-CONFIRM','Đồng ý.')
                    else:await clear_proposal('DECLINE-UNRESOLVED-ADJUSTMENT')
                    if next(t for t in sql()['tasks'] if str(t['id'])==first)['status']=='completed':
                        await turn('DUPLICATE-COMPLETE','Hoàn thành công việc luyện nghe tiếng Hàn.')
                        await complete_task('DUPLICATE-COMPLETE',first)
                    for index,row in enumerate(fixture_rows[1:],2):
                        await clear_proposal(f'DECLINE-BEFORE-SESSION-{index}')
                        await turn(f'COMPLETE-SESSION-{index}','Hoàn thành công việc luyện nghe tiếng Hàn.')
                        await complete_task(f'COMPLETE-SESSION-{index}',str(row['id']))
                        await turn(f'QUERY-AFTER-SESSION-{index}','Tiến độ kế hoạch luyện nghe tiếng Hàn là bao nhiêu?')
                    await turn('QUERY-CALENDAR','Kế hoạch luyện nghe tiếng Hàn còn những buổi nào chưa hoàn thành?')
                    await turn('QUERY-REMINDER','Kế hoạch luyện nghe tiếng Hàn được cảnh báo deadline lúc nào?')
                    await turn('QUERY-REPORT','Báo cáo công việc tuần này của tôi.')
            else:
                report['stop_reason']='No exact feasible 10-session proposal; no confirmation or write'
        finally:
            await provider.aclose()
            report['sql_after']=sql();report['finished_at']=datetime.now(timezone.utc).isoformat();save()
    report['sql_after']=sql();report['finished_at']=datetime.now(timezone.utc).isoformat();save()
asyncio.run(main())
