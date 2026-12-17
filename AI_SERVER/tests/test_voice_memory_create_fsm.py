import asyncio
import hashlib
import json
from types import SimpleNamespace
import unicodedata

import pytest

from app.clients.backend import BackendCode, BackendError
from app.models import backend as dto
from app.models.llm import ConversationKey
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.confirmation import ConfirmationKind, classify_confirmation, confirmation_scope
from app.personal_assistant.confirmation import validate_semantic_confirmation
from app.personal_assistant.semantic_roles import SemanticRole
from app.models.llm import ProviderDelta, ProviderDone
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.tool_boundary import ToolExecutionBoundary
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext
from app.services.device_auth import AuthorizedSession
from app.services.live_local import handle_local_voice_transcript
from app.services.local_chat import LocalChatSessions
from tests.test_pa_memory_workflow import analysis as memory_analysis, engine


@pytest.mark.parametrize(('source', 'subject', 'content', 'issues', 'accepted'), [
    ('Hãy nhớ tu thích chơi cầu lung', 'tu', 'chơi cầu lung', [], True),
    ('Hãy nhớ tu thích chơi cầu lung', None, 'chơi cầu lung', [], False),
    ('Hãy nhớ tu thích chơi cầu lung', 'tôi', 'chơi cầu lung', [], False),
    ('Hãy nhớ tu thích chơi cầu lung', 'tu', 'chơi cầu lông', [], False),
    ('Hãy nhớ Tú thích chơi cầu lung', 'Tú', 'chơi cầu lung', [], False),
    ('Hãy nhớ bạn tôi thích chơi cầu lung', 'tôi', 'chơi cầu lung', [], False),
    ('Hãy nhớ tu không thích chơi cầu lung', 'tu', 'chơi cầu lung', [], False),
    ('Hãy nhớ tu thích chơi cầu lung', 'tu', 'chơi cầu lung', ['ambiguous'], False),
])
def test_semantic_preference_create_requires_grounded_speaker(source, subject, content, issues, accepted):
    from datetime import datetime, timezone

    from app.personal_assistant.schema import Interpretation
    from app.personal_assistant.understanding import guard
    from app.services.voice_memory import voice_memory_create, voice_memory_create_from_semantic_analysis

    interpretation = Interpretation.model_validate({
        'scope': 'pa',
        'operations': [{
            'id': 'op1', 'intent': 'ghi nhớ sở thích', 'feature': 'PA-04',
            'action': 'create', 'source_text': source,
            'entities': {'category': 'preference', 'content': content},
            'memory': {'interaction': 'save_request', 'first_person_subject_evidence': subject,
                       'issues': issues},
        }],
    })
    analysis = guard(interpretation, source, datetime.now(timezone.utc), 'UTC', 'mock')
    assert voice_memory_create(source, 'UTC') is None
    proposal = voice_memory_create_from_semantic_analysis(analysis)
    assert (proposal is not None) is accepted
    if proposal is not None:
        guarded_analysis, facts = proposal
        assert list(facts.values()) == [content]
        assert guarded_analysis.operations[0].confirmation_required


def _semantic_confirmation(decision, domain, speech_act, current_text, pending_text):
    return {
        'decision': decision,
        'target_domain': domain,
        'speech_act': speech_act,
        'semantic_evidence': [
            {'role': 'ACTION' if decision != 'REJECT' else 'NEGATION',
             'text': current_text, 'source': 'current', 'slot': 'none'},
            {'role': 'CONTEXT_REFERENCE', 'text': pending_text,
             'source': 'context', 'slot': 'none'},
        ],
    }


class _ScriptedModel:
    """Stands in for llama-server only; the real IntentUnderstanding validates its output."""

    def __init__(self, decision=None):
        self.decision = decision

    async def discover_model(self):
        return 'fixture-model'

    async def stream(self, request, context, *, response_schema):
        if 'decision' in response_schema['properties']:
            pending = json.loads(request.history[0].text)['trusted_pending_context']
            act = {'CONFIRM': 'affirmative', 'REJECT': 'negative', 'CANCEL': 'cancel'}[self.decision]
            answer = _semantic_confirmation(self.decision, 'calendar', act, request.transcript, pending)
        else:
            answer = {'kind': 'clarify'}  # Recovery grants nothing.
        yield ProviderDelta(json.dumps(answer, ensure_ascii=False))
        yield ProviderDone(True, 'completed')


def _scripted_understanding(decision=None, calls=None):
    understanding = IntentUnderstanding(_ScriptedModel(decision))
    original = understanding.analyze_confirmation

    async def analyze_confirmation(text, **options):
        if calls is not None:
            calls.append((text, options['pending_domain'], options['pending_operation']))
        return await original(text, **options)

    understanding.analyze_confirmation = analyze_confirmation
    return understanding


def audio_context():
    import time
    return AudioContext(deadline=time.monotonic() + 120)


