import asyncio,json,sys,hashlib
from pathlib import Path
from datetime import datetime
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import httpx
from pydantic import SecretStr
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.personal_assistant.prompt import foundation_chat_prompt
from app.services.live_local import local_voice_prompt
from app.models.llm import LLMRequest,ConversationKey,ProviderToolCall
from app.personal_assistant.tool_registry import native_tool_analysis
from app.services.audio_context import AudioContext
async def main():
 b=json.loads((ROOT/'docs/native-tool-calling/verified-baselines.json').read_text());record=next(r for r in b['records'] if r['case']=='create_9');wire=record['request'];seen=[]
 packets=record['raw_packets'];print('packet_type',type(packets[0]).__name__)
 async def replay(request):
  seen.append(json.loads(request.content));return httpx.Response(200,text=''.join('data: '+json.dumps(p)+'\n\n' for p in packets)+'data: [DONE]\n\n')
 a=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('replay-only')));a._model_id=wire['model'];a._client=httpx.AsyncClient(transport=httpx.MockTransport(replay))
 req=LLMRequest(ConversationKey('9','offline','6'),'replay',wire['messages'][-1]['content'],local_voice_prompt(foundation_chat_prompt(),'owner',native_tools=True),(),LLMSettings(model=wire['model'],max_output_tokens=wire['max_tokens'],max_output_chars=4000,voice_chat_streaming=True),tools=tuple(wire['tools']),reference_time=datetime.fromisoformat('2026-12-05T03:17:10+07:00'))
 events=[e async for e in a.stream(req,AudioContext(deadline=None))];calls=[e.call for e in events if isinstance(e,ProviderToolCall)]
 result={'replay_not_native_e2e':True,'wire_equal_to_success':seen[0]==wire,'wire_different_keys':[k for k in set(wire)|set(seen[0]) if seen[0].get(k)!=wire.get(k)],'calls':[{'name':c.name,'arguments':c.arguments} for c in calls],'validation':[native_tool_analysis(c,req,{'event.create'},proposals=True).operations[0].action for c in calls]}
 (Path(__file__).parent/'offline-replay.json').write_text(json.dumps(result,indent=2));(Path(__file__).parent/'reconstructed-success-request.json').write_text(json.dumps(seen[0],ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result));await a.aclose()
asyncio.run(main())
