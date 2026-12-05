import asyncio
import pytest
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.tool_boundary import BackendToolReply
from tests.test_multi_intent_dispatch import Fixture, task
from tests.test_recurring_update import fixture


@pytest.mark.parametrize('name', ['học tiếng Nhật', 'tập piano', 'họp dự án'])
@pytest.mark.parametrize('join', ['sang ', 'thành ', '', 'sáng '])
def test_update_range_boundary(name, join):
    flow = CalendarVoiceWorkflow()
    text = f'Dời lịch {name} ngày mai {join}9h tới 10h sáng'
    old, change, title = flow._split_saved_update(text)
    assert name in old and 'ngày mai' in old
    assert '9' not in old and '10' in change and not title
    assert flow._calendar_intent(text) == 'update'


@pytest.mark.parametrize('name', ['Piano', 'Bơi', 'Họp nhóm'])
@pytest.mark.parametrize('question', ['Ngày mai tôi có những lịch trình gì?',
    'Kiểm tra lịch trình ngày mai của tôi.', 'Kiểm tra toàn bộ lịch ngày mai của tôi.',
    'Xem tất cả lịch ngày mai', 'Ngày mai tôi có lịch gì?', 'Liệt kê các lịch ngày mai'])
def test_general_query_dispatch_has_no_title_filter(name, question):
    async def run():
        voice = Fixture([task(1, 'Fixture')])
        calls = []
        async def read(tool, args, *a, **kw):
            calls.append(tool)
            assert tool == 'schedule.query'
            return BackendToolReply('SUCCESS', {'items': [dict(id='21', title=name,
                starts_at='2030-12-04T07:00:00+07:00', ends_at='2030-12-04T08:00:00+07:00', status='scheduled')]})
        voice.adapter.execute = read
        reply = await voice.say(question)
        assert name in reply, reply
        assert calls == ['schedule.query'] and not voice.calendar._drafts
        assert voice.analyzer_calls == 0
    asyncio.run(run())


def test_no_connector_update_through_dispatcher():
    async def run():
        voice = Fixture([task(1, 'Fixture')])
        _, _, _, backend = fixture()
        backend.rows[0].update(title='học tiếng Nhật', starts_at='2030-12-04T07:00:00+07:00',
            ends_at='2030-12-04T08:00:00+07:00', recurrence_rule=None)
        voice.adapter.execute = backend.execute
        voice.adapter.prepare_confirmation = backend.prepare_confirmation
        voice.adapter.confirm_confirmation = backend.confirm_confirmation
        reply = await voice.say('Hello, dời lịch học tiếng Nhật ngày mai sáng 9h tới 10h sáng.')
        assert backend.prepared and '10' in reply, reply
        assert backend.rows[0]['starts_at'].endswith('07:00:00+07:00')
        await voice.say('Xác nhận.')
        assert backend.rows[0]['starts_at'].endswith('09:00:00+07:00')
        assert voice.analyzer_calls == 0
    asyncio.run(run())


@pytest.mark.parametrize('text', ['Xem lịch đi bộ ngày mai', 'Kiểm tra toàn bộ lịch ngày mai',
    'Ngày mai tôi có những lịch trình gì?'])
def test_query_nouns_cannot_supply_removal_action(text):
    assert CalendarVoiceWorkflow._calendar_intent(text) == 'query'
    assert CalendarVoiceWorkflow._removal_action(CalendarVoiceWorkflow._command(text)) is None


@pytest.mark.parametrize('text', ['Bỏ lịch Piano ngày mai', 'Xóa lịch đó đi', 'Hủy lịch Piano'])
def test_delete_action_kept(text):
    assert CalendarVoiceWorkflow._calendar_intent(text) == 'delete'


def test_old_and_new_clocks_without_boundary_are_ambiguous():
    flow = CalendarVoiceWorkflow()
    assert flow._split_saved_update('Dời lịch Piano ngày mai 7h tới 8h sáng 9h tới 10h sáng')[1] == ''


def test_explicit_morning_prefix_is_preserved():
    _, change, _ = CalendarVoiceWorkflow()._split_saved_update('Dời lịch Piano ngày mai sáng 9h tới 2h chiều')
    assert change == '9h sang toi 2h chieu'
