import asyncio
from types import SimpleNamespace
from uuid import uuid4
from app.models.llm import ConversationKey,Message
from app.services.live_local import handle_local_voice_transcript
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext
from app.personal_assistant.dialogue import RecoveryTurn,DialogueManager
from app.personal_assistant.schema import Entities,Operation,Interpretation
from app.personal_assistant.understanding import guard
from datetime import datetime
from zoneinfo import ZoneInfo

def test_runtime_user_facts_reach_real_calendar_workflow(monkeypatch):
 monkeypatch.setenv('AIVA_EXPERIMENTAL_CONVERSATION_RECOVERY','true')
 async def run():
  inputs=['Hello, tạo lượt học tiếng Anh ngày mai lúc 7 giờ đến 8 giờ sáng.',
          'Hello, hãy thêm nó vào lực của tôi.',
          'Hello, đây là tạo lực, đây là một sự kiện.',
          'Hello Tên của sự kiện là học tiếng Anh']
  seen=[]
  async def recovery(self,content,snapshot,key,context):
   seen.append(content)
   op=Operation(id='op1',intent='create',source_text=content,feature='PA-01',action='create',entities=Entities(title='học tiếng Anh'))
   turn=RecoveryTurn(kind='new');turn._independent_analysis=guard(Interpretation(scope='pa',operations=[op]),content,datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')),'Asia/Ho_Chi_Minh','fixture');return turn
  monkeypatch.setattr(DialogueManager,'resolve_recovery',recovery)
  class Adapter:
   calls=[]
   async def execute(self,tool,*args,**kw):
    self.calls.append(tool);assert tool=='event.check_conflict'
    return SimpleNamespace(status='SUCCESS',data={'has_conflict':False,'conflict_version':'a'*64})
   async def prepare_confirmation(self,*args):return {'pending_id':'actual-pending'}
  session=SimpleNamespace(valid=True,key=ConversationKey('9',uuid4().hex,'6'),delegation_token='fixture')
  flow=CalendarVoiceWorkflow();adapter=Adapter();history=[];proposal=None
  for text in inputs:
   context=AudioContext(deadline=None)
   reply=await handle_local_voice_transcript(session,text,context,adapter,flow,'voice',native_mode=True,history=tuple(history),understanding=object())
   history.extend([Message('user',text),Message('assistant','Đã tạo lịch.' if reply is None else reply)])
   if flow.has_pending_confirmation(SimpleNamespace(user_id='9',session_id=session.key.session_id,device_id='6')):
    proposal=reply;break
  assert seen and proposal
  assert 'Đã tạo lịch.' not in seen[0]
  assert 'event.create' not in adapter.calls
  draft=next(iter(flow._drafts.values()));assert draft['title']=='học tiếng Anh'
  assert draft['state']=='WAITING_CONFIRMATION' and draft['pending_id']=='actual-pending'
 asyncio.run(run())

def test_general_chat_history_does_not_trigger_recovery(monkeypatch):
 async def run():
  async def forbidden(*args):raise AssertionError('No recovery for ordinary chat')
  monkeypatch.setattr(DialogueManager,'resolve_recovery',forbidden)
  session=SimpleNamespace(valid=True,key=ConversationKey('9','chat','6'))
  context=AudioContext(deadline=None)
  reply=await handle_local_voice_transcript(session,'Làm sao học tiếng Anh hiệu quả?',context,None,CalendarVoiceWorkflow(),'voice',native_mode=True,history=(Message('user','Hôm nay tôi hơi mệt.'),),understanding=object())
  assert reply is None and context.general_chat_admission
 asyncio.run(run())
