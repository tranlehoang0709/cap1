"""Recorded real SSE replay is protocol evidence, not live Native E2E."""
import asyncio
import json
from datetime import datetime
from pathlib import Path

import httpx
from pydantic import SecretStr
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey, LLMRequest, ProviderToolCall, ProviderDone
from app.personal_assistant.prompt import foundation_chat_prompt
from app.personal_assistant.tool_registry import native_tool_analysis
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt


def test_proven_create_wire_and_real_fragments_remain_compatible():
    async def check():
        records = json.loads((Path(__file__).parents[1] / 'docs/native-tool-calling/verified-baselines.json').read_text(encoding='utf-8'))
        record = next(r for r in records['records'] if r['case'] == 'create_9')
        wire = record['request']
        seen = []

        async def respond(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200, text=''.join('data: '+json.dumps(packet)+'\n\n'
                for packet in record['raw_packets'])+'data: [DONE]\n\n')

        adapter = LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('offline-replay')))
        adapter._model_id = wire['model']
        adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        request = LLMRequest(ConversationKey('9','offline','6'), 'replay',
            wire['messages'][-1]['content'],
            local_voice_prompt(foundation_chat_prompt(), 'owner', native_tools=True), (),
            LLMSettings(model=wire['model'], max_output_tokens=wire['max_tokens'],
                        max_output_chars=4000, voice_chat_streaming=True),
            tools=tuple(wire['tools']), reference_time=datetime.fromisoformat('2026-12-05T03:17:10+07:00'))
        try:
            events = [event async for event in adapter.stream(request, AudioContext(deadline=None))]
            assert len(seen) == 1
            actual = seen[0]
            assert {k: v for k, v in actual.items() if k != 'messages'} == {
                k: v for k, v in wire.items() if k != 'messages'
            }
            # 31L.11A.2: dynamic time context is placed in messages[1] so Gemma 4's
            # template keeps system + tools as a static KV-cache prefix while
            # preserving the exact same system prompt and time text.
            assert [m['role'] for m in actual['messages']] == ['system', 'system', 'user']
            assert actual['messages'][0]['content'] + '\n\n' + actual['messages'][1]['content'] == wire['messages'][0]['content']
            assert actual['messages'][2] == wire['messages'][1]
            calls = [event.call for event in events if isinstance(event, ProviderToolCall)]
            assert [{'name':call.name,'arguments':call.arguments} for call in calls] == record['assembled_calls']
            assert isinstance(events[-1], ProviderDone) and events[-1].reason == 'tool_calls'
            operation = native_tool_analysis(calls[0], request, {'event.create'}, proposals=True).operations[0]
            assert operation.action == 'create' and operation.entities.title == 'ôn toán'
        finally:
            await adapter.aclose()
    asyncio.run(check())
