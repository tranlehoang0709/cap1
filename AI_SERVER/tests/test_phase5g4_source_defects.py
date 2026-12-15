"""Phase 5G.4: the two low-severity source defects, plus what the fixes must not change."""
import asyncio
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.personal_assistant.schema import Entities, Operation, Temporal
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow

CONTEXT = TrustedToolContext('7', 's', 'c', delegation_token='fixture', device_id='9', dialogue_ready=True)


class Untouched:
    """Neither the model nor the Backend may be reached."""
    async def analyze_calendar_delete(self, *args, **kwargs):
        raise AssertionError('model called')

    async def execute(self, *args, **kwargs):
        raise AssertionError('Backend called')

    prepare_confirmation = confirm_confirmation = execute


@pytest.mark.parametrize('text', ['Xác nhận xóa', 'Đồng ý xóa', 'Đúng, xóa đi', 'Xác nhận hủy'])
def test_consent_with_nothing_pending_is_not_a_new_delete_request(text):
    flow = CalendarVoiceWorkflow(delete_understanding=Untouched())
    reply = asyncio.run(flow.handle(text, CONTEXT, Untouched(), AudioContext(deadline=time.monotonic() + 5)))
    assert reply is None or 'Đã' not in reply
    assert not flow._drafts


def test_explicit_delete_request_still_reaches_the_lookup():
    calls = []

    class Schedule(Untouched):
        async def execute(self, tool, args, context, **kwargs):
            calls.append(tool)
            return SimpleNamespace(status='SUCCESS', data={'items': []})

    flow = CalendarVoiceWorkflow()
    reply = asyncio.run(flow.handle('Xóa lịch họp nhóm ngày mai', CONTEXT, Schedule(),
                                    AudioContext(deadline=time.monotonic() + 5)))
    assert calls == ['event.query'] and 'Không tìm thấy' in reply


def test_delete_wording_never_confirms_a_pending_create():
    calls = []

    class Schedule(Untouched):
        async def execute(self, tool, args, context, **kwargs):
            calls.append(tool)
            return SimpleNamespace(status='SUCCESS', data={'has_conflict': False, 'conflict_version': 'a' * 64})

        async def prepare_confirmation(self, *args, **kwargs):
            return {'pending_id': 'pending'}

    async def run():
        flow = CalendarVoiceWorkflow()
        request = AudioContext(deadline=time.monotonic() + 5)
        await flow.handle('Tạo lịch học đàn ngày mai từ 8 giờ sáng đến 9 giờ sáng', CONTEXT, Schedule(), request)
        assert flow.has_pending_confirmation(CONTEXT)
        await flow.handle('Xác nhận xóa', CONTEXT, Schedule(), request)
        assert 'event.create' not in calls

    asyncio.run(run())


def scoped(source, monkeypatch):
    flow, reads = CalendarVoiceWorkflow(schedule_query_only=False), []

    async def read(start, end, label, title, *args, **kwargs):
        reads.append((end - start, title))
        return 'readback'

    monkeypatch.setattr(flow, '_read_schedule', read)
    operation = Operation(id='op1', intent=source, feature='PA-08', action='query', source_text=source,
                          entities=Entities(start=Temporal(raw='ngày mai')))
    reply = asyncio.run(flow.scoped_read(operation, source, CONTEXT, None, AudioContext(deadline=None)))
    return reply, reads


@pytest.mark.parametrize('tail', ['và công việc đang dang dở', 'cùng các công việc dở dang',
                                  'và những công việc còn chưa xong'])
def test_calendar_part_of_a_compound_read_is_answered(tail, monkeypatch):
    reply, reads = scoped(f'Cho tôi biết lịch ngày mai {tail}.', monkeypatch)
    assert reply == 'readback' and reads == [(timedelta(days=1), None)]


@pytest.mark.parametrize('source', [
    'Cho tôi biết lịch ngày mai và xóa công việc chưa xong.',
    'Cho tôi biết lịch ngày mai và những công việc còn dang dở của Lan.',
])
def test_other_compound_sentences_still_ask(source, monkeypatch):
    reply, reads = scoped(source, monkeypatch)
    assert reply != 'readback' and not reads
