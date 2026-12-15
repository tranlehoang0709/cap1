import asyncio
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.personal_assistant.confirmation import ConfirmationKind, classify_confirmation
from app.personal_assistant.planning_semantic import _dates, _take_end_year, _verify_count
from app.personal_assistant.schema import Entities, Temporal
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.reminder_voice import ReminderVoiceFlow

ZONE = ZoneInfo('Asia/Ho_Chi_Minh')


def _flow():
    calendar = CalendarVoiceWorkflow()
    calendar._clock = lambda: datetime(2026, 12, 13, 1, 0, tzinfo=ZONE)
    return ReminderVoiceFlow(calendar)


@pytest.mark.parametrize('text,due,message', [
    ('Nhắc tôi uống thuốc lúc 8 giờ sáng ngày mai', '2026-12-14T08:00:00+07:00', 'uống thuốc'),
    ('Đặt nhắc nhở uống thuốc lúc 8 giờ sáng ngày mai.', '2026-12-14T08:00:00+07:00', 'uống thuốc'),
    ('Nhắc mình gọi mẹ lúc 7 giờ tối mai', '2026-12-14T19:00:00+07:00', 'gọi mẹ'),
    ('Nhắc tôi nộp bài vào 9 giờ sáng ngày 20 tháng 12 năm nay', '2026-12-20T09:00:00+07:00', 'nộp bài'),
])
def test_standalone_reminder_is_read_from_the_user_words(text, due, message):
    parsed = _flow().standalone_request(text)
    assert (parsed['remind_at'], parsed['message']) == (due, message)


@pytest.mark.parametrize('text', [
    'Nhắc tôi lịch họp nhóm trước 10 phút', 'Đổi nhắc nhở uống thuốc sang 9 giờ sáng ngày mai',
    'Nhắc tôi trước 30 phút', 'Hủy nhắc nhở uống thuốc'])
def test_event_reminders_and_changes_keep_their_route(text):
    assert _flow().standalone_request(text) is None


@pytest.mark.parametrize('text,question', [
    ('Nhắc tôi uống thuốc lúc 8 giờ sáng', 'ngày nào'),
    ('Nhắc tôi uống thuốc ngày mai', 'mấy giờ'),
    ('Nhắc tôi uống thuốc lúc 8 giờ ngày mai', 'sáng hay chiều'),
    ('Nhắc tôi uống thuốc lúc 8 giờ sáng ngày 1 tháng 12', 'đã qua'),
])
def test_missing_or_past_time_is_asked_again(text, question):
    assert question in _flow().standalone_request(text)


def test_total_computed_from_a_weekly_rate_is_dropped():
    entities = Entities(session_count=12, sessions_per_week=3)
    _verify_count(entities, 'ôn thi từ ngày 15 đến ngày 30, mỗi tuần ba buổi')
    assert (entities.session_count, entities.sessions_per_week) == (None, 3)


def test_total_the_user_did_not_say_is_still_rejected():
    with pytest.raises(Exception, match='session_count'):
        _verify_count(Entities(session_count=12), 'ôn thi tiếng Anh')


@pytest.mark.parametrize('text,message', [
    ('Chán quá, mà nhắc mình uống nước lúc 8 giờ tối mai nhé.', 'uống nước'),
    ('Đừng quên nhắc mình nộp bài lúc 8 giờ tối mai.', 'nộp bài'),
    ('À mà nhắc mình gọi mẹ lúc 8 giờ tối mai.', 'gọi mẹ'),
])
def test_a_reminder_with_a_spoken_lead_in_is_still_read(text, message):
    parsed = _flow().standalone_request(text)
    assert (parsed['remind_at'], parsed['message']) == ('2026-12-14T20:00:00+07:00', message)


def test_asking_not_to_be_reminded_sets_nothing():
    assert _flow().standalone_request('Đừng nhắc mình uống nước lúc 8 giờ tối mai.') is None


@pytest.mark.parametrize('lead', [
    'Tạo giúp mình', 'À mà tạo giúp mình', 'Mệt quá, tạo', 'Này, đặt cho mình', 'Thôi mà thêm'])
