"""Injected native calls via real dispatcher + authenticated isolated Backend.
This is integration verification, never auto native E2E or Gemma selection PASS.
"""
import asyncio,json,os,sys
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import httpx
from app.models.backend import DevicePersonalMemoryResult
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall
from app.core.llm_config import LLMSettings
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
OUT=Path(__file__).parent
CASES=[('general','Bạn nhớ gì về tôi?',{}),
 ('personal','Bạn biết những thông tin cá nhân nào của tôi?',{'category':'personal_information'}),
 ('preference','Tôi có sở thích gì?',{'category':'preference'}),
 ('habit','Các thói quen của tôi là gì?',{'category':'habit'}),
 ('invalid_category','Đọc thông tin của tôi.',{'category':'unknown'}),
 ('invalid_fields','Đọc thông tin của tôi.',{'query_fields':['owner_id']}),
 ('forged_owner','Đọc thông tin của tôi.',{'owner_id':'10'})]
async def main():
 private_root=Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/business-capture'
 private=private_root/('capture-memory-integration-'+uuid4().hex[:8]);private.mkdir()
 full=[];summary=[];owner9_values=[]
 async with httpx.AsyncClient(trust_env=False,timeout=15) as http:
  for owner,name,device in [('9','owner','4'),('10','other','5')]:
   proof={'deviceUid':'31i2-'+name,'credential':name*10,'expectedOwner':owner}
   first=await http.post('http://127.0.0.1:43000/internal/devices/personal-memory',
           headers={'Authorization':'Bearer '+'c'*43},json=proof)
   first.raise_for_status();before=first.json()
   if owner=='9':owner9_values=[r['value'] for r in before['items'] if r.get('value')]
   assert len(before['items'])==(1 if owner=='9' else 0),'Fixture changed; stop rather than alter data'
   for case,text,args in CASES:
    class Session:
     valid=True;key=ConversationKey(owner,'injected-'+uuid4().hex,device);reads=[]
     delegation_token='fixture-context-only'
     async def personal_memory(self,context,*,write=None,habit_metadata=None):
      assert write is None
      r=await http.post('http://127.0.0.1:43000/internal/devices/personal-memory',
              headers={'Authorization':'Bearer '+'c'*43},json=proof)
      r.raise_for_status();body=r.json();self.reads.append(body)
      return DevicePersonalMemoryResult.model_validate(body)
    session=Session()
    request=LLMRequest(session.key,'injected',text,'System',(),LLMSettings())
    result=await handle_native_tool_calls(request,(NativeToolCall('injected','memory_query',json.dumps(args)),),
        AudioContext(deadline=None),session=session,schedule=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43),
        calendar_workflow=CalendarVoiceWorkflow(schedule_query_only=True),voice_session_id=session.key.session_id,
        allowed_tools={'memory.query'},proposals=False)
    invalid=case.startswith('invalid') or case=='forged_owner'
    assert len(session.reads)==(0 if invalid else 1)
    assert result[0]['status']==('validation_error' if invalid else 'workflow_read')
    assert not result[0]['mutated'] and not result[0].get('terminal') if not invalid else not result[0]['mutated']
    if owner=='9' and case in ('general','habit'):
     assert all(v in result[0]['reply'] for v in owner9_values)
    if owner=='9' and case in ('personal','preference'):
     assert all(v not in result[0]['reply'] for v in owner9_values),'Unrelated habit leaked into another group'
    if owner=='10':assert all(v not in result[0]['reply'] for v in owner9_values)
    row={'owner':owner,'case':case,'injected':True,'native_e2e':False,'result':result,'backend_reads':session.reads}
    full.append(row);summary.append({'owner':owner,'case':case,'status':'PASS_INTEGRATION','backend_read_count':len(session.reads),'workflow_status':result[0]['status']})
   after=await http.post('http://127.0.0.1:43000/internal/devices/personal-memory',headers={'Authorization':'Bearer '+'c'*43},json=proof)
   after.raise_for_status();assert after.json()==before,'Memory changed during read-only integration'
  wrong=await http.post('http://127.0.0.1:43000/internal/devices/personal-memory',headers={'Authorization':'Bearer '+'c'*43},
    json={'deviceUid':'31i2-owner','credential':'owner'*10,'expectedOwner':'10'})
  assert wrong.status_code in (401,403)
  summary.append({'case':'owner_mismatch','status':'PASS_INTEGRATION','http':wrong.status_code})
 (private/'results.json').write_text(json.dumps(full,ensure_ascii=False,indent=2),encoding='utf-8')
 (OUT/'integration-summary.json').write_text(json.dumps({'native_e2e':False,'results':summary,'private_evidence':str(private/'results.json'),'memory_unchanged':True},indent=2),encoding='utf-8')
 print(json.dumps(summary,indent=2))
asyncio.run(main())
