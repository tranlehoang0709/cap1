import asyncio

import pytest

from app.personal_assistant.tool_boundary import BackendToolReply
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.voice_memory import may_be_personal_memory_query
from tests.test_multi_intent_dispatch import Fixture, task


@pytest.mark.parametrize(('text', 'expected'), [
    ('Hôm nay tôi có lịch gì?', 'query'),
    ('Kiểm tra ngày mai tôi có lịch gì?', 'query'),
    ('Ngày kia đâu có lịch gì', 'query'),
    ('Liệt kê lịch tuần này', 'query'),
    ('Xem lịch trình hôm nay', 'query'),
    ('Tìm lịch tập piano cho tôi', 'query'),
    ('Ngày mai tôi có lịch học vẽ không?', 'query'),
    ('Khi nào tôi họp nhóm?', 'query'),
    ('Tôi học tiếng Anh lúc mấy giờ', 'query'),
    ('Ngày kia, tôi tập yoga lúc nào', 'query'),
    ('Lịch học guitar kéo dài bao lâu?', 'query'),
    ('Buổi nào tôi có lịch tập hát?', 'query'),
    ('Lịch học vẽ kết thúc khi nào?', 'query'),
    ('Tạo lịch đi bơi', 'create'),
    ('Lên lịch họp dự án', 'create'),
    ('Đặt lịch tập piano thứ bảy', 'create'),
    ('Tôi muốn học vẽ ngày mai', 'create'),
    ('Ngày mai tôi sẽ họp nhóm', 'create'),
    ('Đổi tên lịch học vẽ thành vẽ ký họa', 'update'),
    ('Dời buổi luyện phát âm sang 9 giờ sáng', 'update'),
    ('Chuyển buổi họp nhóm sang ngày kia', 'update'),
    ('Hủy lịch tập bơi', 'delete'),
    ('Xóa lịch học vẽ', 'delete'),
    ('Bỏ buổi học vẽ ngày mai', 'delete'),
    ('Tôi thường học piano vào buổi nào?', None),
    ('Tên tôi là gì?', None),
    ('Tôi thích loại nhạc nào?', None),
    ('Ngày mai có thể đi bơi không?', None),
    ('Hôm qua tôi học vẽ', None),
    ('Ngày mai họp nhóm', None),
    ('Hãy kể chuyện vui', None),
    ('Hủy lịch nháp đang chờ', None),
    ('Đổi ngày hoàn thành công việc Báo cáo', None),
    ('Chuyển buổi của kế hoạch Ôn thi sang ngày mai', None),
])
def test_calendar_intent_uses_requested_operation(text, expected):
    assert CalendarVoiceWorkflow._calendar_intent(text) == expected


def test_pending_and_followup_use_separate_context():
    async def run():
        voice = Fixture([task(1, 'Fixture')])
        rows = [
            dict(id='21', title='Học tiếng Nhật', starts_at='2030-12-04T09:00:00+07:00',
                 ends_at='2030-12-04T10:00:00+07:00', status='scheduled'),
            dict(id='22', title='Học tiếng Anh', starts_at='2030-12-04T13:00:00+07:00',
                 ends_at='2030-12-04T14:00:00+07:00', status='scheduled'),
        ]

        async def query(tool, args, *_, **kwargs):
            assert tool == 'schedule.query'
            return BackendToolReply('SUCCESS', {'items': rows})

        voice.adapter.execute = query
        assert 'mấy giờ' in await voice.say('Tạo lịch gặp đối tác ngày mai')
        draft = next(iter(voice.calendar._drafts.values()))
        before = dict(draft)
        assert 'Nhật' in await voice.say('Ngày mai tôi học tiếng Nhật lúc mấy giờ?')
        reply = await voice.say('Thế còn tiếng Anh?')
        assert '13 giờ' in reply and 'tiếng Nhật' not in reply
        assert 'bổ sung hay hủy lịch nháp' in await voice.say('Một đoạn âm thanh không liên quan')
        assert next(iter(voice.calendar._drafts.values())) == before
        await voice.say('Hủy lịch nháp')
        assert not voice.calendar._drafts
        assert voice.analyzer_calls == 0

    asyncio.run(run())


def test_habit_query_is_admitted_to_memory():
    assert may_be_personal_memory_query('Tôi thường học piano vào buổi nào?')
