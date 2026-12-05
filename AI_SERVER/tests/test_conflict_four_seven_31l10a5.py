import asyncio
from types import SimpleNamespace
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.audio_context import AudioContext

def test_four_of_seven_requires_explicit_conflict_consent_and_can_be_rejected():
 async def run():
  class Adapter:
   async def execute(self,tool,*args,**kw):
    assert tool=='event.check_conflict'
    return SimpleNamespace(status='SUCCESS',data={'has_conflict':True,'conflict_version':'a'*64,'total_occurrences':7,'conflicting_occurrences':4,'suggest_alternative':True})
  flow=CalendarVoiceWorkflow();ctx=TrustedToolContext('9','s','c',device_id='6',delegation_token='fixture',dialogue_ready=True)
  reply=await flow.handle('Tạo lịch Piano hằng ngày từ ngày 14/12/2026 đến ngày 20/12/2026 từ 06:00 đến 07:00',ctx,Adapter(),AudioContext(deadline=None))
  assert '4/7' in reply and '30%' in reply and 'chọn khung giờ khác' in reply
  assert flow.pending_confirmation_context(ctx)['conflict']
  reply=await flow.handle('Từ chối',ctx,Adapter(),AudioContext(deadline=None))
  assert reply and not flow._drafts
 asyncio.run(run())
