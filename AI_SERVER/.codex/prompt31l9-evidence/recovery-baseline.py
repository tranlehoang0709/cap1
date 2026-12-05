import asyncio,json,time,runpy,importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('comparison',Path(__file__).with_name('compare.py'))
comparison=importlib.util.module_from_spec(spec);spec.loader.exec_module(comparison)
ns=runpy.run_path('.codex/prompt31k6-evidence/probe.py',run_name='audit_library')
async def main():
 a=ns['Recorded'](ns['LocalLLMSettings']())
 try:
  await a.discover_model()
  for case,text,expected in comparison.CASES:
   analyzer=ns['AnalysisProbe'](a);ctx=ns['AudioContext'](deadline=time.monotonic()+12)
   start=time.monotonic();row=dict(method='recovery',case=case,input=text,expected=expected,deadline=12)
   snapshot=dict(domain='dialogue',state='IDLE',timezone='Asia/Ho_Chi_Minh')
   if case=='context':snapshot['verified_reference']={'domain':'calendar','title':'học tiếng Anh','day':'ngày mai','start':'07:00','end':'08:00'}
   try:
    turn=await ns['DialogueManager'](analyzer,None).resolve_recovery(text,snapshot,
        ns['ConversationKey']('diagnostic','31l9','device'),ctx)
    row.update(turn=turn.model_dump(mode='json') if turn else None,
      analysis=turn.independent_analysis.model_dump(mode='json') if turn and turn.independent_analysis else None)
   except Exception as e:row['error']=type(e).__name__
   row.update(elapsed_ms=round((time.monotonic()-start)*1000,1),provider=getattr(a,'meta',{}))
   with Path('.codex/prompt31l9-evidence/recovery-baseline.jsonl').open('a',encoding='utf-8') as f:
    f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
   print(case,row['elapsed_ms'],row.get('error') or (row.get('turn') or {}).get('kind'),flush=True)
 finally:await a.aclose()
asyncio.run(main())
