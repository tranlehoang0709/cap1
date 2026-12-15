"""A spoken plan change or removal is offered the change tools, not the plan lookup."""
from types import SimpleNamespace

import pytest

from app.personal_assistant.tool_registry import _NATIVE, NATIVE_READ_TOOLS
from app.services.live_local import (hidden_calendar_tools, hidden_plan_tools, hidden_small_talk_tools, is_small_talk,
                                     local_native_tooling)


@pytest.mark.parametrize('text', [
    'Sửa kế hoạch tập đàn đổi mỗi buổi thành 45 phút.',
    'Đổi kế hoạch tập đàn mỗi buổi còn 45 phút.',
    'Đổi tên kế hoạch tập đàn thành luyện piano.',
    'Dời hạn kế hoạch tập đàn đến ngày 31 tháng 1 năm 2027.',
    'Đời hạn kế hoạch tập đàn đến ngày 31 tháng 1.',
    'Xóa kế hoạch tập đàn.',
    'Hủy kế hoạch tập đàn.',
    'Hãy xoá giúp tôi kế hoạch tập đàn.',
    'Giúp tôi hủy buổi 2 của kế hoạch tập đàn.',
    'Thay đổi hạn kế hoạch tập đàn đến ngày 31 tháng 1 năm 2027.',
    'Thay tên kế hoạch tập đàn thành luyện piano.',
    'Tôi muốn chỉnh sửa kế hoạch tập đàn.',
    'Điều chỉnh hạn kế hoạch tập đàn đến ngày 31 tháng 1.',
])
def test_a_plan_change_hides_the_lookup(text):
    # On the board the model once read saved habits back to a deadline change.
    assert hidden_plan_tools(text) == NATIVE_READ_TOOLS
    assert {'planning_query', 'memory_query', 'schedule_query', 'task_query'} <= NATIVE_READ_TOOLS
    assert not any(name.endswith('_proposal') for name in NATIVE_READ_TOOLS)


@pytest.mark.parametrize('text', [
    'Tiến độ kế hoạch tập đàn thế nào?', 'Xem kế hoạch tập đàn.', 'Kế hoạch tập đàn còn mấy buổi?',
    'Đợi tôi xem lại kế hoạch đã.', 'Thay vì vậy xem kế hoạch tập đàn.', 'Lập kế hoạch đổi nghề từ ngày 1 tháng 2.', 'Xóa lịch đi khám ngày mai.',
])
def test_reading_or_creating_keeps_the_lookup(text):
    assert hidden_plan_tools(text) == frozenset()


@pytest.mark.parametrize('pending,hidden,expected', [
    (None, frozenset(), True),
    (None, frozenset({'planning_query'}), False),
    ({'domain': 'planning', 'state': 'COLLECTING_INFO'}, frozenset({'planning_query'}), True),
])
def test_the_hidden_tool_is_left_out_of_that_turn_only(pending, hidden, expected):
    orch = SimpleNamespace(native_tools=())
    schedule = SimpleNamespace(supports=lambda tool: True)
    _, refresh = local_native_tooling(
        SimpleNamespace(_proof=object()), 'ws', schedule, SimpleNamespace(schedule_query_only=False),
        None, None, None, None, get_orch=lambda: orch, enabled=True, choice='required')
    refresh(SimpleNamespace(native_pending_snapshot=pending, native_hidden_tools=hidden))
    names = {tool['function']['name'] for tool in orch.native_tools}
    assert ('planning_query' in names) is expected
    assert {'plan_update_proposal', 'plan_delete_proposal'} <= names or pending is not None


@pytest.mark.parametrize('text', [
    'Hôm nay lịch làm việc của mình nhiều quá, mệt ghê.',
    'Theo bạn lập kế hoạch học tập có khó không?',
    'Nếu mai trời mưa thì có nên hủy kế hoạch đi chơi không?',
    'Cứ nhắc đến học bơi là mình lại thấy sợ nước.',
    'Ghi nhớ giỏi thì học tiếng Anh nhanh lắm nhỉ.',
    'Tuần này lịch học dày quá, mình đuối luôn.',
    'Sao mình hay quên lịch thế nhỉ?',
    'Nhắc lại chuyện cũ làm gì, vui lên đi.',
    'Mình thấy đổi lịch liên tục mệt lắm.',
    'Người yêu mình toàn quên ngày kỷ niệm.',
    'Người yêu mình toàn quân ngày kỷ niệm.',
    'Kế hoạch giảm cân của mình thất bại rồi.',
    'Bạn nghĩ mình có nên đi học thêm tiếng Nhật không?',
    'Thời gian biểu của bạn thế nào?',
    'Mình ghét bị người khác nhắc nhở lắm.',
    'Lịch gì mà dày thế không biết.',
    'Sao lịch của mình lúc nào cũng kín vậy trời.',
])
def test_free_talk_with_a_business_word_is_offered_no_business_tool(text):
    assert is_small_talk(text)
    assert hidden_small_talk_tools(text) == frozenset(_NATIVE)