def test_semantic_confirmation_requires_grounded_unambiguous_roles():
    utterance = 'Vâng, cứ làm như vậy đi.'
    pending = 'domain=memory; operation=memory.create; status=AWAITING_CONFIRMATION'
    valid = _semantic_confirmation('CONFIRM', 'memory', 'affirmative', utterance, pending)
    result = validate_semantic_confirmation(json.dumps(valid, ensure_ascii=False), utterance,
                                            pending, 'memory')
    assert result is not None and result.decision == 'CONFIRM'

    question = _semantic_confirmation('CONFIRM', 'memory', 'affirmative',
                                      'Tôi có nên đồng ý không?', pending)
    question['semantic_evidence'][0].update(role='ACTION', text='đồng ý')
    assert validate_semantic_confirmation(json.dumps(question, ensure_ascii=False),
        'Tôi có nên đồng ý không?', pending, 'memory') is None

    conditional = _semantic_confirmation('CONFIRM', 'memory', 'affirmative',
        'Nếu rảnh thì tôi đồng ý.', pending)
    conditional['semantic_evidence'][0].update(role='ACTION', text='tôi đồng ý')
    assert validate_semantic_confirmation(json.dumps(conditional, ensure_ascii=False),
        'Nếu rảnh thì tôi đồng ý.', pending, 'memory') is None

    quoted_approval = '\u0041\u006e\u0068 \u1ea5\u0079 \u006e\u00f3\u0069 \u201c\u0111\u1ed3\u006e\u0067 \u00fd\u201d.'
    for evidence_text in ('\u0111\u1ed3\u006e\u0067 \u00fd', quoted_approval):
        quoted = _semantic_confirmation('CONFIRM', 'memory', 'affirmative',
                                        evidence_text, pending)
        assert validate_semantic_confirmation(json.dumps(quoted, ensure_ascii=False),
            quoted_approval, pending, 'memory') is None

    mismatch = _semantic_confirmation('CONFIRM', 'calendar', 'affirmative', utterance, pending)
    assert validate_semantic_confirmation(json.dumps(mismatch, ensure_ascii=False),
        utterance, pending, 'memory') is None

    ungrounded = _semantic_confirmation('CONFIRM', 'memory', 'affirmative',
        'Tôi đồng ý.', pending)
    assert validate_semantic_confirmation(json.dumps(ungrounded, ensure_ascii=False),
        utterance, pending, 'memory') is None

    injected = {**valid, 'tool': 'memory.create', 'event_id': 'arbitrary'}
    assert validate_semantic_confirmation(json.dumps(injected, ensure_ascii=False),
        utterance, pending, 'memory') is None


def test_intent_understanding_confirmation_uses_one_existing_structured_call():
    async def exercise():
        calls = []

        class Adapter:
            async def discover_model(self):
                return 'fixture-model'

            async def stream(self, request, context, *, response_schema):
                calls.append((request, response_schema))
                pending = 'domain=calendar; operation=calendar.update; status=AWAITING_CONFIRMATION'
                result = _semantic_confirmation('CONFIRM', 'calendar', 'affirmative',
                    'Vâng, cứ làm như vậy đi.', pending)
                yield ProviderDelta(json.dumps(result, ensure_ascii=False))
                yield ProviderDone(True, 'completed')

        analyzer = IntentUnderstanding(Adapter())
        result = await analyzer.analyze_confirmation(
            'Vâng, cứ làm như vậy đi.', key=ConversationKey('u', 's', 'device'),
            pending_domain='calendar', pending_operation='calendar.update')
        assert result is not None and result.decision == 'CONFIRM'
        assert len(calls) == 1
        request, schema = calls[0]
        assert schema['title'] == 'SemanticConfirmationResult'
        assert request.history and 'calendar.update' in request.history[0].text

    asyncio.run(exercise())


def test_memory_semantic_confirmation_fallback_dispatches_once(monkeypatch):
    async def exercise():
        workflows, adapter = engine(monkeypatch)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()
        calls = []

        async def analyze_confirmation(text, **kwargs):
            calls.append((text, kwargs['pending_domain'], kwargs['pending_operation']))
            pending = 'domain=memory; operation=memory.create; status=AWAITING_CONFIRMATION'
            result = _semantic_confirmation('CONFIRM', 'memory', 'affirmative', text, pending)
            return validate_semantic_confirmation(json.dumps(result, ensure_ascii=False),
                text, pending, 'memory')

        manager.understanding = SimpleNamespace(analyze_confirmation=analyze_confirmation)

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), object(), flow,
                'transport', manager, sessions)

        await turn('Tôi thích uống cà phê.')
        pending = await sessions.pending('u', 's', device_id='device')
        assert pending is not None and pending.status == 'AWAITING_CONFIRMATION'
        reply = await turn('Vâng, cứ làm như vậy đi.')
        assert len(calls) == 1 and calls[0][1:] == ('memory', 'memory.create')
        assert len(adapter.calls) == 1 and adapter.calls[0][0] == 'memory.create'
        assert await sessions.pending('u', 's', device_id='device') is None
        assert 'đã ghi nhớ' in reply

    asyncio.run(exercise())


