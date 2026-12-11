import asyncio
import json
from types import SimpleNamespace
import pytest
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.tool_registry import native_tool_analysis
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.understanding import UnderstandingError


def test_named_query_uses_bounded_extended_horizon_without_claiming_global_absence():
    from datetime import datetime
    async def run():
        flow=CalendarVoiceWorkflow(clock=lambda:datetime.fromisoformat('2026-12-12T08:00:00+07:00'))
        ctx=TrustedToolContext('12','unit','ws',device_id='7',dialogue_ready=True,delegation_token='fixture')
        calls=[]
        class Backend:
            async def execute(self,tool,arguments,*args,**kwargs):
                calls.append(arguments)
                return SimpleNamespace(status='SUCCESS',data={'items':[]})
        reply=await flow.query('Tôi có lịch Đọc sách D4 vào lúc nào?',ctx,Backend(),AudioContext(deadline=None))
        assert (datetime.fromisoformat(calls[-1].to_iso)-datetime.fromisoformat(calls[-1].from_iso)).days==365
        assert 'phạm vi' in reply and 'khoảng thời gian nào khác' in reply
    asyncio.run(run())


@pytest.mark.parametrize('text,args', [
    ('Hôm nay tôi có lịch gì?', {'period_text': 'Hôm nay', 'target_query': 'lịch'}),
    ('Tôi có những lịch nào vào ngày 20/01/2027?', {'period_text': '20/01/2027'}),
    ('Ngày 18/02/2027 tôi có lịch gì?', {'period_text': '18/02/2027', 'target_query': 'lịch trình'}),
    ('Tôi còn lịch Đọc sách D4 không?', {'target_query': 'Đọc sách D4'}),
    ('Tôi còn lịch Đọc sách D4 không?', {'query': 'Đọc sách D4', 'target_query': 'lịch'}),
    ('Tôi còn lịch Đọc sách D4 ngày 20/01/2027 không?', {'period_text': 'ngày 20/01/2027', 'target_query': 'Đọc sách D4'}),
    ('Ngày 20/01/2027 tôi có lịch Đọc sách D4 không?',
     {'period_text': 'Ngày 20/01/2027', 'target_query': 'Đọc sách D4'}),
])
def test_native_read_reuses_full_user_temporal_and_title_roles(text, args):
    async def run():
        request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
        analysis = native_tool_analysis(NativeToolCall('call', 'schedule_query', json.dumps(args)),
                                       request, {'schedule.query'}, proposals=True, controls=True)
        calls = []
        class Adapter:
            async def execute(self, tool, arguments, *pos, **kw):
                calls.append((tool, arguments))
                assert getattr(arguments, 'title', None) != 'còn lịch Đọc sách D4'
                return SimpleNamespace(status='SUCCESS', data={'items': [{'id': 'fixture-event',
                    'title': 'Đọc sách D4', 'starts_at': '2027-01-20T08:00:00Z',
                    'ends_at': '2027-01-20T09:00:00Z', 'status': 'scheduled'}]})
        context = TrustedToolContext('12', 'fixture', 'ws', device_id='7',
                                     delegation_token='unit-fixture', dialogue_ready=True)
        reply = await CalendarVoiceWorkflow().scoped_read(analysis.operations[0], text, context,
                                                         Adapter(), AudioContext(deadline=None))
        assert calls and calls[0][0] == 'schedule.query'
        assert 'Đọc sách D4' in reply
        assert '15 giờ' in reply, reply
    asyncio.run(run())


def test_native_read_still_rejects_date_not_in_user_evidence():
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn',
                        'Xem lịch ngày 20/01/2027.', 'System', (), LLMSettings())
    with pytest.raises(UnderstandingError):
        native_tool_analysis(NativeToolCall('call', 'schedule_query',
            json.dumps({'period_text': 'ngày 21/01/2027'})), request, {'schedule.query'}, controls=True)


def test_native_calendar_range_keeps_two_independent_grounded_boundaries():
    text = 'Xem các lịch từ ngày 19/01/2027 đến ngày 27/01/2027.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', 'schedule_query', json.dumps({
        'period_text': 'từ ngày 19/01/2027 đến ngày 27/01/2027'})), request, {'schedule.query'}, controls=True)
    entities = analysis.operations[0].entities
    assert entities.start.date == '2027-01-19'
    assert entities.end.date == '2027-01-27'
    assert entities.start.raw in text and entities.end.raw in text


def test_published_calendar_create_contract_includes_recurrence():
    from app.personal_assistant.tool_registry import native_tool_definitions
    definition = native_tool_definitions({'event.create'}, proposals=True)[0]['function']
    assert 'recurring' in definition['description'].lower()
    assert 'weekly' in definition['description'].lower()


def test_native_followup_keeps_only_verified_recent_query_filter():
    async def run():
        from datetime import datetime
        flow = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-12-08T08:00:00+07:00'))
        context = TrustedToolContext('12', 'fixture', 'ws', device_id='7', delegation_token='unit', dialogue_ready=True)
        calls = []
        class Backend:
            async def execute(self, tool, arguments, *args, **kwargs):
                calls.append(arguments)
                return SimpleNamespace(status='SUCCESS', data={'items':[{'id':'fixture', 'title':'Đọc sách D4',
                    'starts_at':'2026-12-10T08:00:00Z','ends_at':'2026-12-10T09:00:00Z','status':'scheduled'}]})
        for text, arguments in [
            ('Ngày mai tôi có lịch Đọc sách D4 lúc mấy giờ?', {'period_text':'ngày mai','target_query':'Đọc sách D4'}),
            ('Còn ngày kia?', {'period_text':'ngày kia','query':'Đọc sách D4'}),
        ]:
            request = LLMRequest(ConversationKey('12','fixture','7'),'turn',text,'System',(),LLMSettings())
            analysis = native_tool_analysis(NativeToolCall('call','schedule_query',json.dumps(arguments)),request,{'schedule.query'},controls=True)
            reply = await flow.scoped_read(analysis.operations[0],text,context,Backend(),AudioContext(deadline=None))
        assert 'Đọc sách D4' in reply and '15 giờ' in reply, reply
        assert calls[-1].from_iso.startswith('2026-12-10T00:00:00')
    asyncio.run(run())
