"""Replay actual native read calls through existing PA-23 dispatch, no writes."""
import asyncio,json,os,time
from pathlib import Path
exec(Path('.codex/prompt31l8a-evidence/integration-shared.py').read_text(encoding='utf-8').split('\nasync def main():')[0])
from app.personal_assistant.schema import Analysis,Interpretation,Operation,Entities,Temporal
from app.personal_assistant.understanding import guard
from datetime import datetime
from zoneinfo import ZoneInfo
from types import SimpleNamespace

async def main():
 root=Path('.codex/prompt31l9-evidence')
 record=next(json.loads(l) for l in (root/'native-followup.jsonl').read_text(encoding='utf-8').splitlines()
             if json.loads(l)['case']=='multi')
 calls=record['response']['choices'][0]['message']['tool_calls']
 assert len(calls)==2
 text=record['input'];operations=[]
 for index,call in enumerate(calls,1):
  args=json.loads(call['function']['arguments']);name=call['function']['name']
  assert name in ('schedule_query','task_unfinished_query')
  if name=='schedule_query':
   assert set(args)=={'query'}
   operations.append(Operation(id=f'op{index}',intent=text,source_text=text,feature='PA-08',action='query',
       entities=Entities(start=Temporal(raw='ngày mai'))))
  else:
   assert args=={}
   operations.append(Operation(id=f'op{index}',intent=text,source_text=text,feature='PA-15',action='query'))
 analysis=guard(Interpretation(scope='pa',operations=operations),text,datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')),
      'Asia/Ho_Chi_Minh',record['response']['model'])
 class RecordedAnalysis:
  calls=0
  def __init__(self):
   async def model():return record['response']['model']
   self.adapter=SimpleNamespace(discover_model=model)
  async def analyze(self,*args,**kwargs):
   self.calls+=1;assert self.calls==1
   return analysis
  async def structured(self,*args,**kwargs):
   self.calls+=1;assert self.calls==1
   return json.dumps({'kind':'query','operations':[{'feature':op.feature,'action':op.action,
       'entities':op.entities.model_dump(exclude_none=True)} for op in operations]},ensure_ascii=False)
 analyzer=RecordedAnalysis()
 async with httpx.AsyncClient(base_url=BASE,trust_env=False,timeout=15) as http:
  voice=await login(http,'owner','9','4');start=time.monotonic()
  answer=await handle_local_voice_transcript(voice,text,AudioContext(deadline=time.monotonic()+15),
       voice.adapter,voice.flow,voice.key.session_id,understanding=analyzer)
  trace=voice.adapter.http_trace
  assert analyzer.calls==1
  assert ('schedule.query',200) in trace and ('task.unfinished_query',200) in trace,trace
  assert all('query' in name for name,status in trace)
  result=dict(status='PASS_RECORDED_NATIVE_READ_CALLS_EXISTING_PA23_REAL_BACKEND',
    input=text,native_tool_names=[call['function']['name'] for call in calls],backend_requests=trace,
    answer=answer,elapsed_ms=(time.monotonic()-start)*1000,mutations=0,
    note='Actual captured Gemma calls replayed through current dispatcher; no fresh inference or write')
  (root/'native-multi-read.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
  print(json.dumps(result,ensure_ascii=False),flush=True)
asyncio.run(main())