def test_calendar_semantic_confirmation_fallback_dispatches_once_and_verifies(monkeypatch):
    class CalendarAdapter:
        def __init__(self):
            self.calls = []

        async def confirm_confirmation(self, pending_id, payload, context, request_context):
            self.calls.append(('confirmation', pending_id))
            return {'confirmation_proof': 'fixture-proof'}

        async def execute(self, tool, arguments, context, **kwargs):
            self.calls.append((tool, arguments))
            if tool == 'event.create':
                return SimpleNamespace(status='SUCCESS', data={'id': 'event-fixture'},
                                       backend_confirmed=True)
            if tool == 'schedule.query':
                return SimpleNamespace(status='SUCCESS', data={'items': [{
                    'id': 'event-fixture',
                    'title': 'fixture',
                    'starts_at': '2026-11-27T08:00:00+07:00',
                    'ends_at': '2026-11-27T09:00:00+07:00',
                }]})
            return SimpleNamespace(status='SUCCESS', data={'has_conflict': False})

    async def exercise():
        workflows, _ = engine(monkeypatch)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()
        adapter = CalendarAdapter()
        context = TrustedToolContext('u', 's', 'transport', device_id='device', dialogue_ready=True)
        flow._drafts[flow._key(context)] = {
            'state': 'WAITING_CONFIRMATION', 'operation': 'create', 'created': flow._now(),
            'pending_id': 'fixture-pending', 'conflict_checked': True,
            'title': 'fixture', 'starts_at': '2026-11-27T08:00:00+07:00',
            'ends_at': '2026-11-27T09:00:00+07:00', 'timezone': 'Asia/Ho_Chi_Minh',
            'idempotency_key': 'fixture-key',
            # Backend-bound conflict snapshot required before any create.
            'conflict_version': 'a' * 64, 'has_conflict': False, 'allow_conflict': False,
        }
        calls = []

        manager.understanding = _scripted_understanding('CONFIRM', calls)
        reply = await handle_local_voice_transcript(
            session, 'Vâng, cứ làm như vậy đi.', audio_context(), adapter, flow, 'transport', manager, sessions)
        assert len(calls) == 1 and calls[0][1:] == ('calendar', 'calendar.create')
        assert ('confirmation', 'fixture-pending') in adapter.calls
        assert any(call[0] == 'event.create' for call in adapter.calls)
        assert any(call[0] == 'schedule.query' for call in adapter.calls)
        assert not flow.has_pending_confirmation(context)
        assert reply == 'Đã lưu lịch.'  # Title is proven by the read-back above.

    asyncio.run(exercise())


@pytest.mark.parametrize(('operation', 'decision', 'conflict'), [
    ('update', 'CONFIRM', False), ('update', 'REJECT', False), ('update', 'CANCEL', False),
    ('delete', 'CONFIRM', False), ('delete', 'REJECT', False), ('delete', 'CANCEL', False),
    ('update', 'CONFIRM', True),
    ('update', 'DETERMINISTIC', False), ('delete', 'DETERMINISTIC', False),
])
def test_saved_calendar_shared_confirmation_dispatch(operation, decision, conflict):
    async def exercise():
        key = ConversationKey('u', 's', 'device')
        session = SimpleNamespace(key=key, valid=True)
        context = TrustedToolContext('u', 's', 'transport', device_id='device', dialogue_ready=True)
        flow = CalendarVoiceWorkflow()
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        payload = {'event_id': 'event-fixture', 'operation': operation, 'expected_version': 'v1',
                   'idempotency_key': 'fixture-key', 'title': 'Fixture',
                   'starts_at': '2026-11-27T08:00:00+07:00', 'ends_at': '2026-11-27T09:00:00+07:00',
                   'timezone': 'Asia/Ho_Chi_Minh'}
        if conflict:
            payload.update(conflict_version='a' * 64, allow_conflict=True)
        draft_key = flow._key(context)
        flow._drafts[draft_key] = {
            'operation': operation, 'state': 'WAITING_CONFIRMATION', 'created': flow._now(),
            'pending_id': 'fixture-pending', 'payload': payload, 'has_conflict': conflict,
        }
        backend_calls = []
        semantic_calls = []

        class Adapter:
            async def confirm_confirmation(self, pending_id, arguments, trusted, request_context):
                assert pending_id == 'fixture-pending' and arguments == payload
                assert (trusted.user_id, trusted.session_id, trusted.device_id) == ('u', 's', 'device')
                backend_calls.append('confirm')
                return {'confirmation_proof': 'fixture-proof'}

            async def execute(self, tool, arguments, trusted, **kwargs):
                backend_calls.append(tool)
                if tool == 'event.check_conflict':
                    assert conflict and arguments == payload
                    return SimpleNamespace(status='SUCCESS', data={
                        'has_conflict': True, 'conflict_version': 'a' * 64})
                if tool == 'event.query':
                    if operation == 'update':
                        assert arguments.from_iso == payload['starts_at']
                        assert arguments.to_iso == payload['ends_at']
                        data = {'items': [dict(payload, id=payload['event_id'])]}
                    else:
                        assert arguments.event_id == payload['event_id']
                        data = {'items': [], 'target': {'id': arguments.event_id, 'deleted_at': 'fixture-date'}}
                else:
                    assert tool == 'event.' + operation
                    assert arguments == dict(payload, confirmed=True, confirmation_proof='fixture-proof')
                    data = {'id': payload['event_id']}
                return SimpleNamespace(status='SUCCESS', backend_confirmed=True, data=data)

        manager = DialogueManager(_scripted_understanding(
            None if decision == 'DETERMINISTIC' else decision, semantic_calls), WorkflowOrchestrator())
        adapter = Adapter()

        async def turn(text):
            return await handle_local_voice_transcript(
                session, text, audio_context(), adapter, flow, 'transport', manager, sessions)

        utterance = {'CONFIRM': 'Vâng, cứ làm như vậy đi.', 'REJECT': 'Tôi xin từ chối việc đó.',
                     'CANCEL': 'Xin bỏ qua yêu cầu vừa rồi.',
                     'DETERMINISTIC': 'Đồng ý cập nhật lịch' if operation == 'update' else 'Đồng ý, xóa đi'}[decision]
        reply = await turn(utterance)
        # A conflicting proposal never takes the generic consent fallback (cfac4951):
        # only explicit conflict consent may execute it.
        assert [call[1:] for call in semantic_calls] == (
            [] if decision == 'DETERMINISTIC' or conflict else [('calendar', 'calendar.' + operation)])
        if decision in {'REJECT', 'CANCEL'}:
            assert 'hủy' in reply.casefold() and draft_key not in flow._drafts
            assert not backend_calls
            return
        if conflict:
            assert 'trùng' in reply and not backend_calls and flow.has_pending_confirmation(context)
            reply = await turn('Xác nhận cập nhật dù trùng lịch')
            assert not semantic_calls
        # An accepted conflict is re-checked against the same version before writing.
        expected = (['event.check_conflict'] if conflict else []) + ['confirm', 'event.' + operation, 'event.query']
        assert backend_calls == expected
        assert reply == ('Đã cập nhật lịch.' if operation == 'update' else 'Đã xóa lịch.')
        assert not flow.has_pending_confirmation(context)
        await turn('Đồng ý')
        assert backend_calls == expected

    asyncio.run(exercise())


