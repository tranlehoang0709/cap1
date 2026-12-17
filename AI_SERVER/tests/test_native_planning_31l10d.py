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

def test_create_alias_keeps_explicit_goal_distinct_from_a_grounded_plan_name():
    a=analysis('Lập kế hoạch tên Capstone, mục tiêu học Python','plan_create_proposal',
        {'target_query':'Capstone','goal':'học Python'})
    assert a.operations[0].entities.goal=='học Python'
    assert a.operations[0].entities.title=='Capstone'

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


def test_invalid_native_goal_retains_other_fields_in_existing_planning_draft():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.personal_assistant.planning import PlanningEngine
    from app.personal_assistant.planning_engine import PlanningContext
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.services.live_local import handle_native_tool_calls
    async def run():
        key=ConversationKey('9','unit','6');session=SimpleNamespace(key=key,valid=True,delegation_token='fixture')
        engine=PlanningEngine(session,SimpleNamespace(read=AsyncMock(return_value=PlanningContext(key))))
        calendar=CalendarVoiceWorkflow();flow=PlanningVoiceFlow(engine,calendar=calendar)
        text='Lập kế hoạch học Python từ ngày 20/12/2026 đến ngày 26/12/2026, 5 buổi, mỗi buổi 60 phút.'
        req=LLMRequest(key,'partial',text,'System',(),LLMSettings(),tools=native_tool_definitions(ALLOWED,proposals=True,controls=True),tool_choice='required')
        call=NativeToolCall('c','plan_create_proposal',json.dumps({'goal':'tên hoàn toàn bịa đặt','title':'tên hoàn toàn bịa đặt',
            'start':'ngày 20/12/2026','end':'ngày 26/12/2026','session_count':5,'duration_minutes':60}))
        result=await handle_native_tool_calls(req,(call,),AudioContext(deadline=None),session=session,schedule=None,
            calendar_workflow=calendar,voice_session_id='ws',allowed_tools=ALLOWED,proposals=True,controls=True,planning_flow=flow)
        assert engine.current
        entities=engine.current.dialogue.analysis.operations[0].entities
        assert entities.goal is None and entities.title is None
        assert entities.session_count==5 and entities.duration_minutes==60
        assert entities.start.date=='2026-12-20' and entities.end.date=='2026-12-26'
        assert not result[0]['mutated']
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

def test_planning_query_renders_backend_utc_in_user_timezone_without_mutation():
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        seen=[]
        class Backend:
            async def execute(self,tool,*args,**kwargs):
                seen.append(tool)
                return SimpleNamespace(status='SUCCESS',data={'plans':[{'id':'1','title':'Python','status':'active',
                    'sessions':[{'session_number':1,'title':'Read','status':'pending',
                        'starts_at':'2026-12-31T17:30:00Z','ends_at':'2026-12-31T18:30:00Z'}]}]})
        flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=CalendarVoiceWorkflow())
        a=analysis('Xem các buổi của kế hoạch Python','planning_query',{'target_query':'Python','attribute':'sessions'})
        reply=await flow.native_operation(a,AudioContext(deadline=None),
            tool_context=TrustedToolContext('9','fixture','ws',device_id='6'),adapter=Backend())
        assert '01/01/2027 00:30' in reply and '01:30' in reply,reply
        assert seen==['plan.query']
    asyncio.run(run())

def test_required_pending_planning_patch_reuses_native_grounding_and_cannot_patch_other_domains():
    from app.personal_assistant.tool_registry import native_pending_turn
    pending={'domain':'planning','operation':'plan.create','state':'PLANNING_DRAFT','revision':1,
        'fields':{'goal':'Python'},'missing':['duration_minutes']}
    request=LLMRequest(ConversationKey('9','fixture','6'),'turn','Mỗi buổi 45 phút','System',(),LLMSettings(),
        tools=native_tool_definitions(ALLOWED,proposals=True,controls=True,pending=pending),tool_choice='required')
    call=NativeToolCall('patch','pending_response',json.dumps({'kind':'supplement',
        'planning_arguments':{'duration_minutes':45}}))
    turn=native_pending_turn(call,request,pending)
    assert turn.operations[0].entities.duration_minutes==45
    with pytest.raises(Exception):native_pending_turn(call,request,{**pending,'domain':'calendar'})
    invented=NativeToolCall('patch','pending_response',json.dumps({'kind':'supplement',
        'planning_arguments':{'duration_minutes':300}}))
    with pytest.raises(Exception):native_pending_turn(invented,request,pending)

