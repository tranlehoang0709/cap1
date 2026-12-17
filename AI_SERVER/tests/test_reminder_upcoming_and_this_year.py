import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.reminder_voice import ReminderVoiceFlow

ZONE = ZoneInfo('Asia/Ho_Chi_Minh')


def _calendar():
    calendar = CalendarVoiceWorkflow()
    calendar._clock = lambda: datetime(2026, 12, 12, 23, 0, tzinfo=ZONE)
    return calendar


def _row(message, remind_at, status='pending'):
    return {'message': message, 'remind_at': remind_at, 'status': status}


class _Adapter:
    def __init__(self, rows):
        self.rows = rows

    async def reminder_exchange(self, *args):
        return {'items': self.rows, 'total': len(self.rows)}


def _ask(rows, event_id=None):
    return asyncio.run(ReminderVoiceFlow(_calendar())._query(None, _Adapter(rows), None, event_id))


OLD = _row('Việc cũ: overdue [PA-22:overdue:2026-11-18T17:10:26.000Z]', '2026-11-18T17:10:26Z')


def test_upcoming_first_and_overdue_only_counted():
    reply = _ask([OLD,
                  _row('[PA-22:1440:2026-12-22T10:00:00.000Z] báo cáo hai', '2026-12-21T10:00:00Z', 'scheduled'),
                  _row('[PA-22:4320:2026-12-22T10:00:00.000Z] báo cáo một', '2026-12-19T10:00:00Z', 'scheduled'),
                  _row('đã hủy', '2026-12-30T10:00:00Z', 'cancelled')])
    assert reply.startswith('Nhắc nhở: báo cáo một, 17:00 ngày 19/12')
    assert reply.index('báo cáo một') < reply.index('báo cáo hai')
    assert 'Việc cũ' not in reply and 'đã hủy' not in reply and '[PA-' not in reply
    assert reply.endswith('Có 1 nhắc nhở đã quá giờ.')


def test_only_overdue():
    assert _ask([OLD]) == 'Chưa có nhắc nhở sắp tới. Có 1 nhắc nhở đã quá giờ.'


def test_event_reminders_keep_past_entries():
    row = dict(OLD, event_id='7')
    assert _ask([row], '7').startswith('Nhắc nhở: Việc cũ: overdue, 00:10 ngày 19/11')


@pytest.mark.parametrize('text', ['ngày 20 tháng 12 năm nay tôi có lịch gì',
                                  'tôi có lịch gì ngày 20/12 năm nay'])
def test_this_year_is_a_year(text):
    calendar = _calendar()
    start, end, phrase, _ = calendar._pa08_window(calendar._fold(text), text)
    assert (start.year, start.month, start.day, (end - start).days) == (2026, 12, 20, 1)
    assert phrase.endswith('nam nay')
    assert calendar._calendar_temporal_spans(text, phrase)


def test_range_with_this_year():
    calendar = _calendar()
    text = 'từ ngày 20 tháng 12 năm nay đến ngày 22 tháng 12 năm nay tôi có lịch gì'
    start, end, _, _ = calendar._pa08_window(calendar._fold(text), text)
    assert (start.day, end.day) == (20, 23)


def test_day_without_year_means_the_next_one():
    # User decision 17/12/2026: a day without its year (or month) is the next time it comes.
    calendar = _calendar()
    for text, day in (('ngày 20 tháng 12 tôi có lịch gì', (2026, 12, 20)), ('ngày 5 tháng 1 tôi có lịch gì', (2027, 1, 5)),
                      ('ngày 20 tôi có lịch gì', (2026, 12, 20)), ('ngày 3 tôi có lịch gì', (2027, 1, 3)),
                      ('ngày 12 tôi có lịch gì', (2026, 12, 12))):
        start, end, _, label = calendar._pa08_window(calendar._fold(text), text, upcoming=True)
        assert (start.year, start.month, start.day, (end - start).days) == (*day, 1), text
        assert label == f'Ngày {day[2]:02d}/{day[1]:02d}/{day[0]}', label
    # Planning still asks for the year.
    with pytest.raises(ValueError, match='năm nào'):
        calendar._pa08_window(calendar._fold('ngày 20 tháng 12'), 'ngày 20 tháng 12')
