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
    ('Bị nhắc hoài cũng phiền mà không ai nhắc lại nhớ.', 4),
    ('Người ta nói uống nước nhiều thì tốt.', 4),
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


def _plan_analysis(text, args, *, pending=None):
    import json
    from dataclasses import replace
    from app.core.llm_config import LLMSettings
    from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
    from app.personal_assistant.tool_registry import native_tool_analysis, native_tool_definitions
    allowed = {'schedule.query', 'plan.query', 'plan.create', 'plan.update', 'plan.cancel', 'planning.commit'}
    request = LLMRequest(ConversationKey('9', 'fixture', '6'), 'turn', text, 'System', (), LLMSettings())
    request = replace(request, tools=native_tool_definitions(allowed, proposals=True, controls=True),
                      tool_choice='required')
    return native_tool_analysis(NativeToolCall('c', 'plan_create_proposal', json.dumps(args, ensure_ascii=False)),
                                request, allowed, proposals=True, controls=True)


_SWIM = 'Lập kế hoạch học bơi từ ngày 1 tháng 4 đến ngày 14 tháng 4 năm 2027, 6 buổi, mỗi buổi 45 phút.'


@pytest.mark.parametrize('args', [
    {'goal': 'học bơi', 'session_count': 6, 'duration_minutes': 45},
    {'goal': 'học bơi', 'session_count': 6, 'duration_minutes': 45,
     'period_text': 'từ ngày 1 tháng 4 đến ngày 14 tháng 4 năm 2027'},
])
def test_a_plan_range_with_the_year_said_once_is_accepted_without_model_dates(args):
    entities = _plan_analysis(_SWIM, args).operations[0].entities
    assert (entities.start.date, entities.end.date) == ('2027-04-01', '2027-04-14')


def test_a_plan_range_without_any_year_still_asks_for_it():
    text = 'Lập kế hoạch học bơi từ ngày 1 tháng 4 đến ngày 14 tháng 4, 6 buổi, mỗi buổi 45 phút.'
    with pytest.raises(ValueError, match='năm nào'):
        _plan_analysis(text, {'goal': 'học bơi', 'session_count': 6, 'duration_minutes': 45})


@pytest.mark.parametrize('text,key,quote', [
    ('Lập kế hoạch học bơi 6 buổi, mình thức dậy lúc 6 giờ sáng và học buổi tối.', 'wake_evidence',
     'thức dậy lúc 6 giờ'),
    ('Lập kế hoạch học bơi 6 buổi, mình đi ngủ lúc 11 giờ đêm.', 'sleep_evidence', 'đi ngủ lúc 11 giờ'),
])
def test_a_wake_or_sleep_time_the_user_said_is_kept_when_the_model_omits_it(text, key, quote):
    operation = _plan_analysis(text, {'goal': 'học bơi', 'session_count': 6}).operations[0]
    assert operation.planning[key].startswith(quote)


def test_a_plan_answer_with_the_wake_time_inside_a_sentence_fills_the_draft():
    import json
    from app.core.llm_config import LLMSettings
    from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
    from app.personal_assistant.tool_registry import native_pending_turn, native_tool_definitions
    snap = {'domain': 'planning', 'state': 'PLANNING_DRAFT', 'fields': {}, 'missing': ('wake_time',)}
    text = 'Mình thức dậy lúc 6 giờ sáng và học buổi tối'
    request = LLMRequest(ConversationKey('9', 'fixture', '6'), 'turn', text, 'System', (), LLMSettings(),
        tools=native_tool_definitions({'plan.create'}, proposals=True, controls=True, pending=snap),
        tool_choice='required')
    call = NativeToolCall('c', 'pending_response', json.dumps({'kind': 'supplement', 'evidence': text}))
    turn = native_pending_turn(call, request, snap)
    patch = getattr(turn, '_planning_patch', None) or {}
    nested = (patch.get('planning') or {}) if patch else {}
    found = nested.get('wake_evidence') or (
        turn.operations and (turn.operations[0].planning or {}).get('wake_evidence'))
    assert found and 'thức dậy lúc 6 giờ' in found


def test_a_wake_time_in_the_same_sentence_is_not_the_start_of_the_range():
    text = _SWIM[:-1] + ', mình thức dậy lúc 6 giờ sáng.'
    entities = _plan_analysis(text, {'goal': 'học bơi', 'session_count': 6, 'duration_minutes': 45}).operations[0].entities
    assert (entities.start.date, entities.end.date) == ('2027-04-01', '2027-04-14')


def test_a_deadline_repeating_the_range_end_is_dropped_when_the_year_is_said_once():
    entities = _plan_analysis(_SWIM, {'goal': 'học bơi', 'session_count': 6, 'duration_minutes': 45,
        'deadline': {'raw': 'ngày 14 tháng 4 năm 2027'}}).operations[0].entities
    assert entities.end.date == '2027-04-14' and entities.deadline is None


def test_an_invented_weekly_rate_is_still_refused():
    with pytest.raises(ValueError, match='weekly frequency'):
        _plan_analysis(_SWIM, {'goal': 'học bơi', 'session_count': 6, 'sessions_per_week': 3})


@pytest.mark.parametrize('text', [
    'Hồi nhỏ mẹ hay nhắc mình ăn cơm lắm.',
    'Điện thoại cũ của mình cứ báo thức lúc nửa đêm.',
    'Mình đổi phòng trọ lần thứ ba trong năm rồi.',
    'Ninh có trí nhớ kém lắm học gì cũng quên.',
])
def test_a_statement_is_not_offered_the_memory_reader(text):
    from app.services.live_local import hidden_memory_tools
    assert 'memory_query' in hidden_memory_tools(text)


@pytest.mark.parametrize('text', [
    'Mình thích ăn gì?',
    'Bạn nhớ tên mình không.',
    'Đọc lại những gì bạn đã ghi nhớ về mình.',
    'Cho mình biết thói quen của mình.',
    'Sinh nhật mình là khi nào',
    'Hãy nhớ mình thích ăn phở bò.',
])
def test_asking_about_what_was_kept_still_gets_the_memory_reader(text):
    from app.services.live_local import hidden_memory_tools
    assert 'memory_query' not in hidden_memory_tools(text)


@pytest.mark.parametrize('text', ['Được đó.', 'Được thôi.', 'Đồng ý đó nha.', 'Ok đó.'])
def test_a_relaxed_yes_is_consent(text):
    assert classify_confirmation(text) == ConfirmationKind.CONFIRM


@pytest.mark.parametrize('text', ['Không được đó.', 'Chưa được đó.', 'Được đó nhưng đổi giờ.', 'Không đồng ý đó.'])
def test_a_relaxed_no_or_a_condition_is_not_consent(text):
    assert classify_confirmation(text) != ConfirmationKind.CONFIRM


@pytest.mark.parametrize('text,day', [
    ('Tạo lịch đá cầu từ 7 giờ đến 8 giờ tối nay.', '2026-12-13'),
    ('Tạo lịch đá cầu từ 7 giờ đến 8 giờ tối mai.', '2026-12-14'),
    ('Tạo lịch đá cầu tối nay từ 7 giờ đến 8 giờ.', '2026-12-13'),
])
def test_the_part_of_day_after_the_clock_names_the_day(text, day):
    calendar = CalendarVoiceWorkflow()
    calendar._clock = lambda: datetime(2026, 12, 13, 17, 30, tzinfo=ZONE)
    parsed = calendar._parse(text, partial=True, operation='create')
    assert (parsed['title'], parsed['date'], parsed['starts_at'][11:16], parsed['ends_at'][11:16]) == (
        'đá cầu', day, '19:00', '20:00')


