import asyncio
import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.personal_assistant.tool_registry import native_tool_analysis, native_tool_definitions
from app.personal_assistant.understanding import UnderstandingError
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls

TEXT = 'Tạo lịch tập thể dục từ 7 giờ đến 8 giờ mỗi ngày kéo dài 7 ngày bắt đầu từ ngày mai'

def request(text=TEXT):
    return LLMRequest(ConversationKey('9', 'recovery', '6'), 'turn', text, 'System', (), LLMSettings(),
        tools=tuple(native_tool_definitions({'event.create'}, proposals=True, controls=True)), tool_choice='required')

def call(title='Tập thể dục (7h-8h)', query='tập thể dục'):
    return NativeToolCall('call', 'event_create_proposal', json.dumps({'title': title, 'query': query}))

@pytest.mark.parametrize('title,query,text,expected', [
    ('Tập thể dục (7h-8h)', 'tập thể dục', TEXT, 'tập thể dục'),
    ('Đọc sách (19h-20h)', 'đọc sách', 'Tạo lịch đọc sách ngày mai từ 19 giờ đến 20 giờ', 'đọc sách'),
    ('7h-8h', 'tập thể dục', TEXT, 'tập thể dục'),
])
def test_composite_title_uses_original_temporal_evidence(title, query, text, expected):
    result = native_tool_analysis(call(title, query), request(text), {'event.create'}, proposals=True, controls=True)
    assert result.operations[0].entities.title == expected
    assert result.raw_input == text

@pytest.mark.parametrize('title', ['Tập thể dục (9h-10h)', 'Tập thể dục khám bệnh', 'Tập thể dục (7h-8h tối)'])
def test_no_unverified_annotation_is_discarded(title):
    with pytest.raises((UnderstandingError, ValueError)):
        native_tool_analysis(call(title), request(), {'event.create'}, proposals=True, controls=True)

def test_validation_failure_retains_unconfirmed_user_evidence():
    async def run():
        req = request()
        session = SimpleNamespace(valid=True, key=req.key, delegation_token='fixture')
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 5, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        class NoBackend:
            async def execute(self, *args, **kwargs):
                pytest.fail('Invalid or incomplete arguments must not execute')
        result = await handle_native_tool_calls(req, (call('Tập thể dục (9h-10h)'),),
            AudioContext(deadline=None), session=session, schedule=NoBackend(), calendar_workflow=flow,
            voice_session_id='recovery', allowed_tools={'event.create'}, proposals=True, controls=True)
        assert result[0]['mutated'] is False
        draft = next(iter(flow._drafts.values()))
        assert draft['state'] == 'COLLECTING_INFO'
        assert draft['title'] == 'tập thể dục'
        assert draft['date'] == '2026-12-06'
        assert draft['repeat_frequency'] == 'DAILY'
        assert draft['repeat_until'] == '2026-12-12'
        assert not draft.get('pending_id') and not draft.get('proof')
        assert 'buổi nào' in result[0]['reply']
    asyncio.run(run())

@pytest.mark.parametrize('followup', ['Từ 7 giờ đến 8 giờ sáng', 'buổi sáng', 'Buổi sáng.'])
def test_followup_finishes_existing_draft_without_repeating_title_or_date(followup):
    async def run():
        from app.personal_assistant.tool_boundary import TrustedToolContext
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 12, 5, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        ctx = TrustedToolContext('9', 'recovery', 'recovery', device_id='6', delegation_token='fixture', dialogue_ready=True)
        class Adapter:
            calls = []
            async def execute(self, tool, *args, **kwargs):
                self.calls.append(tool)
                assert tool == 'event.check_conflict'
                return SimpleNamespace(status='SUCCESS', data={'has_conflict':False, 'conflict_version':'a'*64})
            async def prepare_confirmation(self, *args):
                return {'pending_id': 'new-pending'}
        adapter = Adapter()
        await flow.recover_unconfirmed_create(TEXT, ctx, adapter, AudioContext(deadline=None),
            grounded_entities={'title': 'tập thể dục'})
        from app.services.live_local import handle_local_voice_transcript
        session = SimpleNamespace(valid=True, key=request().key, delegation_token='fixture')
        reply = await handle_local_voice_transcript(session, followup, AudioContext(deadline=None),
            adapter, flow, 'recovery', native_mode=True)
        draft = flow._drafts[flow._key(ctx)]
        assert draft['state'] == 'WAITING_CONFIRMATION'
        assert draft['title'] == 'tập thể dục'
        assert draft['starts_at'].startswith('2026-12-06T07:00')
        assert draft['ends_at'].startswith('2026-12-06T08:00')
        assert draft['recurrence_rule'] == 'FREQ=DAILY;UNTIL=20261212T165959Z'
        assert reply and adapter.calls == ['event.check_conflict']
        await flow.handle('Từ chối', ctx, adapter, AudioContext(deadline=None))
        assert not flow._drafts
    asyncio.run(run())

def test_recovery_does_not_replace_pending_or_cross_session():
    from app.personal_assistant.tool_boundary import TrustedToolContext
    flow = CalendarVoiceWorkflow()
    ctx = TrustedToolContext('9', 'recovery', 'ws', device_id='6', dialogue_ready=True)
    other = TrustedToolContext('10', 'other', 'ws', device_id='7', dialogue_ready=True)
    pending = {'state':'WAITING_CONFIRMATION', 'created':flow._now(), 'pending_id':'keep'}
    flow._drafts[flow._key(other)] = pending
    asyncio.run(flow.recover_unconfirmed_create(TEXT, ctx, None, AudioContext(deadline=None),
        grounded_entities={'title':'tập thể dục'}))
    first = flow._drafts[flow._key(ctx)]
    assert asyncio.run(flow.recover_unconfirmed_create(TEXT, ctx, None, AudioContext(deadline=None))) is None
    assert flow._drafts[flow._key(ctx)] is first
    assert flow._drafts[flow._key(other)] is pending

@pytest.mark.parametrize('annotation', ['(7h-8h)', '(9h-10h)', '(7h-8h tối)', '(7)', '(8h-7h)'])
def test_annotation_does_not_supply_period_or_reverse_time(annotation):
    assert CalendarVoiceWorkflow.grounded_clock_annotation(annotation, TEXT) == (annotation == '(7h-8h)')

def test_unclear_recurrence_preserves_verified_date_and_asks_recurrence():
    async def run():
        from app.personal_assistant.tool_boundary import TrustedToolContext
        flow = CalendarVoiceWorkflow(clock=lambda: datetime(2026,12,5,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))
        ctx = TrustedToolContext('9','partial','ws',device_id='6',dialogue_ready=True)
        text = 'Tạo lịch đọc sách từ 4h đến 5h trong 7 ngày, bắt đầu từ ngày mai.'
        parsed = flow._parse(text, partial=True)
        assert parsed.get('invalid')  # Unresolved frequency is never guessed.
        reply = await flow.recover_unconfirmed_create(text,ctx,None,AudioContext(deadline=None),
            grounded_entities={'title':'đọc sách'})
        draft = flow._drafts[flow._key(ctx)]
        assert draft['date'] == '2026-12-06'
        assert not draft.get('repeat_frequency') and not draft.get('pending_id')
        assert 'lặp' in reply and 'ngày nào' not in reply
        reply = await flow.handle('Hằng ngày', ctx, None, AudioContext(deadline=None))
        draft = flow._drafts[flow._key(ctx)]
        assert draft['date'] == '2026-12-06'
        assert draft['repeat_frequency'] == 'DAILY'
        assert draft['repeat_until'] == '2026-12-12'
        assert 'buổi nào' in reply
    asyncio.run(run())
