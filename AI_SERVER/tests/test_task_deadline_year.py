"""A task deadline without a year means this year; a passed one asks for the year."""
import asyncio
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.services.calendar_voice import CalendarVoiceWorkflow


def workflow():
    now = datetime(2026, 12, 12, 21, 0, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
    return CalendarVoiceWorkflow(clock=lambda: now)


@pytest.mark.parametrize('text,expected', [
    ('ngày 20 tháng 12 lúc 5 giờ chiều', ('2026-12-20', '17:00')),
    ('ngày 22/12 lúc 17h', ('2026-12-22', '17:00')),
    ('ngày 12 tháng 12 lúc 22 giờ', ('2026-12-12', '22:00')),
    ('ngày 11/12/2026 lúc 23:00', ('2026-12-11', '23:00')),
])
def test_deadline_parsed(text, expected):
    deadline = workflow()._task_deadline(text)
    assert (deadline.date, deadline.time) == expected


@pytest.mark.parametrize('text', [
    'ngày 12 tháng 12 lúc 20 giờ',
    'ngày 1 tháng 1 lúc 9 giờ sáng',
    'ngày 31 tháng 2 lúc 9 giờ',
    'ngày 22 tháng 12',
])
def test_passed_invalid_or_timeless_deadline_stays_rejected(text):
    assert workflow()._task_deadline(text) is None


def test_passed_date_asks_for_the_year():
    flow = workflow()
    flow._key = lambda context: 'key'
    adapter = SimpleNamespace(supports=lambda name: True)
    reply = asyncio.run(flow.start_task_creation(
        'Tạo công việc mua quà hạn ngày 1 tháng 1 lúc 9 giờ sáng', SimpleNamespace(), adapter, None))
    assert 'kèm năm' in reply
