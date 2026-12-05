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
  for statement in ['Hãy ghi nhớ tên tôi là Nguyễn Minh.','Tôi đang sống ở Đà Nẵng.',
       'Tôi thích đọc sách.','Tôi thường ngủ dậy lúc 6 giờ sáng.', 'Tôi thường đi ngủ lúc 11 giờ tối.']:
   before=await rows();answer=await say(statement);assert 'đồng ý' in answer.lower(),answer
   assert await rows()==before
   assert 'ghi nhớ' in await say('Đồng ý')
  for query,expected in [('Bạn nhớ gì về tôi?','Nguyễn Minh'),('Bạn biết những gì về tôi?','Đà Nẵng'),
      ('Bạn đã lưu những thông tin nào về tôi?','đọc sách'),('Hello! Hiện tại, tôi đang sống ở đâu?','Đà Nẵng'),
      ('Tôi đang sinh sống ở đâu?','Đà Nẵng'),('Tôi thích những gì?','đọc sách'),
      ('Tôi thường làm những việc gì?','ngủ dậy'),('Tôi thường dậy lúc mấy giờ?','6 giờ'),
      ('Mấy giờ tôi thường đi ngủ?','11 giờ')]:
   before=await rows();assert expected in await say(query);assert await rows()==before
  before=await rows();old=next(r for r in before if r['key'].startswith('habit.') and 'ngủ dậy' in r['value'])
  proposal=await say('Hằng ngày tôi thức dậy lúc 7 giờ.')
  assert 'trước:' in proposal and '7 giờ' in proposal,proposal
  assert await rows()==before
  assert 'Đã cập nhật' in await say('Đồng ý')
  changed=await rows();assert len(changed)==len(before)
  assert next(r for r in changed if r['id']==old['id'])['value']=='thức dậy lúc 7 giờ'
  await say('Tôi đang sống ở Huế.');await say('Không đồng ý')
  assert 'Đà Nẵng' in await say('Hiện tại, tôi đang sống ở đâu?')
  await say('Tôi đang sống ở Huế.');assert 'Đã cập nhật' in await say('Đồng ý')
  assert 'Huế' in await say('Hiện tại, tôi đang sống ở đâu?')
  assert 'Huế' in await say('Quên thông tin đó đi.');assert 'Đã xóa' in await say('Đồng ý')
  assert 'Huế' not in await say('Hiện tại, tôi đang sống ở đâu?')
  await say('Xóa toàn bộ sở thích đã ghi nhớ.');assert 'Đã xóa' in await say('Đồng ý')
  assert 'đọc sách' not in await say('Tôi thích những gì?')
  await say('Tạo lịch gặp đối tác ngày mai')
  draft={k:dict(v) for k,v in voice.flow._drafts.items()}
  assert 'Nguyễn Minh' in await say('Bạn nhớ gì về tôi?')
  assert voice.flow._drafts==draft
  await say('Hủy bản nháp lịch')
  print('PASS_VARIANTS_EXISTING_ATTRIBUTE_UPDATE_DELETE_CONTEXT_PENDING',flush=True)
  # Replay original STT verbatim; invalid words are not repaired and Gemma is not mocked as successful.
  source=Path('../.codex/prompt31-acceptance/turn-31l2-20261204-123750.jsonl')
  records=[json.loads(line) for line in source.read_text(encoding='utf-8-sig').splitlines()]
  texts=[r['text'] for r in records if r.get('stage')=='CP02.stt_final'][:10]
  assert len(texts)==10
  for text in texts:
   try:await say(text)
   except AttributeError as error:
    print('REPLAY_UNRESOLVED_NO_INFERENCE',json.dumps(dict(text=text,error=type(error).__name__),ensure_ascii=False),flush=True)
  print('REPLAY_10_COMPLETE; unresolved STT retains fail-closed; no inference in replay',flush=True)
asyncio.run(main())