def test_spoken_lead_ins_stay_out_of_the_event_name(lead):
    parsed = _flow().calendar._parse(
        f'{lead} lịch đi khám ngày 22 tháng 1 năm 2027 từ 9 giờ sáng đến 10 giờ sáng.', partial=True)
    assert parsed['title'] == 'đi khám'


@pytest.mark.parametrize('text', [
    'Ngày mai mình có lịch gì không nhỉ?',
    'Mệt quá, không biết hôm nay mình còn lịch gì nữa không?',
    'Mệt quá, cho mình xem lịch ngày mai đi.',
    'Xem lịch hôm nay nhé.',
])
def test_a_chatty_schedule_question_reads_every_event(text, monkeypatch):
    calendar = _flow().calendar
    asked = []

    async def read(start, end, label, title_filter, *args, **kwargs):
        asked.append(title_filter)
        return 'lịch'

    monkeypatch.setattr(calendar, '_read_schedule', read)
    context = TrustedToolContext('7', 'chatty', 'test', delegation_token='fixture', device_id='9',
                                 dialogue_ready=True)
    assert asyncio.run(calendar.query(text, context, object(), object())) == 'lịch'
    assert asked == [None]


def test_tonight_is_today():
    parsed = _flow().standalone_request('Nhắc mình gọi mẹ lúc 7 giờ tối nay.')
    assert (parsed['remind_at'], parsed['message']) == ('2026-12-13T19:00:00+07:00', 'gọi mẹ')


@pytest.mark.parametrize('target', ['chưa làm', 'chưa hoàn thành', 'còn lại'])
def test_an_unfinished_state_is_not_a_plan_name(target):
    calendar = _flow().calendar
    result = SimpleNamespace(status='SUCCESS', data={'items': [{'title': 'Ôn bài', 'status': 'pending'}]})

    class Adapter:
        def supports(self, tool):
            return True

        async def execute(self, *args, **kwargs):
            return result

    operation = SimpleNamespace(source_text='Mình còn công việc nào chưa làm không?',
                                entities=Entities(target_query=target))
    context = TrustedToolContext('7', 'unfinished', 'test', delegation_token='fixture', device_id='9',
                                 dialogue_ready=True)
    reply = asyncio.run(calendar.query_unfinished_tasks('', context, Adapter(), object(), operation=operation))
    assert 'Ôn bài' in reply, reply


@pytest.mark.parametrize('text,due,message', [
    ('Nhắc tôi ngày 20 tháng 12 lúc 9 giờ sáng đóng tiền nhà.', '2026-12-20T09:00:00+07:00', 'đóng tiền nhà'),
    ('Nhắc mình mua 2 hộp sữa lúc 8 giờ sáng mai.', '2026-12-14T08:00:00+07:00', 'mua 2 hộp sữa'),
    ('7 giờ tối mai nhắc mình gọi mẹ.', '2026-12-14T19:00:00+07:00', 'gọi mẹ'),
    ('Sáng mai 6 giờ gọi mình dậy nhé.', '2026-12-14T06:00:00+07:00', 'dậy'),
    ('Nhắc mình 2 tiếng nữa gọi cho sếp.', '2026-12-13T03:00:00+07:00', 'gọi cho sếp'),
    ('Nửa tiếng nữa nhắc mình uống nước.', '2026-12-13T01:30:00+07:00', 'uống nước'),
    ('Sau 15 phút nhắc mình rút điện thoại.', '2026-12-13T01:15:00+07:00', 'rút điện thoại'),
    ('Nhớ nhắc anh 9 giờ tối nay khóa cửa.', '2026-12-13T21:00:00+07:00', 'khóa cửa'),
    ('Nhắc mình 8 giờ rưỡi sáng mai nộp đơn.', '2026-12-14T08:30:00+07:00', 'nộp đơn'),
    ('Nhắc mình lúc 20:30 tối mai xem phim.', '2026-12-14T20:30:00+07:00', 'xem phim'),
])
def test_ways_of_saying_a_reminder(text, due, message):
    parsed = _flow().standalone_request(text)
    assert (parsed['remind_at'], parsed['message']) == (due, message)


