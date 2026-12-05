import asyncio
from app.personal_assistant.tool_boundary import BackendToolReply
from tests.test_multi_intent_dispatch import Fixture, task


def test_natural_calendar_queries_use_verified_rows():
    async def run():
        voice = Fixture([task(1, 'Fixture')])
        calls = []
        items = [
            {'id': '21', 'title': 'h\u1ecdc ti\u1ebfng Nh\u1eadt', 'starts_at': '2030-12-04T09:00:00+07:00',
             'ends_at': '2030-12-04T10:00:00+07:00', 'status': 'scheduled'},
            {'id': '22', 'title': 'Piano', 'starts_at': '2030-12-04T13:00:00+07:00',
             'ends_at': '2030-12-04T14:30:00+07:00', 'status': 'scheduled'},
            {'id': '23', 'title': 'Piano', 'starts_at': '2030-12-04T16:00:00+07:00',
             'ends_at': '2030-12-04T17:00:00+07:00', 'status': 'cancelled'},
        ]

        async def read(tool, args, *_, **kwargs):
            assert tool == 'schedule.query'
            calls.append((args.from_iso, args.to_iso))
            return BackendToolReply('SUCCESS', {'items': items})

        voice.adapter.execute = read
        reply = await voice.say('Ng\u00e0y mai t\u00f4i c\u00f3 l\u1ecbch h\u1ecdc ti\u1ebfng Nh\u1eadt khi n\u00e0o?')
        assert '9 gi\u1edd' in reply and 'Piano' not in reply, reply
        reply = await voice.say('L\u1ecbch Piano k\u00e9o d\u00e0i bao l\u00e2u?')
        assert '90 ph\u00fat' in reply and '60 ph\u00fat' not in reply, reply
        reply = await voice.say('L\u1ecbch Piano k\u1ebft th\u00fac l\u00fac n\u00e0o?')
        assert '14 gi\u1edd 30 ph\u00fat' in reply, reply
        reply = await voice.say('L\u1ecbch Piano b\u1eaft \u0111\u1ea7u khi n\u00e0o?')
        assert '13 gi\u1edd' in reply and '14 gi\u1edd' not in reply, reply
        assert calls[0][0].startswith('2030-12-04')
        assert calls[1][1][:10] > calls[1][0][:10]
        reply = await voice.say('Khi n\u00e0o, t\u00f4i c\u00f3 l\u1ecbch Piano?')
        assert '13 gi\u1edd' in reply and '16 gi\u1edd' not in reply, reply
        assert voice.analyzer_calls == 0
    asyncio.run(run())


def test_calendar_mutation_ranker_excludes_unrelated_titles():
    from app.services.calendar_voice import CalendarVoiceWorkflow

    rows = [{'id': '1', 'title': 'Họp nhóm đồ án'}, {'id': '2', 'title': 'Luyện tiếng Nhật'}]
    ranked = CalendarVoiceWorkflow()._rank_saved_candidates('tieng nhat', rows)
    assert [row['id'] for _, _, row in ranked] == ['2']
    assert CalendarVoiceWorkflow()._rank_saved_candidates('chay bo', rows) == []
