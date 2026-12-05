import os
from pathlib import Path
exec(Path(os.environ['AIVA_31K_DIR']).joinpath('dispatcher.py').read_text(encoding='utf-8-sig').split('async def main():')[0])
from pydantic import SecretStr
from app.models import backend as dto
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.personal_assistant.tool_boundary import ToolExecutionBoundary
from app.services.local_chat import LocalChatSessions
from app.personal_assistant.planning_context import _memory
from datetime import time as clocktime

async def main():
 assert BASE=='http://127.0.0.1:43000'
 async with httpx.AsyncClient(base_url=BASE,timeout=12,trust_env=False) as http:
  voice=await login(http,'owner','9','4')
  headers={'Authorization':'Bearer '+voice.token}
  for row in (await http.get('/user/memories',headers=headers,params={'limit':100})).json()['items']:
   assert row['user_id']=='9'
   assert (await http.delete('/user/memories/'+row['id'],headers=headers)).is_success
  voice._proof=dto.DeviceProof(deviceUid='31i2-owner',credential=SecretStr('owner'*10))
  voice.adapter.device_service_token='c'*43
  async def personal(context,*,write=None,habit_metadata=None):
   await asyncio.sleep(.6)
   body=dict(deviceUid='31i2-owner',credential='owner'*10,expectedOwner='9')
   if write is not None:body['write']=write
   if habit_metadata is not None:body['habitMetadata']=habit_metadata
   r=await http.post('/internal/devices/personal-memory',json=body,headers={'Authorization':'Bearer '+'c'*43})
   assert r.is_success,('memory',r.status_code)
   return dto.DevicePersonalMemoryResult.model_validate(r.json())
  voice.personal_memory=personal
  sessions=LocalChatSessions(max_sessions=10,max_turns=100,max_history_chars=100000,ttl_seconds=3600)
  manager=DialogueManager(object(),WorkflowOrchestrator(ToolExecutionBoundary(voice.adapter)))
  async def say(text):
   answer=await handle_local_voice_transcript(voice,text,AudioContext(deadline=time.monotonic()+12),
       voice.adapter,voice.flow,voice.key.session_id,manager,sessions)
   print(json.dumps(dict(text=text,response=answer),ensure_ascii=False),flush=True)
   pending=await sessions.pending(voice.key.user_id,voice.key.session_id,device_id=voice.key.device_id)
   if pending and pending.workflow_id and not pending.voice_memory_facts:
    wf=await manager.orchestrator.store.get(pending.workflow_id,manager._context(pending,voice.key))
    print('WF',wf.state,wf.code,[(o.stage,len(o.candidates)) for o in wf.memory_operations],[(s.call.tool_id,s.result.code if s.result else None) for s in wf.steps],flush=True)
   if answer and 'Chưa xác minh' in answer:
    for entry in manager.orchestrator.store._entries.values():
     wf=entry.workflow
     print('FAIL_WF',wf.state,wf.code,[(s.call.tool_id,s.result.code if s.result else None) for s in wf.steps],voice.adapter.http_trace,flush=True)
   return answer or ''
  async def rows():return (await personal(AudioContext(deadline=None))).items
  await say('Hãy ghi nhớ tôi sống ở Huế.');await say('Đồng ý')
  current=(await rows())[0]
  from app.services.memory_confirmation import MemoryConfirmationBinding, MemoryConfirmationIssuer
  from datetime import datetime,timedelta,timezone
  expires=(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat()
  binding=MemoryConfirmationBinding(operation='memory.update',ownerId='10',deviceId='4',
      memoryId=current['id'],expectedType=current['key'],expectedContent=current['value'],
      newType=current['key'],newContent='Hà Nội',expectedUpdatedAt=current['updated_at'],expiresAt=expires)
  body=dict(deviceUid='31i2-owner',credential='owner'*10,expectedOwner='10',memory_id=current['id'],
      expected_memory_type=current['key'],expected_content=current['value'],new_content='Hà Nội',
      expected_updated_at=current['updated_at'],expires_at=expires,
      confirmation_proof=MemoryConfirmationIssuer().issue(binding))
  response=await http.post('/internal/ai/memories/update',headers={'Authorization':'Bearer '+'c'*43},json=body)
  assert response.status_code==403
  response=await http.post('/internal/ai/memories/update',headers={'Authorization':'Bearer '+'c'*43},
      json={**body,'expectedOwner':'9','credential':'wrong'*10})
  assert response.status_code in (401,403,404)
  assert (await rows())[0]['value']=='Huế'
  print('PASS_OWNER_DEVICE_MUTATION_ISOLATION',flush=True)
  await say('Tôi chuyển đến sống ở Đà Nẵng rồi.')
  key=voice.key;voice.key=ConversationKey(key.user_id,'different-session',key.device_id)
  calls=len(voice.adapter.http_trace);await say('Đồng ý');assert len(voice.adapter.http_trace)==calls
  voice.key=key
  voice.valid=False
  calls=len(voice.adapter.http_trace);await say('Đồng ý');assert len(voice.adapter.http_trace)==calls
  voice.valid=True
  assert (await rows())[0]['value']=='Huế'
  print('PASS_SESSION_INVALIDATION_NO_WRITE',flush=True)
  await say('Hiện tại tôi đang sống ở đâu?')
  assert (await http.delete('/user/memories/'+current['id'],headers=headers)).is_success
  calls=len(voice.adapter.http_trace)
  await say('Quên thông tin đó đi.')
  await say('Đồng ý')
  assert len(voice.adapter.http_trace)==calls
  assert not await rows()
  print('PASS_DELETED_CONTEXT_NO_MUTATION',flush=True)
  await say('Hủy bản nháp ghi nhớ')
  await say('Hãy ghi nhớ tôi sống ở Huế.');await say('Đồng ý')
  await say('Tôi chuyển đến sống ở Đà Nẵng rồi.')
  original=voice.adapter.execute
  async def lose_result(tool,*args,**kw):
   result=await original(tool,*args,**kw)
   if tool=='memory.update':
    raise TimeoutError('isolated acknowledgement loss after Backend commit')
   return result
  voice.adapter.execute=lose_result
  assert 'Đã cập nhật' not in await say('Đồng ý')
  voice.adapter.execute=original
  calls=len(voice.adapter.http_trace)
  await say('Đồng ý')
  assert len(voice.adapter.http_trace)==calls
  assert (await rows())[0]['value']=='Đà Nẵng'
  print('PASS_UNKNOWN_OUTCOME_NO_REPLAY',flush=True)
asyncio.run(main())
