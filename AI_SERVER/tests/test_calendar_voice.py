import hashlib
import time
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.tool_boundary import TrustedToolContext

# Backend contract: SHA-256 of the conflict set; these fixtures report no conflict.
NO_CONFLICT = {'has_conflict': False, 'conflict_version': hashlib.sha256(b'[]').hexdigest()}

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
        async def execute(self, tool, args, context, **kwargs):
            assert tool == 'schedule.query'
            assert (args.from_iso, args.to_iso) == ('2026-11-22T00:00:00+07:00', '2026-11-23T00:00:00+07:00')
            return SimpleNamespace(status='SUCCESS', data={'items': [{'title': 'Lịch đã lưu'}]})

    async def run():
        for session in ['first', 'second']:
            flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 20, 18, tzinfo=timezone.utc))
            reply = await flow.query('Ngày mai tôi có lịch gì?', ctx(session), Reads(), None)
            assert 'Lịch đã lưu' in reply

    asyncio.run(run())


def test_create_tomorrow_uses_current_vietnam_date_and_reads_date_back():
    async def run():
        flow = CalendarVoiceWorkflow(
            clock=lambda: datetime(2026, 11, 24, 6, 43, tzinfo=timezone.utc))
        # SHA-256 of the empty conflict set, matching has_conflict False.
        adapter = Adapter(data={'has_conflict': False,
                                'conflict_version': hashlib.sha256(b'[]').hexdigest()})
        reply = await flow.handle(
            'Tạo lịch học tiếng Anh ngày mai từ 1 giờ chiều đến 3 giờ chiều',
            ctx(), adapter, AudioContext(deadline=time.monotonic() + 120))
        draft = flow._drafts[flow._key(ctx())]
        assert draft['starts_at'] == '2026-11-25T13:00:00+07:00'
        assert draft['ends_at'] == '2026-11-25T15:00:00+07:00'
        assert 'ngày mai' in reply.lower() or '25/11/2026' in reply
        assert ('13 giờ' in reply or '13:00' in reply) and ('15 giờ' in reply or '15:00' in reply)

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
        adapter = Adapter(data={'items': [], **NO_CONFLICT})
        flow = CalendarVoiceWorkflow(schedule_query_only=True)
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng', ctx(), adapter, None)
        await flow.handle('Không đúng', ctx(), adapter, None)
        assert 'chỉ có quyền đọc' in await flow.handle('Xác nhận', ctx(), adapter, None)
        assert adapter.calls == ['schedule.query']

    asyncio.run(run())

def test_create_confirm_cancel_and_session_isolation():
    async def run():
        flow=CalendarVoiceWorkflow(); adapter=Adapter(data=dict(NO_CONFLICT), create_status='FORBIDDEN')
        first=await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng',ctx(),adapter,None)
        assert 'xác nhận lưu' in first.lower()
        assert adapter.calls == ['event.check_conflict']
        assert 'chưa được lưu' in (await flow.handle('Đúng',ctx(),adapter,None)).lower()
        assert adapter.calls == ['event.check_conflict', 'event.create']
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng',ctx(),adapter,None)
        assert 'hủy' in (await flow.handle('Thôi hủy',ctx(),adapter,None)).lower()
        assert adapter.calls == ['event.check_conflict', 'event.create', 'event.check_conflict']
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng',ctx('other'),adapter,None)
        assert 'không có lịch nào' in (await flow.handle('Đúng',ctx('wrong'),adapter,None)).lower()
    asyncio.run(run())

def test_missing_information_and_modify_draft():
    async def run():
        flow=CalendarVoiceWorkflow(); adapter=Adapter(data=dict(NO_CONFLICT))
        assert 'mấy giờ' in (await flow.handle('Ngày mai tôi muốn học tiếng Anh',ctx(),adapter,None)).lower()
        for first, hour in (('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng', 9),
                            ('Tạo lịch học tiếng Anh ngày mai lúc 8 giờ tối trong 1 tiếng', 21)):
            flow=CalendarVoiceWorkflow(); adapter=Adapter(data=dict(NO_CONFLICT))
            await flow.handle(first,ctx(),adapter,None)
            reply = await flow.handle('Đổi sang 9 giờ',ctx(),adapter,None)
            draft = flow._drafts[flow._key(ctx())]
            assert f'T{hour:02d}:00:00' in draft['starts_at']
            assert draft['state'] == 'WAITING_CONFIRMATION' and 'đúng không' in reply
            assert 'event.create' not in adapter.calls
    asyncio.run(run())

def test_conflict_and_expired_draft_are_safe():
    async def run():
        flow = CalendarVoiceWorkflow(ttl_seconds=5, now=lambda: 100, clock=lambda: __import__('datetime').datetime(2026, 11, 20, 8, 0))
        conflict = Adapter(data={'has_conflict': True, 'conflict_version': 'a' * 64})
        assert 'trùng' in (await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng', ctx(), conflict, None)).lower()
        assert conflict.calls == ['event.check_conflict']
        ok = Adapter(data=dict(NO_CONFLICT))
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng', ctx(), ok, None)
        flow._now = lambda: 200
        assert 'không có lịch nào' in (await flow.handle('Đúng', ctx(), ok, None)).lower()
        assert 'event.create' not in ok.calls
    asyncio.run(run())

def test_invalid_range_and_disconnect_cleanup():
    async def run():
        flow = CalendarVoiceWorkflow(clock=lambda: __import__('datetime').datetime(2026, 11, 20, 8, 0))
        adapter = Adapter(data=dict(NO_CONFLICT))
        assert 'kết thúc' in (await flow.handle('Ngày mai lúc 10 giờ sáng đến 9 giờ sáng tôi muốn học tiếng Anh', ctx(), adapter, None)).lower()
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng', ctx(), adapter, None)
        assert flow.has_pending_confirmation(ctx())
        flow.disconnect(ctx())
        assert 'không có lịch nào' in (await flow.handle('Đúng', ctx(), adapter, None)).lower()
    asyncio.run(run())


@pytest.mark.parametrize('narrative', [
    'Ngày mai lúc 8 giờ sáng tôi học tiếng Anh trong 2 tiếng',
    'Ngày mai lúc 8 giờ sáng học tiếng Anh trong 2 tiếng',
])
def test_narrative_without_scheduling_intent_never_proposes_or_writes(narrative):
    async def run():
        flow = CalendarVoiceWorkflow()
        adapter = Adapter(data=dict(NO_CONFLICT))
        assert await flow.handle(narrative, ctx(), adapter, None) is None
        assert not flow._drafts and not adapter.calls
        await flow.handle('Đúng', ctx(), adapter, None)
        assert not flow._drafts and not adapter.calls
    asyncio.run(run())
