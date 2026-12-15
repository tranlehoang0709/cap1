"""Phase 5C: semantic confirmation safety through the real voice entry point.

Only llama-server and the Backend adapter are stand-ins. Negative cases end with
the real owner confirming, so an inert harness cannot pass them.
"""

import asyncio
from types import SimpleNamespace

import pytest

from app.models.llm import ConversationKey
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from app.services.local_chat import LocalChatSessions
from tests.test_voice_memory_create_fsm import _ScriptedModel, _semantic_confirmation, audio_context

ACCEPT = 'Vâng, cứ làm như vậy đi.'
DELETED = 'Đã xóa lịch.'


class _WrongDomainModel(_ScriptedModel):
    async def stream(self, request, context, *, response_schema):
        async for item in super().stream(request, context, response_schema=response_schema):
            if 'decision' in response_schema['properties'] and hasattr(item, 'text'):
                assert '"target_domain": "calendar"' in item.text
                item = type(item)(item.text.replace('"target_domain": "calendar"', '"target_domain": "memory"'))
            yield item


class _Harness:
    def __init__(self):
        self.flow = CalendarVoiceWorkflow()
        self.sessions = LocalChatSessions(max_sessions=4, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        self.context = TrustedToolContext('u', 's', 'transport', device_id='device', dialogue_ready=True)
        self.payload = {'event_id': 'event-fixture', 'operation': 'delete', 'expected_version': 'v1',
                        'idempotency_key': 'fixture-key', 'title': 'Fixture',
                        'starts_at': '2026-11-27T08:00:00+07:00', 'ends_at': '2026-11-27T09:00:00+07:00',
                        'timezone': 'Asia/Ho_Chi_Minh'}
        self.calls = []

    def add_pending(self):
        self.flow._drafts[self.flow._key(self.context)] = {
            'operation': 'delete', 'state': 'WAITING_CONFIRMATION', 'created': self.flow._now(),
            'pending_id': 'fixture-pending', 'payload': self.payload, 'has_conflict': False}
        return self.flow._drafts[self.flow._key(self.context)]

    async def confirm_confirmation(self, pending_id, arguments, trusted, request_context):
        assert (pending_id, trusted.user_id, trusted.session_id, trusted.device_id) == (
            'fixture-pending', 'u', 's', 'device')
        self.calls.append('confirm')
        return {'confirmation_proof': 'fixture-proof'}

    async def execute(self, tool, arguments, trusted, **kwargs):
        self.calls.append(tool)
        data = ({'items': [], 'target': {'id': 'event-fixture', 'deleted_at': 'fixture-date'}}
                if tool == 'event.query' else {'id': 'event-fixture'})
        return SimpleNamespace(status='SUCCESS', backend_confirmed=True, data=data)

    async def turn(self, text, decision='CONFIRM', *, session='s', device='device', model=_ScriptedModel):
        manager = DialogueManager(IntentUnderstanding(model(decision)), WorkflowOrchestrator())
        speaker = SimpleNamespace(key=ConversationKey('u', session, device), valid=True)
        return await handle_local_voice_transcript(
            speaker, text, audio_context(), self, self.flow, 'transport', manager, self.sessions)

    def pending(self):
        return self.flow.has_pending_confirmation(self.context)


EXECUTED = ['confirm', 'event.delete', 'event.query']


async def _owner_can_still_confirm(harness):
    assert harness.pending() and not harness.calls
    assert await harness.turn(ACCEPT) == DELETED
    assert harness.calls == EXECUTED and not harness.pending()


def test_accept_executes_once_with_readback():
    async def exercise():
        harness = _Harness()
        harness.add_pending()
        assert await harness.turn(ACCEPT) == DELETED
        assert harness.calls == EXECUTED and not harness.pending()

    asyncio.run(exercise())


@pytest.mark.parametrize(('text', 'decision'), [
    ('Tôi xin từ chối việc đó.', 'REJECT'),
    ('Xin bỏ qua yêu cầu vừa rồi.', 'CANCEL'),
])
def test_reject_and_cancel_drop_pending_without_backend_call(text, decision):
    async def exercise():
        harness = _Harness()
        harness.add_pending()
        reply = await harness.turn(text, decision)
        assert 'hủy' in reply.casefold() and not harness.pending() and not harness.calls
        assert await harness.turn(ACCEPT) != DELETED and not harness.calls

    asyncio.run(exercise())


def test_expired_pending_cannot_be_confirmed():
    async def exercise():
        harness = _Harness()
        draft = harness.add_pending()
        draft['created'] -= harness.flow.ttl * 2
        assert await harness.turn(ACCEPT) != DELETED
        assert not harness.calls and not harness.pending()

    asyncio.run(exercise())


@pytest.mark.parametrize('other', [{'session': 'other'}, {'device': 'other'}], ids=['session', 'device'])
def test_foreign_scope_cannot_confirm_owner_pending(other):
    async def exercise():
        harness = _Harness()
        harness.add_pending()
        assert await harness.turn(ACCEPT, **other) != DELETED
        await _owner_can_still_confirm(harness)

    asyncio.run(exercise())


def test_duplicate_confirmation_does_not_execute_again():
    async def exercise():
        harness = _Harness()
        harness.add_pending()
        assert await harness.turn(ACCEPT) == DELETED
        for text in (ACCEPT, 'Đồng ý'):
            assert await harness.turn(text) != DELETED
        assert harness.calls == EXECUTED

    asyncio.run(exercise())


@pytest.mark.parametrize(('text', 'model'), [
    (ACCEPT, _WrongDomainModel),
    ('Đồng ý ghi nhớ', _ScriptedModel),
], ids=['model-names-other-domain', 'user-names-other-domain'])
def test_wrong_target_cannot_confirm_calendar_pending(text, model):
    async def exercise():
        harness = _Harness()
        harness.add_pending()
        assert await harness.turn(text, model=model) != DELETED
        await _owner_can_still_confirm(harness)

    asyncio.run(exercise())


def test_missing_pending_grants_nothing():
    async def exercise():
        harness = _Harness()
        assert await harness.turn(ACCEPT) != DELETED
        assert await harness.turn('Đồng ý') != DELETED
        assert not harness.calls and not harness.pending()

    asyncio.run(exercise())