@pytest.mark.parametrize('heard,written', [
    ('30 phút nữa nhấp mình uống thuốc.', '30 phút nữa nhắc mình uống thuốc.'),
    ('Sáng mai 9 giờ nhớ nhất mình gọi cho mẹ nha.', 'Sáng mai 9 giờ nhắc mình gọi cho mẹ nha.'),
    ('30 phút nữ nhắc mình đi tắm.', '30 phút nữa nhắc mình đi tắm.'),
    ('Mình nhớ nhất là món phở của mẹ.', 'Mình nhớ nhất là món phở của mẹ.'),
])
def test_a_reminder_verb_misheard_by_the_speech_model_is_written_back(heard, written):
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(heard) == written


def test_going_to_bed_in_a_story_is_not_a_fact_to_keep_but_a_habit_still_is():
    from app.services.live_local import hidden_memory_tools
    assert 'memory_create_proposal' in hidden_memory_tools('Tức quá mình tắt ti vi đi ngủ.')
    assert 'memory_create_proposal' not in hidden_memory_tools('Mình thường đi ngủ lúc 11 giờ đêm.')
    assert 'memory_create_proposal' not in hidden_memory_tools('Mình thức dậy lúc 6 giờ sáng.')


def test_a_life_plan_joke_is_not_a_planning_request():
    from app.services.live_local import hidden_small_talk_tools
    assert hidden_small_talk_tools('Kế hoạch đời mình chắc là ăn rồi ngủ thôi.')
    assert not hidden_small_talk_tools('Lập kế hoạch học bơi từ ngày 1 tháng 4.')


@pytest.mark.parametrize('reply,spoken', [
    ('Sở thích của bạn: 1. uống nước biếc; 2. ăn hành; 3. uống cà phê sữa.',
     'Sở thích của bạn: uống nước biếc; ăn hành; uống cà phê sữa.'),
    ('Hôm nay bạn có lịch 1. ôn thi tiếng Anh, từ 6 giờ đến 6 giờ 30 phút; 2. khám mắt, từ 9 giờ đến 10 giờ.',
     'Hôm nay bạn có lịch ôn thi tiếng Anh, từ 6 giờ đến 6 giờ 30 phút; khám mắt, từ 9 giờ đến 10 giờ.'),
    ('Thông tin thói quen đã lưu: 1. ngủ dậy lúc 6h sáng | 2. đi ngủ lúc 12h đêm.',
     'Thông tin thói quen đã lưu: ngủ dậy lúc 6h sáng | đi ngủ lúc 12h đêm.'),
    # Picking by number keeps the numbers; so does a plain sentence about a date.
    ('Tên lịch chưa khớp. Bạn muốn chọn mục nào? 1. đi khám, 20/12 08:00. Ví dụ nói “số 1”.',
     'Tên lịch chưa khớp. Bạn muốn chọn mục nào? 1. đi khám, 20/12 08:00. Ví dụ nói “số 1”.'),
    ('Lịch họp vào ngày 5. mai bạn rảnh.', 'Lịch họp vào ngày 5. mai bạn rảnh.'),
    ('Đã lưu 2. Xong.', 'Đã lưu 2. Xong.'),
])
def test_list_numbers_are_not_read_aloud_unless_the_user_must_pick_one(reply, spoken):
    from app.services.live_local import without_list_numbers
    assert without_list_numbers(reply) == spoken


@pytest.mark.parametrize('text', ['Sở thích của tôi là gì.', 'Thói quen của tôi là gì.', 'Mình thích gì.'])
def test_a_broad_preference_or_habit_recall_is_a_fixed_read(text):
    from app.services.voice_memory import is_broad_category_recall
    assert is_broad_category_recall(text)


@pytest.mark.parametrize('text', ['Mình thích ăn phở bò.', 'Sở thích uống nước mía của mình là gì.', 'Hôm nay tôi có lịch gì.'])
def test_only_a_broad_recall_skips_the_model(text):
    from app.services.voice_memory import is_broad_category_recall
    assert not is_broad_category_recall(text)


def test_a_plan_date_the_user_never_said_is_still_refused():
    with pytest.raises(ValueError, match='Ungrounded planning date'):
        _plan_analysis('Tôi muốn tạo kế hoạch đi cà phê vào mỗi buổi sáng trong tuần.',
                       {'goal': 'đi cà phê', 'start': ' ', 'end': 'trong tuần này'})


# ---- Latest board sessions: chat before a reminder, answer to "which day?", greeting heard wrongly ----

def test_a_reminder_after_chat_with_no_pause_is_still_a_reminder():
    parsed = _flow().standalone_request('Mình hay quay 30 phút nữa nhắc mình uống nước nhé.')
    assert parsed['message'] == 'uống nước'


