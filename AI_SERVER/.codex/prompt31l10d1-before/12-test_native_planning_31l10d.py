import json
import asyncio
from dataclasses import replace
import pytest
from app.models.llm import ConversationKey,LLMRequest,NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_definitions,native_tool_analysis

ALLOWED={'schedule.query','plan.query','plan.create','plan.update','plan.cancel','planning.commit'}
def analysis(text,name,args):
    request=LLMRequest(ConversationKey('9','fixture','6'),'turn',text,'System',(),LLMSettings())
    request=replace(request,tools=native_tool_definitions(ALLOWED,proposals=True,controls=True),tool_choice='required')
    return native_tool_analysis(NativeToolCall('c',name,json.dumps(args,ensure_ascii=False)),request,ALLOWED,proposals=True,controls=True)

def test_planning_crud_catalog_requires_authorized_capability():
    names={t['function']['name'] for t in native_tool_definitions(ALLOWED,proposals=True,controls=True)}
    assert {'plan_create_proposal','planning_query','plan_update_proposal','plan_delete_proposal'}<=names
    assert 'plan_create_proposal' not in {t['function']['name'] for t in native_tool_definitions({'plan.query'},proposals=True)}

def test_native_create_keeps_session_count_separate_from_weekly_frequency():
    a=analysis('Lập kế hoạch học Python 5 buổi, mỗi buổi 60 phút, chỉ buổi tối từ ngày 20/12/2026 đến ngày 26/12/2026',
        'plan_create_proposal',{'goal':'học Python','session_count':5,'duration_minutes':60,
         'start':{'raw':'ngày 20/12/2026'},'end':{'raw':'ngày 26/12/2026'},
         'planning':{'planning_type':'date_range','required_period':'EVENING','required_period_evidence':'chỉ buổi tối'}})
    assert a.operations[0].entities.session_count==5
    assert a.operations[0].entities.sessions_per_week is None

@pytest.mark.parametrize('field,value',[('goal','tên bịa'),('session_count',40),('duration_minutes',300)])
def test_create_rejects_invented_information(field,value):
    with pytest.raises(Exception):analysis('Lập kế hoạch học Python 5 buổi, mỗi buổi 60 phút','plan_create_proposal',{'goal':'học Python','session_count':5,'duration_minutes':60,field:value})

def test_update_separates_saved_target_and_new_values():
    a=analysis('Đổi tên kế hoạch học Python thành Python nâng cao','plan_update_proposal',
        {'target_query':'học Python','title':'Python nâng cao'})
    assert a.operations[0].entities.target_query=='học Python'
    assert a.operations[0].entities.title=='Python nâng cao'

def test_cancel_scope_is_quoted_and_not_assumed():
    a=analysis('Hủy phần còn lại của kế hoạch học Python','plan_delete_proposal',
        {'target_query':'học Python','scope_text':'phần còn lại'})
    assert a.operations[0].action=='cancel'
    assert a.operations[0].planning['scope_text']=='phần còn lại'
    with pytest.raises(Exception):analysis('Hủy kế hoạch học Python','plan_delete_proposal',{'target_query':'học Python','scope_text':'phần còn lại'})

def test_planning_proposal_schema_has_no_unresolved_refs():
    tool=next(t for t in native_tool_definitions(ALLOWED,proposals=True) if t['function']['name']=='plan_create_proposal')
    assert '$ref' not in json.dumps(tool)

def test_recorded_native_create_aliases_reuse_grounding_and_dates():
    a=analysis('Lập kế hoạch Python 5 buổi, mỗi buổi 45 phút, chỉ buổi tối, từ ngày 20/12/2026 đến ngày 26/12/2026',
        'plan_create_proposal',{'target_query':'Python','session_count':5,'duration_minutes':45,
         'period_text':'từ ngày 20/12/2026 đến ngày 26/12/2026',
         'planning':{'planning_type':'date_range','required_period':'buổi tối'}})
    e=a.operations[0].entities
    assert e.goal=='Python' and e.start.date=='2026-12-20' and e.end.date=='2026-12-26'
    assert a.operations[0].planning['required_period']=='EVENING'

