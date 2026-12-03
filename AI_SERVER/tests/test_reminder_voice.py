import asyncio
import time
from datetime import datetime, timedelta

import pytest

from app.clients.backend import BackendCode, BackendError
from app.services.reminder_voice import handle_reminder_receipt


def test_voice_receipt_requires_explicit_delivery_and_waits_for_backend():
    class Session:
        calls = []
        fail = True

        async def confirm_reminder_receipt(self, reminder_id, delivery_id, context):
            self.calls.append((reminder_id, delivery_id, context))
            if self.fail:
                raise BackendError(BackendCode.NETWORK)

    async def scenario():
        session = Session()
        context = object()
        assert await handle_reminder_receipt(session, 'Tôi chưa nhận nhắc nhở 11', context) is None
        assert await handle_reminder_receipt(session, 'Xác nhận đã nhận nhắc nhở 11', context) is None
        assert session.calls == []
        transcript = 'Xác nhận đã nhận nhắc nhở 11, mã giao 22.'
        assert 'chưa thể' in await handle_reminder_receipt(session, transcript, context)
        session.fail = False
        assert 'Đã xác nhận' in await handle_reminder_receipt(session, transcript, context)
        assert session.calls == [('11', '22', context), ('11', '22', context)]

    asyncio.run(scenario())


def reminder_fixture():
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.tool_boundary import TrustedToolContext
    from app.services.audio_context import AudioContext
    calendar = CalendarVoiceWorkflow(now=lambda: 100, clock=lambda: datetime.fromisoformat('2026-12-03T08:00:00+07:00'))
    context = TrustedToolContext('7', 'relative-reminder', 'test', delegation_token='fixture', device_id='9', dialogue_ready=True)
    row = {'id':'11', 'version':4, 'title':'Lịch cá nhân', 'starts_at':'2026-12-03T10:00:00+07:00', 'status':'scheduled'}

    class Backend:
        reminder_notify_ready = True

        def __init__(self):
            self.calls = []
            self.offset = 10

        async def reminder_exchange(self, action, args, *_):
            self.calls.append((action, args))
            if action == 'query':
                return {'items': []}
            if action == 'create-prepare':
                assert args['event_id'] == '11' and args['expected_version'] == 4
                self.offset = args['offset_minutes']
                return {'pending_id': f'pending-{self.offset}'}
            assert action == 'create-confirm'
            due = datetime.fromisoformat(row['starts_at']) - timedelta(minutes=self.offset)
            return {'id':'71', 'user_id':'7', 'event_id':'11', 'channel':'BOTH', 'status':'pending',
                    'remind_at':due.isoformat(), 'deliveries':[{'channel':'WEB'}, {'channel':'VOICE', 'device_id':'9'}]}

    return calendar, context, row, Backend(), AudioContext(deadline=time.monotonic() + 5)


@pytest.mark.parametrize('text,minutes', [
    ('Hello Nhắc tôi trước 5 phút', 5), ('Hãy nhắc mình sớm hơn 7 phút', 7),
    ('Nhắc trước 12 phút', 12), ('Đổi 15 phút', 15), ('2 giờ', 120),
])
def test_relative_reminder_changes_use_direct_workflow(text, minutes):
    async def scenario():
        calendar, context, row, backend, request = reminder_fixture()
        flow = calendar.reminders
        await flow._prepare(row, 10, context, backend, request, proactive=True)

        async def no_recovery(_):
            raise AssertionError('Clear relative time must use 0 Gemma')

        reply = await flow.handle(text, context, backend, request, other_pending=False, resolve=no_recovery)
        pending = flow.pending(context)
        assert pending['offset'] == minutes and pending['state'] == 'WAITING_CONFIRMATION'
        assert pending['pending_id'] == f'pending-{minutes}' and 'đúng không' in reply
        assert not any(action == 'create-confirm' for action, _ in backend.calls)
        reply = await flow.handle('Xác nhận', context, backend, request, other_pending=False, resolve=no_recovery)
        assert reply == 'Đã đặt nhắc nhở.' and flow.pending(context) is None
        assert sum(action == 'create-confirm' for action, _ in backend.calls) == 1

    asyncio.run(scenario())


def test_reminder_rejection_and_other_pending_preserve_execution_boundary():
    async def scenario():
        calendar, context, row, backend, request = reminder_fixture()
        flow = calendar.reminders
        await flow._prepare(row, 10, context, backend, request, proactive=True)
        old = flow.pending(context)
        reply = await flow.handle('Xác nhận', context, backend, request, other_pending=True)
        assert flow.pending(context) is old and 'bản nháp khác' in reply
        await flow.handle('Nhắc tôi trước 6 phút', context, backend, request, other_pending=False)
        reply = await flow.handle('Không đồng ý', context, backend, request, other_pending=False)
        assert flow.pending(context) is None and 'Lịch vẫn được giữ' in reply
        assert not any(action == 'create-confirm' for action, _ in backend.calls)

    asyncio.run(scenario())


@pytest.mark.parametrize('day', ['ngày hôm nay', 'hôm nay', 'ngay hom nay'])
def test_relative_date_span_does_not_leak_into_event_title(day):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    calendar = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-12-03T00:49:00+07:00'))
    parsed = calendar._parse(f'Tạo lịch học toán lúc 1 giờ sáng tới 3 giờ sáng {day}.', partial=True)
    assert parsed['title'] == 'học toán'
    assert parsed['starts_at'] == '2026-12-03T01:00:00+07:00'
    assert parsed['ends_at'] == '2026-12-03T03:00:00+07:00'
