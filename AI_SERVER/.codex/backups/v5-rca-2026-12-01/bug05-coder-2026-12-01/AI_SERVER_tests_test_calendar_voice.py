import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.tool_boundary import TrustedToolContext

def ctx(session='s', device='9'):
    return TrustedToolContext('7', session, 'c', delegation_token='d', device_id=device, dialogue_ready=True)

class Adapter:
    def __init__(self, status='SUCCESS', data=None, create_status=None): self.status=status; self.create_status=create_status or status; self.data=data or {'has_conflict': False}; self.calls=[]
    async def prepare_confirmation(self, operation, payload, context, request_context=None):
        return {'pending_id': 'pending-test'}
    async def confirm_confirmation(self, pending_id, payload, context, request_context=None):
        return {'confirmation_proof': 'proof-test'}
    async def execute(self, tool, args, context, **kwargs):
        self.calls.append(tool); return SimpleNamespace(status=self.create_status if tool == 'event.create' else self.status, data=self.data)


def test_query_uses_local_day_boundaries_on_new_sessions():
    class Reads:
        def __init__(self): self.calls = []
        async def execute(self, tool, args, context, **kwargs):
            self.calls.append((tool, args.from_iso, args.to_iso))
            assert tool == 'schedule.query'
            assert (args.from_iso, args.to_iso) == ('2026-11-22T00:00:00+07:00', '2026-11-23T00:00:00+07:00')
            return SimpleNamespace(status='SUCCESS', data={'items': [{'title': 'Học tiếng Anh',
                'starts_at': '2026-11-22T13:00:00+07:00', 'ends_at': '2026-11-22T15:00:00+07:00'}]})

    async def run():
        for session in ['first', 'second']:
            flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 20, 18, tzinfo=timezone.utc))
            adapter = Reads()
            reply = await flow.query('Ngày mai tôi có lịch gì?', ctx(session), adapter, None)
            assert 'Ngày mai' in reply and 'Học tiếng Anh' in reply
            assert adapter.calls == [('schedule.query', '2026-11-22T00:00:00+07:00',
                                      '2026-11-23T00:00:00+07:00')]

    asyncio.run(run())


@pytest.mark.parametrize(('transcript', 'expected'), [
    ('Hôm nay tôi có lịch gì?', ('2026-11-21T00:00:00+07:00', '2026-11-22T00:00:00+07:00')),
    ('Ngày mai tôi có lịch gì?', ('2026-11-22T00:00:00+07:00', '2026-11-23T00:00:00+07:00')),
    ('Tuần này tôi có những lịch nào?', ('2026-11-16T00:00:00+07:00', '2026-11-23T00:00:00+07:00')),
])
def test_read_only_queries_use_local_day_or_week_window_without_mutation(transcript, expected):
    class Reads:
        def __init__(self): self.calls = []
        async def execute(self, tool, args, context, **kwargs):
            self.calls.append((tool, args.from_iso, args.to_iso))
            return SimpleNamespace(status='SUCCESS', data={'items': []})

    async def run():
        adapter = Reads()
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 20, 18, tzinfo=timezone.utc))
        await flow.query(transcript, ctx(), adapter, None)
        assert adapter.calls == [('schedule.query', *expected)]

    asyncio.run(run())


def test_create_tomorrow_uses_current_vietnam_date_and_reads_date_back():
    async def run():
        flow = CalendarVoiceWorkflow(
            clock=lambda: datetime(2026, 11, 24, 6, 43, tzinfo=timezone.utc))
        adapter = Adapter()
        reply = await flow.handle(
            'Tạo lịch học tiếng Anh ngày mai từ 1 giờ chiều đến 3 giờ chiều',
            ctx(), adapter, None)
        draft = flow._drafts[flow._key(ctx())]
        assert draft['starts_at'] == '2026-11-25T13:00:00+07:00'
        assert draft['ends_at'] == '2026-11-25T15:00:00+07:00'
        assert 'ngày mai' in reply.lower()
        assert '13 giờ' in reply and '15 giờ' in reply

    asyncio.run(run())