def test_update_one_session_reuses_date_and_range_from_user_without_requiring_repeated_date_at_end():
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        calendar=CalendarVoiceWorkflow();seen=[]
        async def prepare(draft,*args,**kwargs):seen.append(draft['saved_plan']);return 'proposal'
        calendar._prepare_saved_plan=prepare
        flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=calendar)
        a=analysis('Đổi buổi thứ 1 của kế hoạch Yoga vào ngày 02/01/2027 từ 19 giờ đến 20 giờ',
            'plan_update_proposal',{'target_query':'Yoga','session_number':1,'session_evidence':'buổi thứ 1',
              'start':{'raw':'ngày 02/01/2027'},'end':{'raw':'20 giờ'}})
        reply=await flow.native_operation(a,AudioContext(deadline=None),
            tool_context=TrustedToolContext('9','fixture','ws',device_id='6'),adapter=SimpleNamespace(supports=lambda _:True))
        assert reply=='proposal' and seen[0]['session_number']==1,reply
        assert '2027-01-02T19:00' in seen[0]['starts_at']
        assert '2027-01-02T20:00' in seen[0]['ends_at']
        assert 'start_date' not in seen[0] and 'end_date' not in seen[0]
    asyncio.run(run())

def test_resize_proposal_reads_utc_slots_in_calendar_local_time():
    from tests.test_recurring_update import fixture
    async def run():
        flow,ctx,request,backend=fixture()
        draft={'saved_plan':{'reference':'Fixture','total_sessions':2,'additional_sessions':[
            {'starts_at':'2026-12-31T11:00:00Z','ends_at':'2026-12-31T11:45:00Z'}]}}
        flow._task_drafts[flow._key(ctx)]=draft
        async def prepare(*_):return {'pending_id':'fixture','preview':{
            'added_sessions':1,'removed_sessions':0,'moved_sessions':0,'moved_tasks':0,'conflicting_sessions':[]}}
        backend.saved_plan_update=prepare
        reply=await flow._prepare_saved_plan(draft,ctx,backend,request)
        assert '18 giờ' in reply and '18 giờ 45 phút' in reply,reply
        assert '11:00' not in reply and '+00:00' not in reply
    asyncio.run(run())

def test_editing_native_draft_title_does_not_replace_verified_activities_with_schema_defaults():
    from types import SimpleNamespace
    from app.personal_assistant.planning import PlanningEngine
    from app.personal_assistant.planning_engine import PlanningContext
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    async def run():
        key=ConversationKey('9','fixture','6')
        class Reader:
            async def read(self,session,period,request_context):return PlanningContext(key)
        engine=PlanningEngine(SimpleNamespace(key=key,valid=True),Reader())
        flow=PlanningVoiceFlow(engine,calendar=CalendarVoiceWorkflow())
        text='Lập kế hoạch ôn tập gồm đọc sách và luyện đàn, mỗi buổi 30 phút, chỉ buổi tối từ ngày 20/12/2026 đến ngày 26/12/2026'
        first=analysis(text,'plan_create_proposal',{'goal':'ôn tập','duration_minutes':30,
            'start':{'raw':'ngày 20/12/2026'},'end':{'raw':'ngày 26/12/2026'},
            'planning':{'planning_type':'date_range','required_period':'EVENING','required_period_evidence':'chỉ buổi tối',
                'activities':[{'title':'đọc sách'},{'title':'luyện đàn'}]}})
        await flow.native_operation(first,AudioContext(deadline=None),tool_context=None,adapter=None)
        second=analysis('Đổi tên bản nháp thành Ôn tập nâng cao','plan_create_proposal',{'title':'Ôn tập nâng cao'})
        await flow.native_operation(second,AudioContext(deadline=None),tool_context=None,adapter=None)
        assert [a.title for a in engine.current.schedule.activities]==['đọc sách','luyện đàn']
        assert len(engine.current.allocation.slots)==2
    asyncio.run(run())

def test_timed_update_without_session_scope_does_not_silently_become_a_date_only_update():
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        calendar=CalendarVoiceWorkflow();seen=[]
        async def prepare(*args,**kwargs):seen.append(args);return 'proposal'
        calendar._prepare_saved_plan=prepare
        flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=calendar)
        a=analysis('Đổi lịch kế hoạch Yoga vào ngày 02/01/2027 lúc 19 giờ','plan_update_proposal',
            {'target_query':'Yoga','start':{'raw':'ngày 02/01/2027 lúc 19 giờ','time':'19:00'}})
        reply=await flow.native_operation(a,AudioContext(deadline=None),
            tool_context=TrustedToolContext('9','fixture','ws',device_id='6'),adapter=SimpleNamespace(supports=lambda _:True))
        assert not seen and 'giờ' in reply
    asyncio.run(run())