@pytest.mark.parametrize(('text', 'expected'), [
    ('Đồng ý.', ConfirmationKind.CONFIRM),
    ('Đồng ý, hãy lưu lịch cho tôi đi.', ConfirmationKind.CONFIRM),
    ('Xác nhận', ConfirmationKind.CONFIRM),
    ('Không đồng ý', ConfirmationKind.REJECT),
    ('Không tạo', ConfirmationKind.REJECT),
    ('Dạ, tôi đồng ý ạ', ConfirmationKind.CONFIRM),
    ('Vâng, đồng ý nhé', ConfirmationKind.CONFIRM),
    ('Tôi đồng ý', ConfirmationKind.CONFIRM),
    ('Ừ, được', ConfirmationKind.CONFIRM),
    ('Được rồi', ConfirmationKind.CONFIRM),
    ('Tôi không đồng ý', ConfirmationKind.OTHER),
    ('Không cần lưu', ConfirmationKind.REJECT),
    ('Không muốn lưu', ConfirmationKind.OTHER),
    ('Đừng lưu', ConfirmationKind.REJECT),
    ('Hủy đi', ConfirmationKind.CANCEL),
    ('Không, tôi không nói đồng ý', ConfirmationKind.OTHER),
    ('\u0110\u1ed3ng \u00fd?', ConfirmationKind.OTHER),
    ('X\u00e1c nh\u1eadn?', ConfirmationKind.OTHER),
    ('H\u1ee7y l\u1ecbch?', ConfirmationKind.OTHER),
])
def test_shared_confirmation_classifier(text, expected):
    assert classify_confirmation(text) == expected


def test_confirmation_classifier_exposes_only_explicit_domain_scope():
    assert confirmation_scope('Đồng ý tạo lịch') == 'calendar'
    assert confirmation_scope('Đồng ý ghi nhớ') == 'memory'
    assert confirmation_scope('Đồng ý.') is None


@pytest.mark.parametrize('utterance', [
    'Tôi không đồng ý',
    'Không cần lưu',
    'Không muốn lưu',
])
def test_semantic_memory_refusal_cancels_pending_consent_without_write(monkeypatch, utterance):
    async def exercise():
        orchestrator, adapter = engine(monkeypatch)
        manager = DialogueManager(object(), orchestrator)
        key = ConversationKey('u', 's', 'device')
        pending_text = 'domain=memory; operation=memory.create; status=AWAITING_CONFIRMATION'
        content = 'Tôi thích uống trà'
        facts = {'preference.item.0123456789abcdef': content}
        analysis = memory_analysis('create', content=content)
        analysis.operations[0].confirmation_required = True
        pending = await manager.turn(content, key=key, timezone='Asia/Bangkok',
            context=audio_context(), analysis=analysis, voice_create=(analysis, facts))
        assert pending.status == 'AWAITING_CONFIRMATION'
        result = _semantic_confirmation('REJECT', 'memory', 'negative', utterance, pending_text)
        semantic = validate_semantic_confirmation(json.dumps(result, ensure_ascii=False),
            utterance, pending_text, 'memory')
        assert semantic is not None and semantic.decision == 'REJECT'
        declined = await manager.turn(utterance, key=key, timezone='Asia/Bangkok',
            context=audio_context(), pending=pending, semantic_confirmation=semantic)
        assert declined.status == 'CANCELLED' and declined.confirmation == 'DECLINED'
        workflow_context = manager._context(declined, key)
        workflow = await orchestrator.store.get(declined.workflow_id, workflow_context)
        assert workflow.state == 'CANCELLED'
        assert not adapter.calls

    asyncio.run(exercise())