def test_native_multiturn_reuses_engine_and_preserves_verified_goal_and_count():
    from types import SimpleNamespace
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.personal_assistant.planning import PlanningEngine
    from app.personal_assistant.planning_engine import PlanningContext
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.audio_context import AudioContext
    async def run():
        key=ConversationKey('9','fixture','6')
        class Reader:
            async def read(self,session,period,request_context):return PlanningContext(key)
        engine=PlanningEngine(SimpleNamespace(key=key,valid=True),Reader())
        flow=PlanningVoiceFlow(engine,calendar=CalendarVoiceWorkflow())
        async def turn(text,args):
            a=analysis(text,'plan_create_proposal',args)
            return await flow.native_operation(a,AudioContext(deadline=None),tool_context=None,adapter=None)
        reply=await turn('Lập kế hoạch học Python',{'goal':'học Python'})
        assert engine.current and 'bao nhiêu buổi' in reply
        await turn('5 buổi từ ngày 20/12/2026 đến ngày 26/12/2026',{'session_count':5,'start':{'raw':'ngày 20/12/2026'},'end':{'raw':'ngày 26/12/2026'}})
        reply=await turn('Mỗi buổi 60 phút, chỉ buổi tối',{'duration_minutes':60,'planning':{'planning_type':'date_range','required_period':'EVENING','required_period_evidence':'chỉ buổi tối'}})
        draft=engine.current
        assert draft.dialogue.analysis.operations[0].entities.goal=='học Python'
        assert len(draft.allocation.slots)==5 and draft.allocation.feasible,reply
        assert draft.dialogue.confirmation=='UNCONFIRMED'
        assert all(s.interval.start.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).hour>=18 for s in draft.allocation.slots)
    asyncio.run(run())

def test_planning_create_requires_linked_event_readback():
    from app.personal_assistant.planning_context import PlanningContextReader,PlanningCommitError
    from types import SimpleNamespace
    with pytest.raises(PlanningCommitError):
        PlanningContextReader.verified_events(SimpleNamespace(sessions=[('fixture',None,None)]),{'plan_id':'1','events':[]})

def test_saved_plan_conflict_needs_explicit_conflict_acceptance():
    from tests.test_recurring_update import fixture
    from types import SimpleNamespace
    async def run():
        flow,ctx,request,backend=fixture()
        flow._task_drafts[flow._key(ctx)]={'created':flow._now(),'saved_plan':{'reference':'fixture'},
            'pending_id':'fixture','preview':{'conflicting_sessions':['one'],'id':'1'}}
        called=[]
        async def write(*args):called.append(args)
        backend.saved_plan_update=write
        reply=await flow.continue_task_creation('Xác nhận',ctx,backend,request,other_pending=False)
        assert not called and 'trùng' in reply
    asyncio.run(run())

def test_resize_proposes_only_additional_slots_and_preserves_existing_ids():
    from types import SimpleNamespace
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.personal_assistant.planning import PlanningEngine
    from app.personal_assistant.planning_engine import PlanningContext
    async def run():
        key=ConversationKey('9','fixture','6')
        class Reader:
            async def read(self,session,period,request_context):return PlanningContext(key)
        engine=PlanningEngine(SimpleNamespace(key=key,valid=True),Reader())
        snapshot={'id':'1','title':'fixture','start':'2026-12-20','end':'2026-12-26','inclusive_end':True,
          'sessions':[{'task_id':'11','number':1,'title':'fixture','status':'completed','progress_percent':100,'event':{'id':'21','start_at':'2026-12-20T19:00:00+07:00','end_at':'2026-12-20T20:00:00+07:00'}}]}
        slots,remove,reason=await engine.resize_saved(snapshot,3,reference=datetime(2026,12,6,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),zone=ZoneInfo('Asia/Ho_Chi_Minh'),request_context=None)
        assert not reason and len(slots)==2 and not remove
        assert all('task_id' not in slot for slot in slots)
        slots,remove,reason=await engine.resize_saved(snapshot,0,reference=datetime(2026,12,6,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),zone=ZoneInfo('Asia/Ho_Chi_Minh'),request_context=None)
        assert reason and not slots and not remove
    asyncio.run(run())

def test_reschedule_explicit_period_does_not_require_unrelated_sleep_habits():
    from types import SimpleNamespace
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.personal_assistant.planning import PlanningEngine
    from app.personal_assistant.planning_engine import PlanningContext
    async def run():
        key=ConversationKey('9','fixture','6')
        class Reader:
            async def read(self,session,period,request_context,**kwargs):return PlanningContext(key)
        engine=PlanningEngine(SimpleNamespace(key=key,valid=True),Reader())
        snapshot={'id':'1','title':'fixture','start':'2026-12-20','end':'2026-12-26','inclusive_end':True,
          'sessions':[{'task_id':'11','number':1,'title':'fixture','status':'partial','progress_percent':40,
            'due_at':'2026-12-20T13:00:00Z','event':{'id':'21','start_at':'2026-12-20T12:00:00Z','end_at':'2026-12-20T13:00:00Z'}}]}
        slots,reason=await engine.reschedule_saved(snapshot,reference=datetime(2026,12,6,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),
            zone=ZoneInfo('Asia/Ho_Chi_Minh'),required_period='EVENING',request_context=None)
        assert reason is None and len(slots)==1,reason
        assert slots[0]['task_id']=='11'
    asyncio.run(run())
