import asyncio,json,sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import httpx
from app.models.llm import ConversationKey
from app.services.live_local import handle_local_voice_transcript
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
OUT=Path(__file__).parent
async def main():
 results=[]
 async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False) as c:
  for file in ['single-checkpoint.json','replay-checkpoint.json']:
   d=json.loads((OUT/file).read_text(encoding='utf-8'));sid=d['grant']['sessionId']
   async def token(scope,ctx):
    if scope not in {'schedule.query','event.query','event.create'}:return None
    r=await c.post('/auth/tool-delegations/device',headers={'Authorization':'Bearer '+'c'*43},json={'device_uid':'31i2-owner','credential':'owner'*10,'session_id':sid,'proof_nonce':uuid4().hex,'scope':scope,'expected_owner':'9'});r.raise_for_status();v=r.json();return v.get('access_token') or v.get('delegation_token') or v.get('token')
   session=SimpleNamespace(valid=True,key=ConversationKey('9',sid,'4'),delegation_token=await token('schedule.query',None))
   session.calendar_execution={'key':session.key,'status':'SUCCESS','reference':d['payload'],'backend':{'id':d['event_id']}}
   adapter=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=token);flow=CalendarVoiceWorkflow()
   async def say(text):
    context=AudioContext(deadline=None);reply=await handle_local_voice_transcript(session,text,context,adapter,flow,sid,native_mode=True);return {'text':text,'reply':reply,'chat_admitted':context.general_chat_admission is not None}
   status=await say('Kiểm tra kết quả');assert 'đã xác minh' in status['reply']
   query=await say(f"Ngày 11/01/2027 tôi có lịch {d['grant']['title']} khi nào?");assert d['grant']['title'] in query['reply'] and not query['chat_admitted']
   assert flow.recent_query_context(SimpleNamespace(user_id='9',session_id=sid,device_id='4'))
   chat=await say('Tại sao nên ngủ sớm?');assert chat['reply'] is None and chat['chat_admitted']
   ambiguous=await say('Tôi muốn tạo gì đó');assert 'event.create' not in [x[0] for x in adapter.http_trace]
   results.append({'event_id':d['event_id'],'status':status,'query':query,'context_retained_after_query':True,'chat':chat,'ambiguous':ambiguous,'http_trace':adapter.http_trace})
 (OUT/'read-verification.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(results,ensure_ascii=False))
asyncio.run(main())