def test_calendar_confirmation_mode_preserves_bare_no_behavior():
    assert classify_confirmation('Không', allow_bare_no=False) == ConfirmationKind.OTHER


def test_unrecognized_memory_confirmation_is_consumed_without_fallback_or_mutation(monkeypatch):
    async def exercise():
        workflows, adapter = engine(monkeypatch)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), object(), flow, 'transport',
                                                        manager, sessions)

        await turn('Tôi thích uống cà phê')
        pending = await sessions.pending('u', 's', device_id='device')
        assert pending is not None and pending.status == 'AWAITING_CONFIRMATION'
        reply = await turn('Tôi đang nói về việc này')
        assert reply == 'Bạn nói “Đồng ý” để lưu hoặc “Không đồng ý” để hủy nhé.'
        assert 'đã ghi nhớ' not in reply.casefold()
        assert await sessions.pending('u', 's', device_id='device') == pending
        assert not adapter.calls

    asyncio.run(exercise())


def test_bare_confirmation_is_disambiguated_when_memory_and_calendar_are_pending(monkeypatch):
    class CalendarAdapter:
        def __init__(self):
            self.calls = []

        async def execute(self, tool, args, context, **kwargs):
            self.calls.append(tool)
            return SimpleNamespace(status='SUCCESS', data={'has_conflict': False,
                'conflict_version': hashlib.sha256(b'[]').hexdigest()})

        async def prepare_confirmation(self, operation, payload, context, request_context=None):
            return {'pending_id': 'calendar-pending'}

    async def exercise():
        workflows, memory_adapter = engine(monkeypatch)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()
        calendar_adapter = CalendarAdapter()
        context = TrustedToolContext('u', 's', 'transport', device_id='device', dialogue_ready=True)

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), calendar_adapter, flow,
                                                        'transport', manager, sessions)

        await turn('Tôi thích uống cà phê')
        memory_pending = await sessions.pending('u', 's', device_id='device')
        assert memory_pending is not None
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng',
                          context, calendar_adapter, None)
        assert flow.has_pending_confirmation(context)

        reply = await turn('Đồng ý.')
        assert reply and 'bản nháp nào' in reply
        assert await sessions.pending('u', 's', device_id='device') == memory_pending
        assert flow.has_pending_confirmation(context)
        assert not memory_adapter.calls
        assert 'event.create' not in calendar_adapter.calls

    asyncio.run(exercise())


def test_explicit_calendar_confirmation_never_confirms_pending_memory(monkeypatch):
    async def exercise():
        workflows, adapter = engine(monkeypatch)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), object(), flow, 'transport',
                                                        manager, sessions)

        await turn('Tôi thích uống cà phê')
        pending = await sessions.pending('u', 's', device_id='device')
        assert pending is not None
        response = await turn('Đồng ý tạo lịch')
        assert response and 'lịch nào' in response.casefold()
        assert await sessions.pending('u', 's', device_id='device') == pending
        assert not adapter.calls

    asyncio.run(exercise())


def test_calendar_draft_ignores_memory_scoped_confirmation():
    class CalendarAdapter:
        def __init__(self): self.calls = []
        async def execute(self, tool, args, context, **kwargs):
            self.calls.append(tool)
            return SimpleNamespace(status='SUCCESS', data={'has_conflict': False,
                'conflict_version': hashlib.sha256(b'[]').hexdigest()})
        async def prepare_confirmation(self, operation, payload, context, request_context=None):
            return {'pending_id': 'calendar-pending'}

    async def exercise():
        flow = CalendarVoiceWorkflow()
        adapter = CalendarAdapter()
        context = TrustedToolContext('u', 's', 'transport', device_id='device', dialogue_ready=True)
        await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng',
                          context, adapter, None)
        assert flow.has_pending_confirmation(context)
        response = await flow.handle('Đồng ý ghi nhớ', context, adapter, None)
        assert 'yêu cầu lịch vẫn đang chờ' in response
        assert 'event.create' not in adapter.calls
        assert flow.has_pending_confirmation(context)

    asyncio.run(exercise())


@pytest.mark.parametrize('calendar_pending', [False, True])
def test_memory_scoped_confirmation_without_memory_pending_is_direct_and_safe(monkeypatch, calendar_pending):
    class CalendarAdapter:
        def __init__(self): self.calls = []
        async def execute(self, tool, args, context, **kwargs):
            self.calls.append(tool)
            return SimpleNamespace(status='SUCCESS', data={'has_conflict': False,
                'conflict_version': hashlib.sha256(b'[]').hexdigest()})
        async def prepare_confirmation(self, operation, payload, context, request_context=None):
            return {'pending_id': 'calendar-pending'}

    async def exercise():
        workflows, memory_adapter = engine(monkeypatch)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()
        calendar_adapter = CalendarAdapter()
        context = TrustedToolContext('u', 's', 'transport', device_id='device', dialogue_ready=True)
        if calendar_pending:
            await flow.handle('Ngày mai lúc 8 giờ sáng tôi muốn học tiếng Anh trong 2 tiếng',
                              context, calendar_adapter, audio_context())
            assert flow.has_pending_confirmation(context)

        reply = await handle_local_voice_transcript(session, 'Đồng ý ghi nhớ', audio_context(), calendar_adapter,
            flow, 'transport', manager, sessions)
        assert reply == 'Hiện không có yêu cầu ghi nhớ nào đang chờ xác nhận.'
        assert await sessions.pending('u', 's', device_id='device') is None
        assert not memory_adapter.calls
        assert ('event.create' not in calendar_adapter.calls)
        assert flow.has_pending_confirmation(context) is calendar_pending

    asyncio.run(exercise())


