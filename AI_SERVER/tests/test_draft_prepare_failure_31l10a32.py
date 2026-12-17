import asyncio
from types import SimpleNamespace
import pytest
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.audio_context import AudioContext

@pytest.mark.parametrize('failure',['permission','empty'])
def test_failed_prepare_releases_only_its_create_draft(failure):
 async def run():
  class Adapter:
   fail=True
   async def execute(self,tool,*args,**kwargs):
    assert tool=='event.check_conflict'
    return SimpleNamespace(status='SUCCESS',data={'has_conflict':False,'conflict_version':'a'*64})
   async def prepare_confirmation(self,*args):
    if self.fail:
     if failure=='permission':raise PermissionError('out of grant')
     return None
    return {'pending_id':'real-fixture-pending'}
  flow=CalendarVoiceWorkflow();adapter=Adapter()
  ctx=TrustedToolContext('9','fresh','c',device_id='6',delegation_token='fixture',dialogue_ready=True)
  other=TrustedToolContext('10','other','c',device_id='7',delegation_token='fixture',dialogue_ready=True)
  marker={'state':'WAITING_CONFIRMATION','created':flow._now(),'operation':'create','pending_id':'other'}
  flow._drafts[flow._key(other)]=marker
  text='Tạo lịch học tiếng Anh ngày 14/12/2026 từ 07:00 đến 08:00'
  reply=await flow.handle(text,ctx,adapter,AudioContext(deadline=None))
  assert reply and 'Chưa tạo' in reply
  assert flow._key(ctx) not in flow._drafts and flow._drafts[flow._key(other)] is marker
  adapter.fail=False
  reply=await flow.handle(text,ctx,adapter,AudioContext(deadline=None))
  assert flow.pending_confirmation_context(ctx)['pending_id']=='real-fixture-pending'
  snapshot=flow.pending_confirmation_context(ctx)
  from app.personal_assistant.dialogue import RecoveryTurn
  from app.personal_assistant.schema import Entities,Temporal
  kept=await flow.recover_pending_create(RecoveryTurn(kind='continue'),snapshot,'giữ bản nháp',ctx,adapter,AudioContext(deadline=None))
  assert 'Giữ bản nháp' in kept and flow.pending_confirmation_context(ctx)==snapshot
  changed=await flow.recover_pending_create(RecoveryTurn(kind='correct',entities=Entities(title='học tiếng Pháp')),snapshot,
      'Đổi tên thành học tiếng Pháp',ctx,adapter,AudioContext(deadline=None))
  assert changed and flow.pending_confirmation_context(ctx)['revision']!=snapshot['revision']
  assert flow.pending_confirmation_context(ctx)['fields']['title']=='học tiếng Pháp'
  reply=await flow.handle('Nội dung của bản nháp là gì?',ctx,adapter,AudioContext(deadline=None))
  assert 'học tiếng Pháp' in reply and 'Chưa lưu' in reply
  assert flow.pending_confirmation_context(ctx)['pending_id']=='real-fixture-pending'
  await flow.handle('Hủy bản nháp',ctx,adapter,AudioContext(deadline=None))
  assert flow._key(ctx) not in flow._drafts
 asyncio.run(run())


def test_a_quoted_name_that_runs_into_the_time_keeps_only_the_name():
 """Sim 17/12 g7a18: "tưới cây" heard as "tưới tới"; the model quoted the whole time as the name."""
 async def run():
  class Adapter:
   async def execute(self,tool,*args,**kwargs):
    return SimpleNamespace(status='SUCCESS',data={'has_conflict':False,'conflict_version':'a'*64})
   async def prepare_confirmation(self,*args):
    return {'pending_id':'real-fixture-pending'}
  flow=CalendarVoiceWorkflow();adapter=Adapter()
  ctx=TrustedToolContext('9','fresh','c',device_id='6',delegation_token='fixture',dialogue_ready=True)
  await flow.handle('Tạo lịch học tiếng Anh ngày 14/12/2026 từ 07:00 đến 08:00',ctx,adapter,AudioContext(deadline=None))
  snapshot=flow.pending_confirmation_context(ctx)
  from app.personal_assistant.dialogue import RecoveryTurn
  from app.personal_assistant.schema import Entities
  said='Đổi tên thành tưới tới lúc 6 giờ sáng ngày 14 tháng 12'
  await flow.recover_pending_create(RecoveryTurn(kind='correct',entities=Entities(title='tưới tới lúc 6 giờ sáng ngày 14 tháng 12')),
      snapshot,said,ctx,adapter,AudioContext(deadline=None))
  assert flow.pending_confirmation_context(ctx)['fields']['title']=='tưới'
 asyncio.run(run())
