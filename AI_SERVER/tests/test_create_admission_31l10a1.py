import asyncio
from types import SimpleNamespace
import pytest
from app.models.llm import ConversationKey
from app.services.live_local import handle_local_voice_transcript
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow

@pytest.mark.parametrize('repeat',[False,True])
def test_native_mode_direct_create_is_terminal_and_does_not_mutate(repeat):
 async def run():
  class Adapter:
   calls=[]
   async def execute(self,tool,*args,**kwargs):
    self.calls.append(tool);assert tool=='event.check_conflict'
    return SimpleNamespace(status='SUCCESS',data={'has_conflict':False,'conflict_version':'a'*64,'total_occurrences':7 if repeat else 1,'conflicting_occurrences':0})
   async def prepare_confirmation(self,*args):return {'pending_id':'pending'}
  session=SimpleNamespace(valid=True,key=ConversationKey('9','new','4'),delegation_token='fixture')
  flow=CalendarVoiceWorkflow();adapter=Adapter();context=AudioContext(deadline=None)
  text='Tạo lịch ôn toán ngày 21/12/2026 từ 11:00 đến 12:00'+(' hằng ngày đến ngày 27/12/2026' if repeat else '')
  reply=await handle_local_voice_transcript(session,text,context,adapter,flow,'new',native_mode=True)
  assert reply and context.general_chat_admission is None
  draft=next(iter(flow._drafts.values()));assert draft['state']=='WAITING_CONFIRMATION'
  assert bool(draft.get('recurrence_rule'))==repeat
  rejected=await handle_local_voice_transcript(session,'Từ chối',AudioContext(deadline=None),adapter,flow,'new',native_mode=True)
  assert rejected and not flow._drafts and 'event.create' not in adapter.calls
 asyncio.run(run())

def test_general_chat_still_admitted_without_workflow():
 async def run():
  session=SimpleNamespace(valid=True,key=ConversationKey('9','new','4'))
  context=AudioContext(deadline=None)
  reply=await handle_local_voice_transcript(session,'Tại sao nên ngủ sớm?',context,None,CalendarVoiceWorkflow(),'new',native_mode=True)
  assert reply is None and context.general_chat_admission==(session.key,'Tại sao nên ngủ sớm?')
 asyncio.run(run())

@pytest.mark.parametrize('status,receipt',[('SUCCESS','SUCCESS'),('UNKNOWN','UNKNOWN'),('FAILED',None)])
def test_status_reuses_execution_evidence_without_mutation(status,receipt):
 async def run():
  session=SimpleNamespace(valid=True,key=ConversationKey('9','new','4'))
  session.calendar_execution={'key':session.key,'status':status,'reference':{'operation':'create'},'backend':None}
  class Adapter:
   async def execution_receipt(self,*args):return {'status':receipt,'data':{'id':'86'}}
  reply=await handle_local_voice_transcript(session,'Kiểm tra kết quả',AudioContext(deadline=None),Adapter(),CalendarVoiceWorkflow(),'new',native_mode=True)
  assert reply and ('đã xác minh' in reply if receipt=='SUCCESS' else 'chưa' in reply.lower())
 asyncio.run(run())