@pytest.mark.parametrize('answer,completed', [
    ('Đồng ý.', True),
    ('Đồng ý', True), ('Dạ, tôi đồng ý ạ', True), ('Vâng, đồng ý nhé', True),
    ('Không đồng ý', False), ('Không cần lưu', False), ('Đừng lưu', False), ('Hủy đi', False),
])
def test_voice_memory_create_uses_existing_consent_fsm(monkeypatch, answer, completed):
    async def exercise():
        workflows, adapter = engine(monkeypatch)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=5, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()

        async def turn(text, selected=session):
            return await handle_local_voice_transcript(selected, text, audio_context(), object(), flow, 'transport',
                                                        manager, sessions)

        prompt = await turn('Tôi thích uống cà phê')
        pending = await sessions.pending('u', 's', device_id='device')
        assert 'uống cà phê' in prompt and pending.status == 'AWAITING_CONFIRMATION'
        assert pending.workflow_status == 'WAITING_FOR_CONFIRMATION' and not adapter.calls
        foreign_reply = await turn('Đồng ý', SimpleNamespace(key=ConversationKey('other', 's', 'device'), valid=True))
        assert foreign_reply != 'Tôi đã ghi nhớ thông tin bạn yêu cầu.'
        foreign_device = await turn('Đồng ý', SimpleNamespace(key=ConversationKey('u', 's', 'other-device'), valid=True))
        assert foreign_device == 'Hiện không có lịch nào đang chờ xác nhận.'
        assert await sessions.pending('u', 's', device_id='device') == pending
        assert not adapter.calls

        response = await turn(answer)
        workflow = await workflows.store.get(pending.workflow_id, manager._context(pending, session.key))
        assert await sessions.pending('u', 's', device_id='device') is None
        if completed:
            assert response == 'Tôi đã ghi nhớ thông tin bạn yêu cầu.'
            assert workflow.state == 'COMPLETED'
            [(tool, arguments, key)] = adapter.calls
            assert tool == 'memory.create' and key
            assert list(arguments['voice_facts'].values()) == ['uống cà phê']
            assert arguments['proposal_revision'] == pending.workflow_revision
        else:
            assert response == 'Đã dừng yêu cầu đang chờ.' and workflow.state == 'CANCELLED'
        await turn('Đồng ý')
        assert len(adapter.calls) == int(completed)

    asyncio.run(exercise())


def test_question_marked_memory_confirmation_false_positive_model_fails_closed(monkeypatch):
    async def exercise():
        workflows, backend = engine(monkeypatch)
        calls = []
        pending_text = 'domain=memory; operation=memory.create; status=AWAITING_CONFIRMATION'

        class Adapter:
            async def discover_model(self):
                return 'fixture-model'

            async def stream(self, request, context, *, response_schema):
                if 'uống cà phê' in request.transcript:
                    result = {
                        'scope': 'pa',
                        'operations': [{
                            'id': 'op1', 'intent': 'ghi nhớ sở thích', 'feature': 'PA-04',
                            'action': 'create', 'source_text': request.transcript,
                            'entities': {'category': 'preference', 'content': 'uống cà phê'},
                            'memory': {'interaction': 'save_request',
                                       'first_person_subject_evidence': 'tôi', 'issues': []},
                        }],
                    }
                    yield ProviderDelta(json.dumps(result, ensure_ascii=False))
                    yield ProviderDone(True, 'completed')
                    return
                if 'scope' in (response_schema or {}).get('properties', {}):
                    result = {
                        'scope': 'pa',
                        'operations': [{
                            'id': 'op1', 'intent': 'xác nhận ghi nhớ', 'feature': 'PA-04',
                            'action': 'create', 'source_text': request.transcript,
                            'entities': {'category': 'preference', 'content': 'uống cà phê'},
                            'memory': {'interaction': 'save_request', 'issues': []},
                        }],
                    }
                    yield ProviderDelta(json.dumps(result, ensure_ascii=False))
                    yield ProviderDone(True, 'completed')
                    return
                calls.append(request.transcript)
                result = _semantic_confirmation('CONFIRM', 'memory', 'affirmative',
                    '\u0110\u1ed3ng \u00fd', pending_text)
                yield ProviderDelta(json.dumps(result, ensure_ascii=False))
                yield ProviderDone(True, 'completed')

        manager = DialogueManager(IntentUnderstanding(Adapter()), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        proof = SimpleNamespace(deviceUid='dev-1', credential=SimpleNamespace(get_secret_value=lambda: 'c' * 43))
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), _proof=proof, valid=True,
                                  personal_memory=lambda *a, **kw: None)
        flow = CalendarVoiceWorkflow()

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), object(), flow,
                'transport', manager, sessions)

        await turn('H\u00e3y nh\u1edb t\u00f4i th\u00edch u\u1ed1ng c\u00e0 ph\u00ea.')
        pending = await sessions.pending('u', 's', device_id='device')
        assert pending is not None and pending.status == 'AWAITING_CONFIRMATION'
        reply = await turn('\u0110\u1ed3ng \u00fd?')
        assert calls == ['\u0110\u1ed3ng \u00fd?']
        assert await sessions.pending('u', 's', device_id='device') == pending
        assert backend.calls == []
        assert reply is not None

    asyncio.run(exercise())


