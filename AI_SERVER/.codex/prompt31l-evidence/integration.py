import os
from pathlib import Path
exec(Path(os.environ['AIVA_31K_DIR']).joinpath('dispatcher.py').read_text(encoding='utf-8-sig').split('async def main():')[0])
from pydantic import SecretStr
from app.models import backend as dto
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.personal_assistant.tool_boundary import ToolExecutionBoundary
from app.services.local_chat import LocalChatSessions

async def main():
 async with httpx.AsyncClient(base_url=BASE,timeout=12,trust_env=False) as http:
  voice=await login(http,'owner','9','4')
  assert BASE=='http://127.0.0.1:43000'
  # Reset only the authorized isolated fixture account through its existing API.
  fixture_headers={'Authorization':'Bearer '+voice.token}
  listing=await http.get('/user/memories',headers=fixture_headers,params={'limit':100})
  assert listing.is_success
  for row in listing.json()['items']:
   assert row['user_id']=='9'
   assert (await http.delete('/user/memories/'+row['id'],headers=fixture_headers)).is_success
  voice._proof=dto.DeviceProof(deviceUid='31i2-owner',credential=SecretStr('owner'*10))
  async def personal(context,*,write=None,habit_metadata=None):
   await asyncio.sleep(1)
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
   response=await handle_local_voice_transcript(voice,text,AudioContext(deadline=time.monotonic()+12),
       voice.adapter,voice.flow,voice.key.session_id,manager,sessions)
   print(json.dumps(dict(text=text,response=response),ensure_ascii=False),flush=True)
   return response or ''
  async def values():return {r['key']:r['value'] for r in (await personal(AudioContext(deadline=None))).items}
  initial=await values()
  for text,value in [('Hãy ghi nhớ tên tôi là Nguyễn Minh.','Nguyễn Minh'),
     ('Hãy ghi nhớ tôi sống ở Đà Nẵng.','Đà Nẵng'),
     ('Hãy ghi nhớ tôi thích cầu lông.','cầu lông'),('Hãy ghi nhớ tôi thích đọc sách.','đọc sách'),
     ('Hãy ghi nhớ tôi thường thức dậy lúc 06:00.','thức dậy lúc 06:00'),
     ('Hãy ghi nhớ tôi thường đi ngủ lúc 23:00.','đi ngủ lúc 23:00'),
     ('Hãy ghi nhớ tôi thường học tiếng Anh từ 19:00 đến 20:00.','học tiếng Anh từ 19:00 đến 20:00')]:
   before=await values()
   assert 'đồng ý' in (await say(text)).lower()
   assert await values()==before,'Unconfirmed write'
   result=await say('Đồng ý')
   assert value in (await values()).values(),result
   saved=await values()
   await say('Đồng ý')
   assert await values()==saved,'Replay changed memory'
  for text,expected in [('Tên tôi là gì?','Nguyễn Minh'),('Hello. Hiện tại tôi đang sống ở đâu?','Đà Nẵng'),
      ('Hello Tôi có những sở thích gì?','đọc sách'),('Tôi có những thói quen gì?','thức dậy'),
      ('Tôi thường thức dậy lúc mấy giờ?','06:00'),('Tôi thường đi ngủ lúc mấy giờ?','23:00'),
      ('Tôi thường học tiếng Anh khi nào?','19:00'),('Bạn đang ghi nhớ những gì về tôi?','Nguyễn Minh')]:
   before=await values();assert expected in await say(text)
   assert await values()==before,'Read mutated memory'
  before=await values()
  await say('Hãy ghi nhớ tôi thích trượt tuyết.')
  await say('Không đồng ý')
  assert await values()==before,'Decline wrote memory'
  await say('Tạo lịch gặp đối tác ngày mai')
  draft={k:dict(v) for k,v in voice.flow._drafts.items()}
  assert 'Đà Nẵng' in await say('Hiện tại tôi đang sống ở đâu?')
  assert voice.flow._drafts==draft
  print('PASS CREATE CONSENT QUERY REPLAY DECLINE CALENDAR_PENDING; isolated Backend43000/MySQL43316')
  from app.services.voice_memory import _item_key
  from app.personal_assistant.planning_context import _memory
  from datetime import time as clocktime
  headers={'Authorization':'Bearer '+voice.token}
  async def rows():
   r=await http.get('/user/memories',headers=headers,params={'limit':100})
   assert r.is_success
   return r.json()['items']
  existing=await rows()
  await say('Hủy lịch nháp')
  await say('Hãy ghi nhớ tôi thích đọc sách.')
  await say('Đồng ý')
  repeated=await rows()
  assert len(repeated)==len(existing)
  assert len([r for r in repeated if r['memory_value']=='đọc sách'])==1
  print('PASS_DUPLICATE_CONSENT_NO_EXTRA_RECORD')
  for key,new_value in [('profile.residence','Huế'),
      (_item_key('habit','thức dậy lúc 06:00'),'thức dậy lúc 07:00'),
      (_item_key('habit','đi ngủ lúc 23:00'),'đi ngủ lúc 22:30')]:
   row=next(r for r in await rows() if r['memory_key']==key)
   body=dict(consent=True,memory_value=new_value,expected_revision=row['revision'])
   if key.startswith('habit.'):body['memory_key']=_item_key('habit',new_value)
   denied=await http.patch('/user/memories/'+row['id'],headers=headers,json={**body,'consent':False})
   assert denied.status_code==400
   changed=await http.patch('/user/memories/'+row['id'],headers=headers,json=body)
   assert changed.is_success,changed.text
   assert changed.json()['id']==row['id']
   print('WEB_UPDATE_READBACK',row['id'],new_value)
  assert 'Huế' in await say('Hiện tại tôi đang sống ở đâu?')
  facts=_memory(await personal(AudioContext(deadline=None)))
  assert facts['wake_time']==clocktime(7) and facts['sleep_time']==clocktime(22,30)
  # Use the existing voice consent flow to append a separate preference.
  await say('Hủy lịch nháp')
  await say('Hãy ghi nhớ tôi thích bơi lội.')
  await say('Đồng ý')
  other=await login(http,'other','10','5')
  for row in await rows():
   if row['memory_key']=='profile.residence' or row['memory_value']=='cầu lông' or row['memory_value']=='thức dậy lúc 07:00':
    denied=await http.delete('/user/memories/'+row['id'],headers={'Authorization':'Bearer '+other.token})
    assert denied.status_code in (403,404)
    result=await http.delete('/user/memories/'+row['id'],headers=headers)
    assert result.is_success,result.text
    print('WEB_DELETE_READBACK',row['id'],row['memory_key'])
  assert 'chưa biết' in await say('Hiện tại tôi đang sống ở đâu?')
  assert _memory(await personal(AudioContext(deadline=None)))['wake_time'] is None
  for row in await rows():
   if row['memory_key'].startswith('preference.'):
    assert (await http.delete('/user/memories/'+row['id'],headers=headers)).is_success
  assert 'chưa biết' in await say('Tôi có những sở thích gì?')
  assert not _memory(await personal(AudioContext(deadline=None)))['preferences']
  print('PASS_BACKEND_WEB_UPDATE_DELETE_ISOLATION_PERSONALIZATION; voice UPDATE/DELETE remain BLOCKED')
asyncio.run(main())
