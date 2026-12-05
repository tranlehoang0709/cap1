import asyncio,json,sys,copy
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import httpx
from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls,handle_local_voice_transcript
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_boundary import TrustedToolContext
OUT=Path(__file__).parent
async def main():
 results=[];grants=json.loads((OUT/'grants.json').read_text())
 async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False,timeout=20) as http:
  login=await http.post('/auth/login',json={'email':'owner@example.invalid','password':'Only-Isolated-31i2!'});login.raise_for_status()
  owner_headers={'Authorization':'Bearer '+login.json()['access_token']}
  async def rows():
   r=await http.get('/user/calendar/events',headers=owner_headers,params={'from':'2027-01-11T00:00:00+07:00','to':'2027-01-18T00:00:00+07:00'});r.raise_for_status();return r.json()['items']
  for g in grants[1:]:
   sid=g['sessionId'];session=SimpleNamespace(valid=True,key=ConversationKey('9',sid,'4'),delegation_token=None)
   async def delegation(scope,owner='9',device='4',session_id=None):
    return await http.post('/auth/tool-delegations/device',headers={'Authorization':'Bearer '+'c'*43},json={
      'device_uid':'31i2-owner','credential':'owner'*10,'session_id':session_id or sid,'proof_nonce':uuid4().hex,
      'scope':scope,'expected_owner':owner})
   async def token(scope,context):
    if scope not in {'schedule.query','event.query','event.check_conflict','event.create','reminder.query'}:
     return None
    r=await delegation(scope);r.raise_for_status();d=r.json();return d.get('token') or d.get('access_token') or d.get('delegation_token')
   class RecordingAdapter(BackendScheduleAdapter):
    create_args=None
    async def execute(self,tool,args,context,**kw):
     if tool=='event.create':self.create_args=copy.deepcopy(args)
     return await super().execute(tool,args,context,**kw)
   adapter=RecordingAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=token)
   session.delegation_token=await token('schedule.query',None)
   context=TrustedToolContext('9',sid,sid,device_id='4',dialogue_ready=True)
   flow=CalendarVoiceWorkflow();repeat=bool(g['recurrenceRule'])
   text=f"Tạo lịch {g['title']} ngày 11/01/2027 từ {g['startsAt'][11:16]} đến {g['endsAt'][11:16]}"
   if repeat:text+=' hằng ngày đến ngày 17/01/2027'
   req=LLMRequest(session.key,'test',text,'System',(),LLMSettings())
   utterances=[]
   async def say(text):
    context_audio=AudioContext(deadline=None)
    reply=await handle_local_voice_transcript(session,text,context_audio,adapter,flow,sid,native_mode=True)
    utterances.append({'input':text,'reply':reply,'general_chat_admitted':context_audio.general_chat_admission is not None})
    return reply
   async def propose():
    reply=await say(text)
    assert reply and not utterances[-1]['general_chat_admitted']
    return reply
   first=await propose();assert not any(r['title']==g['title'] for r in await rows())
   rejected=await say('Từ chối');assert not any(r['title']==g['title'] for r in await rows())
   second=await propose();draft=next(iter(flow._drafts.values()));payload=flow._create_payload(draft)|{'operation':'create'}
   print('PROPOSAL',second,'DRAFT',draft,flush=True)
   tampered={**payload,'title':'Unapproved revision'}
   wrong_revision=await adapter.confirm_confirmation(draft['pending_id'],tampered,context,AudioContext(deadline=None))
   assert not wrong_revision or not wrong_revision.get('confirmation_proof')
   # A failed revision confirmation may retire the pending. Start a fresh approved proposal.
   flow.retire_pending(context);await propose()
   draft=next(iter(flow._drafts.values()));payload=flow._create_payload(draft)|{'operation':'create'}
   reply=await say('Xác nhận')
   saved=[r for r in await rows() if r['title']==g['title']]
   assert len(saved)==(7 if repeat else 1),(reply,saved,adapter.http_trace)
   assert len({r['id'] for r in saved})==1
   event_id=saved[0]['id']
   receipt=await adapter.execution_receipt('event.create',payload,context,AudioContext(deadline=None))
   duplicate=await adapter.execute('event.create',adapter.create_args,context,operation_id='op1',request_context=AudioContext(deadline=None))
   (OUT/'replay-checkpoint.json').write_text(json.dumps({'event_id':event_id,'args':adapter.create_args,'payload':payload,'grant':g,'reply':reply,'receipt':receipt,'status':duplicate.status,'error':adapter.last_error},ensure_ascii=False,default=str),encoding='utf-8')
   assert duplicate.status=='SUCCESS' and str(duplicate.data['id'])==str(event_id),(duplicate.status,adapter.last_error)
   status_reply=await say('Kiểm tra kết quả')
   assert 'đã xác minh' in status_reply,status_reply
   await say('Không')
   duplicate_reply=await say('Xác nhận')
   assert len([r for r in await rows() if r['title']==g['title']])==len(saved)
   query_reply=await say(f"Ngày 11/01/2027 tôi có lịch {g['title']} khi nào?")
   if utterances[-1]['general_chat_admitted']:
    query_reply=await handle_local_voice_transcript(session,f"Ngày 11/01/2027 tôi có lịch {g['title']} khi nào?",AudioContext(deadline=None),adapter,flow,sid)
   assert g['title'] in query_reply,query_reply
   chat=await say('Tại sao nên ngủ sớm?');assert chat is None and utterances[-1]['general_chat_admitted']
   mismatch=await delegation('event.create',owner='10');assert mismatch.status_code in (401,403)
   # Same real device token cannot read a different device/session binding.
   tok=await token('event.query',None)
   cross=await http.get('/internal/tool-execution/event-query',headers={'Authorization':'Bearer '+tok,'X-AI-Tool-Service':'b'*43},params={'session_id':sid,'device_id':'5','event_id':event_id,'scope':'event.query'})
   assert cross.status_code in (401,403)
   results.append({'title':g['title'],'repeat':repeat,'first_proposal':first,'second_proposal':second,
    'rejection':rejected,'confirmed_reply':reply,'duplicate_reply':duplicate_reply,'event_id':event_id,
    'occurrences':saved,'receipt':receipt,'wrong_revision_rejected':True,'owner_mismatch_http':mismatch.status_code,
    'cross_device_read_http':cross.status_code,'duplicate_execution':{'status':duplicate.status,'data':duplicate.data},'http_trace':adapter.http_trace,'status_reply':status_reply,'query_reply':query_reply,'utterances':utterances})
   (OUT/'integration.json').write_text(json.dumps(results,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
   print(json.dumps({'event_id':event_id,'occurrences':len(saved),'reply':reply,'receipt':receipt,'owner_mismatch_http':mismatch.status_code,'cross_device_read_http':cross.status_code},ensure_ascii=False),flush=True)
asyncio.run(main())


