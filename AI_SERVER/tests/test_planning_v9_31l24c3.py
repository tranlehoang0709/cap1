import json
from datetime import datetime, time
from zoneinfo import ZoneInfo
from tests.test_native_planning_31l10d import analysis, ALLOWED
from app.personal_assistant.tool_registry import native_tool_definitions
from app.personal_assistant.planning_semantic import _dates
from app.personal_assistant.schema import Temporal


def test_plan_name_uses_full_grounded_query_instead_of_shorter_alias():
    result=analysis('Lập kế hoạch tên Ôn tập chứng chỉ, mục tiêu luyện nói.',
        'plan_create_proposal',{'query':'Ôn tập chứng chỉ','target_query':'Ôn tập','goal':'luyện nói'})
    assert result.operations[0].entities.title=='Ôn tập chứng chỉ'


def test_activity_plan_title_does_not_include_generic_object_category():
    result=analysis('Lập kế hoạch học đàn trong tháng sau.',
        'plan_create_proposal',{'title':'Kế hoạch học đàn','goal':'học đàn','period_text':'tháng sau'})
    assert result.operations[0].entities.title=='học đàn'


def test_draft_reads_back_explicit_name_instead_of_replacing_it_with_goal():
    from types import SimpleNamespace
    from tests.test_planning_engine import analysis as internal_analysis,plan
    from app.personal_assistant.planning import format_draft
    a=internal_analysis(title='Ôn tập chứng chỉ',goal='luyện nói',session_count=1)
    draft=SimpleNamespace(dialogue=SimpleNamespace(confirmation='UNCONFIRMED',analysis=a),
        allocation=plan(session_count=1),revision=1,schedule=SimpleNamespace(planning_type='date_range'),conflicting_sessions=0)
    assert format_draft(draft).startswith('Ôn tập chứng chỉ ·')


def test_unsupported_model_decoration_uses_verified_activity_alias_only():
    result=analysis('Lập kế hoạch học nhạc trong tháng sau.',
        'plan_create_proposal',{'title':'Lộ trình học nhạc','target_query':'học nhạc','period_text':'tháng sau'})
    assert result.operations[0].entities.title=='học nhạc'
    assert result.operations[0].entities.goal=='học nhạc'


def test_counted_upcoming_weeks_keep_whole_duration():
    reference=datetime(2026,12,10,12,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
    assert _dates(Temporal(raw='hai tuần tới'),reference).date=='2026-12-10'
    assert _dates(Temporal(raw='hai tuần tới'),reference,is_end=True).date=='2026-12-23'
    assert _dates(Temporal(raw='3 tuần tới'),reference,is_end=True).date=='2026-12-30'


def test_total_over_weeks_does_not_become_an_unstated_weekly_frequency():
    result=analysis('Lập kế hoạch học nhạc trong hai tuần tới, tổng cộng 6 buổi.',
        'plan_create_proposal',{'goal':'học nhạc','period_text':'hai tuần tới','session_count':6,'sessions_per_week':3})
    assert result.operations[0].entities.session_count==6
    assert result.operations[0].entities.sessions_per_week is None


def test_planning_pending_catalog_fits_existing_budget_without_other_mutations():
    from app.personal_assistant.tool_registry import _NATIVE
    allowed={item[0] for item in _NATIVE.values()}
    pending={'domain':'planning','operation':'plan.create','state':'PLANNING_DRAFT','fields':{'goal':'học đàn'},'missing':['session_count']}
    tools=native_tool_definitions(allowed,proposals=True,controls=True,pending=pending)
    names={t['function']['name'] for t in tools}
    assert {'pending_response','planning_query','plan_create_proposal','conversation_reply'}<=names
    assert 'event_update_proposal' not in names
    assert len(json.dumps(tools,ensure_ascii=False))<24000


def test_preferred_period_with_missing_bedtime_asks_for_bound_31l24c6():
    from tests.test_planning_engine import plan,CTX
    from dataclasses import replace
    result=plan(context=replace(CTX,sleep_time=None),preferred_period='AFTERNOON',session_count=1)
    # 31L.24C.6 supersedes the unsafe 24C.3 calendar-only fallback.
    # A soft preference is not evidence authorizing a 24-hour awake window.
    assert not result.feasible and not result.slots
    assert result.missing==('sleep_time',)
