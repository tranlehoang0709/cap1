"""Real authenticated Calendar read + Gemma pending decisions; never execute writes."""
import asyncio, json, os, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / '.env.local')
from app.core.backend_config import BackendSettings
from app.core.gateway_routing_config import GatewayRoutingSettings
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.models.backend import DeviceProof
from app.models.llm import LLMRequest, ProviderDone, ProviderToolCall
from app.services.device_auth import authorize_device
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript, handle_native_tool_calls, local_voice_prompt
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.tool_registry import native_tool_definitions, native_pending_context

OUT = Path(__file__).parent
def ac(): return AudioContext(deadline=time.monotonic()+90)
async def main():
    report={'level':'REAL_GEMMA_AUTHENTICATED_BACKEND_NOT_DEVICE_E2E','turns':[], 'mutation':False}
    def save(): (OUT/'real-conflict.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    metadata=json.loads((OUT.parent/'31l24c2-planning-v9/current-proof-metadata.json').read_text())
    proof=json.loads(Path(metadata['private_file']).read_text())
    settings=BackendSettings()
    assert settings.url.rstrip('/')=='http://127.0.0.1:3000'
    async with settings.create_client() as client:
        session=await authorize_device(client,DeviceProof(deviceUid=proof['deviceUid'],credential=proof['credential']),ac(),expected_device_id='3')
        assert session.key.user_id=='2'
        pid,mid=GatewayRoutingSettings().target_for(proof['deviceUid'])
        config=await session.resolve(ac(),provider_id=pid,model_id=mid)
        runtime=LocalLLMSettings(); provider=LlamaServerAdapter(runtime)
        adapter=BackendScheduleAdapter(settings.url,os.environ['AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN'],timeout_seconds=settings.timeout_seconds,
            delegation_provider=session.calendar_delegation,device_service_token=settings.device_token.get_secret_value())
        original=adapter.execute; calls=[]
        async def execute(tool,*args,**kwargs):
            assert tool in ('event.check_conflict','event.query'), 'No mutation is permitted by this probe'
            result=await original(tool,*args,**kwargs)
            calls.append({'tool':tool,'status':result.status,'data':result.data})
            return result
        adapter.execute=execute
        flow=CalendarVoiceWorkflow()
        ctx=TrustedToolContext(session.key.user_id,session.key.session_id,'31l32',device_id=session.key.device_id,
            delegation_token=session.delegation_token,dialogue_ready=True,device_uid=proof['deviceUid'],device_credential=proof['credential'])
        report['initial']=await flow.handle('Tạo lịch kiểm thử 31L32 ngày 12/12/2026 từ 08:00 đến 10:00',ctx,adapter,ac())
        report['pending']=flow.pending_confirmation_context(ctx); report['backend']=calls; save()
        assert report['pending'] and report['pending']['conflict'], 'Expected existing busy fixture; no data was created'
        cfg=LLMSettings(_env_file=None,model='ggml-org/gemma-4-e4b-it-GGUF:Q4_0',max_output_tokens=runtime.voice_chat_max_output_tokens,
            max_output_chars=runtime.voice_chat_max_output_chars,voice_chat_streaming=True)
        prompt=local_voice_prompt(config.profile.systemPrompt or runtime.system_prompt,config.userDisplayName,native_tools=True)
        caps=frozenset({'event.create','schedule.query','event.query','memory.query'})
        try:
            for text in ('Trùng với những lịch nào?', 'Sửa thành từ 11 giờ sáng đến 12 giờ trưa', 'Tôi đổi ý, đừng lưu bản nháp này nữa'):
                context=ac(); direct=await handle_local_voice_transcript(session,text,context,adapter,flow,'31l32',native_mode=True,native_required=True)
                row={'transcript':text,'direct':direct}; report['turns'].append(row)
                if direct is not None:
                    row['pending_after']=flow.pending_confirmation_context(ctx); save(); continue
                snap=context.native_pending_snapshot
                tools=native_tool_definitions(caps,proposals=True,controls=True,pending=snap)
                request=LLMRequest(session.key,uuid.uuid4().hex,text,prompt,(),cfg,tools=tools,tool_choice='required',
                    pending_context=json.dumps(native_pending_context(snap),ensure_ascii=False) if snap else None)
                native=[]; started=time.monotonic()
                async for event in provider.stream(request,context):
                    if isinstance(event,ProviderToolCall): native.append(event.call)
                    elif isinstance(event,ProviderDone): row['usage']=str(event.usage)
                row['inference_ms']=(time.monotonic()-started)*1000
                row['calls']=[{'name':c.name,'arguments':json.loads(c.arguments)} for c in native]
                row['result']=await handle_native_tool_calls(request,tuple(native),context,session=session,schedule=adapter,
                    calendar_workflow=flow,voice_session_id='31l32',allowed_tools=caps,proposals=True,controls=True)
                row['pending_after']=flow.pending_confirmation_context(ctx)
                row['total_ms']=(time.monotonic()-started)*1000; save()
            report['backend']=calls
            report['draft_released']=flow.pending_confirmation_context(ctx) is None
            save(); print(json.dumps({'turns':len(report['turns']),'draft_released':report['draft_released'],'mutated':False}))
        finally:
            flow.disconnect(ctx); await provider.aclose(); save()
asyncio.run(main())
