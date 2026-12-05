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
  for text in ['Hãy ghi nhớ tôi sống ở Đà Nẵng.','Hãy ghi nhớ tôi thường thức dậy lúc 06:00.',
      'Hãy ghi nhớ tôi thường đi ngủ lúc 23:00.','Hãy ghi nhớ tôi thích cầu lông.','Hãy ghi nhớ tôi thích đọc sách.']:
   await say(text);await say('Đồng ý')
  for text,old,new,question in [
      ('Tôi chuyển đến sống ở Huế rồi.','Đà Nẵng','Huế','Hiện tại tôi đang sống ở đâu?'),
      ('Hãy đổi giờ thức dậy của tôi thành 7 giờ sáng.','06:00','07:00','Tôi thường thức dậy lúc mấy giờ?'),
      ('Bây giờ tôi thường đi ngủ lúc 10 giờ 30 tối.','23:00','22:30','Tôi thường đi ngủ lúc mấy giờ?'),
      ('Tôi không còn thích cầu lông nữa, hãy cập nhật thành bơi lội.','cầu lông','bơi lội','Tôi có những sở thích gì?')]:
   before=await rows();ids={r['id'] for r in before}
   proposal=await say(text)
   assert old in proposal and new in proposal,proposal
   assert await rows()==before
   result=await say('Đồng ý')
   assert 'Đã cập nhật' in result,result
   after=await rows();assert {r['id'] for r in after}==ids
   assert new in await say(question)
   await say('Đồng ý');assert await rows()==after
  facts=_memory(await personal(AudioContext(deadline=None)))
  assert facts['wake_time']==clocktime(7) and facts['sleep_time']==clocktime(22,30)
  before=await rows();await say('Hãy quên thông tin nơi tôi sống.');await say('Không đồng ý');assert await rows()==before
  for text,question,removed in [
      ('Hãy quên thông tin nơi tôi sống.','Hiện tại tôi đang sống ở đâu?','Huế'),
      ('Hãy quên giờ thức dậy của tôi.','Tôi thường thức dậy lúc mấy giờ?','07:00'),
      ('Xóa toàn bộ sở thích đã ghi nhớ.','Tôi có những sở thích gì?','bơi lội')]:
   before=await rows();proposal=await say(text);assert await rows()==before
   result=await say('Đồng ý');assert 'Đã xóa' in result,(proposal,result)
   assert removed not in await say(question)
   after=await rows();await say('Đồng ý');assert await rows()==after
  facts=_memory(await personal(AudioContext(deadline=None)));assert facts['wake_time'] is None and not facts['preferences']
  print('PASS_FULL_CRUD_DISPATCH_BACKEND_MYSQL',flush=True)
  await say('Hãy ghi nhớ tôi sống ở Đà Nẵng.');await say('Đồng ý')
  await say('Tôi chuyển đến sống ở Huế rồi.')
  webrows=(await http.get('/user/memories',headers=headers,params={'limit':100})).json()['items']
  place=next(row for row in webrows if row['memory_key']=='profile.residence')
  r=await http.patch('/user/memories/'+place['id'],headers=headers,json=dict(consent=True,
      memory_value='Cần Thơ',expected_revision=place['revision']))
  assert r.is_success
  assert 'Đã cập nhật' not in await say('Đồng ý')
  assert 'Cần Thơ' in await say('Hiện tại tôi đang sống ở đâu?')
  print('PASS_STALE_SNAPSHOT_REJECTED',flush=True)
  await say('Tôi chuyển đến sống ở Huế rồi.')
  pending=await sessions.pending('9',voice.key.session_id,device_id='4')
  wf=manager.orchestrator.store._entries[pending.workflow_id].workflow
  wf.memory_operations[0].expires_at='2000-01-01T00:00:00+00:00'
  calls=len(voice.adapter.http_trace)
  assert 'Đã cập nhật' not in await say('Đồng ý')
  assert len(voice.adapter.http_trace)==calls
  print('PASS_EXPIRED_CONFIRMATION_NO_DISPATCH',flush=True)
  assert 'Cần Thơ' in await say('Hiện tại tôi đang sống ở đâu?')
  answer=await say('Quên thông tin đó đi.')
  assert 'Cần Thơ' in answer,answer
  assert 'Đã xóa' in await say('Đồng ý')
  assert 'Cần Thơ' not in await say('Hiện tại tôi đang sống ở đâu?')
  print('PASS_CONTEXT_DELETE',flush=True)
asyncio.run(main())
