"""Real Gemma paired interpretation; no dispatcher, prepare, confirmation or mutation."""
import asyncio, json, sys, time, importlib.util
from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[2]
load_dotenv(ROOT/'.env.local')
import httpx
from app.core.backend_config import BackendSettings
from app.core.gateway_routing_config import GatewayRoutingSettings
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.backend import DeviceProof
from app.models.llm import LLMRequest, ProviderToolCall, ProviderDone, ProviderDelta, Message
from app.clients.local.llama import LlamaServerAdapter
from app.services.device_auth import authorize_device
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt
from app.personal_assistant.tool_registry import native_tool_definitions,native_pending_context,native_pending_turn,native_tool_analysis
OUT=Path(__file__).parent
if '--phase36' in sys.argv:
    OUT=OUT.parent/'31l40'
spec=importlib.util.spec_from_file_location('registry_before_31l35',OUT.parent/'31l36-reliability/before/tool_registry.py')
old=importlib.util.module_from_spec(spec);sys.modules[spec.name]=old;spec.loader.exec_module(old)
report={'level':'REAL_GEMMA_SELECTION_AND_VALIDATION_ONLY; no business execution','cases':[]}
active=None
send=httpx.AsyncClient.send
async def record(self,request,*args,**kwargs):
    response=await send(self,request,*args,**kwargs)
    if response.status_code>=400:
        print(request.url.path,response.status_code,flush=True)
    if request.url.port==8001 and request.url.path.endswith('/chat/completions'):
        name=active['id']+active.get('capture_suffix','');body=json.loads(request.content)
        (OUT/(name+'-request.json')).write_text(json.dumps(body,ensure_ascii=False,indent=2),encoding='utf-8')
        lines=response.aiter_lines
        async def capture():
            with (OUT/(name+'-sse.txt')).open('w',encoding='utf-8') as f:
                async for line in lines():
                    f.write(line+'\n');yield line
        response.aiter_lines=capture
    return response
