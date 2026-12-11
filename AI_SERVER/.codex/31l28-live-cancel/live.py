"""Two real Gemma decisions, existing pending workflow, authenticated read-only Backend follow-up."""
import asyncio
import json
import os
import sys
import time
import uuid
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
from app.models.llm import LLMRequest, Message, ProviderDone, ProviderToolCall
from app.services.device_auth import authorize_device
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript, handle_native_tool_calls, local_voice_prompt
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.tool_registry import native_tool_definitions, native_pending_context

OUT = Path(__file__).parent
def ac(): return AudioContext(deadline=time.monotonic() + 90)

async def main():
    report = {'level': 'REAL_GEMMA_WORKFLOW_AUTHENTICATED_BACKEND; NOT PHYSICAL DEVICE E2E',
              'saved_data_mutation': False, 'turns': []}
    def save(): (OUT / 'live.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    metadata = json.loads((OUT.parent / '31l24c2-planning-v9/current-proof-metadata.json').read_text())
    proof = json.loads(Path(metadata['private_file']).read_text())
    settings = BackendSettings()
    assert settings.url.rstrip('/') == 'http://127.0.0.1:3000'
    async with settings.create_client() as client:
        session = await authorize_device(client, DeviceProof(deviceUid=proof['deviceUid'],
            credential=proof['credential']), ac(), expected_device_id='3')
        assert session.key.user_id == '2'
        pid, mid = GatewayRoutingSettings().target_for(proof['deviceUid'])
        config = await session.resolve(ac(), provider_id=pid, model_id=mid)
        report['auth'] = {'owner': session.key.user_id, 'device': session.key.device_id,
                          'session': session.key.session_id, 'credential_changed': False}
        model_settings = LocalLLMSettings()
        provider = LlamaServerAdapter(model_settings)
        adapter = BackendScheduleAdapter(settings.url, os.environ['AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN'],
            timeout_seconds=settings.timeout_seconds, delegation_provider=session.calendar_delegation,
            device_service_token=settings.device_token.get_secret_value())
        reads = []
        original_read = client.device_personal_memory
        async def read(request, context):
            assert request.write is None and request.habitMetadata is None
            result = await original_read(request, context)
            reads.append({'saved': result.saved, 'items': result.items})
            return result
        client.device_personal_memory = read
        flow = CalendarVoiceWorkflow()
        ctx = TrustedToolContext(session.key.user_id, session.key.session_id, 'cancel-live',
            device_id=session.key.device_id, delegation_token=session.delegation_token,
            dialogue_ready=True, device_uid=proof['deviceUid'], device_credential=proof['credential'])
        # Prepare only. No user agreement, execute/commit call, event INSERT or SQL write.
        proposal = await flow.handle('Tạo lịch đọc báo ngày mai từ 10:00 đến 10:30',
                                     ctx, adapter, ac())
        snapshot = flow.stop_snapshot(ctx, 'calendar')
        report['proposal'] = {'response': proposal, 'snapshot': snapshot}
        save()
        assert snapshot and snapshot['state'] == 'WAITING_CONFIRMATION', report['proposal']
        caps = frozenset(t for t in ('schedule.query','memory.query','task.query','task.unfinished_query',
            'reminder.query','plan.query','report.generate','memory.create','memory.update','memory.delete',
            'event.create','event.update','event.delete','task.create','task.update','reminder.update',
            'plan.create','plan.update','plan.cancel') if adapter.supports(t))
        cfg = LLMSettings(_env_file=None, model='ggml-org/gemma-4-e4b-it-GGUF:Q4_0',
            max_output_tokens=model_settings.voice_chat_max_output_tokens,
            max_output_chars=model_settings.voice_chat_max_output_chars, voice_chat_streaming=True)
        prompt = local_voice_prompt(config.profile.systemPrompt or model_settings.system_prompt,
                                    config.userDisplayName, native_tools=True)
        history = []
        try:
            for i, text in enumerate(('Tôi đổi ý rồi, đừng lưu bản nháp này nữa.',
                                      'Bạn nhớ những thông tin gì về tôi?')):
                context = ac()
                direct = await handle_local_voice_transcript(session, text, context, adapter, flow,
                    'cancel-live', native_mode=True, native_required=True, history=tuple(history))
                assert direct is None, direct
                snap = context.native_pending_snapshot
                if i == 1: assert snap is None
                tools = native_tool_definitions(caps, proposals=True, controls=True, pending=snap)
                request = LLMRequest(session.key, uuid.uuid4().hex, text, prompt, tuple(history), cfg,
                    tools=tools, tool_choice='required', pending_context=json.dumps(native_pending_context(snap),
                        ensure_ascii=False) if snap else None)
                calls = []; done = None; start = time.monotonic()
                async for event in provider.stream(request, context):
                    if isinstance(event, ProviderToolCall): calls.append(event.call)
                    elif isinstance(event, ProviderDone): done = event
                row = {'transcript': text, 'tool_catalog': [t['function']['name'] for t in tools],
                       'calls': [{'name': c.name, 'arguments': json.loads(c.arguments)} for c in calls],
                       'model_ms': (time.monotonic()-start)*1000,
                       'usage': str(done.usage) if done else None, 'pending_before': bool(snap)}
                report['turns'].append(row); save()
                assert len(calls) == 1 and calls[0].name == ('pending_response' if i == 0 else 'memory_query')
                row['result'] = await handle_native_tool_calls(request, tuple(calls), context,
                    session=session, schedule=adapter, calendar_workflow=flow, voice_session_id='cancel-live',
                    allowed_tools=caps, proposals=True, controls=True, history=tuple(history))
                row['total_ms'] = (time.monotonic()-start)*1000
                row['pending_after'] = flow.stop_snapshot(ctx, 'calendar')
                save()
                assert not row['pending_after'] and all(not r.get('mutated') for r in row['result'])
                assert row['result'][0]['status'] != 'validation_error'
                history.extend((Message('user', text), Message('assistant', row['result'][0]['reply'])))
            report['memory_backend_readback'] = reads
            assert reads
            flow.disconnect(ctx)
            assert flow.stop_snapshot(ctx, 'calendar') is None
            report['status'] = 'PASS_GEMMA_CANCEL_AND_MEMORY_BACKEND_READ_NOT_DEVICE_E2E'
            save()
            print(json.dumps({'status': report['status'], 'memory_reads': len(reads),
                              'latency_ms': [round(r['total_ms'],1) for r in report['turns']]}))
        finally:
            await provider.aclose()
            save()

asyncio.run(main())
