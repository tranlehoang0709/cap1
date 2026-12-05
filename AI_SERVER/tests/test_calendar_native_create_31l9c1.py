import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls, handle_local_voice_transcript
from app.personal_assistant.tool_registry import native_tool_definitions

ALLOWED={'schedule.query','event.create'}

@pytest.mark.parametrize('repeat',[False,True])
def test_native_create_proposal_preserves_parser_recurrence_and_never_executes(repeat):
    async def run():
        class Adapter:
            calls=[]
            async def execute(self,tool,args,context,**kw):
                self.calls.append(tool)
                assert tool=='event.check_conflict'
                return SimpleNamespace(status='SUCCESS',data={'has_conflict':False,'conflict_version':'a'*64,
                    'total_occurrences':7 if repeat else 1,'conflicting_occurrences':0})
            async def prepare_confirmation(self,*args,**kw):return {'pending_id':'test-pending'}
        session=SimpleNamespace(valid=True,key=ConversationKey('9','fresh','4'),delegation_token='fixture')
        text='Tạo lịch ôn toán ngày 07/12/2026 từ 11:00 đến 12:00'
        if repeat:text+=' hằng ngày đến ngày 13/12/2026'
        flow=CalendarVoiceWorkflow(clock=lambda:datetime(2026,12,5,tzinfo=timezone.utc))
        req=LLMRequest(session.key,'turn',text,'System',(),LLMSettings())
        adapter=Adapter()
        result=await handle_native_tool_calls(req,(NativeToolCall('c','event_create_proposal','{"title":"ôn toán"}'),),
            AudioContext(deadline=None),session=session,schedule=adapter,calendar_workflow=flow,
            voice_session_id='fresh',allowed_tools=ALLOWED,proposals=True)
        assert result[0]['terminal'] and not result[0]['mutated']
        draft=next(iter(flow._drafts.values()))
        assert draft['state']=='WAITING_CONFIRMATION'
        assert draft['starts_at']=='2026-12-07T11:00:00+07:00'
        assert bool(draft.get('recurrence_rule'))==repeat
        if repeat:assert draft['recurrence_rule']=='FREQ=DAILY;UNTIL=20261213T165959Z'
        assert 'event.create' not in adapter.calls
        reply=await handle_local_voice_transcript(session,'Từ chối',AudioContext(deadline=None),adapter,flow,'fresh')
        assert reply and not flow._drafts
    asyncio.run(run())

def test_test_catalog_only_adds_calendar_create():
    names={t['function']['name'] for t in native_tool_definitions(ALLOWED,proposals=True)}
    assert names=={'schedule_query','event_create_proposal'}
