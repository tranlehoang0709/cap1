"""Isolated fixture-only acceptance through the actual native dispatcher and Backend."""
import asyncio,json,os,sys,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from pydantic import SecretStr
from types import SimpleNamespace
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.models.backend import DeviceProof,Authorization
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall
from app.core.llm_config import LLMSettings
from app.services.device_auth import AuthorizedSession
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls,handle_local_voice_transcript
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_registry import native_tool_definitions
from app.personal_assistant.tool_boundary import TrustedToolContext
OUT=Path(__file__).parent
ALLOWED={'schedule.query','event.create','event.update','event.delete'}
def audio():return AudioContext(deadline=time.monotonic()+35)

async def main():
 report={'kind':'PASS_INTEGRATION_ONLY; injected native arguments are not Native E2E','cases':[],'fixture_ids':[]}
 creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
 b=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
 async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as client:
  session=AuthorizedSession(client,DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'))
  session.key=ConversationKey('9',b['session'],'6')
  session.delegation_token=await session.calendar_delegation('schedule.query',audio())
  backend=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
  context=TrustedToolContext('9',b['session'],b['websocket_session'],device_id='6',delegation_token=session.delegation_token,dialogue_ready=True)
  flow=CalendarVoiceWorkflow();tools=native_tool_definitions(ALLOWED,proposals=True,controls=True)
  async def native(text,name,args):
   request=LLMRequest(session.key,uuid.uuid4().hex,text,'System',(),LLMSettings(),tools=tools,tool_choice='required')
   started=time.monotonic()
   result=await handle_native_tool_calls(request,(NativeToolCall(uuid.uuid4().hex,name,json.dumps(args,ensure_ascii=False)),),audio(),session=session,schedule=backend,calendar_workflow=flow,voice_session_id=b['websocket_session'],allowed_tools=ALLOWED,proposals=True,controls=True)
   report['cases'].append({'input':text,'tool':name,'arguments':args,'result':result,'ms':round((time.monotonic()-started)*1000,2)})
   return result
  async def read(event_id):
   assert event_id not in ('89','90','91','92')
   r=await backend.execute('event.query',SimpleNamespace(event_id=event_id),context,operation_id="op1",request_context=audio())
   assert r.status=='SUCCESS',r.status
   return r.data
  async def confirm():
   ac=audio();reply=await flow.handle('Xác nhận',context,backend,ac)
   data=getattr(ac,'business_result',None)
   report['cases'].append({'confirmation':'automated isolated fixture only','reply':reply,'status':data.get('status') if data else None,'backend':data.get('backend') if data else None})
   assert data and data['status']=='SUCCESS',reply
   return data['backend']
  async def make(name,repeat=False):
   text=f'Tạo lịch {name} ngày 20/12/2026 từ 03:00 đến 04:00'+(' hằng ngày đến ngày 26/12/2026' if repeat else '')
   await native(text,'event_create_proposal',{'title':name})
   draft=flow._drafts[flow._key(context)]
   assert draft['state']=='WAITING_CONFIRMATION',draft['state']
   data=await confirm();event_id=str(data['id']);report['fixture_ids'].append(event_id)
   return event_id
  suffix='2aaaeb';name='FixtureNhuan'+suffix  # Existing fixture 93, never user records.
  previous=OUT/'integration-result.json'
  if False and previous.exists():
   old=json.loads(previous.read_text(encoding='utf-8'))
   first=next((c for c in old.get('cases',[]) if c.get('tool')=='event_create_proposal'),None)
   if first:name=first['arguments']['title'];suffix=name.removeprefix('FixtureNhuan')
   elif old.get('raw_fixture_lookup',{}).get('data',{}).get('target'):
    name=old['raw_fixture_lookup']['data']['target']['title'];suffix=name.removeprefix('FixtureNhuan')
  try:
   existing=await backend.execute('event.query',SimpleNamespace(from_iso='2026-12-19T00:00:00+07:00',to_iso='2026-12-28T00:00:00+07:00'),context,operation_id="op1",request_context=audio())
   report['initial_lookup']={'status':existing.status,'titles':[r.get('title') for r in (existing.data or {}).get('items',[])]}
   if existing.status!='SUCCESS':
    import httpx
    token=await session.calendar_delegation('event.query',audio())
    async with httpx.AsyncClient(trust_env=False) as raw:
     response=await raw.get('http://127.0.0.1:43000/internal/tool-execution/event-query',params={'session_id':context.session_id,'device_id':'6','scope':'event.query','event_id':'93'},headers={'Authorization':'Bearer '+token,'X-AI-Tool-Service':'b'*43})
     report['raw_fixture_lookup']={'http':response.status_code,'data':response.json()}
     response=await raw.get('http://127.0.0.1:43000/internal/tool-execution/event-query',params={'session_id':context.session_id,'device_id':'6','scope':'event.query','from':'2026-12-19T00:00:00+07:00','to':'2026-12-28T00:00:00+07:00'},headers={'Authorization':'Bearer '+token,'X-AI-Tool-Service':'b'*43})
     report['raw_range_lookup']={'http':response.status_code,'data':response.json()}
    raise AssertionError('Fixture lookup unavailable; no further mutation')
   found=(await read('93')).get('target')
   if found:
    event_id=str(found['id']);report['fixture_ids'].append(event_id);report['cases'].append({'resumed_fixture':event_id,'title':name})
   else:event_id=await make(name)
   if not found.get('deleted_at'):
    before=await read(event_id)
    initial=before.get('target') or before['items'][0]
    if flow._event_time(initial,'starts_at').hour!=5:
     await native(f'Sửa lịch {name} ngày 20/12/2026 thành 05:00 đến 06:00','event_update_proposal',{'target_selector':{'title':name,'date_text':'ngày 20/12/2026'},'changes':{'start_text':'05:00','end_text':'06:00'}})
     assert (await read(event_id))==before,'proposal mutated data'
     await confirm()
    after=await read(event_id);report['cases'].append({'readback_update':after})
    target=after.get('target') or after['items'][0];assert flow._event_time(target,'starts_at').hour==5,target
    await native(f'Chuyển lịch {name} ngày 20/12/2026 sang ngày 21/12/2026','event_update_proposal',{'target_selector':{'title':name,'date_text':'ngày 20/12/2026'},'changes':{'date_text':'ngày 21/12/2026'}})
    await confirm();after=await read(event_id);report['cases'].append({'readback_date':after})
    renamed='FixtureMoi'+suffix
    await native(f'Đổi tên lịch {name} thành {renamed}','event_update_proposal',{'target_selector':{'title':name},'changes':{'title':renamed}})
    await confirm();after=await read(event_id);assert (after.get('target') or after['items'][0])['title']==renamed
    await native(f'Xóa lịch {renamed}','event_delete_proposal',{'target_selector':{'title':renamed}})
    reply=await flow.handle('Từ chối',context,backend,audio());assert (await read(event_id))==after
    report['cases'].append({'declined_delete':reply,'unchanged':True})
    await native(f'Xóa lịch {renamed}','event_delete_proposal',{'target_selector':{'title':renamed}});await confirm()
    deleted=await read(event_id);assert deleted['target']['deleted_at'];report['cases'].append({'readback_delete':deleted})
   series='FixtureChuoi'+suffix;series_id='94';report['fixture_ids'].append(series_id)
   series_row=(await read(series_id))['target']
   assert series_row['title'] in (series,series+'Moi')
   if not series_row['title'].endswith('Moi'):
    await native(f'Sửa một buổi lịch {series} ngày 22/12/2026 thành 05:00 đến 06:00','event_update_proposal',{'target_selector':{'title':series,'date_text':'ngày 22/12/2026'},'changes':{'start_text':'05:00','end_text':'06:00','scope_text':'một buổi'}})
    await confirm();report['cases'].append({'readback_occurrence_update':await read(series_id)})
    await native(f'Đổi tên toàn bộ chuỗi lịch {series} thành {series}Moi','event_update_proposal',{'target_selector':{'title':series},'changes':{'title':series+'Moi','scope_text':'toàn bộ chuỗi'}})
    if flow._drafts[flow._key(context)]['state']=='COLLECTING_EXCEPTION_POLICY':
     report['cases'].append({'exception_policy':await flow.handle('Giữ nguyên các buổi đã chỉnh riêng',context,backend,audio())})
    await confirm();series+='Moi'
   else:series=series_row['title']
   await native(f'Xóa một buổi lịch {series} ngày 22/12/2026','event_delete_proposal',{'target_selector':{'title':series,'date_text':'ngày 22/12/2026'},'occurrence_scope':'single','scope_text':'một buổi'})
   await confirm();report['cases'].append({'readback_occurrence_delete':await read(series_id)})
   await native(f'Xóa toàn bộ chuỗi lịch {series}','event_delete_proposal',{'target_selector':{'title':series},'occurrence_scope':'series','scope_text':'toàn bộ chuỗi'})
   await confirm();report['cases'].append({'readback_series_delete':await read(series_id)})
   report['status']='PASS_INTEGRATION'
  except Exception as error:
   report['status']='FAIL';report['error']=type(error).__name__+': '+str(error)
  report['http_trace']=backend.http_trace
 (OUT/'integration-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
 print(json.dumps({'status':report['status'],'fixtures':report['fixture_ids'],'cases':len(report['cases']),'error':report.get('error')},ensure_ascii=False))
 if report['status']!='PASS_INTEGRATION':raise SystemExit(1)
asyncio.run(main())
