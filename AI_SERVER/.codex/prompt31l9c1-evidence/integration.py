import asyncio,json,sys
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
from app.personal_assistant.tool_registry import native_tool_definitions

async def main():
 out=Path(__file__).parent;results=[]
 async with httpx.AsyncClient(base_url='http://127.0.0.1:43000',trust_env=False,timeout=20) as http:
  for repeat in (False,True):
   sid='create-test-'+uuid4().hex
   session=SimpleNamespace(valid=True,key=ConversationKey('9',sid,'4'),delegation_token=None)
   async def token(scope,context,owner='9'):
    r=await http.post('/auth/tool-delegations/device',headers={'Authorization':'Bearer '+'c'*43},json={
      'device_uid':'31i2-owner','credential':'owner'*10,'session_id':sid,'proof_nonce':uuid4().hex,
      'scope':scope,'expected_owner':owner})
    if r.status_code>=300:raise RuntimeError('Delegation HTTP '+str(r.status_code))
    d=r.json();return d.get('access_token') or d.get('token') or d.get('delegation_token')
   schedule=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=token)
   flow=CalendarVoiceWorkflow()
   title='kiểm thử CREATE '+uuid4().hex[:6]
   text=f'Tạo lịch {title} ngày 21/12/2026 từ 11:00 đến 12:00'
   if repeat:text+=' hằng ngày đến ngày 27/12/2026'
   request=LLMRequest(session.key,'test',text,'System',(),LLMSettings())
   result=await handle_native_tool_calls(request,(NativeToolCall('call','event_create_proposal',json.dumps({'title':title})),),
     AudioContext(deadline=None),session=session,schedule=schedule,calendar_workflow=flow,voice_session_id=sid,
     allowed_tools={'schedule.query','event.create'},proposals=True)
   drafts=list(flow._drafts.values())
   confirmation=await handle_local_voice_transcript(session,'Xác nhận',AudioContext(deadline=None),schedule,flow,sid)
   mismatch=await http.post('/auth/tool-delegations/device',headers={'Authorization':'Bearer '+'c'*43},json={
      'device_uid':'31i2-owner','credential':'owner'*10,'session_id':sid,'proof_nonce':uuid4().hex,
      'scope':'event.create','expected_owner':'10'})
   results.append({'repeat':repeat,'injected':True,'native_e2e':False,'proposal':result,'drafts':drafts,
      'confirmation_reply':confirmation,'http_trace':schedule.http_trace,'owner_mismatch_http':mismatch.status_code})
 (out/'integration.json').write_text(json.dumps(results,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
 print(json.dumps(results,ensure_ascii=False,default=str))
if __name__=='__main__':asyncio.run(main())
