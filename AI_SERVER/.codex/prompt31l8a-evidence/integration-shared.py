import os
from pathlib import Path
exec(Path('.codex/prompt31l3-evidence/integration.py').read_text(encoding='utf-8-sig').split('\nasync def main():')[0])
from types import SimpleNamespace
from datetime import timedelta
from app.personal_assistant.understanding import IntentUnderstanding

class SemanticFixture(IntentUnderstanding):
    def __init__(self):
        async def model(): return 'controlled-semantic-fixture'
        super().__init__(SimpleNamespace(discover_model=model))
        self.calls=0
        self.operations=[dict(feature='PA-04',action='update',entities=dict(
            target_query='thức dậy',content='thức dậy lúc 7 giờ sáng',category='habit'))]
    async def structured(self,request,context,schema):
        self.calls+=1
        payload=dict(operations=self.operations)
        payload['kind' if 'kind' in schema['properties'] else 'scope']=(
            ('query' if all(op['action']=='query' for op in self.operations) else 'new')
            if 'kind' in schema['properties'] else 'pa')
        return json.dumps(payload,ensure_ascii=False)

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
   body=dict(deviceUid='31i2-owner',credential='owner'*10,expectedOwner='9')
   if write is not None:body['write']=write
   if habit_metadata is not None:body['habitMetadata']=habit_metadata
   r=await http.post('/internal/devices/personal-memory',json=body,headers={'Authorization':'Bearer '+'c'*43})
   assert r.is_success,('memory',r.status_code)
   return dto.DevicePersonalMemoryResult.model_validate(r.json())
  voice.personal_memory=personal
  sessions=LocalChatSessions(max_sessions=10,max_turns=100,max_history_chars=100000,ttl_seconds=3600)
  analyzer=SemanticFixture()
  manager=DialogueManager(analyzer,WorkflowOrchestrator(ToolExecutionBoundary(voice.adapter)))
  async def say(text):
   answer=await handle_local_voice_transcript(voice,text,AudioContext(deadline=time.monotonic()+20),
      voice.adapter,voice.flow,voice.key.session_id,manager,sessions)
   print(json.dumps(dict(input=text,response=answer,semantic_fixture_calls=analyzer.calls),ensure_ascii=False),flush=True)
   return answer
  async def rows():return (await personal(AudioContext(deadline=None))).items
  await say('Hãy ghi nhớ tôi thường thức dậy lúc 06:00.')
  await say('Đồng ý')
  before=await rows();assert len(before)==1,before
  text='Trước đây tôi thức dậy lúc 6 giờ sáng, bây giờ tôi thường thức dậy lúc 7 giờ sáng.'
  await say(text);assert await rows()==before
  await say('Không đồng ý');assert await rows()==before
  await say(text);assert await rows()==before
  for attempt in range(5):
   pending=await sessions.pending(voice.key.user_id,voice.key.session_id,device_id=voice.key.device_id)
   if pending is None:break
   wf=await manager.orchestrator.store.get(pending.workflow_id,manager._context(pending,voice.key))
   stages=[item.stage for item in wf.memory_operations]
   print('WORKFLOW',wf.state,wf.code,stages,flush=True)
   if 'SELECT_MODE' in stages:await say('Thay thế')
   elif 'SELECT_SCOPE' in stages:await say('1')
   elif wf.state=='WAITING_FOR_CONFIRMATION':await say('Đồng ý')
   elif wf.state=='COMPLETED':break
   else:raise AssertionError(('unexpected workflow',wf.state,wf.code,stages))
  after=await rows()
  assert len(after)==1 and after[0]['id']==before[0]['id'],after
  assert '7' in after[0]['value'] and after[0]['value']!=before[0]['value'],after
  assert analyzer.calls==2,analyzer.calls
  print('PASS_SHARED_CONTRACT_REAL_BACKEND_MYSQL_CONSENT_REFUSAL_MUTATION_READBACK; SEMANTIC_OUTPUT_CONTROLLED_NOT_GEMMA',flush=True)
  # Seed through the existing API; only mutations under acceptance use dispatcher confirmation.
  name='shared-'+uuid4().hex[:8]
  due=(voice.flow._clock()+timedelta(days=3)).isoformat()
  created=await http.post('/user/tasks',headers=headers,json=dict(title=name,due_at=due,priority='HIGH'))
  assert created.is_success,created.status_code
  task_row=created.json()
  analyzer.operations=[dict(feature='PA-10',action='set_status',entities=dict(target_query=name,status='completed'))]
  request=f'Bản {name} đã xong rồi.'
  await say(request)
  assert (await http.get('/user/tasks/'+task_row['id'],headers=headers)).json()['status']!='COMPLETED'
  answer=await say('Đồng ý')
  actual=(await http.get('/user/tasks/'+task_row['id'],headers=headers)).json()
  assert actual['status'].lower()=='completed',(answer,actual)
  print('PASS_TASK_SEMANTIC_TRANSITION_REAL_BACKEND_READBACK',flush=True)
  name='shared-'+uuid4().hex[:8]
  await say(f'Tạo lịch {name} ngày mai từ 7 giờ sáng đến 8 giờ sáng.')
  await say('Xác nhận lưu dù trùng lịch')
  await say('Không đồng ý')
  event=snapshot(name)[0]
  analyzer.operations=[dict(feature='PA-01',action='update',entities=dict(target_query=name,start=dict(raw='9 giờ sáng')))]
  await say(f'Buổi {name} cần bắt đầu lúc 9 giờ sáng.')
  original=snapshot(name)[0]
  assert original['start_at']==event['start_at']
  from app.personal_assistant.tool_boundary import TrustedToolContext
  pending=voice.flow.pending_confirmation_context(TrustedToolContext(
      voice.key.user_id,voice.key.session_id,'fixture',device_id=voice.key.device_id))
  await say('Xác nhận cập nhật dù trùng lịch' if pending and pending.get('conflict') else 'Đồng ý')
  updated=snapshot(name)[0]
  assert updated['event_id']==event['event_id'] and updated['start_at']!=original['start_at'],updated
  await say(f'Lịch {name} bắt đầu lúc mấy giờ?')
  print('PASS_CALENDAR_RAW_TEMPORAL_BRIDGE_REAL_BACKEND_READBACK',flush=True)
  await say(f'Nhắc lịch {name} trước 30 phút.')
  await say('Đồng ý')
  initial=snapshot(name)
  assert len(initial)==2 and all(row['advance_minutes']==30 for row in initial),initial
  analyzer.operations=[dict(feature='PA-02',action='update',entities=dict(target_query=name,
      content='trước 15 phút',reminder_offset_minutes=15))]
  await say(f'Thời điểm nhắc của {name} cần trước 15 phút thay vì 30 phút.')
  assert snapshot(name)==initial
  await say('Đồng ý')
  changed=snapshot(name)
  assert len(changed)==2 and all(row['advance_minutes']==15 for row in changed),changed
  assert {row['reminder_id'] for row in initial}=={row['reminder_id'] for row in changed}
  print('PASS_REMINDER_SHARED_BRIDGE_WEB_VOICE_REAL_BACKEND_READBACK',flush=True)
  analyzer.operations=[dict(feature='PA-18',action='query',entities=dict(start=dict(raw='tuần này')))]
  before_tasks=(await http.get('/user/tasks',headers=headers)).json()
  count=analyzer.calls
  trace_start=len(voice.adapter.http_trace)
  await say('Tôi muốn biết kết quả công việc trong tuần này.')
  assert analyzer.calls==count+1
  assert ('report.query',200) in voice.adapter.http_trace[trace_start:]
  assert (await http.get('/user/tasks',headers=headers)).json()==before_tasks
  print('PASS_REPORTING_SHARED_QUERY_NO_MUTATION',flush=True)
  analyzer.operations=[dict(feature='PA-01',action='query',entities=dict(start=dict(raw='ngày mai'))),
                       dict(feature='PA-15',action='query',entities={})]
  count=analyzer.calls
  trace_start=len(voice.adapter.http_trace)
  await say('Cho tôi biết lịch ngày mai và những công việc còn dang dở.')
  assert analyzer.calls==count+1
  trace=voice.adapter.http_trace[trace_start:]
  assert ('schedule.query',200) in trace and ('task.unfinished_query',200) in trace,trace
  assert (await http.get('/user/tasks',headers=headers)).json()==before_tasks
  print('PASS_MULTI_INTENT_SHARED_QUERY_NO_MUTATION',flush=True)
  name='plan-'+uuid4().hex[:8]
  start_day=(voice.flow._clock()+timedelta(days=1)).date().isoformat()
  end_day=(voice.flow._clock()+timedelta(days=3)).date().isoformat()
  created=await http.post('/user/plans',headers=headers,json=dict(title=name,total_sessions=1,
      start_date=start_day,end_date=end_day,confirmed=True))
  assert created.is_success,('plan fixture',created.status_code)
  plan=created.json()
  analyzer.operations=[dict(feature='PA-06',action='update',entities=dict(target_query=name,
      end=dict(raw='25/12/2032')))]
  proposal=await say(f'Kế hoạch {name} cần kéo dài tới 25/12/2032.')
  if 'Chưa chuẩn bị' in (proposal or ''):
   token=await voice.delegate('planning.commit',AudioContext(deadline=None))
   response=await http.post('/internal/tool-execution/tasks/plan-update-prepare',
       params=dict(session_id=voice.key.session_id,device_id=voice.key.device_id),
       headers={'Authorization':'Bearer '+token,'X-AI-Tool-Service':'b'*43},
       json=dict(reference=name,end_date='2032-12-25'))
   print('PLAN_PREPARE_DIAGNOSTIC',response.status_code,response.text[:500],flush=True)
  before=(await http.get('/user/plans/'+plan['id'],headers=headers)).json()
  await say('Đồng ý')
  after=(await http.get('/user/plans/'+plan['id'],headers=headers)).json()
  assert after['id']==before['id'] and str(after['end_date']).startswith('2032-12-25'),after
  print('PASS_PLANNING_SHARED_END_DATE_REAL_BACKEND_READBACK',flush=True)
asyncio.run(main())
