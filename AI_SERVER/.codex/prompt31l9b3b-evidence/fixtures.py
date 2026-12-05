"""Authorized synthetic fixture setup via isolated owner APIs; never device writes."""
import asyncio,json
from pathlib import Path
import httpx
OUT=Path(__file__).parent
EVENT='Thể dục 31J1';PLAN='Ôn tập tiếng Anh'
async def main():
 calls=[]
 async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False,timeout=20) as http:
  login=await http.post('/auth/login',json={'email':'owner@example.invalid','password':'Only-Isolated-31i2!'});login.raise_for_status()
  http.headers['Authorization']='Bearer '+login.json()['access_token']
  async def api(method,path,**kwargs):
   r=await http.request(method,path,**kwargs);calls.append({'method':method,'path':path,'http':r.status_code})
   if not r.is_success:raise RuntimeError((method,path,r.status_code,r.text[:180]))
   return r.json()
  events=await api('GET','/user/calendar/events',params={'from':'2026-12-07T00:00:00+07:00','to':'2026-12-14T00:00:00+07:00'})
  items=events.get('items',[]) if isinstance(events,dict) else events
  existing=[r for r in items if r.get('title')==EVENT and r.get('recurrence_rule')]
  if existing:
   event_id=str(existing[0].get('event_id') or existing[0]['id'])
   event=await api('GET','/user/calendar/events/'+event_id)
  else:
   event=await api('POST','/user/calendar/events',json={'title':EVENT,'description':'Synthetic fixture31L.9B.3B; read-only Xiaozhi smoke',
      'starts_at':'2026-12-07T06:00:00+07:00','ends_at':'2026-12-07T07:00:00+07:00','timezone':'Asia/Ho_Chi_Minh',
      'recurrence_rule':'FREQ=DAILY;COUNT=7'})
   event=await api('GET','/user/calendar/events/'+str(event['id']))
  plans=await api('GET','/user/plans',params={'limit':100})
  found=[p for p in plans.get('items',[]) if p.get('title')==PLAN]
  if found:plan=await api('GET','/user/plans/'+str(found[0]['id']))
  else:
   plan=await api('POST','/user/plans',json={'title':PLAN,'description':'Synthetic fixture31L.9B.3B',
       'goal':'Ôn tập từ vựng, ngữ pháp và luyện đọc','total_sessions':3,'start_date':'2026-12-07','end_date':'2026-12-09','confirmed':True,
       'sessions':[{'title':title,'session_number':i,'due_at':f'2026-12-{6+i:02d}T20:00:00+07:00'} for i,title in enumerate(['Ôn từ vựng','Ôn ngữ pháp','Luyện đọc'],1)]})
   plan=await api('GET','/user/plans/'+str(plan['id']))
  expanded=await api('GET','/user/calendar/events',params={'from':'2026-12-07T00:00:00+07:00','to':'2026-12-14T00:00:00+07:00'})
  result={'owner':'9','device':'6','event':event,'calendar_readback':expanded,'plan':plan,'api_calls':calls}
  (OUT/'fixtures.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
  print(json.dumps(result,ensure_ascii=False,indent=2))
asyncio.run(main())