def test_native_planning_read_failure_has_a_terminal_reply_without_destroying_a_draft():
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    async def run():
        draft=object();engine=SimpleNamespace(current=draft)
        flow=PlanningVoiceFlow(engine,calendar=CalendarVoiceWorkflow())
        class Backend:
            async def execute(self,*args,**kwargs):raise PermissionError('fixture expired')
        a=analysis('Xem kế hoạch Python','planning_query',{'target_query':'Python'})
        reply=await flow.native_operation(a,AudioContext(deadline=None),tool_context=None,adapter=Backend())
        assert reply and engine.current is draft
    asyncio.run(run())

def test_native_plan_reference_reuses_verified_read_identity_and_rejects_ambiguous_context():
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        ctx=TrustedToolContext('9','fixture','ws',device_id='6',dialogue_ready=True)
        calendar=CalendarVoiceWorkflow();seen=[]
        calendar.remember_recent_query(ctx,'plan',[{'id':'1','title':'Old name'}])
        class Backend:
            def supports(self,_):return True
            async def execute(self,*args,**kwargs):return SimpleNamespace(status='SUCCESS',data={'plans':[
                {'id':'1','user_id':'9','title':'Verified current name','status':'active'}]})
        async def prepare(draft,*args,**kwargs):seen.append(draft['saved_plan']);return 'proposal'
        calendar._prepare_saved_plan=prepare
        flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=calendar)
        a=analysis('Đổi tên kế hoạch đó thành Kế hoạch mới','plan_update_proposal',
            {'reference_text':'đó','title':'Kế hoạch mới'})
        assert await flow.native_operation(a,AudioContext(deadline=None),tool_context=ctx,adapter=Backend())=='proposal'
        assert seen[0]['plan_id']=='1' and seen[0]['reference']=='Verified current name'
        calendar._task_drafts.clear()
        rearrange=analysis('Xếp lại kế hoạch đó vào buổi tối','plan_update_proposal',
            {'reference_text':'đó','reschedule_requested':True,'preferred_period':'EVENING'})
        assert await flow.native_operation(rearrange,AudioContext(deadline=None),tool_context=ctx,adapter=Backend())=='proposal'
        assert seen[-1]['plan_id']=='1' and seen[-1]['reference']=='Verified current name'
        calendar._task_drafts.clear();calendar.remember_recent_query(ctx,'plan',[{'id':'1'},{'id':'2'}]);seen.clear()
        reply=await flow.native_operation(a,AudioContext(deadline=None),tool_context=ctx,adapter=Backend())
        assert not seen and 'chọn' in reply
    asyncio.run(run())

def test_query_day_scope_uses_local_session_dates_instead_of_returning_other_days():
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        seen=[]
        class Backend:
            async def execute(self,tool,args,*rest,**kwargs):
                seen.append(args)
                return SimpleNamespace(status='SUCCESS',data={'plans':[{'id':'1','title':'Python','status':'active',
                    'sessions':[{'session_number':1,'title':'In scope','status':'pending','starts_at':'2026-12-31T17:30:00Z','ends_at':'2026-12-31T18:00:00Z'},
                        {'session_number':2,'title':'Other day','status':'pending','starts_at':'2027-01-01T17:30:00Z','ends_at':'2027-01-01T18:00:00Z'}]}]})
        flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=CalendarVoiceWorkflow())
        a=analysis('Xem các buổi chưa xong của kế hoạch Python ngày 01/01/2027','planning_query',
            {'target_query':'Python','attribute':'unfinished','period_text':'ngày 01/01/2027'})
        reply=await flow.native_operation(a,AudioContext(deadline=None),
            tool_context=TrustedToolContext('9','fixture','ws',device_id='6'),adapter=Backend())
        assert 'In scope' in reply and 'Other day' not in reply,reply
        assert seen[0].include_sessions is True
    asyncio.run(run())

def test_unscheduled_plan_task_due_time_is_labelled_as_deadline_not_event_start():
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        class Backend:
            async def execute(self,*args,**kwargs):return SimpleNamespace(status='SUCCESS',data={'plans':[
                {'id':'1','title':'Python','status':'active','sessions':[{'session_number':1,'title':'Read',
                    'status':'pending','due_at':'2026-12-31T17:30:00Z'}]}]})
        flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=CalendarVoiceWorkflow())
        a=analysis('Xem các buổi kế hoạch Python','planning_query',{'target_query':'Python','attribute':'sessions'})
        reply=await flow.native_operation(a,AudioContext(deadline=None),
            tool_context=TrustedToolContext('9','fixture','ws',device_id='6'),adapter=Backend())
        assert 'hạn 01/01/2027 00:30' in reply and 'đến' not in reply,reply
    asyncio.run(run())


