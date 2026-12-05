import asyncio,difflib,importlib.util,json,time
from pathlib import Path
from app.core.llm_config import LLMSettings
from app.models.llm import ProviderDelta,ProviderDone,TextChunk
from app.models.audio import TranscriptionResult
from app.services.llm import LLMRunner,SentenceOutput
from tests.test_llm import make_turn,make_conversation
from tests.test_native_tools_31l9a import TOOLS
OUT=Path('.codex/prompt31l9b1-evidence')
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
old=module('before_31l9b1_final','.codex/prompt31l9b1-before/app/services/llm.py')
probe=module('existing_mixed_probe','.codex/prompt31l9b-evidence/stream-safety.py')
async def main():
 safety=dict(before=await probe.probe(old.LLMRunner),after=await probe.probe(LLMRunner))
 assert safety['before']['tts_safe_chunks'] and not safety['after']['tts_safe_chunks']
 assert safety['after']['tool_executions']==0 and safety['after']['error']=='invalid_stream'
 (OUT/'mixed-probe.json').write_text(json.dumps(safety,ensure_ascii=False,indent=2),encoding='utf-8')
 timings=[]
 for native in (False,True):
  for name,runner in [('before',old.LLMRunner),('after',LLMRunner)]:
   class Adapter:
    async def stream(self,request,context):
     await asyncio.sleep(.02);yield ProviderDelta('Xin chào. ')
     await asyncio.sleep(.03);yield ProviderDelta('Tôi là AIVA. ')
     await asyncio.sleep(.03);yield ProviderDone(True,'completed')
   async def handler(*args):raise AssertionError('No tool call')
   conv=make_conversation();turn=make_turn();start=time.monotonic();first=None
   async for e in runner(LLMSettings()).stream(Adapter(),conv,conv.key,turn,
        TranscriptionResult('hello',True),'System',turn.audio.context,
        tools=TOOLS if native else (),tool_handler=handler if native else None):
    if isinstance(e,TextChunk) and first is None:first=(time.monotonic()-start)*1000
   timings.append(dict(native=native,runner=name,first_chunk_ms=first,total_ms=(time.monotonic()-start)*1000))
   await turn.aclose();conv.release(turn)
 (OUT/'deterministic-latency.json').write_text(json.dumps(timings,indent=2),encoding='utf-8')
asyncio.run(main())
changes=[];diff=[]
for name in ['app/services/llm.py','tests/test_native_stream_safety_31l9b1.py']:
 before=Path('.codex/prompt31l9b1-before')/name
 a=before.read_text(encoding='utf-8-sig').splitlines(True) if before.exists() else []
 b=Path(name).read_text(encoding='utf-8-sig').splitlines(True)
 d=list(difflib.unified_diff(a,b,fromfile='before/'+name,tofile='after/'+name));diff+=d
 changes.append(dict(file=name,added=sum(x.startswith('+') and not x.startswith('+++') for x in d),
   deleted=sum(x.startswith('-') and not x.startswith('---') for x in d),
   hunks=[x.strip() for x in d if x.startswith('@@')]))
(OUT/'prompt31l9b1.diff').write_text(''.join(diff),encoding='utf-8')
real=[]
for line in (OUT/'smoke.jsonl').read_text(encoding='utf-8').splitlines():
 r=json.loads(line);sentence=SentenceOutput(2400,complete_sentences_only=True);available=None;last_event=None
 for packet in r['sse']:
  raw=packet['raw'].removeprefix('data:').strip()
  if raw=='[DONE]':continue
  e=json.loads(raw)
  for c in e.get('choices',[]):
   text=c.get('delta',{}).get('content')
   if text and sentence.push(text) and available is None:available=packet['ms']
   if c.get('finish_reason'):last_event=packet['ms']
 real.append(dict(case=r['case'],runner=r['runner'],passed=r['pass'],first_sentence_available_ms=available,
   first_tts_safe_ms=r['chunks'][0]['ms'] if r['chunks'] else None,total_ms=r['total_ms'],
   finish_ms=last_event,calls=r['calls'],backend=r['backend'],answer=r.get('answer')))
(OUT/'changes.json').write_text(json.dumps(changes,indent=2),encoding='utf-8')
(OUT/'smoke-summary.json').write_text(json.dumps(real,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(changes=changes,smoke=real),ensure_ascii=False,indent=2))
