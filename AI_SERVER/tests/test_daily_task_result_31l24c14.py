import json
import pytest
from app.models.llm import LLMRequest, NativeToolCall, ConversationKey
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis
from app.personal_assistant.tool_contracts import TaskChanges


def test_native_negative_result_uses_status_workflow_not_general_update():
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',
        'Tôi xác nhận không hoàn thành buổi luyện đàn hôm nay.','System',(),LLMSettings())
    result=native_tool_analysis(NativeToolCall('q','task_update_proposal',json.dumps({
        'target_query':'luyện đàn','status':'not_completed','period_text':'hôm nay'})),
        request,{'task.update'},proposals=True,controls=True)
    op=result.operations[0]
    assert op.action=='set_status' and op.entities.status=='not_completed'
    assert op.entities.start.raw=='hôm nay'


def test_negative_result_reuses_existing_confirmed_task_changes_contract():
    assert TaskChanges(transition='not_completed').transition=='not_completed'


@pytest.mark.parametrize('period_text',['ngày 11/12/2026 lúc 08:00','ngày 11/12/2026'])
def test_named_task_day_and_clock_are_independent_lookup_constraints(period_text):
    import asyncio
    from types import SimpleNamespace
    from app.services.calendar_voice import CalendarVoiceWorkflow
    async def run():
        text='Tôi đã hoàn thành buổi luyện đàn ngày 11/12/2026 lúc 08:00.'
        request=LLMRequest(ConversationKey('2','fixture','3'),'t',text,'System',(),LLMSettings())
        op=native_tool_analysis(NativeToolCall('q','task_update_proposal',json.dumps({
            'target_query':'luyện đàn','status':'completed','period_text':period_text})),
            request,{'task.update'},proposals=True,controls=True).operations[0]
        workflow=CalendarVoiceWorkflow()
        seen=[]
        async def read(args,*rest):
            seen.append(args)
            return SimpleNamespace(status='NOT_FOUND',data={})
        workflow._read_task_tool=read
        await workflow.start_task_update(text,SimpleNamespace(user_id='2',device_id='3',session_id='fixture'),
            SimpleNamespace(supports=lambda _:True),None,operation=op)
        assert len(seen)==1 and seen[0].start_time=='08:00'
        assert seen[0].start_at.startswith('2026-12-11T00:00:00')
    asyncio.run(run())


def test_progress_reference_can_contain_the_exact_owned_plan_title():
    import asyncio
    from types import SimpleNamespace
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.planning_voice import PlanningVoiceFlow
    text='Tiến độ kế hoạch luyện đàn là bao nhiêu?'
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',text,'System',(),LLMSettings())
    op=native_tool_analysis(NativeToolCall('q','planning_query',json.dumps({
        'query':'tiến độ kế hoạch luyện đàn'})),request,{'plan.query'},controls=True)
    class Adapter:
        async def execute(self,*args,**kw):
            return SimpleNamespace(status='SUCCESS',data={'plans':[{
                'id':'1','user_id':'2','title':'luyện đàn','status':'active','total_sessions':3,'completed_sessions':1,'progress_percent':33}]})
    flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=CalendarVoiceWorkflow())
    reply=asyncio.run(flow.native_operation(op,None,
        tool_context=SimpleNamespace(user_id='2',device_id='3',session_id='fixture'),adapter=Adapter()))
    assert '1/3' in reply and '33%' in reply


def test_task_review_delivery_uses_backend_question_without_an_event_start():
    import asyncio
    from types import SimpleNamespace
    from app.services.reminder_voice import ReminderNotifyConsumer
    async def run():
        requests=[]
        async def synthesize(request,context):
            requests.append(request)
            if False: yield
        class Adapter:
            async def reminder_exchange(self,*args):
                return {'item':{'delivery_id':'1','title':'Task','kind':'task_result',
                    'message':'Bạn đã hoàn thành công việc này chưa?','starts_at':None},'grant':'unit-grant'}
        session=SimpleNamespace(valid=True,key=ConversationKey('2','fixture','3'))
        orch=SimpleNamespace(reminder_adapter=Adapter(),tts=SimpleNamespace(synthesize=synthesize),tts_config=SimpleNamespace())
        consumer=ReminderNotifyConsumer(session,orch,None,SimpleNamespace(correlation_id='t'),'',lambda:True)
        await consumer._one()
        assert len(requests)==1 and requests[0].text=='Bạn đã hoàn thành công việc này chưa?'
    asyncio.run(run())


def test_task_session_number_reuses_grounded_session_contract():
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',
        'Tôi hoàn thành buổi thứ hai kế hoạch luyện đàn.','System',(),LLMSettings())
    result=native_tool_analysis(NativeToolCall('q','task_update_proposal',json.dumps({
        'target_query':'luyện đàn','status':'completed','session_number':2,'session_evidence':'buổi thứ hai'})),
        request,{'task.update'},proposals=True,controls=True)
    assert result.operations[0].planning['session_number']==2


def test_sparse_ordinal_uses_user_words_and_never_a_model_invented_day():
    text='Tôi hoàn thành buổi thứ ba kế hoạch luyện đàn.'
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',text,'System',(),LLMSettings())
    result=native_tool_analysis(NativeToolCall('q','task_update_proposal',json.dumps({
        'status':'completed','session_number':3,'period_text':'hôm nay'})),
        request,{'task.update'},proposals=True,controls=True)
    op=result.operations[0]
    assert op.planning['session_number']==3 and op.planning['lookup_from_source']
    assert op.entities.start.raw==text and 'hôm nay' not in op.entities.start.raw
    assert op.entities.target_query in text


def test_weekday_or_total_count_cannot_become_a_session_ordinal():
    import pytest
    for text in ('Tôi hoàn thành luyện đàn thứ ba.','Kế hoạch luyện đàn có tổng cộng ba buổi.'):
        request=LLMRequest(ConversationKey('2','fixture','3'),'t',text,'System',(),LLMSettings())
        with pytest.raises(ValueError):
            native_tool_analysis(NativeToolCall('q','task_update_proposal',json.dumps({
                'target_query':'luyện đàn','status':'completed','session_number':3})),request,{'task.update'},proposals=True,controls=True)


def test_task_query_alias_and_ordinal_share_existing_lookup_contract():
    text='Tôi đã hoàn thành buổi thứ ba của kế hoạch luyện đàn.'
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',text,'System',(),LLMSettings())
    result=native_tool_analysis(NativeToolCall('q','task_update_proposal',json.dumps({
        'query':'buổi thứ ba của kế hoạch luyện đàn','status':'completed'})),
        request,{'task.update'},proposals=True,controls=True)
    assert result.operations[0].planning['session_number']==3
    assert result.operations[0].entities.target_query=='buổi thứ ba của kế hoạch luyện đàn'
