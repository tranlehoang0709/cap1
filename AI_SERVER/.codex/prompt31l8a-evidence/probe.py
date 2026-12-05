import asyncio
import json
from pathlib import Path
import runpy
import time

ns=runpy.run_path('.codex/prompt31k6-evidence/probe.py',run_name='audit_library')
CASES=[
 ('memory','Trước đây tôi thức dậy lúc 6 giờ sáng, bây giờ tôi thường thức dậy lúc 7 giờ sáng.'),
 ('calendar','Buổi họp nhóm ngày mai cần bắt đầu lúc 9 giờ sáng thay vì 7 giờ sáng.'),
 ('task','Tôi đã hoàn thành công việc viết báo cáo rồi.'),
 ('reminder','Nhắc buổi họp nhóm trước 15 phút thay vì 30 phút nhé.'),
 ('planning','Kế hoạch Ôn thi cần kéo dài tới ngày 25 tháng 12 năm 2026.'),
 ('reporting','Tuần này tôi đã hoàn thành những công việc nào?'),
 ('multi','Xem lịch ngày mai và những công việc chưa hoàn thành.'),
 ('temporary','Hôm nay tôi chỉ tạm thời thức dậy lúc 7 giờ sáng.'),
 ('future','Tháng sau tôi dự định chuyển đến sống ở Huế.'),
]

async def main():
 adapter=ns['Recorded'](ns['LocalLLMSettings']())
 try:
  await adapter.discover_model()
  for label,text in CASES:
   analyzer=ns['AnalysisProbe'](adapter)
   context=ns['AudioContext'](deadline=time.monotonic()+12)
   start=time.monotonic()
   try:
    turn=await ns['DialogueManager'](analyzer,None).resolve_recovery(text,
      dict(domain='dialogue',state='IDLE',timezone='Asia/Ho_Chi_Minh'),
      ns['ConversationKey']('diagnostic','31l8a','device'),context)
    result=dict(turn=turn.model_dump(mode='json'),
      analysis=turn.independent_analysis.model_dump(mode='json') if turn.independent_analysis else None)
   except Exception as e:result=dict(error=type(e).__name__,code=str(getattr(e,'code','')))
   row=dict(case=label,input=text,deadline=12,elapsed_ms=round((time.monotonic()-start)*1000,1),
       **result,request=getattr(analyzer,'request',None),provider=getattr(adapter,'meta',None))
   with Path('.codex/prompt31l8a-evidence/gemma.jsonl').open('a',encoding='utf-8') as f:
    f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
   print(label,row['elapsed_ms'],result.get('error') or turn.kind,flush=True)
 finally:await adapter.aclose()

asyncio.run(main())
