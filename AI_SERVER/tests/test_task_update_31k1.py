import asyncio

from app.personal_assistant.tool_boundary import BackendToolReply
from tests.test_multi_intent_dispatch import Fixture, task


def test_dispatcher_task_mutation_uses_confirmed_reference_without_replay():
    async def run():
        fixture = Fixture([task(1, 'Report')])
        pending_id = '11111111-1111-4111-8111-111111111111'
        row = {'id': '21', 'user_id': '7', 'title': 'Report', 'status': 'pending', 'version': 'a' * 64}
        calls = []

        async def read(*args):
            return BackendToolReply('SUCCESS', {'items': [dict(row)]})

        async def exchange(action, payload, *args, **kwargs):
            calls.append((action, payload))
            if action == 'update-prepare':
                return {'pending_id': pending_id}
            transition = calls[-2][1]['transition']
            row['status'] = {'complete': 'completed', 'reopen': 'pending'}[transition]
            return dict(row)

        fixture.calendar._read_task_tool = read
        fixture.adapter._task_write_exchange = exchange
        assert 'Report' in await fixture.say('Đánh dấu hoàn thành công việc Report')
        assert [action for action, _ in calls] == ['update-prepare']
        assert (await fixture.say('Xác nhận')).startswith('Đã đánh dấu hoàn thành')
        assert 'không có công việc' in await fixture.say('Xác nhận')
        assert (await fixture.say('Mở lại công việc đó')).startswith('Bạn có đồng ý mở lại')
        assert (await fixture.say('Xác nhận')).startswith('Đã mở lại')
        assert [action for action, _ in calls] == ['update-prepare', 'update-confirm'] * 2
        assert fixture.analyzer_calls == 0

    asyncio.run(run())


def test_task_priority_target_can_include_change_delimiter():
    async def run():
        fixture = Fixture([task(1, 'Report')])
        lookups = []

        async def read(args, *rest):
            lookups.append(args.reference)
            return BackendToolReply('SUCCESS', {'items': []})

        fixture.calendar._read_task_tool = read
        await fixture.say('Đổi mức ưu tiên của công việc Hoàn thành báo cáo sang thấp')
        assert lookups == ['Hoàn thành báo cáo']
        assert fixture.analyzer_calls == 0

    asyncio.run(run())
