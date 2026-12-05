import asyncio
from app.services.audio_context import AudioContext
from tests.test_reminder_mutations import setup


def test_explicit_linked_reminder_preserves_offset_and_requires_its_confirmation():
    async def run():
        reminders, context, backend, request, event = setup()
        original = backend.reminder_exchange
        calls = []

        async def exchange(action, payload, *args):
            calls.append((action, payload))
            if action == 'query':
                return {'items': [], 'total': 0}
            if action == 'create-prepare':
                return {'pending_id': 'server-proposal'}
            return await original(action, payload, *args)

        backend.reminder_exchange = exchange
        reply = await reminders.offer('11', context, backend,
                                                AudioContext(deadline=None), offset=25)
        assert 'đúng không' in reply
        prepared = next(payload for action,payload in calls if action == 'create-prepare')
        assert prepared['event_id'] == '11'
        assert prepared['offset_minutes'] == 25
        assert not any(action == 'create-confirm' for action,_ in calls)
    asyncio.run(run())
