from dataclasses import replace
from datetime import datetime,time
from zoneinfo import ZoneInfo
import pytest
from tests.test_native_planning_31l10d import analysis
from tests.test_planning_engine import plan,CTX,Schedule,PlanningContext,KEY
from app.personal_assistant.planning_semantic import _dates
from app.personal_assistant.schema import Temporal


@pytest.mark.parametrize('sleep,expected',[
    ('đi ngủ lúc 23 giờ','23:00'),
    ('không đi ngủ lúc 23 giờ',None),
    ('đi ngủ lúc 23 giờ hoặc đi ngủ lúc 22 giờ',None),
])
def test_explicit_routine_evidence_is_not_lost_when_native_omits_sleep_field(sleep,expected):
    from app.personal_assistant.planning_semantic import PlanningSemantic,_PlanningDetails
    from datetime import time
    text='Lập kế hoạch học đàn trong một tuần. Tôi thức dậy lúc 6 giờ sáng và '+sleep+'.'
    native=analysis(text,'plan_create_proposal',{'title':'học đàn'})
    from app.personal_assistant.schema import Interpretation
    native=Interpretation(scope='pa',operations=native.operations)
    details=_PlanningDetails(planning_type='date_range')
    _,schedule=PlanningSemantic.validate_proposal(native,details,text,
        datetime(2026,12,15,12,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),'Asia/Ho_Chi_Minh','fixture')
    assert schedule.sleep_time==(time.fromisoformat(expected) if expected else None)


def test_window_withdrawal_keeps_user_clause_when_native_quote_omits_verb():
    from app.personal_assistant.planning_semantic import _window_withdrawal
    text='Bỏ yêu cầu chỉ xếp từ 5 giờ đến 6 giờ sáng, đổi sang buổi chiều.'
    assert _window_withdrawal('yêu cầu chỉ xếp từ 5 giờ đến 6 giờ sáng',text)==text.split(',')[0]


@pytest.mark.parametrize('source,evidence',[
    ('Giữ yêu cầu chỉ xếp từ 5 giờ đến 6 giờ sáng.','yêu cầu chỉ xếp từ 5 giờ đến 6 giờ sáng'),
    ('Đổi sang buổi chiều.','Bỏ khung giờ cũ'),
    ('Bỏ yêu cầu chỉ xếp từ 5 giờ đến 6 giờ sáng. Bỏ yêu cầu chỉ xếp từ 5 giờ đến 6 giờ sáng.',
     'Bỏ yêu cầu chỉ xếp từ 5 giờ đến 6 giờ sáng'),
])
def test_window_withdrawal_rejects_missing_ambiguous_or_nonwithdrawal_evidence(source,evidence):
    from app.personal_assistant.planning_semantic import _window_withdrawal
    from app.personal_assistant.understanding import UnderstandingError
    with pytest.raises(UnderstandingError):
        _window_withdrawal(evidence,source)


def test_time_only_required_window_inherits_exact_user_day_and_period():
    from app.personal_assistant.planning_semantic import _window,_WindowEvidence
    source='Trong ngày 20/12/2026, chỉ xếp từ 5 giờ đến 6 giờ sáng.'
    item=_WindowEvidence(evidence='chỉ xếp từ 5 giờ đến 6 giờ sáng',start='5 giờ',end='6 giờ sáng')
    result=_window(item,source,datetime(2026,12,15,12,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),exclusion=False)
    assert result.start.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).isoformat()=='2026-12-20T05:00:00+07:00'
    assert result.end.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).isoformat()=='2026-12-20T06:00:00+07:00'


