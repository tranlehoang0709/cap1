import asyncio,json,sys,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.models.llm import ConversationKey,LLMRequest,ProviderToolCall,ProviderDone
from app.services.audio_context import AudioContext
from app.services.live_local import local_voice_prompt
from app.personal_assistant.tool_registry import native_tool_definitions,native_tool_analysis
OUT=Path(__file__).parent
def audio(): return AudioContext(deadline=time.monotonic()+90)
async def main():
 settings=LocalLLMSettings();provider=LlamaServerAdapter(settings)
 allowed={'memory.query','memory.create','memory.update','memory.delete'}
 tools=native_tool_definitions(allowed,proposals=True,controls=True)
 names={t['function']['name'] for t in tools}
 expected_catalog={'memory_query','memory_create_proposal','memory_update_proposal','memory_delete_proposal','conversation_reply','clarification_request','unsupported_request'}
 report={'method':'31L.10D LlamaServerAdapter + native tool catalog + tool_choice=required; selection only; no dispatch or mutation','catalog':sorted(names),'cases':[]}
 prompt=local_voice_prompt(settings.system_prompt,'',native_tools=True)
 key=ConversationKey('9',uuid.uuid4().hex,'6')
 samples=[('CREATE','Hãy ghi nhớ rằng tôi thích uống trà ô long.','memory_create_proposal'),('SELECT','Tôi đã nói mình thích uống loại trà nào?','memory_query')]
 try:
  assert expected_catalog<=names,{'missing':sorted(expected_catalog-names)}
  for label,text,expected in samples:
   request=LLMRequest(key,uuid.uuid4().hex,text,prompt,(),LLMSettings(model="gemma-runtime",max_output_tokens=settings.voice_chat_max_output_tokens,max_output_chars=settings.voice_chat_max_output_chars,voice_chat_streaming=True),tools=tools,tool_choice='required')
   calls=[];finish=None
   async for event in provider.stream(request,audio()):
    if isinstance(event,ProviderToolCall):calls.append(event.call)
    if isinstance(event,ProviderDone):finish=event.reason
   if len(calls)!=1: raise AssertionError({'case':label,'call_count':len(calls),'finish_reason':finish})
   mapped=native_tool_analysis(calls[0],request,allowed,proposals=True,controls=True)
   op=mapped.operations[0]
   row={'case':label,'selected_tool':calls[0].name,'expected_tool':expected,'mapping_feature':op.feature,'mapping_action':op.action,'validation':'PASS' if not op.missing_fields else 'CLARIFICATION_REQUIRED','missing_fields':op.missing_fields,'arguments':json.loads(calls[0].arguments)}
   report['cases'].append(row)
   if calls[0].name!=expected: raise AssertionError({'case':label,'selected':calls[0].name,'expected':expected})
  report['status']='PASS_GEMMA_NATIVE_SELECTION_AND_BRIDGE'
 except Exception as e: report.update(status='FAIL',error=type(e).__name__+': '+str(e))
 finally:
  (OUT/'gemma-create-select.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
  await provider.aclose()
 print(json.dumps({**report,'cases':[ {k:v for k,v in x.items() if k!='arguments'} for x in report['cases']]},ensure_ascii=False,indent=2))
asyncio.run(main())