httpx.AsyncClient.send=record
def save(): (OUT/('fixture-e2e.json' if '--fixture-e2e' in sys.argv else 'live-final.json' if '--final' in sys.argv else 'live-results.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
async def main():
    global active
    meta=json.loads((OUT.parent/'31l24c2-planning-v9/current-proof-metadata.json').read_text())
    proof=json.loads(Path(meta['private_file']).read_text())
    settings=BackendSettings()
    assert settings.url.rstrip('/')=='http://127.0.0.1:3000'
    ac=lambda:AudioContext(deadline=time.monotonic()+LocalLLMSettings().timeout_seconds)
    async with settings.create_client() as client:
        session=await authorize_device(client,DeviceProof(deviceUid=proof['deviceUid'],credential=proof['credential']),ac(),expected_device_id='3')
        assert session.key.user_id=='2'
        pid,mid=GatewayRoutingSettings().target_for(proof['deviceUid'])
        config=await session.resolve(ac(),provider_id=pid,model_id=mid)
        prompt=local_voice_prompt(config.profile.systemPrompt or LocalLLMSettings().system_prompt,config.userDisplayName,native_tools=True)
        llm=LocalLLMSettings();provider=LlamaServerAdapter(llm)
        underlying_provider=provider
        if '--phase36' in sys.argv:
            from app.services.backend_execution import QuotaLLMAdapter,UsageReporter
            provider=QuotaLLMAdapter(provider,session,UsageReporter(client,max_entries=20),mock_only=False,
                max_total_tokens=str(len(prompt.encode('utf-8'))+32000+llm.voice_chat_max_output_tokens),
                report_context_factory=ac,expected_system_prompt=prompt,
                credential_source='LOCAL_ENV',expected_provider_code='LOCAL')
            from app.personal_assistant.tool_registry import _NATIVE
            caps36={v[0] for v in _NATIVE.values()}
        cfg=LLMSettings(model=config.model.modelCode,max_output_tokens=llm.voice_chat_max_output_tokens,max_output_chars=llm.voice_chat_max_output_chars,voice_chat_streaming=True)
        caps={'schedule.query','event.create','memory.query','task.query','task.unfinished_query','reminder.query','plan.query','report.generate'}
        pending={'domain':'calendar','operation':'calendar.create','state':'WAITING_CONFIRMATION','missing':[],
            'fields':{'title':'tập thể dục','date':'2026-12-12','starts_at':'2026-12-12T13:00:00+07:00','ends_at':'2026-12-12T15:00:00+07:00'}}
        collecting={**pending,'state':'COLLECTING_INFO','missing':['title'],'fields':{k:v for k,v in pending['fields'].items() if k!='title'}}
        cases=[('confirm-audio','Hello Ava. Xác nhận.',pending),('confirm-text','Xác nhận.',pending),
            ('unclear-audio','Sạc nhạm!',pending),('cancel-text','Tôi đổi ý rồi, đừng lưu bản nháp này nữa.',pending),
            ('title-audio','Tạp thể yếu',collecting),('title-text','Tên lịch là tập thể dục.',collecting),
            ('create-audio','Tạo nên tập hay dục ngày mai từ 1h chiều đến 3h chiều.',None),
            ('create-text','Tạo lịch tập thể dục ngày mai từ 1h chiều đến 3h chiều.',None)]
        if '--final' in sys.argv:
            cases=[(name+'-final',text,snap) for name,text,snap in cases
                   if name in ('confirm-audio','cancel-text','title-text','title-audio')]
        if '--phase36' in sys.argv:
            base_cases=cases;caps=caps36
            previous=json.loads((OUT.parent/'31l35-session-review/session.json').read_text(encoding='utf-8'))
            by_id={t['turn']:t for t in previous['turns']}
            cases=[('memory-audio',by_id['409067071be5492e']['stt'],None),
                ('memory-text','Ghi nhớ giúp tôi là tôi thích tập thể dục.',None),
                ('planning-audio',by_id['a3985d26ca486c82']['stt'],None),
                ('planning-text','Lập kế hoạch ôn thi chứng chỉ của quốc gục làu từ ngày 10 tháng 2 năm 2027 đến ngày 25 tháng 2 năm 2027, tổng cộng 6 buổi, mỗi buổi 60 phút, ưu tiên buổi tối.',None),
                ('edit-audio',by_id['ee59c33386b3e1dd']['stt'],None),
                ('edit-text','Đổi giờ riêng buổi học đàn guitar ngày 11 tháng 10 năm 2027 sang 8 giờ đến 9 giờ tối.',None),
                ('pending-conflict','Có bị trùng lịch nào không?',pending)]
            cases+=base_cases
            cases+=[('detail'+str(i),q,None) for i,q in enumerate(['??c to?n b? l?ch h?c ti?ng Nh?t cho t?i.','Bu?i th? ba h?c l?c m?y gi??','Tu?n n?y t?i c? nh?ng bu?i h?c n?o?','Khi n?o ??n bu?i ti?p theo?','Nh?c t?i l?c m?y gi? cho t?ng bu?i h?c ti?ng Nh?t?',previous['turns'][17]['stt']])]
            if '--reminder' in sys.argv:
                cases.append(('reminder-series','Tôi muốn đặt nhắc trước 30 phút cho cả 5 buổi.',None))
        if '--only' in sys.argv:
            wanted=sys.argv[sys.argv.index('--only')+1].split(',')
            cases=[c for c in cases if c[0] in wanted]
        if '--workflow' in sys.argv:
            cases=[c for c in cases if c[0] in ('memory-text','planning-text','pending-conflict','reminder-series')]
            import os
            from app.personal_assistant.backend_schedule import BackendScheduleAdapter
            from app.personal_assistant.workflow import WorkflowOrchestrator
            from app.personal_assistant.tool_boundary import ToolExecutionBoundary,TrustedToolContext
            from app.personal_assistant.dialogue import DialogueManager
            from app.personal_assistant.understanding import IntentUnderstanding
            from app.services.local_chat import LocalChatSessions
            from app.services.calendar_voice import CalendarVoiceWorkflow
            from app.personal_assistant.planning import PlanningEngine
            from app.personal_assistant.planning_context import PlanningContextReader
            from app.personal_assistant.planning_semantic import PlanningSemantic
            from app.services.planning_voice import PlanningVoiceFlow
            from app.services.live_local import handle_local_voice_transcript,handle_native_tool_calls
            schedule=BackendScheduleAdapter(settings.url,os.getenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN',''),timeout_seconds=settings.timeout_seconds,
                delegation_provider=session.calendar_delegation,device_service_token=settings.device_token.get_secret_value())
        if '--read-plan' in sys.argv:
            from app.models.llm import NativeToolCall
            session.history_source='fixture'
            trusted=TrustedToolContext(session.key.user_id,session.key.session_id,session.key.session_id,device_id=session.key.device_id,dialogue_ready=True,delegation_token=session.delegation_token)
            calendar=CalendarVoiceWorkflow()
            planning=PlanningVoiceFlow(PlanningEngine(session,PlanningContextReader(schedule,planning_context_api=True),PlanningSemantic(IntentUnderstanding(underlying_provider,timeout_seconds=llm.timeout_seconds))),calendar=calendar)
            name='học tiếng Nhật 31L36-20261211210832'
            for attr,prefix in [('sessions','Đọc lịch'),('sessions','Buổi thứ ba của'),('reminders','Giờ nhắc của'),('unfinished','Buổi chưa hoàn thành của'),('next_session','Buổi tiếp theo của')]:
                req=LLMRequest(session.key,'read',prefix+' '+name,prompt,(),cfg)
                call=NativeToolCall('read','planning_query',json.dumps(dict(target_query=name,attribute=attr)))
                analysis=native_tool_analysis(call,req,caps,proposals=True,controls=True)
                print(prefix,await planning.native_operation(analysis,ac(),tool_context=trusted,adapter=schedule))
            await underlying_provider.aclose()
            return
        if '--fixture-e2e' in sys.argv:
            assert '--workflow' in sys.argv and '--phase36' in sys.argv
            marker='31L36-'+datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
            report['level']='REAL_NATIVE_GEMMA_WORKFLOW_BACKEND_MYSQL_FIXTURE; synthetic authorized fixture consent, NOT physical Xiaozhi E2E'
            report['fixture_marker']=marker
            report['fixture_preference']='sưu tầm bản đồ sao cổ'
            cases=[('memory-text','Hãy nhớ tôi thích sưu tầm bản đồ sao cổ.',None),
                ('planning-text',f'Lập kế hoạch học tiếng Nhật {marker} từ ngày 10 tháng 2 năm 2027 đến ngày 25 tháng 2 năm 2027, tổng cộng 6 buổi, mỗi buổi 60 phút, ưu tiên buổi tối.',None)]
            if '--only' in sys.argv:
                wanted=sys.argv[sys.argv.index('--only')+1].split(',')
                cases=[c for c in cases if c[0] in wanted]
        try:
            for name,text,snap in cases:
                session.history_source='fixture'
                session.conversation_id=None  # Each paired sample starts a fresh fixture.
                active={'id':name+('-'+marker if '--fixture-e2e' in sys.argv else ''),'text':text,'pending':snap,'calls':[]};report['cases'].append(active);save()
                workflow_context=ac()
                if '--workflow' in sys.argv:
                    calendar=CalendarVoiceWorkflow()
                    understanding=IntentUnderstanding(underlying_provider,timeout_seconds=llm.timeout_seconds)
                    planning=PlanningVoiceFlow(PlanningEngine(session,PlanningContextReader(schedule,planning_context_api=True),PlanningSemantic(understanding)),calendar=calendar)
                    memories=LocalChatSessions(max_sessions=8,max_turns=llm.max_turns,max_history_chars=llm.max_context_tokens*4,ttl_seconds=llm.session_ttl_seconds)
                    manager=DialogueManager(understanding,WorkflowOrchestrator(boundary=ToolExecutionBoundary(schedule)))
                    if name=='reminder-series':
                        from types import SimpleNamespace
                        trusted=TrustedToolContext(session.key.user_id,session.key.session_id,session.key.session_id,device_id=session.key.device_id,dialogue_ready=True,delegation_token=session.delegation_token)
                        rows=await calendar._saved_tool(schedule,'event.query',SimpleNamespace(from_iso='2027-10-11T00:00:00+07:00',to_iso='2027-11-15T00:00:00+07:00'),trusted,workflow_context)
                        events=[r for r in rows.data.get('items',[]) if str(r.get('id'))=='685']
                        active['occurrence_count']=len(events)
                        if len(events)!=5:
                            active['error']='ExpectedExistingFiveOccurrences';save();continue
                        active['setup_proposal']=await calendar.reminders.offer_series(events,trusted,schedule,workflow_context,'2027-10-11T00:00:00+07:00','2027-11-15T00:00:00+07:00')
                        before=calendar.reminders.pending(trusted)
                        if before is None:
                            active['error']='SeriesPrepareUnavailable';save();continue
                        old_pending_id=before['pending_id']
                        await handle_local_voice_transcript(session,text,workflow_context,schedule,calendar,session.key.session_id,
                            manager,memories,planning,understanding=understanding,native_mode=True,native_required=True)
                        snap=getattr(workflow_context,'native_pending_snapshot',None)
                        assert snap and snap['domain']=='reminder'
                    if name=='pending-conflict':
                        trusted=TrustedToolContext(session.key.user_id,session.key.session_id,session.key.session_id,device_id=session.key.device_id,dialogue_ready=True,delegation_token=session.delegation_token)
                        active['setup_proposal']=await calendar.handle('Tạo lịch tập thể dục ngày 13/12/2026 từ 17:00 đến 21:00',trusted,schedule,workflow_context)
                        direct=await handle_local_voice_transcript(session,text,workflow_context,schedule,calendar,session.key.session_id,
                            manager,memories,planning,understanding=understanding,native_mode=True,native_required=True)
                        snap=getattr(workflow_context,'native_pending_snapshot',None)
                        assert snap, 'No real pending created'
                tools=native_tool_definitions(caps,proposals=True,controls=True,pending=snap)
                history=(Message('user','Tạo lịch tập thể dục ngày mai từ 1 giờ chiều đến 3 giờ chiều.'),) if snap else ()
                if '--phase36' in sys.argv and name=='pending-conflict':
                    history=tuple(m for t in previous['turns'] for m in (Message('user',t['stt']),Message('assistant',t['reply'])) if m.text)
                req=LLMRequest(session.key,name,text,prompt,history,cfg,tools=tools,tool_choice='required',
                    pending_context=json.dumps(native_pending_context(snap),ensure_ascii=False) if snap else None)
                started=time.monotonic()
                actual_calls=[]
                if '--phase36' in sys.argv:
                    active['legacy_byte_estimate']=len(prompt.encode())+len(text.encode())+len(json.dumps(tools).encode())+sum(len(m.text.encode()) for m in history)+cfg.max_output_tokens
                    active['reserved_token_budget']=provider.budget
                try:
                    async for event in provider.stream(req,ac()):
                        if isinstance(event,(ProviderToolCall,ProviderDelta)) and 'ttft_ms' not in active:active['ttft_ms']=(time.monotonic()-started)*1000
                        if isinstance(event,ProviderToolCall):
                            call=event.call;actual_calls.append(call);row={'name':call.name,'arguments':json.loads(call.arguments)};active['calls'].append(row)
                            for label,registry in [('before',old),('after',sys.modules['app.personal_assistant.tool_registry'])]:
                                try:
                                    if call.name=='pending_response':
                                        row[label]={'decision':registry.native_pending_turn(call,req,snap).kind}
                                    elif call.name not in ('general_chat','clarification','unsupported_request'):
                                        result=registry.native_tool_analysis(call,req,caps,proposals=True,controls=True)
                                        row[label]={'normalized':result.model_dump(mode='json')}
                                    else:row[label]={'not_dispatched':True}
                                except Exception as e: row[label]={'validation_error':type(e).__name__,'reason':str(e)}
                        if isinstance(event,ProviderDone):active.update(finish=event.reason,usage=str(event.usage))
                    if '--workflow' in sys.argv:
                        assert all(c.name in ('memory_create_proposal','plan_create_proposal','pending_response','clarification_request') for c in actual_calls)
                        assert all(json.loads(c.arguments).get('kind') not in ('confirm','confirm_conflict','reject','cancel') for c in actual_calls)
                        active['workflow_results']=await handle_native_tool_calls(req,tuple(actual_calls),workflow_context,session=session,schedule=schedule,calendar_workflow=calendar,
                            voice_session_id=session.key.session_id,allowed_tools=caps,proposals=True,controls=True,planning_flow=planning,memory_dialogue=manager,memory_sessions=memories,understanding=understanding,history=history)
                        assert not any(r.get('mutated') for r in active['workflow_results'])
                        active['http_trace']=schedule.http_trace[-12:]
                        if name=='reminder-series':
                            after=calendar.reminders.pending(trusted)
                            active['prepared_offset']=after.get('offset') if after else None
                            active['new_proof']=bool(after and after.get('pending_id')!=old_pending_id)
                            assert active['prepared_offset']==30 and active['new_proof']
                            await calendar.reminders._reject(after,trusted,schedule,workflow_context)
                        if '--fixture-e2e' in sys.argv:
                            async def user_fixture_turn(value):
                                ctx=ac()
                                result=await handle_local_voice_transcript(session,value,ctx,schedule,calendar,session.key.session_id,
                                    manager,memories,planning,understanding=understanding,history=history,
                                    native_mode=True,native_required=True)
                                if result is None:
                                    ps=getattr(ctx,'native_pending_snapshot',None)
                                    follow=LLMRequest(session.key,name+'-supplement',value,prompt,history,cfg,
                                        tools=native_tool_definitions(caps,proposals=True,controls=True,pending=ps),tool_choice='required',
                                        pending_context=json.dumps(native_pending_context(ps),ensure_ascii=False) if ps else None)
                                    active['capture_suffix']='-supplement';issued=[]
                                    async for event in provider.stream(follow,ctx):
                                        if isinstance(event,ProviderToolCall):issued.append(event.call)
                                    active.pop('capture_suffix',None)
                                    active.setdefault('supplement_calls',[]).extend({'name':c.name,'arguments':json.loads(c.arguments)} for c in issued)
                                    assert all(json.loads(c.arguments).get('kind') not in ('confirm','confirm_conflict') for c in issued)
                                    result=await handle_native_tool_calls(follow,tuple(issued),ctx,session=session,schedule=schedule,calendar_workflow=calendar,
                                        voice_session_id=session.key.session_id,allowed_tools=caps,proposals=True,controls=True,
                                        planning_flow=planning,memory_dialogue=manager,memory_sessions=memories,understanding=understanding,history=history)
                                return result
                            if name=='memory-text':
                                pending_memory=await memories.pending(session.key.user_id,session.key.session_id,device_id=session.key.device_id)
                                assert pending_memory and pending_memory.voice_memory_facts
                                assert all(v==report['fixture_preference'] for v in pending_memory.voice_memory_facts.values()),'Non-fixture content: do not confirm'
                                current_memory=await session.personal_memory(ac())
                                assert all(report['fixture_preference'] not in str(item) for item in current_memory.items),'Fixture already exists; do not create a duplicate'
                                active['fixture_consent_reply']=await user_fixture_turn('Đồng ý lưu')
                                trusted_memory=manager._context(pending_memory,session.key)
                                wf=await manager.orchestrator.store.get(pending_memory.workflow_id,trusted_memory)
                                active['workflow_state']=wf.state
                                active['receipts']=[s.result.receipt.model_dump(mode='json') for s in wf.steps if s.result and s.result.receipt]
                            else:
                                current=planning.engine.current
                                assert current and marker in (current.dialogue.analysis.operations[0].entities.goal or '')
                                if 'sleep_time' in current.allocation.missing:
                                    active['sleep_reply']=await user_fixture_turn('00:00')
                                current=planning.engine.current
                                active['draft_before_confirmation']={'revision':current.revision,'entities':current.dialogue.analysis.operations[0].entities.model_dump(mode='json'),
                                    'slots':len(current.allocation.slots),'missing':list(current.allocation.missing),'feasible':current.allocation.feasible}
                                assert current.allocation.feasible and len(current.allocation.slots)==6
                                active['fixture_confirmation_reply']=await user_fixture_turn('Đồng ý lưu')
                                active['saved_plan_id']=planning.engine._saved
                                active['saved_events']=getattr(planning.engine,'saved_events',())
                                assert planning.engine._saved,'No verified plan commit'
                except Exception as e:active.update(error=type(e).__name__,error_code=str(getattr(e,'code','')))
                active['total_ms']=(time.monotonic()-started)*1000;save()
                print(json.dumps({'id':name,'calls':[c['name'] for c in active['calls']],'ms':active['total_ms']},ensure_ascii=False),flush=True)
        finally:
            await underlying_provider.aclose()
            save()
if __name__=='__main__':asyncio.run(main())
