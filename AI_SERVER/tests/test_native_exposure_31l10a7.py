import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.personal_assistant.tool_registry import native_tool_definitions, native_tool_analysis
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls

ALLOWED = {'schedule.query', 'event.create'}

def test_create_schema_uses_existing_temporal_contract():
    tools = native_tool_definitions(ALLOWED, proposals=True)
    schema = next(t['function']['parameters'] for t in tools if t['function']['name']=='event_create_proposal')
    assert {'title','start','end','period_text'} <= set(schema['properties'])
    assert schema['properties']['start']['required'] == ['raw']
    assert not any(t['function']['name']=='event_create_proposal' for t in native_tool_definitions(ALLOWED))

def test_native_missing_fields_creates_real_collecting_draft_not_mutation():
    async def check():
        key = ConversationKey('9','fixture','6')
        session = SimpleNamespace(valid=True,key=key,delegation_token='fixture')
        req = LLMRequest(key,'turn','Tạo lịch học đàn','System',(),LLMSettings())
        flow = CalendarVoiceWorkflow(clock=lambda:datetime(2026,12,5,tzinfo=timezone.utc))
        class Adapter:
            async def execute(self,*args,**kwargs):
                raise AssertionError('Missing fields must not mutate')
        results = await handle_native_tool_calls(req,(NativeToolCall('call','event_create_proposal',json.dumps({'title':'học đàn'})),),
            AudioContext(deadline=None),session=session,schedule=Adapter(),calendar_workflow=flow,
            voice_session_id='fixture',allowed_tools=ALLOWED,proposals=True)
        assert results[0]['terminal'] and not results[0]['mutated']
        assert next(iter(flow._drafts.values()))['state']=='COLLECTING_INFO'
    asyncio.run(check())

def test_temporal_arguments_remain_grounded_and_cannot_invent_title():
    req=LLMRequest(ConversationKey('9','fixture','6'),'turn','Tạo lịch học đàn ngày mai lúc 7 giờ đến 8 giờ sáng','System',(),LLMSettings())
    call=NativeToolCall('call','event_create_proposal',json.dumps({'title':'học đàn','start':{'raw':'ngày mai lúc 7 giờ','date':'2026-12-06','time':'07:00'},'end':{'raw':'8 giờ sáng','time':'08:00'}}))
    result=native_tool_analysis(call,req,ALLOWED,proposals=True)
    assert result.operations[0].entities.title=='học đàn'
    import pytest
    from app.personal_assistant.understanding import UnderstandingError
    with pytest.raises((ValueError, UnderstandingError)):
        native_tool_analysis(NativeToolCall('bad','event_create_proposal','{"title":"invented"}'),req,ALLOWED,proposals=True)
