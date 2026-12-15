import json
from types import SimpleNamespace
from app.models.llm import LLMRequest,NativeToolCall,ConversationKey
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis,native_tool_definitions,native_pending_turn
from app.services.calendar_voice import CalendarVoiceWorkflow


def test_task_native_completed_maps_to_existing_status_transition():
    request=LLMRequest(ConversationKey('2','fixture','3'),'t','Tôi đã hoàn thành công việc luyện đàn.','System',(),LLMSettings())
    analysis=native_tool_analysis(NativeToolCall('c','task_update_proposal',json.dumps({
        'target_query':'luyện đàn','status':'completed'})),request,{'task.update'},proposals=True,controls=True)
    assert analysis.operations[0].action=='set_status'
    assert analysis.operations[0].entities.status=='completed'


def test_task_ordinal_uses_one_explicit_quoted_name_when_model_omits_selector():
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',
        'Tôi đã hoàn thành buổi thứ 2 của kế hoạch "Luyện đàn mùa hè".','System',(),LLMSettings())
    analysis=native_tool_analysis(NativeToolCall('c','task_update_proposal',json.dumps({
        'query':'buổi thứ 2 của kế hoạch "Luyện đàn mùa hè"','status':'completed'})),
        request,{'task.update'},proposals=True,controls=True)
    op=analysis.operations[0]
    assert op.entities.target_query=='Luyện đàn mùa hè'
    assert op.planning['session_number']==2


def test_native_planning_type_metadata_alias_uses_existing_contract():
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',
        'Lập kế hoạch luyện đàn trong một tuần, 3 buổi, mỗi buổi 30 phút.','System',(),LLMSettings())
    result=native_tool_analysis(NativeToolCall('c','plan_create_proposal',json.dumps({
        'goal':'luyện đàn','planning_type':'date_range','session_count':3,'duration_minutes':30})),
        request,{'plan.create'},proposals=True,controls=True)
    assert result.operations[0].planning['planning_type']=='date_range'


def test_task_selection_snapshot_carries_choice_role_without_exposing_ids():
    workflow=CalendarVoiceWorkflow()
    context=SimpleNamespace(user_id='2',device_id='3',session_id='fixture')
    workflow._task_drafts[workflow._key(context)]={'created':workflow._now(),
        'update':{'transition':'complete'},'selection':(workflow._now(),'task',({'id':'11'},{'id':'12'}),None,{})}
    snap=workflow.stop_snapshot(context,'task')
    assert snap['state']=='SELECTING_TASK' and snap['selection_count']==2
    assert not any(value in ('11','12') for value in snap.values())


def pending_turn(text,kind='confirm'):
    snap={'domain':'task','operation':'task.update','state':'SELECTING_TASK','selection_count':2,'revision':'r1'}
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',text,'System',(),LLMSettings(),
        tools=native_tool_definitions({'task.update'},proposals=True,controls=True,pending=snap),tool_choice='required')
    return native_pending_turn(NativeToolCall('p','pending_response',json.dumps({'kind':kind,'evidence':text})),request,snap)


def test_task_ordinal_is_selection_not_confirmation():
    turn=pending_turn('Số 2')
    assert turn.kind=='correct' and turn.source_text=='Số 2'
    assert not turn.operations


def test_out_of_range_or_bare_consent_does_not_confirm_a_selection():
    assert pending_turn('Số 3').kind=='clarify'
    assert pending_turn('Đồng ý').kind=='clarify'


def test_task_deadline_label_uses_user_timezone():
    workflow=CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    label=workflow._task_details({'title':'Luyện đàn','due_at':'2026-12-11T23:30:00Z'},brief=True)
    assert '12/12/2026' in label


def test_native_plan_display_reference_is_resolved_against_owned_records():
    import asyncio
    from app.services.planning_voice import PlanningVoiceFlow
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',
        'Tiến độ kế hoạch luyện đàn là bao nhiêu?','System',(),LLMSettings())
    analysis=native_tool_analysis(NativeToolCall('q','planning_query',json.dumps({
        'query':'kế hoạch luyện đàn'})),request,{'plan.query'},controls=True)
    class Adapter:
        async def execute(self,tool,args,*pos,**kw):
            assert tool=='plan.query' and args.reference is None
            return SimpleNamespace(status='SUCCESS',data={'plans':[
                {'id':'88','user_id':'2','title':'luyện đàn','status':'completed',
                 'completed_sessions':3,'total_sessions':3,'progress_percent':100},
                {'id':'89','user_id':'2','title':'luyện hát','status':'active'}]})
    flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=CalendarVoiceWorkflow())
    reply=asyncio.run(flow.native_operation(analysis,None,
        tool_context=SimpleNamespace(user_id='2',device_id='3',session_id='fixture'),adapter=Adapter()))
    assert '3/3' in reply and '100%' in reply and 'luyện hát' not in reply