def test_calendar_questioned_cancel_keeps_pending_and_local_entrypoint_safe():
    class CalendarAdapter:
        def __init__(self): self.calls = []
        async def execute(self, tool, arguments, context, **kwargs):
            self.calls.append(tool)
            return SimpleNamespace(status='SUCCESS', data={'has_conflict': False})

    async def exercise():
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()
        adapter = CalendarAdapter()
        context = TrustedToolContext('u', 's', 'transport', device_id='device', dialogue_ready=True)
        key = flow._key(context)
        flow._drafts[key] = {
            'state': 'WAITING_CONFIRMATION', 'operation': 'delete', 'created': flow._now(),
            'pending_id': 'pending-delete', 'conflict_checked': True,
            'title': 'fixture', 'starts_at': '2026-11-27T08:00:00+07:00',
            'ends_at': '2026-11-27T09:00:00+07:00', 'timezone': 'Asia/Ho_Chi_Minh',
            'idempotency_key': 'fixture-key',
        }
        reply = await handle_local_voice_transcript(session, '\u0048\u1ee7y l\u1ecbch?', audio_context(),
            adapter, flow, 'transport', memory_dialogue=None, memory_sessions=None)
        assert reply is not None
        assert flow.has_pending_confirmation(context)
        assert not any(tool in {'event.create', 'event.update', 'event.delete'} for tool in adapter.calls)

    asyncio.run(exercise())


def test_default_voice_memory_create_remains_blocked_without_verified_backend():
    async def exercise():
        workflows = WorkflowOrchestrator()
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        flow = CalendarVoiceWorkflow()

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), object(), flow, 'transport',
                                                        manager, sessions)

        assert 'uống cà phê' in await turn('Tôi thích uống cà phê')
        pending = await sessions.pending('u', 's', device_id='device')
        assert 'chưa thể xác nhận' in await turn('Đồng ý')
        assert await sessions.pending('u', 's', device_id='device') is None
        result = await workflows.store.get(pending.workflow_id, manager._context(pending, session.key))
        assert result.state == 'BLOCKED' and all(step.attempts == 0 for step in result.steps)

    asyncio.run(exercise())


@pytest.mark.parametrize('outcome', ['saved', 'timeout', 'mismatched_readback'])
def test_voice_memory_create_production_adapter_dispatches_once(outcome):
    aliases = {'saved': 'cafe', 'timeout': 'café', 'mismatched_readback': 'cà phê'}
    expected_content = 'uống ' + aliases[outcome]

    class DeviceBackend:
        def __init__(self):
            self.requests = []

        async def device_personal_memory(self, request, context):
            self.requests.append(request)
            assert request.expectedOwner == '7' and request.deviceUid == 'trusted-device'
            assert request.credential.get_secret_value() == 'x' * 43
            value, = request.write.values()
            assert value == expected_content
            if outcome == 'timeout':
                raise BackendError(BackendCode.TIMEOUT)
            return dto.DevicePersonalMemoryResult(saved=True, name=None, residence=None,
                items=[{'key': key, 'value': value if outcome == 'saved' else 'khác'}
                       for key, value in request.write.items()])

    async def exercise():
        client = DeviceBackend()
        session = AuthorizedSession(client, dto.DeviceProof(deviceUid='trusted-device', credential='x' * 43),
                                    dto.Authorization(allowed=True, deviceId='42', ownerUserId='7'))
        adapter = BackendScheduleAdapter('http://fake-backend', '')
        boundary = ToolExecutionBoundary(adapter)
        workflows = WorkflowOrchestrator(boundary)
        manager = DialogueManager(object(), workflows)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        flow = CalendarVoiceWorkflow()

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), object(), flow, 'transport',
                                                        manager, sessions)

        utterance = unicodedata.normalize('NFD', 'Tôi thích ' + expected_content)
        assert await turn(utterance) == f'Bạn có đồng ý để tôi lưu sở thích “{expected_content}” không?'
        pending = await sessions.pending(session.key.user_id, session.key.session_id, device_id=session.key.device_id)
        assert pending.workflow_status == 'WAITING_FOR_CONFIRMATION' and not client.requests
        assert not boundary.can_retry_write('memory.create')
        reply = await turn('Đồng ý')
        assert await sessions.pending(session.key.user_id, session.key.session_id, device_id=session.key.device_id) is None
        context = manager._context(pending, session.key)
        result = await workflows.store.get(pending.workflow_id, context)
        step, = result.steps
        assert step.attempts == 1 and len(client.requests) == 1
        if outcome == 'saved':
            assert 'đã ghi nhớ' in reply and result.state == 'COMPLETED'
            assert step.result.data['saved'] is True and 'memory_id' not in step.result.data
        else:
            assert 'chưa thể xác nhận' in reply and result.state == 'BLOCKED'
            assert step.result.outcome == 'UNKNOWN'
            assert (await workflows.retry_memory(result.id, context)).code == 'RECONCILIATION_REQUIRED'
        await workflows.run(result.id, context)
        await turn('Đồng ý')
        assert len(client.requests) == 1

    asyncio.run(exercise())