@pytest.mark.parametrize('text', [
    'Hôm nay tôi có lịch gì?',
    'Mệt quá, không biết hôm nay mình còn lịch gì nữa không?',
    'Chán quá, mà nhắc mình uống nước lúc 8 giờ tối mai nhé.',
    'Buồn quá, xem lịch tuần này đi.',
    'Mệt quá hủy lịch tối nay giúp mình.',
    'Chán thật, đổi hạn kế hoạch học tiếng Nhật đến ngày 9 tháng 1.',
    'Mệt quá mình muốn xem lịch.',
    'Mình buồn, hãy nhớ là mình thích nghe nhạc.',
    'Nhắc mình gọi điện cho mẹ lúc 7 giờ tối mai.',
    'Lập giúp mình kế hoạch học tiếng Nhật trong hai tuần.',
    'Mình còn công việc nào chưa làm không?',
    'Mình thích uống gì nhỉ?',
])
def test_a_request_keeps_its_tools_even_with_a_feeling(text):
    assert not is_small_talk(text)
    assert hidden_small_talk_tools(text) == frozenset()


@pytest.mark.parametrize('text', [
    'Xóa lịch tập lâu.', 'Hủy giúp mình lịch đi chơi.', 'Đổi tên lịch đi bơi thành đi lặn.', 'À mà dời lịch họp sang 9 giờ.'])
def test_a_calendar_change_is_not_offered_the_plan_tools(text):
    hidden = hidden_calendar_tools(text)
    assert {'plan_delete_proposal', 'plan_update_proposal', 'planning_query'} <= hidden
    assert 'event_delete_proposal' not in hidden


@pytest.mark.parametrize('text', ['Tối nay mình có bận gì không?', 'Chiều mai mình có học không?',
                                  'Đọc lịch ngày mai cho mình nghe với.'])
def test_a_question_about_one_day_is_not_a_plan_question(text):
    assert hidden_calendar_tools(text) == frozenset({'planning_query'})


@pytest.mark.parametrize('text', [
    'Xóa kế hoạch tập đàn.', 'Hủy buổi 2 của kế hoạch tập đàn.', 'Kế hoạch của mình ngày mai có gì?',
    'Ngày mai mình còn công việc phải nộp.', 'Tiến độ sao rồi?', 'Kể chuyện cười đi.'])
def test_plan_and_other_sentences_keep_their_tools(text):
    assert hidden_calendar_tools(text) == frozenset()


def test_a_question_about_remaining_work_is_not_answered_with_a_question():
    hidden = hidden_calendar_tools('Mình còn công việc gì không?')
    assert {'clarification_request', 'task_query'} <= hidden and 'task_unfinished_query' not in hidden


@pytest.mark.parametrize('text', ['Lịch làm việc bận rộn quá mình căng thẳng ghê.',
                                  'Mình vừa đi học về, lịch hôm nay dầy thật.'])
def test_complaints_about_a_full_day_are_small_talk(text):
    assert is_small_talk(text)


def test_only_another_kind_of_command_replaces_an_unfinished_event():
    from app.services.live_local import _OTHER_COMMAND
    assert _OTHER_COMMAND.match('Tạo công việc mua sữa.') and _OTHER_COMMAND.match('Xóa giúp mình cái kế hoạch tập đàn.')
    assert not any(_OTHER_COMMAND.match(text) for text in (
        'Chủ nhật.', 'Từ 5 giờ đến 6 giờ.', 'Đổi thành 6 giờ.', 'Xóa lịch đá bóng đi.', 'Tên lịch là đá bóng.'))


def test_a_new_event_or_reminder_replaces_an_unfinished_task_only():
    from app.services.live_local import _NEW_NOT_A_TASK
    assert _NEW_NOT_A_TASK.match('Tạo lịch họp mai.') and _NEW_NOT_A_TASK.match('Lập kế hoạch tập đàn.')
    assert not any(_NEW_NOT_A_TASK.match(text) for text in ('5 giờ chiều mai.', 'Tạo công việc khác.', 'Hạn ngày mai.'))
