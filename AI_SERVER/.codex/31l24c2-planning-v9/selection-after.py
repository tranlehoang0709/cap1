"""Capture real Provider/Registry and authorized workflows; never manufacture authentication."""
import asyncio,json,os,sys,time,uuid
from pathlib import Path
from dataclasses import asdict,is_dataclass
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv,dotenv_values
load_dotenv(ROOT/'.env.local')
import httpx
from app.core.backend_config import BackendSettings
from app.core.gateway_routing_config import GatewayRoutingSettings
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.models.backend import DeviceProof,ConfigRequest
from app.models.llm import ConversationKey,LLMRequest,Message,ProviderToolCall,ProviderDone,ProviderDelta
from app.services.device_auth import authorize_device
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt,handle_native_tool_calls,handle_local_voice_transcript
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.planning_voice import PlanningVoiceFlow
from app.personal_assistant.planning import PlanningEngine
from app.personal_assistant.planning_context import PlanningContextReader
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_registry import native_tool_definitions,native_tool_analysis
OUT=Path(__file__).parent
def safe(value):
    if is_dataclass(value):value=asdict(value)
    if isinstance(value,dict):return {k:('[REDACTED]' if any(x in k.lower() for x in ('credential','secret','password','proof','authorization','delegation_token')) else safe(v)) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [safe(x) for x in value]
    if hasattr(value,'model_dump'):return safe(value.model_dump(mode='json'))
    return value
def ac(seconds=30):return AudioContext(deadline=time.monotonic()+seconds)
report={'source_root':str(ROOT.parent),'source':'tichhopv9 32e0f084','backend':'http://127.0.0.1:3000','database':'aiva_iot:3306','cases':[],'http':[],
        'mock_used':False,'business_mutation_allowed_only_after_real_auth_and_confirmation':True}
current=None
original_send=httpx.AsyncClient.send
async def send(self,request,*args,**kwargs):
    started=time.monotonic();response=await original_send(self,request,*args,**kwargs)
    if request.url.port==3000:
        try:body=json.loads(request.content) if request.content else None
        except ValueError:body=None
        try:result=response.json()
        except (ValueError,httpx.ResponseNotRead):result=None
        row={'method':request.method,'path':request.url.path,'status':response.status_code,'input':safe(body),'output':safe(result),'ms':round((time.monotonic()-started)*1000,2)}
        report['http'].append(row)
        if current is not None:current.setdefault('backend_http',[]).append(row)
    if request.url.port==8001 and request.url.path.endswith('/chat/completions') and current is not None:
        row=current;body=json.loads(request.content)
        (OUT/(row['id']+'-request.json')).write_text(json.dumps(safe(body),ensure_ascii=False,indent=2),encoding='utf-8')
        original_lines=response.aiter_lines
        async def lines():
            with (OUT/(row['id']+'-sse.txt')).open('w',encoding='utf-8') as f:
                async for line in original_lines():
                    f.write(line+'\n');f.flush()
                    if line.startswith('data: ') and line!='data: [DONE]':
                        try:
                            delta=json.loads(line[6:]).get('choices',[{}])[0].get('delta',{})
                            if delta.get('content') or delta.get('tool_calls'):row.setdefault('ttft_ms',round((time.monotonic()-started)*1000,2))
                        except (ValueError,IndexError):pass
                    yield line
        response.aiter_lines=lines
    return response
httpx.AsyncClient.send=send
def save(): (OUT/'trace.json').write_text(json.dumps(safe(report),ensure_ascii=False,indent=2,default=str),encoding='utf-8')

async def main():
    global current
    settings=BackendSettings();assert settings.url.rstrip('/')=='http://127.0.0.1:3000'
    values=json.loads(dotenv_values(ROOT/'.env').get('AI_SERVER_ROBOT_LOCAL_DEVICE_CREDENTIALS','{}'))
    assert len(values)==1,'Require an unambiguous configured device proof'
    uid,credential=next(iter(values.items()));session=None
    async with settings.create_client() as client:
        try:
            session=await authorize_device(client,DeviceProof(deviceUid=uid,credential=credential),ac())
            report['authentication']={'status':'SUCCESS','owner':session.key.user_id,'device':session.key.device_id,'session':session.key.session_id}
        except Exception as error:
            report['authentication']={'status':'FAILED','http_status':getattr(error,'status',None),'error':type(error).__name__,'draft':None,'pending':None,
                'first_failure':'Before STT/Planning admission: Backend rejected configured device proof. No trusted execution context was created.'}
        save()
        # This existing internal configuration service is authenticated by its service token.
        # With failed device auth it supplies reference profile data only, never write authority.
        owner,device=(session.key.user_id,session.key.device_id) if session else ('2','3')
        provider_id,model_id=GatewayRoutingSettings().target_for(uid)
        try:
            config=await client.resolve_config(ConfigRequest(userId=owner,deviceId=device,providerId=provider_id,modelId=model_id),ac())
        except Exception as error:
            report['config_error']={'type':type(error).__name__,'status':getattr(error,'status',None)};save();return
        report['reference_profile']={'provider':config.provider.code,'model':config.model.modelCode,'origin':'Authenticated internal config API; not a substitute for device authentication'}
        if config.provider.code!='LOCAL':report['status']='BLOCKED_PROVIDER_NOT_LOCAL';save();return
        llm_settings=LocalLLMSettings();provider=LlamaServerAdapter(llm_settings)
        prompt=local_voice_prompt(config.profile.systemPrompt or llm_settings.system_prompt,config.userDisplayName,native_tools=True)
        # Same capability names selected in create_local_robot. These definitions carry no execution authority.
        capabilities=frozenset(['schedule.query','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate',
            'memory.create','memory.update','memory.delete','event.create','event.update','event.delete','task.create','task.update','reminder.update','plan.create','plan.update','plan.cancel'])
        tools=native_tool_definitions(capabilities,proposals=True,controls=True)
        report['catalog']=[t['function']['name'] for t in tools]
        flow=engine=calendar=schedule=None
        if session is not None:
            session.config=config
            schedule=BackendScheduleAdapter(settings.url,os.getenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN',''),
                timeout_seconds=settings.timeout_seconds,delegation_provider=session.calendar_delegation,
                device_service_token=settings.device_token.get_secret_value())
            calendar=CalendarVoiceWorkflow(schedule_query_only=True)
            engine=PlanningEngine(session,PlanningContextReader(schedule,planning_context_api=True))
            flow=PlanningVoiceFlow(engine,calendar=calendar)
        cases=[('FULL','Lập kế hoạch tên PA06 kiểm chứng 10-12 A, mục tiêu luyện giao tiếp tiếng Anh, tổng cộng 3 buổi, mỗi buổi 45 phút, chỉ buổi chiều từ ngày 18/01/2027 đến ngày 22/01/2027.',()),
               ('MULTI-1','Giúp tôi lập kế hoạch tên PA06 kiểm chứng 10-12 B để luyện đọc sách.',()),
               ('MULTI-2','Kế hoạch này có 2 buổi, mỗi buổi 30 phút, chỉ buổi sáng, từ ngày 25/01/2027 đến ngày 29/01/2027.',
                (Message('user','Giúp tôi lập kế hoạch tên PA06 kiểm chứng 10-12 B để luyện đọc sách.'),))]
        try:
            for case_id,text,history in cases[:2]+[('READ-CONTROL','Cho t?i xem nh?ng k? ho?ch ?? l?u.',())]:
                row={'id':case_id,'transcript':text,'history':[{'role':m.role,'text':m.text} for m in history],
                     'mode':'AUTHENTICATED_WORKFLOW' if session else 'REAL_GEMMA_REGISTRY_DIAGNOSTIC_ONLY',
                     'draft_before':safe(engine.current) if engine else None,'pending_before':None,
                     'workflow_executed':False,'confirmation':False,'mutation':False}
                report['cases'].append(row);current=row;save();started=time.monotonic()
                key=session.key if session else ConversationKey('diagnostic-not-authorized',uuid.uuid4().hex,'no-device-authority')
                request=LLMRequest(key,uuid.uuid4().hex,text,prompt,history,
                    LLMSettings(_env_file=None,model=config.model.modelCode,max_output_tokens=llm_settings.voice_chat_max_output_tokens,
                        max_output_chars=llm_settings.voice_chat_max_output_chars,voice_chat_streaming=True),tools=tools,tool_choice='required')
                calls=[];chunks=[]
                try:
                    async for event in provider.stream(request,ac(llm_settings.timeout_seconds)):
                        if isinstance(event,ProviderToolCall):calls.append(event.call)
                        elif isinstance(event,ProviderDelta):chunks.append(event.text)
                        elif isinstance(event,ProviderDone):row['finish_reason']=event.reason;row['usage']=str(event.usage)
                    row['gemma_ms']=round((time.monotonic()-started)*1000,2)
                    row['tool_calls']=[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls];row['raw_text']=''.join(chunks)
                    for call in calls:
                        if call.name.startswith('plan_') or call.name=='planning_query':
                            try:row['analysis']=safe(native_tool_analysis(call,request,capabilities,proposals=True,controls=True));row['grounding_validator']='ACCEPTED'
                            except Exception as error:row['grounding_validator']='REJECTED';row['validation_error']=type(error).__name__+': '+str(error)
                    if session is None:
                        row['workflow_status']='NOT_REACHED_AUTH_401';row['draft_after']=None;row['pending_after']=None
                        row['server_response']=None
                        row['limitation']='This is not a live authenticated Planning turn. User-only history is not a Server pending draft. No workflow, confirmation or Backend mutation was attempted.'
                    else:
                        row['workflow_result']=safe(await handle_native_tool_calls(request,tuple(calls),ac(),session=session,schedule=schedule,
                            calendar_workflow=calendar,voice_session_id=session.key.session_id,allowed_tools=capabilities,proposals=True,
                            planning_flow=flow,history=history,controls=True));row['workflow_executed']=True
                        row['draft_after']=safe(engine.current)
                        # Never automatically consent to a different title/constraint or an incomplete draft.
                        row['confirmation']='NOT_SENT: report real proposal before confirmation'
                    row['status']='RECORDED_NOT_E2E'
                except Exception as error:row['status']='ERROR';row['error']=type(error).__name__+': '+str(error)
                row['total_ms']=round((time.monotonic()-started)*1000,2);save();current=None
                print(json.dumps({k:row.get(k) for k in ['id','mode','tool_calls','grounding_validator','validation_error','workflow_status','status','total_ms']},ensure_ascii=False),flush=True)
        finally:await provider.aclose()
    report['status']='BLOCKED_AUTHENTICATION' if session is None else 'PROPOSAL_CAPTURED_REQUIRES_VERIFIED_CONFIRMATION'
    save()
asyncio.run(main())
