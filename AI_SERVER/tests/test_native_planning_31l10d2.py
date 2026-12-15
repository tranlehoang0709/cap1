import pytest
from tests.test_native_planning_31l10d import analysis, ALLOWED
from app.personal_assistant.tool_registry import native_tool_definitions


def test_planning_date_range_recovery_ignores_separately_grounded_awake_clocks():
    text='Lập kế hoạch học đàn, từ ngày 23/08/2027 đến ngày 26/08/2027, tổng cộng 2 buổi, mỗi buổi 30 phút.\nTôi thức dậy lúc 6 giờ sáng và đi ngủ lúc 23 giờ.'
    result=analysis(text,'plan_create_proposal',{'title':'học đàn','planning':{
        'wake_evidence':'thức dậy lúc 6 giờ sáng','sleep_evidence':'đi ngủ lúc 23 giờ'}})
    assert result.operations[0].entities.start.date=='2027-08-23'
    assert result.operations[0].entities.end.date=='2027-08-26'


def test_native_awake_evidence_field_alias_still_requires_user_grounding():
    text='Lập kế hoạch học đàn trong một tuần. Tôi đi ngủ lúc 23 giờ.'
    result=analysis(text,'plan_create_proposal',{'title':'học đàn','sleep_evidence':'đi ngủ lúc 23 giờ'})
    assert result.operations[0].planning['sleep_evidence']=='đi ngủ lúc 23 giờ'
    from app.personal_assistant.understanding import UnderstandingError
    with pytest.raises((ValueError,UnderstandingError)):
        analysis(text,'plan_create_proposal',{'title':'học đàn','sleep_evidence':'đi ngủ lúc 21 giờ'})


@pytest.mark.parametrize('text,period',[
    ('Đọc toàn bộ các buổi của kế hoạch học đàn.',False),
    ('Đọc các buổi của kế hoạch học đàn trong tuần này.',True),
])
def test_empty_optional_plan_query_period_preserves_actual_user_window(text,period):
    op=analysis(text,'planning_query',{'target_query':'học đàn','attribute':'sessions','period_text':''}).operations[0]
    assert bool(op.planning.get('period_text')) is period


def test_range_end_copied_as_deadline_cannot_shorten_last_day_when_awake_clocks_present():
    text='Lập kế hoạch học đàn từ ngày 23/08/2027 đến ngày 26/08/2027, 2 buổi mỗi buổi 30 phút. Tôi thức dậy lúc 6 giờ sáng và đi ngủ lúc 23 giờ.'
    op=analysis(text,'plan_create_proposal',{'title':'học đàn','start':'23/08/2027',
        'end':'26/08/2027','deadline':'26/08/2027','session_count':2,'duration_minutes':30}).operations[0]
    assert op.entities.deadline is None
    assert op.entities.end.date=='2027-08-26'


@pytest.mark.parametrize('end,accepted',[('26/08/2027',True),('27/08/2027',False)])
def test_plan_read_date_interval_equivalence_preserves_both_user_boundaries(end,accepted):
    text='Đọc các buổi kế hoạch học đàn từ ngày 23/08/2027 đến ngày 26/08/2027.'
    args={'target_query':'học đàn','attribute':'sessions','period_text':f'23/08/2027 đến {end}'}
    if accepted:
        result=analysis(text,'planning_query',args)
        assert result.operations[0].planning['attribute']=='sessions'
    else:
        from app.personal_assistant.understanding import UnderstandingError
        with pytest.raises((ValueError,UnderstandingError)):
            analysis(text,'planning_query',args)


def test_planning_wire_dates_are_quotes_not_internal_temporal_objects():
    tools = native_tool_definitions(ALLOWED, proposals=True, controls=True)
    for name in ('plan_create_proposal', 'plan_update_proposal'):
        fields = next(t['function']['parameters']['properties'] for t in tools if t['function']['name'] == name)
        for field in ('start', 'end', 'deadline'):
            assert fields[field]['type'] == 'string'
            assert 'properties' not in fields[field]
    create = next(t['function']['parameters']['properties'] for t in tools if t['function']['name'] == 'plan_create_proposal')
    assert 'required_window' not in create['planning']['properties']
    assert create['planning']['properties']['required_period']['enum'] == ['MORNING', 'NOON', 'AFTERNOON', 'EVENING']


