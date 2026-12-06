import asyncio,hashlib,json,os,re,sys,time,uuid,unicodedata
from dataclasses import replace
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from pydantic import SecretStr
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.models.backend import DeviceProof,Authorization
from app.models.llm import ConversationKey
from app.services.device_auth import AuthorizedSession
from app.services.audio_context import AudioContext
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.personal_assistant.tool_boundary import ToolExecutionBoundary,TrustedToolContext
from app.personal_assistant.schema import Analysis,Operation,Entities
from app.personal_assistant.memory_contracts import MemoryQueryArgs
OUT=Path(__file__).parent
def audio(): return AudioContext(deadline=time.monotonic()+120)
def memtype(s): return 'preference.item.'+hashlib.sha256(re.sub(r'\s+',' ',unicodedata.normalize('NFC',s).casefold().strip()).encode()).hexdigest()[:16]
def analysis(action,text,query=None):
 op=Operation(id='op1',intent='synthetic fixture memory '+action,feature='PA-04',action=action,source_text=('Remember fixture '+text) if action=='create' else ('Update fixture '+text) if action=='update' else 'Delete exact fixture',entities=Entities(content=text if action!='delete' else None,target_query=query,category='preference'))
 return Analysis(scope='pa',operations=[op],raw_input=op.source_text,reference_time=datetime.now().astimezone(),timezone='Asia/Bangkok',model='fixture')
