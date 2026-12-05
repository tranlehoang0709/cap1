import asyncio

from app.personal_assistant.tool_boundary import BackendToolReply
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript
from tests.test_multi_intent_dispatch import Fixture, task


def test_calendar_clarification_reuses_grounded_times():
    async def run():
        fixture = Fixture([task(1, 'Report')])

        async def say(text):
            return await handle_local_voice_transcript(
                fixture.session, text, AudioContext(deadline=None), fixture.adapter,
                fixture.calendar, 'multi')

        reply = await say('Tạo một mục ngày mai từ 7 giờ tối đến 8 giờ tối')
        assert 'loại' in reply or 'công việc hay mục' in reply, reply
        assert not fixture.calendar._drafts
        reply = await say('Là lịch')
        assert 'tên' in reply, reply
        draft = next(iter(fixture.calendar._drafts.values()))
        assert draft['date'] == '2030-12-04'
        assert 'T19:00' in draft['starts_at'] and 'T20:00' in draft['ends_at']
        assert not fixture.calls

    asyncio.run(run())


def test_empty_calendar_query_keeps_day_followup_context():
    async def run():
        fixture = Fixture([task(1, 'Report')])
        calls = []

        async def read(tool, args, *_, **kwargs):
            assert tool == 'schedule.query'
            calls.append(args.from_iso)
            return BackendToolReply('SUCCESS', {'items': []})

        fixture.adapter.execute = read
        assert 'chưa có lịch' in await fixture.say('Hôm nay tôi có lịch gì?')
        assert 'Ngày mai' in await fixture.say('Còn ngày mai thì sao?')
        assert [date[:10] for date in calls] == ['2030-12-03', '2030-12-04']
        assert fixture.analyzer_calls == 0

    asyncio.run(run())


def test_timing_correction_keeps_verified_reminder_event():
    from app.personal_assistant.tool_boundary import TrustedToolContext

    async def run():
        fixture = Fixture([task(1, 'Report')])
        fixture.events['100'] = {
            'id': '100', 'title': 'Piano', 'starts_at': '2030-12-04T19:00:00+07:00',
            'ends_at': '2030-12-04T20:00:00+07:00', 'version': 'b' * 64,
            'status': 'scheduled',
        }
        context = TrustedToolContext('7','multi','multi',device_id='9',dialogue_ready=True)
        await fixture.calendar.reminders.offer('100', context, fixture.adapter, AudioContext(deadline=None))
        reply = await fixture.say('Đổi thời gian nhắc sang trước 30 phút')
        draft = fixture.calendar.reminders.pending(context)
        assert 'đúng không' in reply
        assert draft['row']['id']=='100' and draft['offset']==30
        assert not fixture.reminders and fixture.analyzer_calls==0
        await fixture.say('Đồng ý')
        assert len(fixture.reminders)==1 and fixture.reminders[0]['event_id']=='100'

    asyncio.run(run())


def test_existing_calendar_draft_accepts_range_with_trailing_period():
    async def run():
        fixture = Fixture([task(1, 'Report')])

        async def backend(tool, *args, **kwargs):
            assert tool == 'event.check_conflict'
            return BackendToolReply('SUCCESS', {'has_conflict': False, 'conflict_version': 'f' * 64})

        async def prepare(*args, **kwargs):
            return {'pending_id': 'verified-proposal'}

        fixture.adapter.execute = backend
        fixture.adapter.prepare_confirmation = prepare
        await fixture.say('Tạo lịch học tiếng Nhật')
        await fixture.say('Lực bắt đầu từ ngày mai lúc 7 giờ đến 8 giờ sáng.')
        draft = next(iter(fixture.calendar._drafts.values()))
        assert draft['title'] == 'học tiếng Nhật'
        assert draft['starts_at'] == '2030-12-04T07:00:00+07:00'
        assert draft['ends_at'] == '2030-12-04T08:00:00+07:00'
        assert draft['state'] == 'WAITING_CONFIRMATION'
        assert fixture.analyzer_calls == 0

    asyncio.run(run())
