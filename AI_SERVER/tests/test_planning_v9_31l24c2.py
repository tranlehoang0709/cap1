import pytest
from tests.test_native_planning_31l10d import analysis


def test_planning_range_uses_grounded_dates_when_model_omits_from():
    result=analysis(
        'Lập kế hoạch luyện nói 3 buổi, mỗi buổi 45 phút, từ ngày 18/01/2027 đến ngày 22/01/2027.',
        'plan_create_proposal',{'goal':'luyện nói','session_count':3,'duration_minutes':45,
            'period_text':'18/01/2027 đến ngày 22/01/2027'})
    fields=result.operations[0].entities
    assert fields.start.date=='2027-01-18'
    assert fields.end.date=='2027-01-22'
    assert fields.duration_minutes==45 and fields.session_count==3


@pytest.mark.parametrize('source,period',[
    ('Lập kế hoạch luyện nói từ ngày 22/01/2027 đến ngày 18/01/2027.', '22/01/2027 đến ngày 18/01/2027'),
    ('Lập kế hoạch luyện nói vào ngày 18/01/2027 và ngày 22/01/2027.', '18/01/2027 và ngày 22/01/2027'),
    ('Lập kế hoạch luyện nói từ ngày 18/01/2027 đến ngày 22/01/2027.', '18/01/2027 đến ngày 25/01/2027'),
])
def test_range_prefix_normalization_does_not_invent_or_guess_boundaries(source,period):
    with pytest.raises(Exception):
        analysis(source,'plan_create_proposal',{'goal':'luyện nói','period_text':period})


def test_missing_range_prefix_keeps_query_contract_unchanged():
    from app.services.calendar_voice import CalendarVoiceWorkflow
    flow=CalendarVoiceWorkflow()
    text='18/01/2027 đến ngày 22/01/2027'
    with pytest.raises(ValueError):
        flow._pa08_window(flow._fold(text),text,default_today=False)


def test_named_plan_alias_is_not_discarded_when_a_separate_goal_exists():
    result=analysis('Lập kế hoạch tên Kiểm chứng Anh văn, mục tiêu luyện nói.',
        'plan_create_proposal',{'target_query':'Kiểm chứng Anh văn','goal':'luyện nói'})
    assert result.operations[0].entities.title=='Kiểm chứng Anh văn'
    assert result.operations[0].entities.goal=='luyện nói'


def test_name_alias_still_needs_original_user_evidence():
    with pytest.raises(Exception):
        analysis('Lập kế hoạch mục tiêu luyện nói.', 'plan_create_proposal',
            {'target_query':'Tên không có căn cứ','goal':'luyện nói'})


def test_user_range_survives_a_non_temporal_period_field_and_dates_inside_the_title():
    text=('Lập kế hoạch tên Kiểm chứng 10-12, mục tiêu luyện nói, tổng cộng 3 buổi, '
          'mỗi buổi 45 phút, từ ngày 18/01/2027 đến ngày 22/01/2027.')
    result=analysis(text,'plan_create_proposal',{'title':'Kiểm chứng 10-12','goal':'luyện nói',
        'start':'18/01/2027','period_text':'tổng cộng 3 buổi','session_count':3,'duration_minutes':45})
    assert result.operations[0].entities.end.date=='2027-01-22'


@pytest.mark.parametrize('fields',[
    {'title':'Kiểm chứng 10-12'},
    {'target_query':'Kiểm chứng'},
])
def test_name_date_fragment_does_not_supply_an_unstated_start_date(fields):
    result=analysis('Giúp tôi lập kế hoạch tên Kiểm chứng 10-12 để luyện đọc sách.',
        'plan_create_proposal',{'goal':'luyện đọc sách',**fields})
    assert result.operations[0].entities.start is None