def test_the_answer_to_which_day_keeps_the_task_the_user_already_said():
    flow = _flow()
    context = TrustedToolContext('7', 'follow', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    asked = flow.standalone_for_turn(context, 'Nhắc mình lúc 7 giờ gọi cho ba nhé lâu rồi mình chưa gọi.')
    assert isinstance(asked, str) and 'ngày nào' in asked
    parsed = flow.standalone_for_turn(context, 'Nhắc vào lúc 7 giờ tối hôm nay.')
    assert (parsed['remind_at'], parsed['message']) == ('2026-12-13T19:00:00+07:00', 'gọi cho ba')
    # One answer only: a later time-only sentence has no task to borrow.
    assert flow.standalone_for_turn(context, 'Nhắc vào lúc 8 giờ tối hôm nay.') is None


def test_an_unrelated_sentence_does_not_borrow_an_old_reminder_task():
    flow = _flow()
    context = TrustedToolContext('7', 'unrelated', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    assert isinstance(flow.standalone_for_turn(context, 'Nhắc mình lúc 7 giờ gọi cho ba.'), str)
    assert flow.standalone_for_turn(context, 'Hôm nay trời đẹp quá nhỉ.') is None
    assert flow.standalone_for_turn(context, 'Nhắc vào lúc 7 giờ tối hôm nay.') is None


@pytest.mark.parametrize('heard,written', [
    ('Hê lô hai bà sở thích của tôi là gì.', 'sở thích của tôi là gì.'),
    ('Hê lô ai bạ những sở thích của tôi là gì.', 'những sở thích của tôi là gì.'),
    ('Hê lô bai ba tôi có những sở thích nào.', 'tôi có những sở thích nào.'),
    ('Hê lô.', 'Hê lô.'),
])
def test_a_greeting_heard_as_hello_aiva_is_dropped(heard, written):
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(heard) == written


# ---- Business replies said naturally, never with other facts ----

@pytest.mark.parametrize('original,reworded', [
    ('Bạn có muốn đặt nhắc nhở “uống nước” lúc 17 giờ 18 phút, hôm nay không?',
     'Mình đặt nhắc “uống nước” lúc 17 giờ 18 phút hôm nay cho bạn nhé?'.replace('“', '').replace('”', '')),
    ('Đã đặt nhắc nhở độc lập.', 'Xong rồi, mình đã đặt nhắc nhở cho bạn.'),
    ('Tôi đã ghi nhớ thông tin bạn yêu cầu.', 'Mình nhớ rồi nhé.'),
    ('Hôm nay bạn có lịch 1. đi khám, từ 10 giờ đến 11 giờ.', 'Hôm nay bạn có lịch đi khám, từ 10 giờ đến 11 giờ.'),
    ('Kế hoạch bắt đầu ngày nào? Kế hoạch kết thúc ngày nào?',
     'Bạn định bắt đầu kế hoạch ngày nào? Còn kế hoạch kết thúc ngày nào?'),          # the same two questions
    ('Lịch kết thúc lúc mấy giờ? Ví dụ nói “đến 8 giờ sáng”.', 'Lịch kết thúc lúc mấy giờ? Ví dụ bạn nói đến 8 giờ sáng.'),
    ('Chưa tìm thấy thông tin phù hợp đã được ghi nhớ.', 'Mình chưa tìm thấy thông tin phù hợp nào trong trí nhớ.'),
])
def test_a_reworded_reply_that_keeps_every_fact_is_accepted(original, reworded):
    from app.services.llm import reworded_keeps_facts
    assert reworded_keeps_facts(original, reworded)


def test_a_number_the_user_just_said_may_be_repeated_but_no_other():
    from app.services.llm import reworded_keeps_facts
    said = 'Ngày 21 tháng 12 mình có lịch gì.'
    assert reworded_keeps_facts('Ngày bạn hỏi là năm nào?', 'Ngày 21 tháng 12 bạn hỏi là của năm nào?', said)
    assert not reworded_keeps_facts('Ngày bạn hỏi là năm nào?', 'Ngày 22 tháng 12 bạn hỏi là của năm nào?', said)
    assert not reworded_keeps_facts('Ngày bạn hỏi là năm nào?', 'Ngày 21 tháng 12 bạn hỏi là của năm nào?')


@pytest.mark.parametrize('original,state', [
    ('Kế hoạch: tập đàn, đang thực hiện, tiến độ 0%.', 'thông tin tra cứu'),
    ('Chưa tìm thấy thông tin phù hợp đã được ghi nhớ.', 'thông tin tra cứu'),
    ('Đã đặt nhắc nhở độc lập.', 'ĐÃ hoàn tất'),
    ('Bạn có muốn lưu lịch đi bơi không?', 'CHƯA được thực hiện'),
])
def test_the_model_is_told_whether_a_reply_is_a_question_a_lookup_or_a_receipt(original, state):
    from app.services.llm import _reword_state
    assert state in _reword_state(original)


@pytest.mark.parametrize('original,reworded', [
    ('Bạn có muốn đặt nhắc nhở “uống nước” lúc 17 giờ 18 phút, hôm nay không?',
     'Mình đặt nhắc uống nước lúc 17 giờ 20 phút hôm nay nhé?'),        # another time
    ('Bạn có muốn đặt nhắc nhở “uống nước” lúc 17 giờ 18 phút, hôm nay không?',
     'Mình đã đặt nhắc uống nước lúc 17 giờ 18 phút hôm nay.'),          # a question became a receipt
    ('Đã đặt nhắc nhở độc lập.', 'Đã đặt xong, bạn cần gì nữa không?'),   # a statement became a question
    ('Bạn muốn đặt nhắc “gọi cho ba” lúc 20 giờ không?', 'Bạn muốn đặt nhắc lúc 20 giờ không?'),  # lost the task
    ('Hôm nay bạn chưa có lịch.', 'Hôm nay bạn có lịch đi khám.'),       # a negation flipped
    ('Đã xóa nhắc nhở.', 'Đã xóa nhắc nhở.\nChúc bạn một ngày tốt lành!'),  # more than one line
    ('Xóa nhắc đi đổ rác, giữ nguyên lịch, đúng không?', 'Tôi đã xóa nhắc đi đổ rác và giữ nguyên lịch, đúng không?'),  # not done yet
    ('Lịch khám mắt, ngày 29 tháng 12, từ 9 giờ đến 10 giờ. Bạn xác nhận lưu chứ?',
     'Tôi đã thêm lịch khám mắt ngày 29 tháng 12 từ 9 giờ đến 10 giờ. Bạn xác nhận lưu chứ?'),
    ('Đã xóa nhắc nhở đi đổ rác.', 'Mình sẽ xóa nhắc nhở đi đổ rác.'),     # a receipt became a plan
    ('Đã đặt nhắc nhở độc lập.', ''),
    ('Kế hoạch bắt đầu ngày nào?', 'Kế hoạch bắt đầu ngày nào? Bạn muốn mấy buổi?'),   # a question the workflow did not ask
    ('Sở thích: uống trà đào.', 'Bạn có muốn mình lưu sở thích uống trà đào không?'),  # a lookup became an offer
])
def test_a_reworded_reply_that_changes_a_fact_is_refused(original, reworded):
    from app.services.llm import reworded_keeps_facts
    assert not reworded_keeps_facts(original, reworded)


def _reword(original, outputs, *, delay=0.0):
    from app.core.llm_config import LLMSettings
    from app.models.llm import ConversationKey, LLMRequest, ProviderDelta, ProviderDone
    from app.services.audio_context import AudioContext
    from app.services.llm import reword_verified_reply
    seen = []

    class Adapter:
        async def stream(self, request, context):
            seen.append(request)
            await asyncio.sleep(delay)
            for part in outputs:
                yield ProviderDelta(part)
            yield ProviderDone(True, 'completed')
    request = LLMRequest(ConversationKey('9', 'fixture', '6'), 'turn', 'Đồng ý.', 'System', (), LLMSettings())
    result = asyncio.run(reword_verified_reply(Adapter(), request, original, AudioContext(deadline=None), 'Đồng ý.'))
    return result, seen


def test_the_model_voices_the_verified_reply_without_history_or_tools():
    result, seen = _reword('Đã đặt nhắc nhở độc lập.', ['Xong rồi, ', 'mình đã đặt nhắc nhở cho bạn.'])
    assert result == 'Xong rồi, mình đã đặt nhắc nhở cho bạn.'
    assert seen[0].tools == () and seen[0].history == ()
    assert 'Đã đặt nhắc nhở độc lập.' in seen[0].transcript


def test_a_wrong_or_late_model_answer_leaves_the_workflow_reply():
    assert _reword('Đã xóa nhắc “đi đổ rác”.', ['Mình đã xóa nhắc đi mua sữa.'])[0] == 'Đã xóa nhắc “đi đổ rác”.'
    from app.services import llm
    saved = llm._REWORD_TIMEOUT_SECONDS
    llm._REWORD_TIMEOUT_SECONDS = 0.05
    try:
        assert _reword('Đã đặt nhắc nhở độc lập.', ['Xong rồi.'], delay=0.5)[0] == 'Đã đặt nhắc nhở độc lập.'
    finally:
        llm._REWORD_TIMEOUT_SECONDS = saved


@pytest.mark.parametrize('original', [
    'Chưa xác minh được kết quả. Bạn hãy kiểm tra lại.',
    'Bản nháp vẫn được giữ. Bạn muốn xác nhận, sửa thông tin hay hủy đề xuất?',
    'x' * 500,
])
def test_uncertain_or_long_replies_are_never_sent_to_the_model(original):
    result, seen = _reword(original, ['Mình nói lại nhé.'])
    assert result == original and not seen


def test_rewording_can_be_switched_off(monkeypatch):
    monkeypatch.setenv('AIVA_NATURAL_BUSINESS_REPLY', 'false')
    result, seen = _reword('Đã đặt nhắc nhở độc lập.', ['Xong rồi.'])
    assert result == 'Đã đặt nhắc nhở độc lập.' and not seen


# ---- "Ngày mai tao khá bận nhưng vẫn muốn tập thể dục": read the day, suggest, then save with confirmation ----

@pytest.mark.parametrize('text,activity,day', [
    ('Ngày mai tao khá bận nhưng tao vẫn muốn tập thể dục.', 'tập thể dục', 'ngày mai'),
    ('Mai mình bận lắm mà vẫn định đi chạy bộ một chút.', 'đi chạy bộ', 'mai'),
    ('Chủ nhật này tôi muốn đi đá bóng với bạn.', 'đi đá bóng với bạn', 'chủ nhật'),
    ('Mai tao cần đi khám răng mà chưa biết lúc nào rảnh.', 'đi khám răng', 'mai'),
    ('Hôm nay mình hơi lười nhưng muốn đọc sách một lúc.', 'đọc sách', 'hôm nay'),
])
def test_a_wish_to_do_something_on_a_named_day_is_recognised(text, activity, day):
    from app.services.live_local import activity_wish
    assert activity_wish(text) == (activity, day)


@pytest.mark.parametrize('text', [
    'Ngày mai tao muốn tập thể dục lúc 6 giờ sáng.',            # already has its hour: a plain command
    'Tôi muốn lập kế hoạch tập thể dục mỗi sáng.',
    'Mai tôi muốn biết thời tiết thế nào.',                       # not something to do
    'Mình muốn tập thể dục.',                                      # no day named
    'Nhắc mình mai muốn tập thể dục.',
])
def test_other_sentences_are_not_a_wish_for_a_day(text):
    from app.services.live_local import activity_wish
    assert activity_wish(text) is None


def test_a_wish_gets_free_talk_with_the_verified_schedule_and_no_business_tool():
    from app.personal_assistant.tool_registry import _NATIVE
    from app.services.live_local import activity_wish_prompt, hidden_small_talk_tools
    assert hidden_small_talk_tools('Ngày mai tao khá bận nhưng tao vẫn muốn tập thể dục.') == frozenset(_NATIVE)
    prompt = activity_wish_prompt('tập thể dục', 'ngày mai', 'Ngày mai bạn có lịch 1. ôn thi, từ 6 giờ đến 7 giờ.')
    assert 'ôn thi, từ 6 giờ đến 7 giờ' in prompt and 'Chưa lưu hay đặt gì cả' in prompt


def test_the_hour_picked_after_the_suggestion_becomes_the_users_own_create_command():
    import time
    from app.services.live_local import activity_wish_followup
    session = SimpleNamespace(key=('u', 'd', 's'))
    wish = {'key': session.key, 'activity': 'tập thể dục', 'day': 'ngày mai', 'at': time.monotonic()}
    assert activity_wish_followup(wish, session, 'Vậy tập lúc 6 giờ sáng đi.') == 'Tạo lịch tập thể dục lúc 6 giờ sáng ngày mai'
    assert (activity_wish_followup(wish, session, 'Từ 5 giờ chiều đến 6 giờ chiều nhé.')
            == 'Tạo lịch tập thể dục Từ 5 giờ chiều đến 6 giờ chiều ngày mai')
    # Never a command from the assistant's words, from someone else's session, from a stale wish or a no.
    assert activity_wish_followup(wish, session, 'Ừ được đó.') is None
    assert activity_wish_followup(wish, session, 'Không tập lúc 6 giờ sáng đâu.') is None
    assert activity_wish_followup(wish, SimpleNamespace(key=('x', 'y', 'z')), 'Vậy tập lúc 6 giờ sáng đi.') is None
    assert activity_wish_followup({**wish, 'at': time.monotonic() - 700}, session, 'Vậy tập lúc 6 giờ sáng đi.') is None
    assert activity_wish_followup(None, session, 'Vậy tập lúc 6 giờ sáng đi.') is None
    parsed = _flow().calendar._parse('Tạo lịch tập thể dục lúc 6 giờ sáng ngày mai', partial=True)
    assert parsed['title'] == 'tập thể dục' and parsed['starts_at'] == '2026-12-14T06:00:00+07:00'


def test_the_day_named_in_free_talk_is_read_from_the_schedule(monkeypatch):
    calendar = _flow().calendar
    asked = []

    async def read(start, end, label, title_filter, *args, **kwargs):
        asked.append((start.day, label))
        return 'Ngày mai bạn có lịch 1. ôn thi, từ 6 giờ đến 7 giờ.'

    monkeypatch.setattr(calendar, '_read_schedule', read)
    context = TrustedToolContext('7', 'wish', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    reply = asyncio.run(calendar.day_schedule_for_talk('Ngày mai tao khá bận nhưng vẫn muốn tập thể dục.',
                                                       context, object(), object()))
    assert reply.startswith('Ngày mai bạn có lịch') and asked and asked[0][0] == 14


def test_rewording_uses_the_raw_provider_and_never_the_backend_bound_adapter():
    from app.core.llm_config import LLMSettings
    from app.models.llm import ConversationKey, LLMRequest, ProviderDelta, ProviderDone
    from app.services.audio_context import AudioContext
    from app.services.llm import reword_verified_reply

    class Bound:
        async def stream(self, request, context):
            raise AssertionError('the Backend-bound adapter would open a second turn and quota record')
            yield

    class Raw:
        async def stream(self, request, context):
            yield ProviderDelta('Xong rồi, mình đã đặt nhắc nhở cho bạn.')
            yield ProviderDone(True, 'completed')

    bound = Bound()
    bound.reword_adapter = Raw()
    request = LLMRequest(ConversationKey('9', 'fixture', '6'), 'turn', 'Đồng ý.', 'System', (), LLMSettings())
    assert asyncio.run(reword_verified_reply(bound, request, 'Đã đặt nhắc nhở độc lập.', AudioContext(deadline=None),
                                             'Đồng ý.')) == 'Xong rồi, mình đã đặt nhắc nhở cho bạn.'


@pytest.mark.parametrize('text,what,day', [
    ('Tối nay tao sợ quên gọi cho mẹ.', 'gọi cho mẹ', 'tối nay'),
    ('Mai mình hay quên uống thuốc lắm.', 'uống thuốc lắm', 'mai'),
])
def test_a_fear_of_forgetting_on_a_named_day_is_a_reminder_wish(text, what, day):
    from app.services.live_local import reminder_wish
    assert reminder_wish(text) == (what, day)


def test_the_hour_after_a_reminder_wish_is_the_users_own_reminder_command():
    import time
    from app.services.live_local import activity_wish_followup, reminder_wish
    session = SimpleNamespace(key=('u', 'd', 's'))
    wish = {'key': session.key, 'kind': 'reminder', 'activity': 'gọi cho mẹ', 'day': 'tối nay', 'at': time.monotonic()}
    said = activity_wish_followup(wish, session, 'Tám giờ tối nhé.')
    assert said is None  # words for numbers are not read as an hour
    said = activity_wish_followup(wish, session, '8 giờ tối nhé.')
    assert said == 'Nhắc mình gọi cho mẹ lúc 8 giờ tối hôm nay'
    parsed = _flow().standalone_request(said)
    assert (parsed['remind_at'], parsed['message']) == ('2026-12-13T20:00:00+07:00', 'gọi cho mẹ')
    assert reminder_wish('Tối nay tôi muốn nhắc gọi cho mẹ.') is None
    chiều = activity_wish_followup({**wish, 'activity': 'đi bơi', 'day': 'chiều mai', 'kind': 'event'}, session, 'Lúc 5 giờ nhé.')
    assert chiều == 'Tạo lịch đi bơi lúc 5 giờ chiều ngày mai'


def test_a_day_and_month_in_free_talk_is_the_next_such_day_without_asking_the_year(monkeypatch):
    calendar = _flow().calendar
    asked = []

    async def read(start, end, label, title_filter, *args, **kwargs):
        asked.append((start.year, start.month, start.day))
        return 'Ngày bạn chưa có lịch.'

    monkeypatch.setattr(calendar, '_read_schedule', read)
    context = TrustedToolContext('7', 'dated', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    for text in ('Ngày 22 tháng 12 mình cần đi mua đồ cho mẹ.', 'Ngày 5 tháng 1 mình cần đi mua đồ cho mẹ.'):
        assert asyncio.run(calendar.day_schedule_for_talk(text, context, object(), object()))
    # The clock of these tests is 13/12/2026: 22/12 is this year, 5/1 has passed this year so it is next year.
    assert asked == [(2026, 12, 22), (2027, 1, 5)]


@pytest.mark.parametrize('text,command', [
    ('Xóa cái đầu tiên đi.', 'Xóa lịch ôn thi tiếng Anh ngày 14 tháng 12 năm 2026'),
    ('Hủy cái thứ hai nhé.', 'Hủy lịch khám mắt ngày 14 tháng 12 năm 2026'),
    ('Dời cái cuối cùng sang mai đi.', 'Dời lịch khám mắt ngày 14 tháng 12 năm 2026 sang mai'),
    ('Đổi mục số 1 sang 9 giờ.', 'Dời lịch ôn thi tiếng Anh ngày 14 tháng 12 năm 2026 sang 9 giờ'),
])
def test_a_spoken_reference_to_the_last_calendar_read_names_that_event(text, command):
    calendar = _flow().calendar
    context = TrustedToolContext('7', 'refs', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    calendar.remember_recent_query(context, 'calendar', [
        {'id': 1, 'title': 'ôn thi tiếng Anh', 'starts_at': '2026-12-14T06:00:00+07:00', 'ends_at': '2026-12-14T06:30:00+07:00', 'version': 1},
        {'id': 2, 'title': 'khám mắt', 'starts_at': '2026-12-14T09:00:00+07:00', 'ends_at': '2026-12-14T10:00:00+07:00', 'version': 1}])
    assert calendar.list_reference_command(text, context) == command


def test_a_reference_without_a_calendar_read_or_a_clear_row_changes_nothing():
    calendar = _flow().calendar
    context = TrustedToolContext('7', 'norefs', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    assert calendar.list_reference_command('Xóa cái đầu tiên đi.', context) is None
    calendar.remember_recent_query(context, 'calendar', [
        {'id': 1, 'title': 'a', 'starts_at': '2026-12-14T06:00:00+07:00', 'ends_at': '2026-12-14T07:00:00+07:00', 'version': 1},
        {'id': 2, 'title': 'b', 'starts_at': '2026-12-14T08:00:00+07:00', 'ends_at': '2026-12-14T09:00:00+07:00', 'version': 1}])
    assert calendar.list_reference_command('Xóa cái đó đi.', context) is None       # two rows: which one?
    assert calendar.list_reference_command('Xóa cái thứ ba.', context) is None       # no third row
    assert calendar.list_reference_command('Tạo lịch mới.', context) is None


@pytest.mark.parametrize('said,end', [
    ('Kéo dài một tiếng.', 'đến 10 giờ sáng'), ('Trong 2 tiếng nhé.', 'đến 11 giờ sáng'), ('Khoảng nửa tiếng.', 'đến 9 giờ 30 phút sáng'),
    ('Một tiếng rưỡi đi.', 'đến 10 giờ 30 phút sáng'), ('Tới 10 giờ.', 'đến 10 giờ sáng'), ('Đến 11 giờ rưỡi.', 'đến 11 giờ 30 phút sáng'),
    ('Tới 1 giờ.', 'đến 1 giờ chiều'),
])
def test_a_duration_or_end_hour_answers_a_draft_that_lacks_only_its_end(said, end):
    calendar = _flow().calendar
    draft = {'operation': 'create', 'state': 'COLLECTING_INFO', 'title': 'đi nha sĩ',
             'starts_at': '2026-12-28T09:00:00+07:00'}
    assert calendar.end_time_answer(draft, said) == end


@pytest.mark.parametrize('draft,said', [
    ({'operation': 'create', 'state': 'COLLECTING_INFO', 'starts_at': '2026-12-28T09:00:00+07:00', 'ends_at': 'x'}, 'Kéo dài một tiếng.'),
    ({'operation': 'create', 'state': 'COLLECTING_INFO'}, 'Kéo dài một tiếng.'),
    ({'operation': 'create', 'state': 'COLLECTING_INFO', 'starts_at': '2026-12-28T09:00:00+07:00'}, 'Kéo dài hai mươi tiếng.'),
    ({'operation': 'create', 'state': 'COLLECTING_INFO', 'starts_at': '2026-12-28T09:00:00+07:00'}, 'Đặt tên là đi nha sĩ.'),
    (None, 'Kéo dài một tiếng.'),
])
def test_an_end_answer_changes_nothing_when_it_does_not_fit_the_draft(draft, said):
    assert _flow().calendar.end_time_answer(draft, said) is None


def test_a_duration_past_midnight_is_kept_as_an_amount():
    draft = {'operation': 'create', 'state': 'COLLECTING_INFO', 'starts_at': '2026-12-28T23:00:00+07:00'}
    assert _flow().calendar.end_time_answer(draft, 'Kéo dài hai tiếng.') == '120 phút'


@pytest.mark.parametrize('said,end', [
    ('Lịch kết thúc lúc 23 giờ.', 'đến 11 giờ đêm'), ('Lịch kết thúc đến 23 giờ tối.', 'đến 11 giờ đêm'),
    ('Kết thúc lúc 11 giờ tối.', 'đến 11 giờ đêm'), ('Xong lúc 23 giờ nhé.', 'đến 11 giờ đêm'),
])
def test_the_end_hour_said_in_the_words_of_the_question_answers_the_draft(said, end):
    draft = {'operation': 'create', 'state': 'COLLECTING_INFO', 'title': 'học toán', 'starts_at': '2026-02-15T22:00:00+07:00'}
    assert _flow().calendar.end_time_answer(draft, said) == end


@pytest.mark.parametrize('heard,written', [
    ('Tạo lịch học toán ngày mai lúc 9am đến 10am', 'Tạo lịch học toán ngày mai lúc 9 giờ sáng đến 10 giờ sáng'),
    ('họp từ 2pm đến 3pm', 'họp từ 2 giờ chiều đến 3 giờ chiều'),
    ('ăn tối 7 pm', 'ăn tối 7 giờ tối'),
])
def test_spoken_english_am_and_pm_become_vietnamese_clock_words(heard, written):
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(heard) == written


@pytest.mark.parametrize('said,title', [
    ('Tạo lịch đi nha sĩ ngày 28 tháng 12 lúc 9 giờ sáng.', 'đi nha sĩ'),
    ('Tạo lịch đi khám bệnh ngày 28 tháng 12 lúc 9 giờ sáng.', 'đi khám bệnh'),
])
def test_a_new_calendar_draft_keeps_the_name_said_when_the_model_leaves_it_out(said, title):
    calendar = _flow().calendar
    context = TrustedToolContext('7', 'noname', 'test', delegation_token='fixture', device_id='9',
                                 dialogue_ready=True)
    operation = SimpleNamespace(feature='PA-01', action='create', source_text=said,
                                entities=Entities(start=Temporal(raw='ngày 28 tháng 12 lúc 9 giờ sáng',
                                                                 date='2026-12-28', time='09:00')))
    reply = asyncio.run(calendar.start_recovered_create(operation, context, object(),
                                                        SimpleNamespace(check=lambda: None)))
    assert 'tên lịch' not in reply
    assert calendar._drafts[calendar._key(context)]['title'] == title


def test_a_follow_up_without_a_create_command_still_gets_no_name_from_its_words():
    calendar = _flow().calendar
    context = TrustedToolContext('7', 'noname2', 'test', delegation_token='fixture', device_id='9',
                                 dialogue_ready=True)
    said = 'ngày 28 tháng 12 lúc 9 giờ sáng'
    operation = SimpleNamespace(feature='PA-01', action='create', source_text=said,
                                entities=Entities(start=Temporal(raw=said, date='2026-12-28', time='09:00')))
    reply = asyncio.run(calendar.start_recovered_create(operation, context, object(),
                                                        SimpleNamespace(check=lambda: None)))
    assert reply == 'Bạn muốn đặt tên lịch là gì?'


@pytest.mark.parametrize('minutes,spoken', [(1440, '1 ngày'), (4320, '3 ngày'), (60, '1 giờ'), (90, '1 giờ 30 phút'),
                                            (10, '10 phút'), (0, '0 phút')])
def test_a_reminder_offset_is_read_in_days_hours_and_minutes(minutes, spoken):
    assert ReminderVoiceFlow._spoken_advance(minutes) == spoken


# ---- Natural answers to the (reworded) questions are understood ----

@pytest.mark.parametrize('said,end', [
    ('Chắc tầm một tiếng thôi.', 'đến 10 giờ sáng'), ('Chất tầm 1 tiếng thôi.', 'đến 10 giờ sáng'),
    ('Có lẽ 2 tiếng là được.', 'đến 11 giờ sáng'), ('Cỡ nửa tiếng à.', 'đến 9 giờ 30 phút sáng'),
])
def test_a_hedged_duration_answers_a_draft_that_lacks_its_end(said, end):
    draft = {'operation': 'create', 'state': 'COLLECTING_INFO', 'title': 'đi siêu thị',
             'starts_at': '2026-12-28T09:00:00+07:00'}
    assert _flow().calendar.end_time_answer(draft, said) == end


@pytest.mark.parametrize('answer', ['Ngày mai nha.', 'Này mai nhà.', 'Mai nhé.', 'Ngày mai.', 'Ngày mai nhạc.'])
def test_a_day_only_answer_keeps_the_reminder_clock_already_said(answer):
    flow = _flow()
    context = TrustedToolContext('7', 'dayonly', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    assert flow.standalone_for_turn(context, 'Nhắc mình gọi cho ba lúc 8 giờ tối.') == 'Bạn muốn nhắc vào ngày nào?'
    parsed = flow.standalone_for_turn(context, answer)
    assert (parsed['remind_at'], parsed['message']) == ('2026-12-14T20:00:00+07:00', 'gọi cho ba')


def test_a_new_clock_in_the_answer_still_replaces_the_earlier_one():
    flow = _flow()
    context = TrustedToolContext('7', 'dayclock', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    flow.standalone_for_turn(context, 'Nhắc mình gọi cho ba lúc 8 giờ tối.')
    parsed = flow.standalone_for_turn(context, 'Ngày mai lúc 9 giờ tối nha.')
    assert parsed['remind_at'] == '2026-12-14T21:00:00+07:00'


@pytest.mark.parametrize('items,expected', [
    ([], 'Ngày mai bạn chưa có lịch nào.'),
    ([{'title': 'họp nhóm', 'starts_at': '2026-12-14T02:00:00Z', 'ends_at': '2026-12-14T03:00:00Z'}],
     'Mình không thấy lịch nào tên luật. '),
])
def test_a_name_that_matches_nothing_still_answers_the_day(monkeypatch, items, expected):
    # STT heard "lịch" as "luật": the user asked about tomorrow, not about an event named "luật".
    calendar = CalendarVoiceWorkflow()
    async def saved(*_args, **_kwargs):
        return SimpleNamespace(status='SUCCESS', data={'items': items})
    monkeypatch.setattr(calendar, '_saved_tool', saved)
    monkeypatch.setattr(calendar, 'remember_recent_query', lambda *a, **k: None)
    start = datetime(2026, 12, 14, tzinfo=ZONE)
    reply = asyncio.run(calendar._read_schedule(start, start.replace(day=15), 'Ngày mai', 'luật', None, None, None))
    assert reply.startswith(expected)
    if items:
        assert 'họp nhóm' in reply


def test_a_name_over_a_long_window_keeps_the_not_found_answer(monkeypatch):
    calendar = CalendarVoiceWorkflow()
    async def saved(*_args, **_kwargs):
        return SimpleNamespace(status='SUCCESS', data={'items': []})
    monkeypatch.setattr(calendar, '_saved_tool', saved)
    monkeypatch.setattr(calendar, 'remember_recent_query', lambda *a, **k: None)
    start = datetime(2026, 12, 14, tzinfo=ZONE)
    reply = asyncio.run(calendar._read_schedule(start, start.replace(year=2027), 'Trong 365 ngày tới', 'đi nha sĩ', None, None, None))
    assert reply == 'Trong 365 ngày tới mình chưa thấy lịch nào tên đi nha sĩ. Bạn muốn tìm vào khoảng thời gian khác không?'


@pytest.mark.parametrize('text', ['Tôi hủy đi nhà.', 'Thơi hủy đi nhà.', 'Mình hủy nha.'])
def test_stt_slips_of_thoi_still_cancel_the_waiting_draft(text):
    from app.personal_assistant.confirmation import pending_stop_control
    assert pending_stop_control(text) == ConfirmationKind.CANCEL


@pytest.mark.parametrize('heard,written', [
    ('Cường đặt lịch lúc 7 giờ tối.', 'đặt lịch lúc 7 giờ tối.'), ('Cạo lịch làm báo cáo.', 'Tạo lịch làm báo cáo.'),
    ('Sáng ngày hay mươi 5 tháng 12 nhà.', 'Sáng ngày 25 tháng 12 nhà.'), ('Đến bả giờ sáng thôi.', 'Đến 7 giờ sáng thôi.'),
    ('Tới sau giờ rưỡi sáng nhé.', 'Tới 6 giờ rưỡi sáng nhé.'), ('Tầm 1 tiếng dưới á.', 'Tầm 1 tiếng rưỡi á.'),
    ('Tôi quỷ đi nhà.', 'Thôi hủy đi nha.'), ('Chất đầm 1 tiếng thôi.', 'Chắc tầm 1 tiếng thôi.'),
    ('Thạo lịch đọc sách.', 'Tạo lịch đọc sách.'), ('Đặt lịch cách tóc lúc bao giờ chiều nhé.', 'Đặt lịch cắt tóc lúc 3 giờ chiều nhé.'),
    ('Tới 10 giờ tôi nhé.', 'Tới 10 giờ tối nhé.'), ('Tạo lịch hoặc dự án.', 'Tạo lịch họp dự án.'),
    ('8 giờ tôi đi làm.', '8 giờ tôi đi làm.'), ('Lúc bao giờ thì họp.', 'Lúc bao giờ thì họp.'),
    ('Càng ngày 25 tháng 10 hài đó.', 'Càng ngày 25 tháng 12 đó.'), ('Tới 10 sợ tôi nhé.', 'Tới 10 giờ tối nhé.'),
    ('Lúc 7 sợ sáng mai.', 'Lúc 7 giờ sáng mai.'), ('Tới 8 giờ giới tôi nha.', 'Tới 8 giờ rưỡi tối nha.'),
    ('Đặc liệt học tiếng anh.', 'Đặt lịch học tiếng anh.'),
    ('Giờ buổi một của kế hoạch ôn thi cuối kỳ sang ngày 23 tháng 12 năm 2026 từ 6 giờ sáng đến 7 giờ sáng.',
     'Dời buổi một của kế hoạch ôn thi cuối kỳ sang ngày 23 tháng 12 năm 2026 từ 6 giờ sáng đến 7 giờ sáng.'),
    # Ordinary sentences stay as heard.
    ('Ngày 5 tháng 10 hai tiếng nhé.', 'Ngày 5 tháng 10 hai tiếng nhé.'), ('Xem tháng 10 hài kịch.', 'Xem tháng 10 hài kịch.'),
    ('Có 2 người sợ tôi.', 'Có 2 người sợ tôi.'),
    ('Sau giờ làm mình đi bơi.', 'Sau giờ làm mình đi bơi.'), ('Tôi hủy lịch họp.', 'Tôi hủy lịch họp.'),
    ('Hôm nay ta đi chơi.', 'Hôm nay ta đi chơi.'), ('Giờ buổi sáng tôi đi bơi.', 'Giờ buổi sáng tôi đi bơi.'),
])
def test_stt_slips_seen_in_the_filler_batch(heard, written):
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(heard) == written


@pytest.mark.parametrize('text', ['Xác nhận ô.', 'Xác nhận ok.', 'Xác nhận luôn nha.', 'Đồng ý ô.'])
def test_a_confirmation_with_a_short_tail_is_a_yes(text):
    """N16R8 16/12 23:02: "Xác nhận ô." was answered with "Bản nháp vẫn được giữ"."""
    assert classify_confirmation(text) == ConfirmationKind.CONFIRM


@pytest.mark.parametrize('text', ['Xác nhận ô nhưng đổi giờ.', 'Ô không.', 'Xác nhận không?'])
def test_a_tail_does_not_turn_other_words_into_a_yes(text):
    assert classify_confirmation(text) != ConfirmationKind.CONFIRM


def test_a_refusal_followed_by_cancel_is_a_no():
    """Sim 17/12 g7a07: "Không lưu đâu hủy đi." got "Bản nháp vẫn được giữ"."""
    assert classify_confirmation('Không lưu đâu hủy đi.') == ConfirmationKind.REJECT
    assert classify_confirmation('Không lưu đâu.') == ConfirmationKind.REJECT


def test_a_misheard_yes_lead_still_confirms():
    """Sim 17/12 g7a04: STT heard "Ừ đúng rồi lưu đi nha" as "Cứ đúng rồi lưu đi nhà."."""
    assert classify_confirmation('Cứ đúng rồi lưu đi nhà.') == ConfirmationKind.CONFIRM
    assert classify_confirmation('Cứ đúng rồi nhưng đổi giờ.') != ConfirmationKind.CONFIRM


def test_no_then_stop_cancel_is_a_cancel_but_dont_cancel_is_not():
    """Sim 17/12 g7a17: "Không thôi hủy đi." at the save question got "Bản nháp vẫn được giữ"."""
    assert classify_confirmation('Không thôi hủy đi.') == ConfirmationKind.CANCEL
    assert classify_confirmation('Không hủy.') != ConfirmationKind.CANCEL


@pytest.mark.parametrize('heard,meant', [
    ('Tạo chị học nhóm ngày 17 tháng 1 né.', 'Tạo lịch học nhóm ngày 17 tháng 1 né.'),
    ('Ở tạo luật đi bơi lúc 6 giờ sáng.', 'Ở tạo lịch đi bơi lúc 6 giờ sáng.'),
    ('Cơm tầm 3 giờ triệu á.', 'tầm 3 giờ chiều á.'),
    ('30 phút hời.', '30 phút thôi.'),
    ('Hơi hủy đi nhà.', 'Thôi hủy đi nha.'),
    ('Thơi huỷ đi nà.', 'Thôi hủy đi nha.'),
])
def test_sim_stt_slips_of_17_12_are_read_back(heard, meant):
    """Sim 17/12 g8a01-g8a03: these STT slips made the robot ask again or miss the cancel."""
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(heard) == meant


@pytest.mark.parametrize('kept', ['Chị ấy tạo lịch họp.', 'Hơi mệt, hủy đi.', 'Cơm trưa nay ngon.'])
def test_sim_stt_rules_leave_ordinary_words(kept):
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(kept) == kept


@pytest.mark.parametrize('heard,meant', [
    ('Giới hạn công việc nộp báo cáo thực tập sang ngày 2 tháng 1 nga.', 'Dời hạn công việc nộp báo cáo thực tập sang ngày 2 tháng 1 nga.'),
    ('Thêm việc mục báo cáo thực tập hạng ngày 30 tháng 12 nga.', 'Thêm việc nộp báo cáo thực tập hạn ngày 30 tháng 12 nga.'),
    ('Phá công việc nộp báo cáo thực tập nhà.', 'Xóa công việc nộp báo cáo thực tập nhà.'),
    ('Đồ nhắc đi đồ giắt sang 8 giờ sáng nhé.', 'Đổi nhắc đi đổ rác sang 8 giờ sáng nhé.'),
    ('Tạo lịch họp nhóm ngày 20 gió tháng 12 từ 2 giờ đến 3 giờ chiều nha.', 'Tạo lịch họp nhóm ngày 26 tháng 12 từ 2 giờ đến 3 giờ chiều nha.'),
])
def test_sim_stt_slips_of_task_and_edit_commands_are_read_back(heard, meant):
    """Sim 17/12 g9: these slips turned a task, a reminder change and an event into the wrong request."""
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(heard) == meant


@pytest.mark.parametrize('kept', ['Phá lấu ngon quá.', 'Đồ ăn nhà mình ngon.', 'Giới hạn tốc độ là bao nhiêu?'])
def test_task_stt_rules_leave_ordinary_words(kept):
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(kept) == kept


def test_a_particle_after_the_reminder_time_is_not_in_the_message():
    """Sim 17/12 g9r1: "nhắc mình đi đổ rác lúc 7 giờ sáng mai nhà." saved "đi đổ rác nhà"."""
    parsed = _flow().standalone_request('nhắc mình đi đổ rác lúc 7 giờ sáng mai nhà.')
    assert parsed and parsed['message'] == 'đi đổ rác', parsed
    kept = _flow().standalone_request('nhắc mình dọn nhà lúc 7 giờ sáng mai.')
    assert kept and kept['message'] == 'dọn nhà', kept


def test_upcoming_reminders_on_a_later_backend_page_are_read():
    """Sim 17/12 g9r3: 50 old pending rows filled page 1, so "Chưa có nhắc nhở sắp tới" hid tomorrow's one."""
    flow = _flow()
    old = [{'id': str(i), 'message': f'cũ {i}', 'remind_at': '2026-12-01T00:00:00Z', 'status': 'pending',
            'timezone': 'Asia/Ho_Chi_Minh'} for i in range(50)]
    new = [{'id': '427', 'message': 'đi đổ rác', 'remind_at': '2026-12-14T00:00:00Z', 'status': 'scheduled',
            'timezone': 'Asia/Ho_Chi_Minh'}]

    class Adapter:
        asked = []

        async def reminder_exchange(self, action, query, context, request_context):
            self.asked.append(query)
            return {'items': new if query.get('page') == 2 else old, 'total': 51, 'total_pages': 2}

    reply = asyncio.run(flow._query(object(), Adapter(), object()))
    assert 'đi đổ rác' in reply and '07:00 ngày 14/12' in reply, reply
    assert Adapter.asked == [{}, {'page': 2}]


@pytest.mark.parametrize('heard,meant', [
    ('Giới hạn công việt nộp báo cáo thực tập sang ngày 2 tháng 1 nga.', 'Dời hạn công việc nộp báo cáo thực tập sang ngày 2 tháng 1 nga.'),
    ('Giời lịch họp nhóm sang ngày 27 tháng 12 nhé.', 'Dời lịch họp nhóm sang ngày 27 tháng 12 nhé.'),
    ('Đội nhắc uống thuốc sang 9 giờ sáng nhé.', 'Đổi nhắc uống thuốc sang 9 giờ sáng nhé.'),
])
def test_sim_stt_slips_of_edit_verbs_are_read_back(heard, meant):
    """Sim 17/12 g9 rerun: "Dời/Đổi" heard as "Giời/Đội" before the target."""
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(heard) == meant


@pytest.mark.parametrize('heard,meant', [
    ('Phó công việc nộp báo cáo thực tập nga.', 'Xóa công việc nộp báo cáo thực tập nga.'),
    ('Giá lịch họp nhóm ngày 27 tháng 12 nga.', 'Xóa lịch họp nhóm ngày 27 tháng 12 nga.'),
    ('Thêm việc một báo cáo thực tập hạn ngày 30 tháng 12 nhà.', 'Thêm việc nộp báo cáo thực tập hạn ngày 30 tháng 12 nhà.'),
])
def test_sim_stt_slips_of_delete_and_submit_are_read_back(heard, meant):
    """Sim 17/12 g10: "Phó công việc" was turned into a reopen proposal; "Giá lịch" asked for a name."""
    from app.clients.local.stt import restore_session_word
    assert restore_session_word(heard) == meant


def test_a_task_due_time_answer_with_fillers_completes_the_deadline():
    """Sim 17/12 g10t1: "Lúc 5 giờ chiều nhé." after "hạn ngày 30 tháng 12 nhà" got "Bản nháp vẫn được giữ"."""
    flow = CalendarVoiceWorkflow()
    flow._clock = lambda: datetime(2026, 12, 17, 9, 0, tzinfo=ZONE)
    day = flow._clean_answer('ngày 30 tháng 12 nhà')
    assert day == 'ngày 30 tháng 12'
    deadline = flow._task_deadline(f"{flow._clean_answer('Lúc 5 giờ chiều nhé.')} {day}")
    assert deadline and (deadline.date, deadline.time) == ('2026-12-30', '17:00'), deadline


# --- Gemma reads what the user meant when the recogniser misheard (17/12) ---

def _repair(heard, outputs, *, history=(), delay=0.0):
    from app.core.llm_config import LLMSettings
    from app.models.llm import ConversationKey, LLMRequest, ProviderDelta, ProviderDone
    from app.services.audio_context import AudioContext
    from app.services.llm import repair_transcript
    seen = []

    class Adapter:
        async def stream(self, request, context):
            seen.append(request)
            await asyncio.sleep(delay)
            for part in outputs:
                yield ProviderDelta(part)
            yield ProviderDone(True, 'completed')
    request = LLMRequest(ConversationKey('9', 'fixture', '6'), 'turn', heard, 'System', tuple(history), LLMSettings())
    return asyncio.run(repair_transcript(Adapter(), request, AudioContext(deadline=None))), seen


@pytest.mark.parametrize('heard,meant', [
    ('Giờ lịch học nhóm sang ngày 24 tháng 12 nhé.', 'Dời lịch học nhóm sang ngày 24 tháng 12 nhé.'),
    ('Thầy lô ai ba trạo lịch họp nhóm từ ngày 2 hai đến ngày.', 'Tạo lịch họp nhóm từ ngày 22.'),
    ('Hé lô hai ba tạo lịch họp nhóm ngày 22 tháng 12 từ 2 giờ đến 4 giờ chiều.',
     'Tạo lịch họp nhóm ngày 22 tháng 12 từ 2 giờ đến 4 giờ chiều.'),
    ('Hợi y đề xuất.', 'Đồng ý đề xuất.'),
    ('Đầu mỹ.', 'Đồng ý.'),
    ('Thôi hỷ đi.', 'Thôi hủy đi.'),
    ('Tạo địch tạo lịch đi làm thêm ngày 22 tháng 12 lúc 4 giờ chiều.',
     'Tạo lịch đi làm thêm ngày 22 tháng 12 lúc 4 giờ chiều.'),
])
def test_a_misheard_sentence_becomes_what_the_user_meant(heard, meant):
    from app.models.llm import Message
    history = (Message('user', 'Tạo lịch học nhóm ngày 22 tháng 12 từ 4 giờ chiều đến 6 giờ chiều.'),
               Message('assistant', 'Bạn xác nhận lưu lịch học nhóm ngày 22 tháng 12 từ 16 giờ đến 18 giờ chứ?'))
    result, seen = _repair(heard, [meant], history=history)
    assert result == meant
    asked = seen[0]
    assert asked.tools == () and asked.history == ()
    assert heard.strip() in asked.transcript and 'Trợ lý: Bạn xác nhận lưu' in asked.transcript


@pytest.mark.parametrize('heard,guess', [
    ('Giờ lịch học nhóm sang ngày 24 tháng 12 nhé.', 'Dời lịch học nhóm sang ngày 25 tháng 12 nhé.'),
    ('Không lưu đâu.', 'Đồng ý lưu.'),
    ('Đầu mỹ.', 'Đồng ý tạo lịch họp nhóm ngày 22 tháng 12 lúc 3 giờ chiều và nhắc trước 10 phút nhé.'),
    ('Hở ý.', 'Bạn muốn xác nhận đúng không?\nĐồng ý.'),
    # Seen on the board 17/12: an end-time answer turned into a new create command.
    ('Kết thúc vào lúc 9 giờ sáng.', 'Tạo lịch kết thúc vào lúc 9 giờ sáng.'),
    # A guess that does not sound like what was heard is not a correction.
    ('Sao đi.', 'Đồng ý.'),
    ('Phỉnh u phỉ á só lệch.', 'Hủy đề xuất.'),
    # An answer without a single word is not a sentence.
    ('lịch ngày mai của tôi có gì', '{}'),
])
def test_a_repair_that_adds_a_number_drops_a_negation_or_grows_is_refused(heard, guess):
    assert _repair(heard, [guess])[0] == heard


def test_clear_answers_and_a_late_model_keep_the_heard_words():
    result, seen = _repair('Đồng ý.', ['Đồng ý.'])
    assert result == 'Đồng ý.' and seen == []
    from app.services import llm
    saved = llm._REPAIR_TIMEOUT_SECONDS
    llm._REPAIR_TIMEOUT_SECONDS = 0.05
    try:
        assert _repair('Giờ lịch học nhóm sang ngày 24.', ['Dời lịch học nhóm sang ngày 24.'],
                       delay=0.5)[0] == 'Giờ lịch học nhóm sang ngày 24.'
    finally:
        llm._REPAIR_TIMEOUT_SECONDS = saved


def test_the_repair_can_be_switched_off(monkeypatch):
    monkeypatch.setenv('AIVA_TRANSCRIPT_REPAIR', 'false')
    result, seen = _repair('Đầu mỹ.', ['Đồng ý.'])
    assert result == 'Đầu mỹ.' and seen == []


def test_board_17_12_reminder_name_and_a_bare_yes():
    # "nhắc tôi" stayed in the name, and "Có." to "Bạn có muốn đặt nhắc nhở … không?" was not consent.
    parsed = _flow().standalone_request('Hãy tạo nhắc nhở cho tôi 2 phút nữa nhắc tôi uống nước nhé.')
    assert parsed['message'] == 'uống nước', parsed
    from app.models.llm import Message
    from app.services.live_local import answers_save_question
    asked = Message('assistant', 'Bạn có muốn đặt nhắc nhở uống nước vào lúc 18 giờ hôm nay không?')
    assert answers_save_question('Có.', (asked,))
    assert not answers_save_question('Có.', (Message('assistant', 'Bạn có muốn lưu lịch họp dù trùng không?'),))


@pytest.mark.parametrize('heard,guess,history', [
    # Board 17/12 19:36: the plan name went missing and the earlier question came back word for word.
    ('Hãy cho tôi biết kế hoạch ôm thi cuối kỳ gồm những ngày nào.',
     'Hãy cho tôi biết kế hoạch gồm những ngày nào.', ()),
    ('Hãy cho tôi biết kế hoạch ôm thi cuối kỳ gồm những ngày nào.',
     'Hãy cho tôi biết kế hoạch gồm những ngày nào.',
     (('user', 'Hãy cho tôi biết kế hoạch gồm những ngày nào.'),)),
    ('Cho tôi biết kế hoạch ơn thi cuối kỳ nhé.', 'Cho tôi biết kế hoạch gồm những ngày nào.',
     (('user', 'Cho tôi biết kế hoạch gồm những ngày nào.'),)),
])
def test_a_repair_never_drops_the_name_or_repeats_an_earlier_sentence(heard, guess, history):
    from app.models.llm import Message
    assert _repair(heard, [guess], history=[Message(role, text) for role, text in history])[0] == heard


def test_a_repair_may_still_fix_the_name_and_drop_a_filler():
    meant = 'Hãy cho tôi biết kế hoạch ôn thi cuối kỳ gồm những ngày nào.'
    assert _repair('Hãy cho tôi biết kế hoạch ôm thi cuối kỳ gồm những ngày nào ạ nhé.', [meant])[0] == meant
