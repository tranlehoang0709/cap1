import asyncio
import json

import pytest

from app.core.llm_config import LLMSettings
from app.models.llm import LLMRequest, NativeToolCall
from app.personal_assistant.tool_registry import native_pending_turn, native_tool_definitions
from app.personal_assistant.understanding import UnderstandingError
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript, handle_native_tool_calls
from tests.test_native_pending_31l10a14 import fixture


def test_pending_catalog_separates_action_evidence_from_proposal_data():
    first = {'domain': 'calendar', 'state': 'WAITING_CONFIRMATION',
             'fields': {'title': 'A private draft', 'starts_at': '2026-12-07T13:00:00+07:00'}}
    second = {**first, 'fields': {'title': 'Another private draft'}}
    def pending(snapshot):
        return next(t['function'] for t in native_tool_definitions(
            set(), controls=True, pending=snapshot) if t['function']['name'] == 'pending_response')
    a, b = pending(first), pending(second)
    assert a == b  # The separate Server pending_context supplies proposal data.
    assert 'current user' in a['parameters']['properties']['evidence']['description']


@pytest.mark.parametrize('evidence', [
    'đọc sách vào 2026-12-07T13:00:00+07:00',  # Exact failing model output.
    'đừng lưu nữa',  # Cannot omit intervening words, including a negation.
])
def test_wrong_or_discontinuous_pending_evidence_still_rejected(evidence):
    async def run():
        flow, session, ctx, adapter = await fixture()
        text = 'Tôi đổi ý rồi, đừng lưu bản nháp này nữa.'
        snapshot = flow.stop_snapshot(ctx, 'calendar')
        tools = native_tool_definitions({'event.create'}, controls=True, pending=snapshot)
        req = LLMRequest(session.key, 'cancel', text, 'System', (), LLMSettings(),
                         tools=tools, tool_choice='required')
        with pytest.raises((UnderstandingError, ValueError)):
            native_pending_turn(NativeToolCall('c', 'pending_response', json.dumps(
                {'kind': 'cancel', 'evidence': evidence})), req, snapshot)
        assert flow.stop_snapshot(ctx, 'calendar') == snapshot
    asyncio.run(run())


def test_grounded_cancel_releases_draft_then_independent_chat_is_not_blocked():
    async def run():
        flow, session, ctx, adapter = await fixture()
        text = 'Tôi đổi ý rồi, đừng lưu bản nháp này nữa.'
        audio = AudioContext(deadline=None)
        assert await handle_local_voice_transcript(session, text, audio, adapter, flow, 'ws',
            native_mode=True, native_required=True) is None
        tools = native_tool_definitions({'event.create'}, controls=True,
                                         pending=audio.native_pending_snapshot)
        req = LLMRequest(session.key, 'cancel', text, 'System', (), LLMSettings(),
                         tools=tools, tool_choice='required')
        calls = (NativeToolCall('c', 'pending_response', json.dumps(
            {'kind': 'cancel', 'evidence': 'đừng lưu bản nháp này nữa'})),)
        result = await handle_native_tool_calls(req, calls, audio, session=session, schedule=adapter,
            calendar_workflow=flow, voice_session_id='ws', allowed_tools={'event.create'}, controls=True)
        assert not result[0]['mutated'] and flow.stop_snapshot(ctx, 'calendar') is None
        assert adapter.calls == ['event.check_conflict']
        following = AudioContext(deadline=None)
        await handle_local_voice_transcript(session, 'Bạn nhớ gì về tôi?', following, adapter,
            flow, 'ws', native_mode=True, native_required=True)
        assert following.native_pending_snapshot is None
        flow.disconnect(ctx)
        assert flow.stop_snapshot(ctx, 'calendar') is None
    asyncio.run(run())