@pytest.mark.parametrize('text', [
    'Đừng nhắc mình uống nước lúc 8 giờ tối mai.', 'Mẹ hay gọi mình dậy lúc 6 giờ sáng.',
    'Hôm qua mình nhắc bạn 2 lần mà bạn quên.', '7 giờ tối mai mình đi học.'])
def test_talk_about_being_reminded_sets_nothing(text):
    assert _flow().standalone_request(text) is None


@pytest.mark.parametrize('text,title,start', [
    ('Thêm vào lịch họp nhóm ngày 20 tháng 12 từ 2 giờ chiều đến 3 giờ chiều.', 'họp nhóm', '12-20T14:00'),
    ('Đặt lịch học đàn tối mai từ 8 giờ đến 9 giờ.', 'học đàn', '12-14T20:00'),
    ('Lên lịch giúp mình đi siêu thị ngày mai từ 5 giờ chiều đến 6 giờ chiều.', 'đi siêu thị', '12-14T17:00'),
    ('Ê tạo cho mình cái lịch đá bóng ngày mai từ 4 giờ chiều đến 5 giờ chiều.', 'đá bóng', '12-14T16:00'),
    ('Bạn ơi tạo lịch ăn tối với gia đình 7 giờ đến 8 giờ tối mai nhé.', 'ăn tối với gia đình', '12-14T19:00'),
    ('Tạo lịch ăn tối mai từ 7 giờ đến 8 giờ.', 'ăn tối', '12-14T19:00'),
    ('Cho mình thêm lịch đi bộ sáng mai 6 giờ đến 7 giờ.', 'đi bộ', '12-14T06:00'),
])
def test_ways_of_saying_a_new_event(text, title, start):
    parsed = _flow().calendar._parse(text, partial=True)
    assert (parsed['title'], parsed['starts_at'][5:16]) == (title, start)


@pytest.mark.parametrize('text,window,name', [
    ('Lịch hôm nay của mình thế nào?', 'Hôm nay', None),
    ('Lịch ngày kia có gì không bạn?', 'Ngày kia', None),
    ('Lịch của mình ngày mai thế nào rồi bạn?', 'Ngày mai', None),
    ('Ủa mai mình có lịch gì ta?', 'Ngày mai', None),
    ('Mấy giờ mình đi khám vậy?', 'Trong 365 ngày tới', 'đi khám'),
    ('Lịch sửa xe của mình khi nào?', 'Trong 365 ngày tới', 'sửa xe'),
])
def test_ways_of_asking_for_the_schedule(text, window, name, monkeypatch):
    calendar = _flow().calendar
    asked = []

    async def read(start, end, label, title_filter, *args, **kwargs):
        asked.append((label, title_filter))
        return 'lịch'

    monkeypatch.setattr(calendar, '_read_schedule', read)
    context = TrustedToolContext('7', 'asking', 'test', delegation_token='fixture', device_id='9',
                                 dialogue_ready=True)
    asyncio.run(calendar.query(text, context, object(), object()))
    assert asked == [(window, name)]


@pytest.mark.parametrize('text', ['Lịch sự là gì vậy?', 'Lịch sử Việt Nam hay thật đấy.'])
def test_politeness_and_history_are_not_the_schedule(text):
    assert _flow().calendar._calendar_intent(text) is None


