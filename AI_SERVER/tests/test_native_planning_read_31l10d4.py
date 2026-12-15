import json
import pytest
from app.personal_assistant.understanding import UnderstandingError
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis


@pytest.mark.parametrize('text,fields,number',[
    ('Buổi thứ ba học lúc mấy giờ?',{'attribute':'sessions'},3),
    ('Cho tôi xem buổi số 12 trong bản nháp',{'attribute':'sessions','source':'draft'},12),
    ('Lịch học tuần này',{'attribute':'sessions','period_text':'tuần này'},None),
])
def test_planning_detail_selector(text,fields,number):
    request=LLMRequest(ConversationKey('12','fixture','7'),'turn',text,'System',(),LLMSettings())
    op=native_tool_analysis(NativeToolCall('call','planning_query',json.dumps(fields)),
        request,{'plan.query'},controls=True).operations[0]
    assert op.planning.get('session_number')==number
    assert op.planning.get('source')==fields.get('source')


def test_planning_draft_detail_does_not_change_revision_or_slots():
    from types import SimpleNamespace as NS
    from datetime import datetime,timedelta,timezone
    from app.services.planning_voice import PlanningVoiceFlow
    start=datetime(2027,2,10,11,tzinfo=timezone.utc)
    slots=[NS(interval=NS(start=start+timedelta(days=i),end=start+timedelta(days=i,hours=1))) for i in range(12)]
    draft=NS(dialogue=NS(confirmation='PENDING',analysis=NS(timezone='Asia/Ho_Chi_Minh')),
             allocation=NS(slots=slots),revision=3,reminder_offset=30)
    flow=PlanningVoiceFlow(NS(current=draft,_saved=None))
    assert 'Buổi 12' in flow.describe_sessions()
    reply=flow.describe_sessions(3)
    assert '12/02/2027 18:00' in reply and '17:30' in reply and 'Buổi 4' not in reply
    assert draft.revision==3 and draft.allocation.slots is slots


def test_recent_plan_reloads_changed_times_progress_and_reminders_and_expires_with_session():
    import asyncio
    from types import SimpleNamespace as NS
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.planning_voice import PlanningVoiceFlow
    from app.personal_assistant.tool_boundary import TrustedToolContext
    calendar=CalendarVoiceWorkflow()
    flow=PlanningVoiceFlow(NS(current=None),calendar=calendar)
    ctx=TrustedToolContext('12','fixture','ws',device_id='7',dialogue_ready=True)
    calendar.remember_recent_query(ctx,'plan',[{'id':'40'}])
    slot=dict(session_number=3,event_id='7',status='pending',starts_at='2027-01-10T09:00:00Z',ends_at='2027-01-10T10:00:00Z')
    class Reader:
        async def execute(self,tool,args,*a,**kw):
            assert tool=='plan.query' and args.include_sessions
            return NS(status='SUCCESS',data={'plans':[dict(id='40',user_id='12',title='Nhạc',status='active',sessions=[dict(slot)])]})
        async def reminder_exchange(self,action,params,*a):
            assert action=='query' and params=={'event_id':'7'}
            return {'items':[dict(event_id='7',remind_at='2027-01-10T10:30:00Z')]}
    def query(attr,context=ctx):
        req=LLMRequest(ConversationKey('12','fixture','7'),'turn','Xem kế hoạch vừa tạo','System',(),LLMSettings())
        analysis=native_tool_analysis(NativeToolCall('r','planning_query',json.dumps(dict(source='recent',attribute=attr))),
                                      req,{'plan.query'},controls=True)
        return asyncio.run(flow.native_operation(analysis,None,tool_context=context,adapter=Reader()))
    assert '16:00' in query('unfinished')
    slot.update(status='completed',starts_at='2027-01-10T11:00:00Z',ends_at='2027-01-10T12:00:00Z')
    assert '18:00' in query('completed') and '17:30' in query('reminders')
    assert 'Không có buổi' in query('unfinished')
    assert 'tên gì' in query('sessions',TrustedToolContext('12','another','ws',device_id='7',dialogue_ready=True))