def test_quoted_dates_normalize_on_server_and_keep_total_distinct_from_frequency():
    result = analysis('Lập kế hoạch học đàn 3 buổi, mỗi buổi 30 phút, từ ngày 28/12/2026 đến ngày 30/12/2026',
        'plan_create_proposal', {'goal': 'học đàn', 'session_count': 3, 'duration_minutes': 30,
            'start': 'ngày 28/12/2026', 'end': 'ngày 30/12/2026'})
    fields = result.operations[0].entities
    assert fields.start.raw == 'ngày 28/12/2026'
    assert fields.start.date == '2026-12-28' and fields.end.date == '2026-12-30'
    assert fields.sessions_per_week is None


@pytest.mark.parametrize('args', [
    {'start': 'ngày 29/12/2026'},
    {'sessions_per_week': 1},
    {'start': {'date': '28/12/2026'}},
])
def test_sparse_contract_still_rejects_invented_or_unquoted_facts(args):
    with pytest.raises(Exception):
        analysis('Lập kế hoạch học đàn 3 buổi từ ngày 28/12/2026',
            'plan_create_proposal', {'goal': 'học đàn', 'session_count': 3, **args})


def test_native_vietnamese_day_words_reuse_calendar_reference_year():
    result = analysis('Lập kế hoạch học đàn 3 buổi, bắt đầu ngày 20 tháng 12',
        'plan_create_proposal', {'goal': 'học đàn', 'session_count': 3, 'start': 'ngày 20 tháng 12'})
    assert result.operations[0].entities.start.date == '2026-12-20'


def test_missing_native_boundary_reuses_unambiguous_user_date_range():
    result = analysis('Lập kế hoạch học đàn 3 buổi, từ ngày 10/01/2027 đến ngày 16/01/2027',
        'plan_create_proposal', {'goal': 'học đàn', 'session_count': 3, 'start': '10/01/2027'})
    fields = result.operations[0].entities
    assert fields.start.date == '2027-01-10' and fields.end.date == '2027-01-16'


def test_a_single_start_day_does_not_invent_an_end_date():
    result = analysis('Lập kế hoạch học đàn 3 buổi, bắt đầu ngày 10/01/2027',
        'plan_create_proposal', {'goal': 'học đàn', 'session_count': 3, 'period_text': 'ngày 10/01/2027'})
    assert result.operations[0].entities.end is None


def test_an_explicit_owned_name_in_reference_field_is_resolved_without_prior_read():
    import asyncio
    from types import SimpleNamespace
    from app.services.planning_voice import PlanningVoiceFlow
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services.audio_context import AudioContext
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        class Backend:
            async def execute(self,*args,**kwargs):
                return SimpleNamespace(status='SUCCESS',data={'plans':[
                    {'id':'1','user_id':'9','title':'Luyện đàn','status':'active','progress_percent':20}]})
        flow=PlanningVoiceFlow(SimpleNamespace(current=None),calendar=CalendarVoiceWorkflow())
        result=analysis('Tiến độ kế hoạch Luyện đàn thế nào?','planning_query',
            {'reference_text':'Luyện đàn','attribute':'progress'})
        reply=await flow.native_operation(result,AudioContext(deadline=None),
            tool_context=TrustedToolContext('9','fixture','ws',device_id='6'),adapter=Backend())
        assert 'Luyện đàn' in reply and '20%' in reply,reply
    asyncio.run(run())


def test_cancel_scope_paraphrase_needs_independent_existing_workflow_evidence():
    source='Hủy phần còn lại của kế hoạch Luyện đàn, giữ các buổi đã hoàn thành.'
    result=analysis(source,'plan_delete_proposal',{'target_query':'Luyện đàn',
        'cancel_scope':'remaining','scope_text':'remaining'})
    assert result.operations[0].planning['scope_text']==source
    with pytest.raises(Exception):
        analysis('Hủy kế hoạch Luyện đàn','plan_delete_proposal',
            {'target_query':'Luyện đàn','cancel_scope':'remaining','scope_text':'remaining'})


