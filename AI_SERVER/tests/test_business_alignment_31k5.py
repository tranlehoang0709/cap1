import asyncio
from types import SimpleNamespace

import pytest

from app.personal_assistant.dialogue import DialogueManager
from app.services.audio_context import AudioContext
from app.personal_assistant.tool_boundary import BackendToolReply
from app.services.calendar_voice import CalendarVoiceWorkflow
from tests.test_multi_intent_dispatch import Fixture, task


VARIANTS = [
    ('Xem lịch ngày kia', 'query'), ('Liệt kê lịch hôm nay', 'query'),
    ('Tìm sự kiện bảo vệ đề cương', 'query'), ('Tìm lịch học vẽ', 'query'),
    ('Khi nào tôi họp tổ kỹ thuật?', 'query'), ('Tôi tập guitar lúc nào?', 'query'),
    ('Lịch chạy bộ kéo dài bao lâu?', 'query'), ('Lịch đọc sách kết thúc khi nào?', 'query'),
    ('Tạo lịch gặp giảng viên', 'create'), ('Đặt lịch học đàn ngày mai', 'create'),
    ('Tôi muốn tập yoga ngày mai', 'create'), ('Lên lịch chụp ảnh', 'create'),
    ('Chuyển buổi đọc sách sang ngày kia', 'update'), ('Đổi tên lịch đá bóng thành tập thể lực', 'update'),
    ('Dời lịch đứng lớp sang 10 giờ sáng', 'update'), ('Sửa ngày lịch luyện đàn sang ngày mai', 'update'),
    ('Hủy lịch nộp bài', 'delete'), ('Bỏ buổi tập vẽ ngày mai', 'delete'),
    ('Xóa sự kiện gặp cố vấn', 'delete'), ('Tôi thường học đàn vào buổi nào?', None),
]


@pytest.mark.parametrize(('text', 'expected'), VARIANTS)
def test_calendar_variants(text, expected):
    assert CalendarVoiceWorkflow._calendar_intent(text) == expected


def test_recovery_patch_rejects_independent_operation_fields():
    async def discover_model():
        return 'fixture'

    async def run():
        fixture = Fixture([task(1, 'Report')])
        snapshot = {'domain': 'calendar', 'operation': 'calendar.create',
                    'state': 'COLLECTING_INFO', 'missing': ['starts_at']}
        transcript = '8 giờ sáng'
        pending = DialogueManager(SimpleNamespace(
            adapter=SimpleNamespace(discover_model=discover_model)), None)

        async def invalid(*args):
            return ('{"kind":"supplement","action":"update",'
                    '"entities":{"start":{"raw":"8 giờ sáng","time":"08:00"}}}')

        async def valid(*args):
            return ('{"kind":"supplement",'
                    '"entities":{"start":{"raw":"8 giờ sáng","time":"08:00"}}}')

        pending.understanding.structured = invalid
        result = await pending.resolve_recovery(transcript, snapshot, fixture.session.key,
                                                AudioContext(deadline=None))
        assert result.kind == 'clarify'
        pending.understanding.structured = valid
        result = await pending.resolve_recovery(transcript, snapshot, fixture.session.key,
                                                AudioContext(deadline=None))
        assert result.kind == 'supplement' and result.entities.start.time == '08:00'

    asyncio.run(run())


def test_plan_list_and_named_upcoming_queries_bypass_memory():
    async def run():
        fixture = Fixture([task(1, 'Report')])
        calls = []

        async def read(tool, args, *_, **kwargs):
            calls.append((tool, args))
            if tool == 'plan.query':
                return BackendToolReply('SUCCESS', {'plans': [{'id': '81', 'title': 'Ôn thi'}]})
            return BackendToolReply('SUCCESS', {'items': []})

        fixture.adapter.execute = read
        assert 'Ôn thi' in await fixture.say('Liệt kê kế hoạch của tôi')
        assert 'Trong 30 ngày tới' in await fixture.say('Tìm lịch học vẽ')
        assert 'Ngày mai' in await fixture.say('Tìm lịch học vẽ ngày mai')
        assert [name for name, _ in calls] == ['plan.query', 'schedule.query', 'schedule.query']
        assert fixture.analyzer_calls == 0

    asyncio.run(run())


def test_rename_requires_old_name_boundary_from_the_matched_task():
    async def run():
        fixture = Fixture([task(1, 'Report')])
        row = {'id': '21', 'user_id': '7', 'title': 'Hoàn thành báo cáo',
               'status': 'pending', 'version': 'a'*64}
        refs = []

        async def read(args, *_):
            if args.reference:
                refs.append(args.reference)
            return BackendToolReply('SUCCESS', {'items': [row]})

        async def prepare(action, payload, *_, **kwargs):
            assert action == 'update-prepare'
            assert payload['title'] == 'Báo cáo tốt nghiệp'
            return {'pending_id': '11111111-1111-4111-8111-111111111111'}

        fixture.calendar._read_task_tool = read
        fixture.adapter._task_write_exchange = prepare
        reply = await fixture.say('Đổi tên công việc Hoàn thành báo cáo thành Báo cáo tốt nghiệp')
        assert 'đổi tên thành Báo cáo tốt nghiệp' in reply
        assert refs == ['Hoàn thành báo cáo']

    asyncio.run(run())