def test_unhandled_calendar_create_fails_closed_instead_of_falling_through_to_llm():
    async def run():
        flow = CalendarVoiceWorkflow()
        reply = await flow.handle('Tạo lịch học toán ngày mai', ctx(), Adapter(), None)
        assert reply is not None
        assert 'bao lâu' in reply.lower() or 'mấy giờ' in reply.lower()

    asyncio.run(run())


def test_afternoon_query_supersedes_create_draft_and_uses_overlap_window():
    class Reads:
        def __init__(self): self.calls = []
        async def execute(self, tool, args, context, **kwargs):
            self.calls.append((tool, getattr(args, 'from_iso', None), getattr(args, 'to_iso', None)))
            if tool == 'event.check_conflict':
                return SimpleNamespace(status='SUCCESS', data={'has_conflict': False})
            assert tool == 'schedule.query'
            assert (args.from_iso, args.to_iso) == ('2026-11-22T12:00:00+07:00', '2026-11-22T18:00:00+07:00')
            return SimpleNamespace(status='SUCCESS', data={'items': [{'id': '21', 'title': 'Học tiếng Anh',
                'starts_at': '2026-11-22T13:00:00+07:00', 'ends_at': '2026-11-22T15:00:00+07:00'}]})
        async def prepare_confirmation(self, operation, payload, context, request_context=None):
            return {'pending_id': 'pending-test'}

    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 20, 18, tzinfo=timezone.utc))
        adapter = Reads()
        await flow.handle('Tạo lịch học tiếng Anh ngày mai từ 1 giờ chiều đến 3 giờ chiều', ctx(), adapter, None)
        reply = await flow.query('Chiều mai tôi có lịch gì không?', ctx(), adapter, None)
        assert 'Học tiếng Anh' in reply
        assert not flow._drafts

    asyncio.run(run())


def test_robot_read_only_delegation_previews_but_never_sends_write():
    async def run():
        adapter = Adapter(data={'items': []})
        flow = CalendarVoiceWorkflow(schedule_query_only=True)
        proposal = await flow.handle('Ngày mai lúc 8 giờ sáng học tiếng Anh trong 2 tiếng', ctx(), adapter, None)
        assert 'đúng không' in proposal.lower()
        assert adapter.calls == ['schedule.query']
        reply = await flow.handle('Xác nhận', ctx(), adapter, None)
        assert 'chỉ có quyền đọc' in reply
        assert adapter.calls == ['schedule.query']

    asyncio.run(run())

def test_create_confirm_cancel_and_session_isolation():
    async def run():
        flow=CalendarVoiceWorkflow(); adapter=Adapter(create_status='FORBIDDEN')
        first=await flow.handle('Ngày mai lúc 8 giờ sáng tôi học tiếng Anh trong 2 tiếng',ctx(),adapter,None)
        assert 'đúng không' in first.lower()
        assert 'chưa được lưu' in (await flow.handle('Đúng',ctx(),adapter,None)).lower()
        assert adapter.calls == ['event.check_conflict', 'event.create']
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi học tiếng Anh trong 2 tiếng',ctx(),adapter,None)
        assert 'hủy' in (await flow.handle('Thôi hủy',ctx(),adapter,None)).lower()
        assert adapter.calls == ['event.check_conflict', 'event.create', 'event.check_conflict']
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi học tiếng Anh trong 2 tiếng',ctx('other'),adapter,None)
        assert 'không có lịch nào' in (await flow.handle('Đúng',ctx('wrong'),adapter,None)).lower()
    asyncio.run(run())