@pytest.mark.parametrize('raw,start,end',[
    ('trong một tháng','2026-12-10','2027-01-09'),
    ('trong 2 tháng','2026-12-10','2027-02-09'),
    ('trong ba tuần','2026-12-10','2026-12-30'),
    ('trong 5 ngày','2026-12-10','2026-12-14'),
])
def test_relative_duration_preserves_calendar_bounds(raw,start,end):
    reference=datetime(2026,12,10,12,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
    assert _dates(Temporal(raw=raw),reference).date==start
    assert _dates(Temporal(raw=raw),reference,is_end=True).date==end


def test_missing_native_period_is_recovered_from_original_planning_evidence():
    result=analysis('Lập kế hoạch học nhạc trong một tháng, tổng cộng 10 buổi, mỗi buổi 60 phút.',
        'plan_create_proposal',{'goal':'học nhạc','session_count':10,'duration_minutes':60})
    fields=result.operations[0].entities
    assert fields.start and fields.end and fields.start.date and fields.end.date
    assert fields.start.raw==fields.end.raw=='trong một tháng'


@pytest.mark.parametrize('planning_type',['goal','daily'])
def test_explicit_relative_period_is_not_lost_by_model_planning_subtype(planning_type):
    result=analysis('Lập kế hoạch học nhạc trong một tháng, tổng cộng 10 buổi, mỗi buổi 60 phút.',
        'plan_create_proposal',{'goal':'học nhạc','planning':{'planning_type':planning_type},'session_count':10,'duration_minutes':60})
    fields=result.operations[0].entities
    assert fields.start and fields.end and fields.start.date and fields.end.date


def test_plan_alias_is_normalized_before_becoming_a_draft_title():
    result=analysis('Lập kế hoạch học nhạc trong một tháng, tổng cộng 10 buổi, mỗi buổi 60 phút.',
        'plan_create_proposal',{'goal':'học nhạc','target_query':'Lịch học nhạc','session_count':10,'duration_minutes':60})
    assert result.operations[0].entities.title=='học nhạc'


def test_calendar_context_selector_does_not_replace_plan_goal_as_name():
    result=analysis('Lập kế hoạch học nhạc trong một tháng, tự sắp xếp theo lịch rảnh của tôi.',
        'plan_create_proposal',{'goal':'học nhạc','target_query':'lịch rảnh của tôi'})
    assert result.operations[0].entities.title=='học nhạc'


def test_native_plan_type_alias_uses_existing_nested_contract():
    result=analysis('Lập kế hoạch học nhạc trong một tháng, tổng cộng 10 buổi, mỗi buổi 60 phút.',
        'plan_create_proposal',{'goal':'học nhạc','plan_type':'deadline','session_count':10,'duration_minutes':60})
    assert result.operations[0].entities.end.date


def test_conflicting_plan_type_alias_is_rejected():
    with pytest.raises(ValueError):
        analysis('Lập kế hoạch học nhạc trong một tháng.', 'plan_create_proposal',
            {'goal':'học nhạc','plan_type':'deadline','planning':{'planning_type':'daily'}})


def test_soft_preference_does_not_invent_missing_bedtime():
    result=plan(context=replace(CTX,sleep_time=None),preferred_period='AFTERNOON',session_count=1)
    assert result.missing==('sleep_time',)
    assert not result.slots


def test_required_period_cannot_erase_known_bedtime():
    result=plan(Schedule('date_range',required_period='EVENING'),context=replace(CTX,sleep_time=time(19)),
        session_count=1,duration_minutes=120)
    assert not result.feasible and not result.slots


def test_partial_awake_bound_is_preserved_in_explicit_period():
    result=plan(Schedule('date_range',required_period='MORNING'),
        context=PlanningContext(KEY,wake_time=time(10)),session_count=1,duration_minutes=60)
    assert result.feasible
    assert result.slots[0].interval.start.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).hour==10


def test_long_soft_preference_fallback_stays_inside_known_awake_window():
    result=plan(context=replace(CTX,wake_time=time(6),sleep_time=time(22)),
        preferred_period='AFTERNOON',session_count=1,duration_minutes=270)
    assert result.feasible and result.preference_misses
    start=result.slots[0].interval.start.astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    end=result.slots[0].interval.end.astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    assert start.hour>=6 and end.hour<=22


def test_known_overnight_routine_remains_supported():
    result=plan(Schedule('date_range',wake_time=time(20),sleep_time=time(2)),
        session_count=1,duration_minutes=120)
    assert result.feasible
    start=result.slots[0].interval.start.astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    end=result.slots[0].interval.end.astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    assert start.hour>=20 or (start.hour<2 and end.hour<=2)


def test_memory_preferences_are_not_daily_awake_constraints():
    from app.models.backend import DevicePersonalMemoryResult
    from app.personal_assistant.planning_context import _memory
    facts=_memory(DevicePersonalMemoryResult(saved=False,name=None,residence=None,items=[
        {'key':'habit.item.wake','value':'thức dậy lúc 6 giờ sáng'},
        {'key':'habit.item.sleep','value':'đi ngủ lúc 10 giờ tối'},
        {'key':'preference.item.like','value':'thức dậy lúc 1 giờ sáng'},
    ]))
    assert facts['wake_time']==time(6) and facts['sleep_time']==time(22)
    assert len(facts['habits'])==2 and len(facts['preferences'])==1


def test_structured_habit_clock_and_activity():
    from app.models.backend import DevicePersonalMemoryResult
    from app.personal_assistant.planning_context import _memory
    key = 'habit.item.wake'
    facts = _memory(DevicePersonalMemoryResult(saved=False, name=None, residence=None,
        items=[{'key':key,'value':'Thức dậy lúc 6 giờ sáng'}],
        habitMetadata={key:{'activity':'Thức dậy','time':'06:00:00','period':'MORNING','frequency':'DAILY'}}))
    assert facts['wake_time'] == time(6)
    habit, = facts['habits']
    assert (habit.content, habit.time, habit.frequency) == ('Thức dậy',time(6),'DAILY')
    from tests.test_planning_engine import at, interval
    meditation = replace(habit, content='Thiền', key='habit.item.meditation')
    ctx = replace(CTX, habits=(meditation,), wake_time=facts['wake_time'])
    assert plan(context=ctx, habit=meditation, goal='Thiền').slots[0].interval.start == at(1,6)
    busy = replace(ctx, busy=(interval(1,6,7),))
    assert plan(context=busy, habit=meditation, goal='Thiền').slots[0].interval.start >= at(1,7)