def test_voice_memory_read_is_direct_and_preserves_pending_proposal(monkeypatch):
    class DeviceBackend:
        def __init__(self):
            self.reads = []
            self.items = [{'key': 'preference.item.0123456789abcdef', 'value': 'đọc sách'}]

        async def device_personal_memory(self, request, context):
            assert request.write is None and request.expectedOwner == '7'
            self.reads.append(request)
            if self.items is None:
                raise BackendError(BackendCode.NETWORK)
            return dto.DevicePersonalMemoryResult(saved=False, name=None, residence=None, items=self.items)

    async def exercise():
        client = DeviceBackend()
        session = AuthorizedSession(client, dto.DeviceProof(deviceUid='trusted-device', credential='x' * 43),
                                    dto.Authorization(allowed=True, deviceId='42', ownerUserId='7'))
        manager = DialogueManager(_scripted_understanding(), WorkflowOrchestrator())
        original_turn = manager.turn
        pending_reads = []

        async def record_turn(text, **options):
            if text == 'Tôi thích gì?':
                pending_reads.append(options['pending'].workflow_revision)
            return await original_turn(text, **options)

        monkeypatch.setattr(manager, 'turn', record_turn)
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        flow = CalendarVoiceWorkflow()

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), object(), flow, 'transport',
                                                        manager, sessions)

        await turn('Tôi không thích cà phê.')
        assert await sessions.pending(session.key.user_id, session.key.session_id,
                                      device_id=session.key.device_id) is None
        assert await turn('Tôi thường đọc sách') == 'Bạn có đồng ý để tôi lưu thói quen “đọc sách” không?'
        pending = await sessions.pending(session.key.user_id, session.key.session_id,
                                      device_id=session.key.device_id)
        assert await turn('Tôi thích gì?') == 'Sở thích của bạn: 1. đọc sách.'
        client.items = []
        assert 'chưa biết' in await turn('Tôi thích gì?')
        client.items = None
        assert 'chưa thể tra cứu' in await turn('Tôi thích gì?')
        current = await sessions.pending(session.key.user_id, session.key.session_id,
                                      device_id=session.key.device_id)
        assert current.workflow_id == pending.workflow_id and current.workflow_revision == pending.workflow_revision
        assert len(client.reads) == 3
        assert not pending_reads  # Reads bypass the dialogue turn, so the proposal is untouched.
        await turn('Không đồng ý')
        assert await sessions.pending(session.key.user_id, session.key.session_id,
                                      device_id=session.key.device_id) is None

    asyncio.run(exercise())


def test_unrelated_calendar_turn_preserves_pending_voice_memory():
    async def exercise():
        session = SimpleNamespace(key=ConversationKey('u', 's', 'device'), valid=True)
        manager = DialogueManager(object(), WorkflowOrchestrator())
        sessions = LocalChatSessions(max_sessions=2, max_turns=5, max_history_chars=10000, ttl_seconds=60)
        calendar = CalendarVoiceWorkflow()

        async def turn(text):
            return await handle_local_voice_transcript(session, text, audio_context(), object(), calendar, 'transport',
                                                        manager, sessions)

        assert 'sở thích' in await turn('Tôi thích đọc sách.')
        before = await sessions.pending('u', 's', device_id='device')
        reply = await turn('Tạo lịch ăn sáng ngày mai')
        assert 'bắt đầu lúc mấy giờ' in reply
        assert calendar._drafts[('u', 'device', 's')]['title'] == 'ăn sáng'
        after = await sessions.pending('u', 's', device_id='device')
        assert after == before

    asyncio.run(exercise())


@pytest.mark.parametrize('text,content', [
    ('Hãy ghi nhớ sở thích của tôi là uống cà phê.', 'uống cà phê'),
    ('Hãy lưu sở thích của tôi là thích uống cà phê.', 'uống cà phê'),
    ('Hãy lưu tôi thích uống cà phê sữa.', 'uống cà phê sữa'),
])
def test_board_17_12_a_named_preference_is_proposed(text, content):
    # Board 17/12: these answered "Nội dung này chưa đủ điều kiện để đề xuất ghi nhớ."
    from app.services.voice_memory import voice_memory_create
    proposal = voice_memory_create(text, 'Asia/Ho_Chi_Minh')
    assert proposal and proposal[0].operations[0].entities.content == content, proposal
    assert voice_memory_create('Hãy lưu lịch họp ngày mai.', 'Asia/Ho_Chi_Minh') is None