# Real Gemma fills scope_text with its own words although the user named no lesson.
@pytest.mark.parametrize('text,values',[
    ('Đổi kế hoạch học vẽ mỗi buổi thành 45 phút.',{'duration_minutes':45}),
    ('Dời hạn kế hoạch học vẽ đến ngày 28 tháng 2 năm 2027.',{'deadline':'28 tháng 2 năm 2027'}),
])
def test_an_invented_whole_plan_scope_is_replaced_by_the_user_words(text,values):
    a=analysis(text,'plan_update_proposal',{'target_query':'học vẽ','scope_text':'toàn bộ kế hoạch',**values})
    assert a.operations[0].planning['scope_text']==text
    assert 'session_number' not in a.operations[0].planning


@pytest.mark.parametrize('text',[
    'Dời buổi thứ hai của kế hoạch học vẽ sang ngày 3 tháng 2.',
    'Đổi buổi cuối của kế hoạch học vẽ sang ngày 20 tháng 2.',
    'Dời buổi này của kế hoạch học vẽ sang ngày 3 tháng 2.',
])
def test_an_invented_scope_never_widens_a_change_to_one_lesson(text):
    with pytest.raises(Exception):
        analysis(text,'plan_update_proposal',{'target_query':'học vẽ','scope_text':'toàn bộ kế hoạch'})


# Real Gemma quotes the plan once with and once without the word "kế hoạch".
def test_a_reference_with_the_plan_word_is_the_same_plan():
    a=analysis('Đổi tên kế hoạch học vẽ thành học tranh màu.','plan_update_proposal',
        {'target_query':'học vẽ','reference_text':'kế hoạch học vẽ','title':'học tranh màu'})
    assert a.operations[0].entities.target_query=='học vẽ'
    assert a.operations[0].entities.title=='học tranh màu'


def test_a_reference_to_another_plan_still_conflicts():
    with pytest.raises(Exception):
        analysis('Đổi tên kế hoạch học vẽ hay kế hoạch tập đàn thành học tranh màu.','plan_update_proposal',
            {'target_query':'học vẽ','reference_text':'kế hoạch tập đàn','title':'học tranh màu'})


# A whole-plan scope the user never said is dropped, so the server asks instead of guessing.
@pytest.mark.parametrize('extra',[{},{'cancel_scope':'remaining'}])
def test_an_invented_delete_scope_is_dropped_and_asked_about(extra):
    a=analysis('Tôi muốn xóa kế hoạch học tranh màu.','plan_delete_proposal',
        {'target_query':'học tranh màu','scope_text':'toàn bộ kế hoạch',**extra})
    planning=a.operations[0].planning or {}
    assert a.operations[0].action=='cancel' and a.operations[0].entities.target_query=='học tranh màu'
    assert not {'scope_text','cancel_scope','session_number'}&set(planning)


def test_the_year_repeated_by_the_model_is_accepted_for_the_start():
    text = 'Lập kế hoạch học đàn từ ngày 1 tháng 2 đến ngày 14 tháng 2 năm 2027.'
    a = analysis(text, 'plan_create_proposal', {'goal': 'học đàn',
                 'start': 'ngày 1 tháng 2 năm 2027', 'end': 'ngày 14 tháng 2 năm 2027'})
    entities = a.operations[0].entities
    assert entities.start.raw == 'ngày 1 tháng 2' and '2027' in entities.end.raw
    with pytest.raises(ValueError):
        analysis(text, 'plan_create_proposal', {'goal': 'học đàn', 'start': 'ngày 1 tháng 2 năm 2029'})


def test_a_question_about_which_sessions_a_plan_has_lists_them():
    # Web 17/12: "kế hoạch tập đàn gồm những buổi nào" answered only "0/4 buổi hoàn thành".
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        class Backend:
            async def execute(self,tool,*args,**kwargs):
                return SimpleNamespace(status='SUCCESS',data={'plans':[{'id':'1','title':'tập đàn','status':'active',
                    'completed_sessions':0,'total_sessions':1,'sessions':[{'session_number':1,'title':'tập đàn',
                    'status':'scheduled','starts_at':'2026-12-20T13:00:00Z','ends_at':'2026-12-20T14:00:00Z'}]}]})
        flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=CalendarVoiceWorkflow())
        a=analysis('kế hoạch tập đàn gồm những buổi nào','planning_query',{'target_query':'tập đàn'})
        reply=await flow.native_operation(a,AudioContext(deadline=None),
            tool_context=TrustedToolContext('9','fixture','ws',device_id='6'),adapter=Backend())
        assert 'buổi 1' in reply and '20/12/2026 20:00' in reply and 'chưa làm' in reply,reply
    asyncio.run(run())