def test_missing_information_and_modify_draft():
    async def run():
        flow=CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 20, 18, tzinfo=timezone.utc)); adapter=Adapter()
        assert 'mấy giờ' in (await flow.handle('Ngày mai tôi muốn học tiếng Anh',ctx(),adapter,None)).lower()
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi học tiếng Anh trong 2 tiếng',ctx(),adapter,None)
        reply = await flow.handle('Đổi sang 9 giờ',ctx(),adapter,None)
        draft = flow._drafts[flow._key(ctx())]
        assert '9 giờ' in reply.lower()
        assert draft['starts_at'] == '2026-11-22T09:00:00+07:00'
        assert draft['ends_at'] == '2026-11-22T11:00:00+07:00'
        assert adapter.calls.count('event.check_conflict') == 2
    asyncio.run(run())

def test_conflict_draft_is_not_created_without_explicit_conflict_confirmation():
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: __import__('datetime').datetime(2026, 11, 20, 8, 0))
        conflict = Adapter(data={'has_conflict': True})
        assert 'trùng' in (await flow.handle('Ngày mai lúc 8 giờ sáng học tiếng Anh trong 2 tiếng', ctx(), conflict, None)).lower()
        assert conflict.calls == ['event.check_conflict']
        assert 'event.create' not in conflict.calls
    asyncio.run(run())

def test_expired_calendar_draft_cannot_be_confirmed():
    async def run():
        flow = CalendarVoiceWorkflow(ttl_seconds=5, now=lambda: 100,
            clock=lambda: __import__('datetime').datetime(2026, 11, 20, 8, 0))
        adapter = Adapter()
        await flow.handle('Ngày mai lúc 8 giờ sáng học tiếng Anh trong 2 tiếng', ctx(), adapter, None)
        flow._now = lambda: 200
        reply = await flow.handle('Đúng', ctx(), adapter, None)
        assert 'không có lịch nào' in reply.lower()
        assert 'event.create' not in adapter.calls
    asyncio.run(run())


@pytest.mark.parametrize('transcript', [
    'Tạo lịch học tiếng Anh hôm nay từ 20 giờ đến 18 giờ',
    'Tạo lịch học tiếng Anh hôm nay từ 19 giờ đến 19 giờ',
])
def test_invalid_or_empty_calendar_interval_is_rejected_before_conflict_check(transcript):
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: __import__('datetime').datetime(2026, 11, 20, 8, 0))
        adapter = Adapter()
        reply = await flow.handle(transcript, ctx(), adapter, None)
        assert 'kết thúc' in reply.lower()
        assert adapter.calls == []
    asyncio.run(run())


def test_explicit_overnight_interval_keeps_both_local_dates():
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: __import__('datetime').datetime(2026, 11, 20, 8, 0))
        adapter = Adapter()
        reply = await flow.handle('Hôm nay từ 23 giờ đến 1 giờ sáng ngày mai tôi học tiếng Anh',
                                  ctx(), adapter, None)
        draft = flow._drafts[flow._key(ctx())]
        assert draft['title'].casefold() == 'học tiếng anh'
        assert draft['starts_at'] == '2026-11-20T23:00:00+07:00'
        assert draft['ends_at'] == '2026-11-21T01:00:00+07:00'
        start = datetime.fromisoformat(draft['starts_at'])
        end = datetime.fromisoformat(draft['ends_at'])
        assert (end - start).total_seconds() == 2 * 60 * 60
        assert '23 giờ' in reply and '1 giờ' in reply
        assert adapter.calls == ['event.check_conflict']
        assert 'event.create' not in adapter.calls
    asyncio.run(run())


def test_disconnect_discards_pending_draft_before_confirmation():
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: __import__('datetime').datetime(2026, 11, 20, 8, 0))
        adapter = Adapter()
        await flow.handle('Ngày mai lúc 8 giờ sáng học tiếng Anh trong 2 tiếng', ctx(), adapter, None)
        flow.disconnect(ctx())
        reply = await flow.handle('Đúng', ctx(), adapter, None)
        assert 'không có lịch nào' in reply.lower()
        assert 'event.create' not in adapter.calls
        assert adapter.calls == ['event.check_conflict']
    asyncio.run(run())
