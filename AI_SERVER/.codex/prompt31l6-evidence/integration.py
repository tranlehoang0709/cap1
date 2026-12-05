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
  await say('Hãy ghi nhớ tôi thường thức dậy lúc 06:00.');await say('Đồng ý')
  from app.clients.local.llama import LlamaServerAdapter
  from app.core.runtime_config import LocalLLMSettings
  from app.personal_assistant.understanding import IntentUnderstanding
  from app.services.audio_context import VoiceDeadlines
  from dotenv import load_dotenv
  load_dotenv('.env.local',override=False)
  llm=LlamaServerAdapter(LocalLLMSettings())
  manager.understanding=IntentUnderstanding(llm)
  for text in [
      'Dạo trước thì tôi có thức dạy lúc 6h sáng, nhưng bây giờ tôi thường thức dạy lúc 7h sáng hơn.',
      'Dạo trước thì tôi thức dậy lúc 6h sáng, nhưng bây giờ tôi thường thức dậy lúc 7h sáng.']:
   before=await rows();context=AudioContext(deadline=None)
   context.begin_response(time.monotonic(),VoiceDeadlines(15,15,5,8,12))
   started=time.monotonic()
   answer=await handle_local_voice_transcript(voice,text,context,voice.adapter,voice.flow,voice.key.session_id,
       manager,sessions)
   print(json.dumps(dict(text=text,response=answer,elapsed_ms=(time.monotonic()-started)*1000,
       claimed=context._recovery_claimed,inference_timeout=context.inference_timeout),ensure_ascii=False),flush=True)
   assert context._recovery_claimed
   assert await rows()==before
   assert 'Hãy nhớ' not in answer
  await llm.aclose()
  await say('Hãy đổi giờ thức dậy của tôi thành 7 giờ sáng.')
  before=await rows();await say('Không đồng ý');assert await rows()==before
  await say('Hãy đổi giờ thức dậy của tôi thành 7 giờ sáng.')
  assert 'Đã cập nhật' in await say('Đồng ý')
  assert '07:00' in await say('Tôi thường thức dậy lúc mấy giờ?')
  print('PASS_SHARED_RECOVERY_REAL_GEMMA_NO_UNCONFIRMED_WRITE_AND_DIRECT_CRUD',flush=True)
asyncio.run(main())
