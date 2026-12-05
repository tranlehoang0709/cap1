import asyncio,json,runpy,time
from pathlib import Path
ns=runpy.run_path('.codex/prompt31k6-evidence/probe.py',run_name='audit_library')
import importlib.util,sys
spec=importlib.util.spec_from_file_location('baseline_31l8', '.codex/prompt31l8-before/AI_SERVER/app/personal_assistant/dialogue.py')
module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
ns['DialogueManager']=module.DialogueManager
async def main():
 adapter=ns['Recorded'](ns['LocalLLMSettings']())
 try:
  await adapter.discover_model()
  cases=[('changed','Trước đây tôi thức dậy lúc 6 giờ sáng, bây giờ tôi thường thức dậy lúc 7 giờ sáng.'),('temporary','Hôm nay tôi chỉ tạm thời thức dậy lúc 7 giờ sáng.'),('future','Tháng sau tôi dự định chuyển đến sống ở Huế.')]
  out=Path('.codex/prompt31l8-evidence/budgets-baseline.jsonl')
  for label,text in cases:
   for phase,budget in (('warmup',12),('measure',5),('measure',8),('measure',12)):
    context=ns['AudioContext'](deadline=time.monotonic()+budget)
    analyzer=ns['AnalysisProbe'](adapter)
    start=time.monotonic()
    try:
     turn=await ns['DialogueManager'](analyzer,None).resolve_recovery(text,{'domain':'memory','state':'IDLE'},ns['ConversationKey']('diagnostic','31l8','device'),context)
     data=dict(turn=turn.model_dump(mode='json') if turn else None,analysis=turn.independent_analysis.model_dump(mode='json') if turn and turn.independent_analysis else None)
    except Exception as e:data={'error':type(e).__name__,'code':str(getattr(e,'code',''))}
    row=dict(case=label,phase=phase,budget=budget,input=text,elapsed_ms=round((time.monotonic()-start)*1000,1),**data,request=getattr(analyzer,'request',None),provider=getattr(adapter,'meta',None))
    with out.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
    print(label,budget,row['elapsed_ms'],data.get('error') or (data.get('turn') or {}).get('kind'),flush=True)
 finally:await adapter.aclose()
asyncio.run(main())