@pytest.mark.parametrize('first,last,expected', [
    ('ngày 1 tháng 2', 'ngày 14 tháng 2 năm 2027', '2027-02-01'),
    ('ngày 20 tháng 12', 'ngày 5 tháng 1 năm 2027', '2026-12-20'),
    ('ngày 1 tháng 2 năm 2026', 'ngày 14 tháng 2 năm 2027', '2026-02-01'),
])
def test_the_year_said_once_covers_both_ends(first, last, expected):
    now = datetime(2026, 12, 14, 19, 0, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
    start = _dates(Temporal(raw=first), now)
    end = _dates(Temporal(raw=last), now, is_end=True)
    assert _take_end_year(start, end).date == expected


@pytest.mark.parametrize('text', [
    'Thôi không cần đâu.', 'Tôi không cần đâu.', 'Không cần nhắc đâu.', 'Khỏi lưu.', 'Thôi khỏi.', 'Để sau đi.'])
def test_a_plain_refusal_is_a_no(text):
    assert classify_confirmation(text) == ConfirmationKind.REJECT
    assert classify_confirmation(text, allow_bare_no=False) == ConfirmationKind.OTHER


@pytest.mark.parametrize('text', [
    'Không cần đâu, mình tự làm được.', 'Không biết nữa.', 'Để sau đi làm cũng được.', 'Không sao đâu.'])
def test_talk_that_starts_like_a_refusal_is_not_a_no(text):
    assert classify_confirmation(text) != ConfirmationKind.REJECT


def test_a_second_reminder_replaces_the_one_still_waiting():
    flow = _flow()
    context = TrustedToolContext('7', 'again', 'test', delegation_token='fixture', device_id='9',
                                 dialogue_ready=True)
    sent = []

    class Adapter:
        def supports(self, tool):
            return True

        async def reminder_exchange(self, action, arguments, *_):
            sent.append(action)
            return {'pending_id': f'pending-{len(sent)}'}

    async def run():
        audio = SimpleNamespace(check=lambda: None)
        fields = flow.standalone_request('Nhắc mình gọi bà lúc 7 giờ tối mai.')
        await flow.request('create', None, None, context, Adapter(), audio, absolute=fields)
        assert await flow.replace_standalone('Hôm nay mệt quá.', context, Adapter(), audio) is None
        reply = await flow.replace_standalone('Nửa tiếng nữa nhắc mình tắt bếp.', context, Adapter(), audio)
        assert 'tắt bếp' in reply and flow.pending(context)['message'] == 'tắt bếp'
        assert sent == ['standalone-prepare', 'standalone-reject', 'standalone-prepare']

    asyncio.run(run())


@pytest.mark.parametrize('text,due,message', [
    ('Đặt báo thức 6 giờ sáng mai.', '2026-12-14T06:00:00+07:00', 'dậy'),
    ('Nhắc mình nộp bài thứ sáu lúc 9 giờ sáng.', '2026-12-18T09:00:00+07:00', 'nộp bài'),
    ('Nhắc mình họp lúc 9 giờ sáng thứ hai tuần sau.', '2026-12-14T09:00:00+07:00', 'họp'),
])
def test_alarms_and_weekdays(text, due, message):
    # The clock of these tests is Sunday 13/12/2026.
    parsed = _flow().standalone_request(text)
    assert (parsed['remind_at'], parsed['message']) == (due, message)


@pytest.mark.parametrize('text,window', [
    ('Thứ sáu này mình có lịch gì?', 'ngày 18 tháng 12'),
    ('Đọc lịch ngày mai cho mình nghe với.', 'Ngày mai'),
])
def test_weekday_and_read_aloud_schedule_questions(text, window, monkeypatch):
    calendar = _flow().calendar
    asked = []

    async def read(start, end, label, title_filter, *args, **kwargs):
        asked.append((f'ngày {start.day} tháng {start.month}', label, title_filter))
        return 'lịch'

    monkeypatch.setattr(calendar, '_read_schedule', read)
    context = TrustedToolContext('7', 'weekday', 'test', delegation_token='fixture', device_id='9',
                                 dialogue_ready=True)
    asyncio.run(calendar.query(text, context, object(), object()))
    assert asked and window in asked[0][:2] and asked[0][2] is None, asked


@pytest.mark.parametrize('text', ['Mai mình bận không?', 'Chiều mai mình rảnh không?', 'Tối nay mình có bận gì không?'])
def test_asking_whether_a_day_is_busy_reads_the_schedule(text, monkeypatch):
    calendar = _flow().calendar
    asked = []

    async def read(start, end, label, title_filter, *args, **kwargs):
        asked.append(title_filter)
        return 'lịch'

    monkeypatch.setattr(calendar, '_read_schedule', read)
    context = TrustedToolContext('7', 'busy', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    assert asyncio.run(calendar.day_overview(text, context, object(), object())) == 'lịch'
    assert asked == [None]
    assert asyncio.run(calendar.day_overview('Bạn có bận không?', context, object(), object())) is None


def test_a_weekday_names_the_date_of_a_new_event():
    parsed = _flow().calendar._parse('Tạo lịch đá bóng chủ nhật từ 5 giờ chiều đến 7 giờ tối.', partial=True)
    # The clock of these tests is Sunday 13/12/2026.
    assert (parsed['title'], parsed['starts_at'], parsed['ends_at']) == (
        'đá bóng', '2026-12-13T17:00:00+07:00', '2026-12-13T19:00:00+07:00')
    weekly = _flow().calendar._parse('Tạo lịch học thứ hai hàng tuần từ 8 giờ đến 9 giờ sáng.', partial=True)
    assert weekly['repeat_frequency'] == 'WEEKLY' and weekly['repeat_weekdays'] == ('MO',)


@pytest.mark.parametrize('text', ['Cuối tuần sau mình có lịch gì?', 'Cuối tuần sau mình có bận không?'])
def test_the_weekend_is_saturday_and_sunday(text, monkeypatch):
    calendar = _flow().calendar
    asked = []

    async def read(start, end, label, title_filter, *args, **kwargs):
        asked.append((start.day, (end - start).days))
        return 'lịch'

    monkeypatch.setattr(calendar, '_read_schedule', read)
    context = TrustedToolContext('7', 'weekend', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    if asyncio.run(calendar.day_overview(text, context, object(), object())) is None:
        asyncio.run(calendar.query(text, context, object(), object()))
    assert asked == [(19, 2)]


def test_forgetting_the_saved_name_is_a_removal():
    from app.services.voice_memory import voice_memory_change
    analysis = voice_memory_change('Quên tên mình đi.', 'Asia/Ho_Chi_Minh')
    assert [(op.action, op.entities.category) for op in analysis.operations] == [('delete', 'personal_information')]


@pytest.mark.parametrize('text', ['Chủ nhật mình có bận không?', 'Thứ sáu mình rảnh không?'])
def test_asking_whether_a_weekday_is_busy_reads_that_day(text, monkeypatch):
    calendar = _flow().calendar

    async def read(*args, **kwargs):
        return 'lịch'

    monkeypatch.setattr(calendar, '_read_schedule', read)
    context = TrustedToolContext('7', 'weekday-busy', 'test', delegation_token='fixture', device_id='9',
                                 dialogue_ready=True)
    assert asyncio.run(calendar.day_overview(text, context, object(), object())) == 'lịch'


def test_a_polite_lead_in_still_makes_a_reminder():
    from app.clients.local.stt import restore_session_word
    parsed = _flow().standalone_request(restore_session_word('Anh nhắc mình 15 phút nữa tắt bếp nhà.'))
    assert parsed and parsed['message'].startswith('tắt bếp')


@pytest.mark.parametrize('text,message', [
    ('Mình hay quên lắm 30 phút nữa nhắc mình uống nước nhé.', 'uống nước'),
    ('Đau đầu quá à 15 phút nữa nhắc mình đi nghỉ.', 'đi nghỉ'),
    ('nhắc mình tắm sau 20 phút nữa nha trời nóng quá.', 'tắm'),
    ('nhắc mình gọi cho ba lúc 8 giờ tối mai lâu rồi chưa gọi.', 'gọi cho ba'),
    ('Nhắc mình đi nha sĩ lúc 8 giờ sáng mai.', 'đi nha sĩ'),
])
def test_chat_around_a_reminder_stays_out_of_it(text, message):
    assert _flow().standalone_request(text)['message'] == message


@pytest.mark.parametrize('text', ['Hồi nhỏ mẹ hay nhắc mình ăn cơm lắm.', 'Trời nóng quá nhắc mình uống nước.'])
def test_chat_before_an_incomplete_reminder_is_not_a_command(text):
    assert _flow().standalone_request(text) is None


@pytest.mark.parametrize('text,asked', [
    ('Đang rảnh lè tối mai mình có lịch gì.', 'tối mai mình có lịch gì.'),
    ('Nói chuyện nãy giờ quên mất tối mai mình có bận gì không ta.', 'tối mai mình có bận gì không ta.'),
    ('Tối mai mình có lịch gì.', 'Tối mai mình có lịch gì.'),
    ('Chiều mai rảnh quá mình có lịch gì không', 'Chiều mai rảnh quá mình có lịch gì không'),
])
def test_a_schedule_question_is_read_past_the_chat(text, asked):
    assert _flow().calendar.question_without_chat_lead(text) == asked


def test_this_year_is_understood_in_a_task_deadline():
    deadline = _flow().calendar._task_deadline('5 giờ chiều ngày 30 tháng 12 năm nay')
    assert (deadline.date, deadline.time) == ('2026-12-30', '17:00')


@pytest.mark.parametrize('text', ['Không đâu bạn đừng lưu', 'Mình đổi ý rồi', 'Khoan đã đừng tạo', 'Thôi đừng nhắc nữa'])
def test_taking_it_back_with_a_lead_in_is_a_refusal(text):
    assert classify_confirmation(text) in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL)


@pytest.mark.parametrize('text', ['Đúng, lưu đi', 'Đồng ý'])
def test_consent_is_still_consent(text):
    assert classify_confirmation(text) == ConfirmationKind.CONFIRM


@pytest.mark.parametrize('text,offered', [
    ('Trà sữa ngon thật đấy.', False),
    ('Hôm qua mình quên mất một cuộc hẹn ngại quá.', False),
    ('Hồi nhỏ mẹ hay nhắc mình ăn cơm lắm.', False),
    ('Mình thấy ngày nào cũng giống nhau.', False),
    ('Mình đổi phòng trọ lần thứ ba trong năm rồi.', False),
    ('Hãy nhớ mình thích ăn phở bò.', True),
    ('Mình nghe chả đào lắm luôn bạn nhớ dùm mình thích uống chả đào nha.', True),
    ('Mình thích uống trà đào.', True),
    ('Mình bị dị ứng tôm.', True),
])
def test_memory_writer_is_offered_only_when_there_is_something_to_keep(text, offered):
    from app.services.live_local import hidden_memory_tools
    assert ('memory_create_proposal' not in hidden_memory_tools(text)) is offered


@pytest.mark.parametrize('text', ['Xoá sở thích uống chả đào của mình.', 'Quên chuyện mình thích uống nước mía đi.'])
def test_forgetting_a_liking_is_read_as_a_removal(text):
    from app.services.live_local import asks_to_forget
    assert asks_to_forget(text)


@pytest.mark.parametrize('text,hidden', [
    ('Bị nhắc hoài cũng phiền mà không ai nhắc lại nhớ.', 3),
    ('Người ta nói uống nước nhiều thì tốt.', 3),
    ('Đổi nơi ở của mình thành Đà Nẵng.', 1),
    ('Cập nhật giúp mình số điện thoại.', 1),
    ('Bạn biết tên mình là gì không.', 0),
])
def test_memory_writers_are_offered_only_when_asked(text, hidden):
    from app.services.live_local import asks_to_remember, hidden_memory_tools
    assert len(hidden_memory_tools(text)) == hidden
    assert not asks_to_remember(text)


@pytest.mark.parametrize('text,plain', [
    ('Người ta nói uống nước nhiều thì tốt.', True),
    ('Cà phê sữa nóng là chân ái.', True),
    ('Mình vừa xem một bộ phim hài.', True),
    ('Lần sau chắc bớt mua đồ lạnh.', True),
    ('Nấu cơm mà quên bật nút là chuyện thường.', True),
    ('Trà sữa ngon thật đấy bạn ơi.', True),
    ('Mình thích uống gì.', False),
    ('Ngày mai mình có lịch gì.', False),
    ('Hãy nhớ mình thích ăn phở bò.', False),
    ('Quên sở thích uống nước mía đi.', False),
    ('Tôi xong báo cáo nộp rồi nhé.', False),
    ('Mai mình đi khám răng lúc 9 giờ.', False),
    ('Đá bóng với bạn.', False),
])
def test_only_talk_with_nothing_to_do_skips_the_business_tools(text, plain):
    from app.services.live_local import is_plain_talk
    assert is_plain_talk(text) is plain


def test_plain_talk_is_offered_no_business_tool():
    from app.services.live_local import hidden_small_talk_tools
    from app.personal_assistant.tool_registry import _NATIVE
    assert hidden_small_talk_tools('Mình vừa xem một bộ phim hài.') == frozenset(_NATIVE)
    assert not hidden_small_talk_tools('Mai mình đi khám răng lúc 9 giờ.')