def test_planning_range_reuses_calendar_independent_temporal_boundaries():
    text = 'Xem các buổi kế hoạch từ ngày 24/01/2027 đến ngày 26/01/2027.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', 'planning_query', json.dumps({
        'period_text': 'từ ngày 24/01/2027 đến ngày 26/01/2027', 'attribute': 'sessions'})),
        request, {'plan.query'}, controls=True)
    entity = analysis.operations[0].entities
    assert (entity.start.date, entity.end.date) == ('2027-01-24', '2027-01-26')


def test_planning_update_normalizes_calendar_style_changes_without_new_authority():
    text = 'Đổi tên kế hoạch FixturePlanningD4 thành FixturePlanningD4 mới.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', 'plan_update_proposal', json.dumps({
        'target_query': 'FixturePlanningD4', 'changes': {'title': 'FixturePlanningD4 mới'}})),
        request, {'plan.update'}, proposals=True, controls=True)
    entity = analysis.operations[0].entities
    assert entity.title == 'FixturePlanningD4 mới'
    assert entity.target_query == 'FixturePlanningD4'


@pytest.mark.parametrize('changes,flat', [
    ({'target_query': 'Other plan'}, {}),
    ({'owner_id': '9'}, {}),
    ({'title': 'Invented title'}, {}),
    ({'title': 'FixturePlanningD4 mới'}, {'title': 'Different title'}),
])
def test_planning_changes_wrapper_cannot_change_target_or_bypass_grounding(changes, flat):
    text = 'Đổi tên kế hoạch FixturePlanningD4 thành FixturePlanningD4 mới.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    with pytest.raises((ValueError, UnderstandingError)):
        native_tool_analysis(NativeToolCall('call', 'plan_update_proposal', json.dumps({
            'target_query': 'FixturePlanningD4', 'changes': changes, **flat})),
            request, {'plan.update'}, proposals=True, controls=True)


@pytest.mark.parametrize('end_text,valid', [('28/01/2027 16:30', True), ('29/01/2027 16:30', False)])
def test_numbered_planning_session_uses_shared_calendar_time_evidence(end_text, valid):
    text = 'Dời buổi thứ 2 của kế hoạch FixturePlanningD4 vào ngày 28/01/2027 từ 16:00 đến 16:30.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    call = NativeToolCall('call', 'plan_update_proposal', json.dumps({
        'scope_text': 'buổi thứ 2 của kế hoạch FixturePlanningD4', 'session_number': 2,
        'target_query': 'FixturePlanningD4',
        'changes': {'start_text': '28/01/2027 16:00', 'end_text': end_text}}))
    if not valid:
        with pytest.raises((ValueError, UnderstandingError)):
            native_tool_analysis(call, request, {'plan.update'}, proposals=True, controls=True)
    else:
        operation = native_tool_analysis(call, request, {'plan.update'}, proposals=True, controls=True).operations[0]
        assert (operation.entities.start.date, operation.entities.start.time, operation.entities.end.time) == ('2027-01-28', '16:00', '16:30')


def test_my_plans_progress_without_a_recent_plan_reads_every_plan():
    import asyncio
    from types import SimpleNamespace as NS
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.planning_voice import PlanningVoiceFlow
    from app.personal_assistant.tool_boundary import TrustedToolContext
    flow = PlanningVoiceFlow(NS(current=None), calendar=CalendarVoiceWorkflow())
    ctx = TrustedToolContext('12', 'mine', 'ws', device_id='7', dialogue_ready=True)

    class Reader:
        async def execute(self, tool, args, *a, **kw):
            assert tool == 'plan.query'
            return NS(status='SUCCESS', data={'plans': [
                dict(id='40', user_id='12', title='Học bơi', status='active', progress_percent=25, sessions=[]),
                dict(id='41', user_id='12', title='Tập đàn', status='active', progress_percent=0, sessions=[])]})

    def ask(text):
        req = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
        analysis = native_tool_analysis(NativeToolCall('r', 'planning_query', json.dumps(dict(source='recent', attribute='progress'))),
                                        req, {'plan.query'}, controls=True)
        return asyncio.run(flow.native_operation(analysis, None, tool_context=ctx, adapter=Reader()))
    reply = ask('Kế hoạch của mình tiến độ sao rồi.')
    assert 'Học bơi, đang thực hiện, tiến độ 25%' in reply and 'Tập đàn' in reply
    assert 'tên gì' in ask('Kế hoạch vừa tạo tiến độ sao rồi.')
