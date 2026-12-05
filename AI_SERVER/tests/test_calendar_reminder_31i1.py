import asyncio

from app.personal_assistant.tool_boundary import BackendToolReply
from tests.test_multi_intent_dispatch import Fixture, task
from tests.test_recurring_update import fixture
from tests.test_reminder_mutations import setup


def test_calendar_update_and_named_query_through_dispatcher():
    async def run():
        voice = Fixture([task(1, 'Fixture')])
        _, _, _, backend = fixture()
        backend.rows[0].update(
            title='h\u1ecdc ti\u1ebfng Nh\u1eadt', starts_at='2030-12-04T07:00:00+07:00',
            ends_at='2030-12-04T08:00:00+07:00', recurrence_rule=None)
        reads = []

        async def execute(tool, *args, **kwargs):
            if tool == 'schedule.query':
                reads.append(tool)
                return BackendToolReply('SUCCESS', {'items': [*backend.rows,
                    {**backend.rows[0], 'id': '99', 'title': 'Unrelated fixture'}]})
            return await backend.execute(tool, *args, **kwargs)

        voice.adapter.execute = execute
        voice.adapter.prepare_confirmation = backend.prepare_confirmation
        voice.adapter.confirm_confirmation = backend.confirm_confirmation
        reply = await voice.say('D\u1eddi l\u1ecbch h\u1ecdc ti\u1ebfng Nh\u1eadt ng\u00e0y mai sang 9 gi\u1edd \u0111\u1ebfn 10 gi\u1edd s\u00e1ng.')
        assert '9' in reply and '10' in reply and backend.prepared
        assert [tool for tool, _ in backend.calls] == ['event.query', 'event.check_conflict']
        await voice.say('X\u00e1c nh\u1eadn.')
        assert [tool for tool, _ in backend.calls][-2:] == ['event.update', 'event.query']
        assert backend.rows[0]['id'] == '21' and backend.rows[0]['location'] == 'A'
        reply = await voice.say('Ng\u00e0y mai t\u00f4i c\u00f3 l\u1ecbch h\u1ecdc ti\u1ebfng Nh\u1eadt l\u00fac m\u1ea5y gi\u1edd?')
        assert ('09:00' in reply or '9 gi\u1edd' in reply) and reads == ['schedule.query'], reply
        assert 'Unrelated fixture' not in reply
        assert voice.analyzer_calls == 0
    asyncio.run(run())


def test_read_verified_reminder_then_change_offset_through_dispatcher():
    async def run():
        voice = Fixture([task(1, 'Fixture')])
        _, _, backend, _, event = setup()
        event.update(title='h\u1ecdc ti\u1ebfng Nh\u1eadt', starts_at='2030-12-04T09:00:00+07:00')
        row = backend.rows[0]
        row.update(event_title=event['title'], advance_minutes=30, event_starts_at=event['starts_at'],
                   remind_at='2030-12-04T08:30:00+07:00')
        voice.adapter.reminder_exchange = backend.reminder_exchange
        question = 'L\u1ecbch h\u1ecdc ti\u1ebfng Nh\u1eadt \u0111\u01b0\u1ee3c nh\u1eafc l\u00fac m\u1ea5y gi\u1edd?'
        reply = await voice.say(question)
        assert '08:30' in reply and '30 ph\u00fat' in reply, reply
        assert backend.calls == [('events', {}), ('query', {'event_id': '11'})]
        reply = await voice.say('\u0110\u1ed5i nh\u1eafc nh\u1edf l\u1ecbch h\u1ecdc ti\u1ebfng Nh\u1eadt th\u00e0nh tr\u01b0\u1edbc 15 ph\u00fat.')
        assert '45' in reply and row['advance_minutes'] == 30
        await voice.say('X\u00e1c nh\u1eadn.')
        reply = await voice.say(question)
        assert '08:45' in reply and '15 ph\u00fat' in reply, reply
        assert len(backend.rows) == 1 and voice.analyzer_calls == 0
    asyncio.run(run())