def test_conflicting_habit_times_require_clarification():
    from app.models.backend import DevicePersonalMemoryResult
    from app.personal_assistant.planning_context import _memory
    facts=_memory(DevicePersonalMemoryResult(saved=False,name=None,residence=None,items=[
        {'key':'habit.item.first','value':'thức dậy lúc 6 giờ sáng'},
        {'key':'habit.item.second','value':'thức dậy lúc 7 giờ sáng'},
    ]))
    assert facts['wake_time'] is None


def test_calendar_month_rollover_uses_actual_month_length():
    reference=datetime(2027,1,31,12,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
    assert _dates(Temporal(raw='trong một tháng'),reference,is_end=True).date=='2027-02-27'


@pytest.mark.parametrize('raw,expected',[
    ('12g tối',time(0)),('12 giờ đêm',time(0)),('00:00',time(0)),
    ('12 giờ trưa',time(12)),('11 giờ tối',time(23)),
])
def test_bedtime_clock_keeps_midnight_distinct_from_noon(raw,expected):
    from app.personal_assistant.planning_semantic import _clock
    assert _clock(raw)==expected


def test_pending_bedtime_shorthand_uses_user_clock_not_model_paraphrase():
    import json
    from tests.test_native_planning_31l10d import ALLOWED,ConversationKey,LLMRequest,NativeToolCall,LLMSettings,native_tool_definitions
    from app.personal_assistant.tool_registry import native_pending_turn
    pending={'domain':'planning','operation':'plan.create','state':'PLANNING_DRAFT','revision':1,
        'fields':{'title':'học nhạc'},'missing':['sleep_time']}
    req=LLMRequest(ConversationKey('2','test','3'),'t','12g tối','System',(),LLMSettings(),
        tools=native_tool_definitions(ALLOWED,proposals=True,controls=True,pending=pending),tool_choice='required')
    call=NativeToolCall('p','pending_response',json.dumps({'kind':'supplement','evidence':'đi ngủ lúc 12g tối',
        'planning_arguments':{'sleep_evidence':'đi ngủ lúc 12g tối'},'title':'Tên model tự thêm'}))
    turn=native_pending_turn(call,req,pending)
    assert turn.entities.title is None
    assert getattr(turn,'_planning_patch',{})=={'planning':{'sleep_evidence':'12g tối'}}


def test_pending_clock_supplement_without_model_arguments_keeps_user_value():
    import json
    from tests.test_native_planning_31l10d import ALLOWED,ConversationKey,LLMRequest,NativeToolCall,LLMSettings,native_tool_definitions
    from app.personal_assistant.tool_registry import native_pending_turn
    pending={'domain':'planning','operation':'plan.create','state':'PLANNING_DRAFT','revision':1,
        'fields':{'title':'học nhạc'},'missing':['sleep_time']}
    req=LLMRequest(ConversationKey('2','test','3'),'t','00:00','System',(),LLMSettings(),
        tools=native_tool_definitions(ALLOWED,proposals=True,controls=True,pending=pending),tool_choice='required')
    turn=native_pending_turn(NativeToolCall('p','pending_response',json.dumps({
        'kind':'supplement','evidence':'đi ngủ lúc 00:00'})),req,pending)
    assert getattr(turn,'_planning_patch',{})=={'planning':{'sleep_evidence':'00:00'}}


@pytest.mark.parametrize('raw,model_clock,missing',[
    ('không phải 12g tối','12g tối',['sleep_time']),
    ('12g tối','11g tối',['sleep_time']),
    ('12g tối','12g tối',['wake_time']),
])
def test_pending_clock_normalization_does_not_accept_ambiguous_or_wrong_field(raw,model_clock,missing):
    import json
    from tests.test_native_planning_31l10d import ALLOWED,ConversationKey,LLMRequest,NativeToolCall,LLMSettings,native_tool_definitions
    from app.personal_assistant.tool_registry import native_pending_turn
    pending={'domain':'planning','operation':'plan.create','state':'PLANNING_DRAFT','revision':1,'fields':{},'missing':missing}
    req=LLMRequest(ConversationKey('2','test','3'),'t',raw,'System',(),LLMSettings(),
        tools=native_tool_definitions(ALLOWED,proposals=True,controls=True,pending=pending),tool_choice='required')
    call=NativeToolCall('p','pending_response',json.dumps({'kind':'supplement','evidence':'đi ngủ lúc '+model_clock,
        'planning_arguments':{'sleep_evidence':'đi ngủ lúc '+model_clock}}))
    from app.personal_assistant.understanding import UnderstandingError
    with pytest.raises((ValueError,UnderstandingError)):native_pending_turn(call,req,pending)