@pytest.mark.parametrize('source',[
    'Hủy buổi thứ 2 của kế hoạch Luyện đàn',
    'Nếu hủy phần còn lại của kế hoạch Luyện đàn thì sao?',
])
def test_paraphrase_does_not_expand_single_session_or_conditional_cancellation(source):
    with pytest.raises(Exception):
        analysis(source,'plan_delete_proposal',{'target_query':'Luyện đàn',
            'cancel_scope':'remaining','scope_text':'remaining'})


def test_omitted_scope_quote_can_only_be_recovered_from_existing_scope_parser():
    source='Hủy phần còn lại của kế hoạch Luyện đàn'
    result=analysis(source,'plan_delete_proposal',{'target_query':'Luyện đàn','cancel_scope':'remaining'})
    assert result.operations[0].planning['scope_text']==source


@pytest.mark.parametrize('prefix,accepted',[('Hủy riêng',True),('Không hủy riêng',False),('Nếu hủy riêng',False)])
def test_single_session_scope_qualifier_keeps_explicit_user_cancellation(prefix,accepted):
    text=prefix+' buổi thứ 2 của kế hoạch "Luyện đàn mùa hè"'
    args={'target_query':'Luyện đàn mùa hè','cancel_scope':'session'}
    if accepted:
        op=analysis(text,'plan_delete_proposal',args).operations[0]
        assert op.planning['session_number']==2 and op.planning['cancel_scope']=='session'
    else:
        from app.personal_assistant.understanding import UnderstandingError
        with pytest.raises((ValueError,UnderstandingError)):analysis(text,'plan_delete_proposal',args)


def test_planning_after_clarification_reuses_only_authenticated_user_words():
    import json
    from app.models.llm import Message, LLMRequest, ConversationKey, NativeToolCall
    from app.core.llm_config import LLMSettings
    from app.personal_assistant.tool_registry import native_tool_analysis
    first='Lập kế hoạch học đàn 3 buổi, mỗi buổi 30 phút, chỉ buổi chiều'
    text='Từ ngày 20/01/2027 đến ngày 26/01/2027'
    history=(Message('user',first),Message('assistant','Thông tin do assistant tự nói: học cờ'),
        Message('tool',json.dumps({'status':'clarification_request','reply':'Ngày nào?'}),tool_call_id='previous'))
    request=LLMRequest(ConversationKey('9','fixture','6'),'turn',text,'System',history,LLMSettings(),
        tools=native_tool_definitions(ALLOWED,proposals=True,controls=True),tool_choice='required')
    args={'goal':'học đàn','session_count':3,'duration_minutes':30,'period_text':text}
    result=native_tool_analysis(NativeToolCall('c','plan_create_proposal',json.dumps(args,ensure_ascii=False)),request,ALLOWED,proposals=True,controls=True)
    assert result.operations[0].entities.goal=='học đàn'
    assert result.operations[0].entities.start.date=='2027-01-20'
    assert 'assistant' not in result.operations[0].source_text
    renamed={**args,'goal':'học tiếng Anh','title':'Kế hoạch mới'}
    from dataclasses import replace
    changed=replace(request,transcript='Tên Kế hoạch mới, mục tiêu học tiếng Anh. '+text)
    revised=native_tool_analysis(NativeToolCall('c','plan_create_proposal',json.dumps(renamed,ensure_ascii=False)),changed,ALLOWED,proposals=True,controls=True)
    assert revised.operations[0].entities.session_count==3
    with pytest.raises(Exception):
        native_tool_analysis(NativeToolCall('c','plan_create_proposal',json.dumps({**args,'goal':'học cờ'},ensure_ascii=False)),request,ALLOWED,proposals=True,controls=True)


def test_a_duplicated_range_end_is_not_a_separate_exclusive_deadline():
    result=analysis('Lập kế hoạch học đàn 3 buổi từ ngày 20/01/2027 đến ngày 26/01/2027',
        'plan_create_proposal',{'goal':'học đàn','session_count':3,'deadline':'26/01/2027',
            'period_text':'từ ngày 20/01/2027 đến ngày 26/01/2027'})
    fields=result.operations[0].entities
    assert fields.end.date=='2027-01-26' and fields.deadline is None


