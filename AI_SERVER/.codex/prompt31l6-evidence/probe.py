import asyncio,json,runpy,sys,time
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
ns=runpy.run_path('.codex/prompt31k6-evidence/probe.py',run_name='audit_library')
globals().update({k:ns[k] for k in ['Recorded','AnalysisProbe','LocalLLMSettings','AudioContext','ConversationKey','DialogueManager']})
async def main():
 adapter=Recorded(LocalLLMSettings());model=await adapter.discover_model()
 inputs=['Dạo trước thì tôi có thức dạy lúc 6h sáng, nhưng bây giờ tôi thường thức dạy lúc 7h sáng hơn.',
         'Dạo trước thì tôi thức dậy lúc 6h sáng, nhưng bây giờ tôi thường thức dậy lúc 7h sáng.']
 out=Path('.codex/prompt31l6-evidence/probe.jsonl')
 import httpx
 async with httpx.AsyncClient(trust_env=False,timeout=30) as client:
  for text in inputs:
   simple=await ns['diagnostic'](client,adapter,model,{'input':text,'snapshot':{'habit':'thức dậy lúc 06:00'}},'D')
   with out.open('a',encoding='utf-8') as f:f.write(json.dumps(dict(level='D',input=text,**simple),ensure_ascii=False)+'\n')
   analyzer=AnalysisProbe(adapter);context=AudioContext(deadline=time.monotonic()+25)
   start=time.monotonic()
   try:
    turn=await DialogueManager(analyzer,None).resolve_recovery(text,
        dict(domain='memory',state='IDLE',verified_habits=['thức dậy lúc 6 giờ sáng']),
        ConversationKey('diagnostic','memory-natural','device'),context)
    data=turn.model_dump(mode='json') if turn else None
   except Exception as e:data={'error':type(e).__name__}
   with out.open('a',encoding='utf-8') as f:f.write(json.dumps(dict(level='production_recovery',input=text,result=data,elapsed_ms=(time.monotonic()-start)*1000,request=analyzer.request,raw=adapter.meta),ensure_ascii=False,default=str)+'\n')
   print(text[:25],simple.get('raw'),data,flush=True)
 await adapter.aclose()
asyncio.run(main())