async def main():
 report={'method':'31L.10D BackendClient + AuthorizedSession + BackendScheduleAdapter + MemoryWorkflow; synthetic preference fixture only','cases':[]}
 creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig')); saved=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
 proof=DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential']))
 async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as client:
  session=AuthorizedSession(client,proof,Authorization(allowed=True,ownerUserId='9',deviceId='6'));session.key=ConversationKey('9',saved['session'],'6');bound=session.key
  async def writer(ctx,*,write=None,habit_metadata=None):
   if not session.valid or session.key!=bound: raise RuntimeError('session binding changed')
   result=await session.personal_memory(ctx,write=write,habit_metadata=habit_metadata);ctx.check()
   if not session.valid or session.key!=bound: raise RuntimeError('session binding changed after request')
   return result
  backend=BackendScheduleAdapter('http://127.0.0.1:43000',os.getenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN',''),delegation_provider=session.calendar_delegation,device_service_token=os.getenv('AI_SERVER_BACKEND_DEVICE_TOKEN',''))
  context=TrustedToolContext('9',bound.session_id,saved['websocket_session'],dialogue_ready=True,allowed_tools=frozenset({'memory.create','memory.query','memory.update','memory.delete'}),device_id='6',device_uid=proof.deviceUid,device_credential=proof.credential.get_secret_value(),voice_memory_writer=writer)
  service=WorkflowOrchestrator(ToolExecutionBoundary(backend))
  first='AIVA preference fixture '+uuid.uuid4().hex
  second='AIVA preference fixture '+uuid.uuid4().hex
  declined='AIVA declined fixture '+uuid.uuid4().hex
  async def query(value,purpose='management'):
   args=MemoryQueryArgs(query=value,timezone='Asia/Bangkok',limit=8,purpose=purpose,permitted_use_only=(purpose=='personalization'))
   result=await backend.execute('memory.query',args,context,operation_id='op1',request_context=audio())
   assert result.status=='SUCCESS',result.status
   return result.data['items']
  async def consent_run(wf):
   wf=await service.memory_readback(wf.id,context,revision=wf.revision)
   wf=await service.confirm_memory(wf.id,context,revision=wf.revision,accept=True)
   return await service.run_memory(wf.id,context)
  try:
   assert not [x for x in await query(first) if x['content']==first], 'first marker existed; aborted without writing'
   assert not [x for x in await query(second) if x['content']==second], 'second marker existed; aborted without writing'
   wf=await service.sync_memory(analysis('create',first),context,voice_facts={memtype(first):first})
   wf=await consent_run(wf);assert wf.state=='COMPLETED',(wf.state,wf.code)
   first_rows=[x for x in await query(first) if x['content']==first];assert len(first_rows)==1
   first_id=first_rows[0]['id'];assert len([x for x in await query(first,'personalization') if x['id']==first_id])==1
   report['cases'].append({'CREATE_FIRST':'PASS','SELECT':'PASS','PERSONALIZATION':'PASS','receipt':bool(wf.steps[-1].result.receipt)})

   context=replace(context,correlation_id=uuid.uuid4().hex)
   wf=await service.sync_memory(analysis('create',second),context,voice_facts={memtype(second):second})
   wf=await consent_run(wf);assert wf.state=='COMPLETED',(wf.state,wf.code)
   second_rows=[x for x in await query(second) if x['content']==second];assert len(second_rows)==1
   second_id=second_rows[0]['id']
   assert second_id!=first_id and len([x for x in await query(first) if x['content']==first])==1
   assert len([x for x in await query(second,'personalization') if x['id']==second_id])==1
   report['cases'].append({'CREATE_SECOND_INDEPENDENT':'PASS','both_independent':'PASS'})

   context=replace(context,correlation_id=uuid.uuid4().hex)
   wf=await service.sync_memory(analysis('create',first),context,voice_facts={memtype(first):first})
   wf=await consent_run(wf);assert wf.state=='COMPLETED',(wf.state,wf.code)
   first_rows=[x for x in await query(first) if x['content']==first]
   assert len(first_rows)==1 and first_rows[0]['id']==first_id
   report['cases'].append({'DUPLICATE_PREVENTION':'PASS','single_record':True,'stable_id':True})

   context=replace(context,correlation_id=uuid.uuid4().hex)
   wf=await service.sync_memory(analysis('create',declined),context,voice_facts={memtype(declined):declined})
   wf=await service.memory_readback(wf.id,context,revision=wf.revision)
   wf=await service.confirm_memory(wf.id,context,revision=wf.revision,accept=False)
   wf=await service.run_memory(wf.id,context)
   assert wf.state=='CANCELLED' and not [x for x in await query(declined) if x['content']==declined]
   report['cases'].append({'CONSENT_DECLINE':'PASS','no_write':True})

   context=replace(context,correlation_id=uuid.uuid4().hex)
   wf=await service.sync_memory(analysis('delete','',first),context);wf=await service.run(wf.id,context)
   assert any(x.id==first_id for x in wf.memory_operations[0].candidates)
   wf=await service.select_memory(wf.id,context,revision=wf.revision,operation_id='op1',record_ids=[first_id])
   wf=await consent_run(wf);assert wf.state=='COMPLETED',(wf.state,wf.code)
   assert not [x for x in await query(first) if x['id']==first_id]
   remaining=[x for x in await query(second) if x['id']==second_id and x['content']==second]
   assert len(remaining)==1
   assert not [x for x in await query(first,'personalization') if x['id']==first_id]
   assert len([x for x in await query(second,'personalization') if x['id']==second_id])==1
   report['cases'].append({'DELETE_ONE_PREFERENCE':'PASS','deleted_absent':'PASS','other_preference_preserved':'PASS',
       'personalization_excludes_deleted':'PASS','receipt':bool(wf.steps[-1].result.receipt)})

   context=replace(context,correlation_id=uuid.uuid4().hex)
   wf=await service.sync_memory(analysis('delete','',second),context);wf=await service.run(wf.id,context)
   assert any(x.id==second_id for x in wf.memory_operations[0].candidates)
   wf=await service.select_memory(wf.id,context,revision=wf.revision,operation_id='op1',record_ids=[second_id])
   wf=await consent_run(wf);assert wf.state=='COMPLETED',(wf.state,wf.code)
   assert not [x for x in await query(second) if x['id']==second_id]
   report['cases'].append({'FIXTURE_CLEANUP_DELETE':'PASS','readback_absent':True,'receipt':bool(wf.steps[-1].result.receipt)})
   report['status']='PASS_BACKEND_MYSQL_PREFERENCE_INTEGRATION'
  except Exception as e: report.update(status='FAIL',error=type(e).__name__+': '+str(e))
  report['backend_http_trace']=backend.http_trace
  (OUT/'memory-integration.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2,default=str))
asyncio.run(main())