def test_a_separately_stated_deadline_remains_authoritative():
    result=analysis('Lập kế hoạch học đàn 3 buổi từ ngày 20/01/2027 đến ngày 26/01/2027, hạn ngày 25/01/2027',
        'plan_create_proposal',{'goal':'học đàn','session_count':3,'start':'ngày 20/01/2027',
            'end':'ngày 26/01/2027','deadline':'ngày 25/01/2027'})
    assert result.operations[0].entities.deadline.date=='2027-01-25'


def test_duplicate_selector_aliases_are_one_target_but_conflicting_names_are_rejected():
    result=analysis('Đổi tên kế hoạch Luyện đàn thành Đàn nâng cao','plan_update_proposal',
        {'target_query':'Luyện đàn','reference_text':'Luyện đàn','title':'Đàn nâng cao'})
    assert result.operations[0].entities.target_query=='Luyện đàn'
    assert not result.operations[0].planning.get('reference_text')
    with pytest.raises(Exception):
        analysis('Đổi tên kế hoạch Luyện đàn hoặc Yoga thành Đàn nâng cao','plan_update_proposal',
            {'target_query':'Luyện đàn','reference_text':'Yoga','title':'Đàn nâng cao'})


def test_session_scope_is_already_number_evidence_and_calendar_owns_clock_normalization():
    text='Dời buổi thứ 2 của kế hoạch Luyện đàn vào ngày 24/01/2027 từ 16:00 đến 16:30.'
    result=analysis(text,'plan_update_proposal',{'scope_text':'buổi thứ 2','session_number':2,'target_query':'Luyện đàn'})
    fields=result.operations[0].entities
    assert fields.start.date=='2027-01-24' and fields.start.time=='16:00' and fields.end.time=='16:30'
    with pytest.raises(Exception):
        analysis(text,'plan_update_proposal',{'scope_text':'buổi thứ 2','session_number':3,'target_query':'Luyện đàn'})


def test_update_omitted_total_uses_the_existing_grounded_count_normalizer():
    result=analysis('Tăng kế hoạch Luyện đàn lên tổng cộng 4 buổi','plan_update_proposal',{'target_query':'Luyện đàn'})
    assert result.operations[0].entities.session_count==4


def test_native_session_delete_can_reuse_existing_scope_and_number_evidence():
    source='Hủy buổi thứ 2 của kế hoạch Luyện đàn.'
    result=analysis(source,'plan_delete_proposal',{'reference_text':'Luyện đàn','session_number':2,'cancel_scope':'session'})
    assert result.operations[0].planning['session_number']==2
    assert result.operations[0].planning['scope_text']==source
    with pytest.raises(Exception):
        analysis(source,'plan_delete_proposal',{'reference_text':'Luyện đàn','session_number':3,'cancel_scope':'session'})
    with pytest.raises(Exception):
        analysis(source,'plan_delete_proposal',{'target_query':'Luyện đàn','scope_text':'buổi thứ 2','cancel_scope':'remaining'})


def test_count_change_in_scope_field_uses_only_the_verified_total_from_user():
    result=analysis('Thay đổi tổng số buổi của kế hoạch Luyện đàn thành 3 buổi','plan_update_proposal',
        {'target_query':'Luyện đàn','scope_text':'to 3 sessions'})
    assert result.operations[0].entities.session_count==3
    with pytest.raises(Exception):
        analysis('Đổi kế hoạch Luyện đàn','plan_update_proposal',{'target_query':'Luyện đàn','scope_text':'to 3 sessions'})


def test_mutation_query_alias_is_only_a_grounded_lookup_candidate():
    result=analysis('Thay đổi tổng số buổi của kế hoạch Luyện đàn thành 3 buổi','plan_update_proposal',
        {'query':'Luyện đàn','scope_text':'entire plan','session_count':3})
    assert result.operations[0].entities.target_query=='Luyện đàn'
    missing=analysis('Thay đổi tổng số buổi của kế hoạch Luyện đàn thành 3 buổi','plan_update_proposal',
        {'query':'tên không tồn tại','session_count':3})
    assert missing.operations[0].entities.target_query is None
