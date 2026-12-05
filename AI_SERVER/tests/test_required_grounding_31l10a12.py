import json
import pytest
from app.core.llm_config import LLMSettings
from app.models.llm import LLMRequest, ConversationKey, NativeToolCall
from app.personal_assistant.tool_registry import native_tool_analysis
from app.personal_assistant.understanding import UnderstandingError
from app.services.calendar_voice import CalendarVoiceWorkflow
from datetime import datetime
from zoneinfo import ZoneInfo

def request(text):
    return LLMRequest(ConversationKey('9','test','6'),'turn',text,'System',(),LLMSettings())

def test_reordered_independent_evidence_and_small_title_normalization():
    text='Tạo lịch trập thể dục hằng ngày từ ngày 07/12/2026 đến ngày 13/12/2026 từ 6 giờ đến 7 giờ sáng.'
    call=NativeToolCall('call','event_create_proposal',json.dumps({'title':'Tập thể dục','period_text':'từ 6 giờ đến 7 giờ sáng, hằng ngày'}))
    analysis=native_tool_analysis(call,request(text),{'event.create'},proposals=True,controls=True)
    # Preserve original evidence. The actual proposal may normalize casing but never invent facts.
    assert analysis.operations[0].entities.title=='trập thể dục'

@pytest.mark.parametrize('title,period',[
    ('đi khám bệnh','ngày mai'),('tập thể dục','ngày mai lúc 11 giờ'),
    ('tập thể dục','ngày mai ngày mai'),
])
def test_new_values_or_duplicate_evidence_not_accepted(title,period):
    text='Tạo lịch tập thể dục ngày mai lúc 6 giờ đến 7 giờ sáng.'
    call=NativeToolCall('call','event_create_proposal',json.dumps({'title':title,'period_text':period}))
    with pytest.raises((UnderstandingError,ValueError)):
        native_tool_analysis(call,request(text),{'event.create'},proposals=True,controls=True)

def test_auto_keeps_strict_original_contract():
    call=NativeToolCall('call','event_create_proposal','{"title":"Tập thể dục"}')
    with pytest.raises((UnderstandingError,ValueError)):
        native_tool_analysis(call,request('Tạo lịch trập thể dục ngày mai.'),{'event.create'},proposals=True)

def test_existing_recurrence_parser_daily_period_and_day_count():
    flow=CalendarVoiceWorkflow(clock=lambda:datetime(2026,12,5,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
    parsed=flow._parse('Tạo lịch tập thể dục mỗi sáng từ 6 giờ đến 7 giờ, trong vòng 7 ngày, bắt đầu từ ngày mai.',partial=True)
    assert parsed['repeat_frequency']=='DAILY'
    assert parsed['repeat_until']=='2026-12-12'
    assert parsed['starts_at'].startswith('2026-12-06T06:00')

@pytest.mark.parametrize('text',[
    'Tạo lịch tập yoga mỗi sáng từ 6 giờ đến 7 giờ trong 0 ngày bắt đầu ngày mai.',
    'Tạo lịch tập yoga mỗi sáng từ 6 giờ đến 7 giờ trong 7 ngày từ ngày 07/12/2026 đến ngày 15/12/2026.',
])
def test_recurrence_count_invalid_or_conflicting_rejected(text):
    assert CalendarVoiceWorkflow()._parse(text,partial=True).get('invalid')

def test_ambiguous_day_query_deferred_instead_of_requesting_title():
    import asyncio
    from types import SimpleNamespace
    from app.personal_assistant.tool_boundary import TrustedToolContext
    from app.services.audio_context import AudioContext
    flow=CalendarVoiceWorkflow()
    context=TrustedToolContext('9','test','ws',device_id='6',delegation_token='fixture',dialogue_ready=True)
    class Adapter:
        async def execute(self,*a,**k):return SimpleNamespace(status='SUCCESS',data={'items':[]})
    result=asyncio.run(flow.query('Hello! Kiểm tra xem ngày mai cho có lịch gì không?',context,Adapter(),AudioContext(deadline=None)))
    assert result != 'Bạn muốn xem lịch tên gì?'
