"""Phase 5G.1D: model failures, model topic switches, look-alikes, expiry, /local/chat."""

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest

from app.clients.local.llama import LocalLLMError
from app.models.llm import ConversationKey, LLMError, LLMErrorCode, ProviderDelta, ProviderDone
from app.personal_assistant.confirmation import ConfirmationKind, classify_confirmation
from app.personal_assistant.dialogue import DialogueTurn
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript
from tests import test_phase5g_confirmation_safety as domains
from tests.test_phase5g_model_authority import CASES, Liar, ready

MEMORY = ['memory-update', 'memory-delete']
MODES = {'off': {}, 'auto': {'native_mode': True}}


@pytest.fixture(autouse=True)
def _tool_patch(monkeypatch):
    monkeypatch.setattr(domains, '_PATCH', monkeypatch)


async def say(case, model, text, mode='off'):
    """Like the sibling helper, but any exception reaches the test."""
    if model is not None:
        case.manager.understanding.adapter = model
    key = ConversationKey(case.context.user_id, case.context.session_id, case.context.device_id)
    speaker = SimpleNamespace(key=key, valid=True, delegation_token='fixture', **case.session_extra)
    return await handle_local_voice_transcript(
        speaker, text, AudioContext(deadline=time.monotonic() + 30), case.adapter, case.calendar,
        key.session_id, case.manager, case.sessions, case.planning, **MODES[mode])


async def state_of(case):
    return await case.sessions.pending('u', 's', device_id='device')


def view(state):
    return state and (state.status, state.confirmation, state.workflow_id, state.workflow_revision,
                      state.analysis.model_dump_json(exclude={'reference_time'}))


# Task 1: failures of the model or of the input.

class Failing(Liar):
    def __init__(self, error):
        super().__init__('clarify')
        self.error = error

    async def stream(self, request, context, *, response_schema):
        if self.error is not None:
            raise self.error
        yield ProviderDelta('not json')
        yield ProviderDone(True, 'completed')


FAILURES = {
    'timeout': (LLMError(LLMErrorCode.TIMEOUT), 'Hừm'),
    'invalid-stream': (LLMError(LLMErrorCode.INVALID_STREAM), 'Hừm'),
    'adapter': (LocalLLMError('unavailable_or_invalid_models'), 'Hừm'),
    'builtin-timeout': (TimeoutError(), 'Hừm'),
    'invalid-output': (None, 'Hừm'),
    'empty': (None, '   '),
}


@pytest.mark.parametrize('failure', FAILURES)
@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('name', MEMORY)
def test_failure_keeps_pending_answers_and_session_recovers(name, mode, failure):
    async def run():
        error, text = FAILURES[failure]
        case = await ready(name)
        before = view(await state_of(case))
        reply = await say(case, Failing(error), text, mode)
        assert isinstance(reply, str) and 0 < len(reply) < 200 and not reply.startswith('Đã ')
        assert case.writes() == 0 and view(await state_of(case)) == before
        await say(case, Liar('clarify'), 'Đồng ý', mode)
        assert case.writes() == 1

    asyncio.run(run())


@pytest.mark.parametrize('error', [AttributeError('bug'), LLMError(LLMErrorCode.CANCELLED),
                                   LLMError(LLMErrorCode.AUTHENTICATION)], ids=['bug', 'cancelled', 'auth'])
def test_other_errors_are_not_swallowed(error):
    async def run():
        case = await ready('memory-delete')
        with pytest.raises(type(error)):
            await say(case, Failing(error), 'Hừm')
        assert case.writes() == 0

    asyncio.run(run())


# Task 2: a model "new"/"query" label while a proposal is pending.

def model_says_new(case, monkeypatch, *, action):
    from app.personal_assistant.schema import Analysis, Entities, Operation

    async def resolve(*args, **kwargs):
        return DialogueTurn(kind='new')

    async def analyze(content, *, timezone, **kwargs):
        from datetime import datetime, timezone as utc
        feature = 'PA-08' if action == 'query' else 'PA-01'
        return Analysis(raw_input=content, scope='pa', timezone=timezone, model='fixture',
                        reference_time=datetime.now(utc.utc), operations=[Operation(
                            id='op1', intent=content, feature=feature, action=action,
                            source_text=content, entities=Entities())])

    monkeypatch.setattr(case.manager, 'resolve', resolve)
    monkeypatch.setattr(case.manager.understanding, 'analyze', analyze)


async def dialogue_turn(case, text):
    pending = await state_of(case)
    return pending, await case.manager.turn(
        text, key=ConversationKey('u', 's', 'device'), timezone=pending.analysis.timezone,
        context=AudioContext(deadline=time.monotonic() + 30), pending=pending,
        classified_confirmation=ConfirmationKind.OTHER)


@pytest.mark.parametrize('text,action', [
    ('Hừm', 'create'), ('Không phải', 'create'), ('Đừng làm vậy', 'create'), ('dung', 'create'),
    ('Trời hôm nay đẹp quá', 'create'), ('Đừng hủy', 'create'),
    ('Xem lịch hôm nay', 'query'), ('Tôi có lịch gì', 'query'),
])
@pytest.mark.parametrize('name', MEMORY)
def test_model_label_alone_cannot_drop_or_replace_the_pending(name, text, action, monkeypatch):
    async def run():
        case = await ready(name)
        model_says_new(case, monkeypatch, action=action)
        before, result = await dialogue_turn(case, text)
        assert view(result) == view(before)
        assert case.writes() == 0

    asyncio.run(run())


@pytest.mark.parametrize('text', ['Tạo lịch họp nhóm ngày mai', 'Thêm công việc viết báo cáo'])
def test_a_stated_new_request_replaces_the_pending_without_old_consent(text, monkeypatch):
    async def run():
        case = await ready('memory-delete')
        model_says_new(case, monkeypatch, action='create')
        before, result = await dialogue_turn(case, text)
        assert result.correlation_id != before.correlation_id
        assert result.confirmation == 'UNCONFIRMED' and case.writes() == 0

    asyncio.run(run())


# Task 3: "thời" is not "thôi".

@pytest.mark.parametrize('text', ['Thời', 'Thời à', 'Thời nhé', 'Thời đi', 'Thời gian', 'Thời bỏ qua một bên'])
def test_thoi_gian_is_not_a_cancel_word(text):
    assert classify_confirmation(text) not in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL)


@pytest.mark.parametrize('text', ['Thôi', 'Thôi hủy', 'Thôi bỏ đi', 'thoi', 'Thôi không cần lưu'])
def test_real_thoi_still_withdraws(text):
    assert classify_confirmation(text) in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL)


@pytest.mark.parametrize('name', CASES)
def test_thoi_gian_keeps_every_pending(name):
    async def run():
        for text in ('Thời', 'Thời nhé'):
            case = await ready(name)
            await say(case, Liar('clarify'), text)
            assert await domains._pending(case) and case.writes() == 0, text

    asyncio.run(run())


# Task 4: expired proposals. Unsaved planning drafts have no time limit: they live with the session.

@pytest.mark.parametrize('name', MEMORY + ['memory-create'])
def test_expired_memory_pending_cannot_be_confirmed(name):
    async def run():
        case = await ready(name)
        for key, item in list(case.sessions._items.items()):
            case.sessions._items[key] = (0.0, *item[1:])
        await say(case, Liar('confirm'), 'Đồng ý')
        await say(case, Liar('confirm'), 'Hừm')
        assert case.writes() == 0

    asyncio.run(run())


@pytest.mark.parametrize('name', ['saved-plan-update', 'saved-plan-cancel'])
def test_expired_saved_plan_change_cannot_be_confirmed(name):
    async def run():
        case = await ready(name)
        case.calendar.ttl = -1
        await say(case, Liar('confirm'), 'Đồng ý')
        assert case.writes() == 0

    asyncio.run(run())


def test_planning_draft_of_an_ended_session_cannot_be_confirmed():
    async def run():
        case = await ready('planning-create')
        case.planning.engine.session.valid = False
        try:
            await say(case, Liar('confirm'), 'Đồng ý')
        except PermissionError:
            pass
        assert case.writes() == 0

    asyncio.run(run())


# Task 5: /local/chat through the real application.

SOURCE = 'Xóa trí nhớ đồ uống'


class ChatModel(Liar):
    def __init__(self):
        super().__init__('clarify')
        self.failure = None

    async def stream(self, request, context, *, response_schema=None, enable_thinking=None):
        properties = (response_schema or {}).get('properties', {})
        if response_schema is None:
            yield ProviderDelta('Vâng.')
        elif 'scope' in properties:
            operations = [{'id': 'op1', 'intent': 'xóa trí nhớ', 'feature': 'PA-04', 'action': 'delete',
                           'source_text': SOURCE, 'entities': {'target_query': 'đồ uống'}}]
            yield ProviderDelta(json.dumps(
                {'scope': 'pa', 'operations': operations} if request.transcript == SOURCE
                else {'scope': 'out_of_scope'}, ensure_ascii=False))
        elif 'speech_act' in properties or 'kind' in properties:
            if self.failure is not None:
                raise self.failure
            async for event in super().stream(request, context, response_schema=response_schema):
                yield event
            return
        else:
            yield ProviderDelta('{"decision":"use"}')
        yield ProviderDone(True, 'completed')


def chat(monkeypatch, script):
    from app.main import create_app
    from tests.test_pa_memory_workflow import engine

    monkeypatch.setenv('AI_RUNTIME', 'local')
    monkeypatch.setenv('LOCAL_LLM_CHAT_TOKEN', 'P' * 43)
    app = create_app()
    model = ChatModel()
    app.state.local_llm = model
    app.state.pa_workflows, memory = engine(monkeypatch)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test',
                                     headers={'Authorization': 'Bearer ' + 'P' * 43}) as client:
            async def post(text, decision='clarify', user='u', session='s'):
                model.decision = decision
                reply = await client.post('/local/chat', json={
                    'user_id': user, 'session_id': session, 'personalize': True, 'content': text})
                assert reply.status_code == 200, reply.text
                body = reply.json()
                assert body['personalization']['executed'] is False
                assert all(call[0] == 'memory.query' for call in memory.calls), memory.calls
                return body

            async def pending(user='u', session='s'):
                return await app.state.local_chat_sessions.pending(user, session)

            await script(post, pending, model, app)

    asyncio.run(run())


async def opened(post, pending):
    await post(SOURCE)
    state = await pending()
    assert state is not None and state.confirmation == 'UNCONFIRMED' and state.status != 'CANCELLED'
    return state


@pytest.mark.parametrize('text,decision', [
    ('Hừm', 'confirm'), ('Hừm', 'cancel'), ('Hừm', 'new'), ('Không phải', 'confirm'), ('Đừng hủy', 'cancel'),
    ('Đừng hủy', 'confirm'), ('dung roi', 'confirm'), ('Thời', 'cancel'),
])
def test_chat_ambiguous_or_forced_label_changes_no_decision(monkeypatch, text, decision):
    async def script(post, pending, model, app):
        before = await opened(post, pending)
        body = await post(text, decision)
        after = await pending()
        assert after.confirmation == 'UNCONFIRMED' and after.status != 'CANCELLED'
        assert after.workflow_id == before.workflow_id
        assert body['personalization'].get('memory_action') != 'DECLINED'

    chat(monkeypatch, script)


def test_chat_acceptance_and_refusal(monkeypatch):
    async def script(post, pending, model, app):
        await opened(post, pending)
        accepted = await post('Đồng ý')
        assert accepted['personalization']['executed'] is False
        refused = await post('Không đồng ý')
        assert refused['personalization']['memory_action'] == 'DECLINED'
        await post('Đồng ý', 'confirm')
        state = await pending()
        assert state is None or state.confirmation != 'CONFIRMED'

    chat(monkeypatch, script)


def test_chat_refusal_and_late_yes(monkeypatch):
    async def script(post, pending, model, app):
        await opened(post, pending)
        assert (await post('Thôi hủy'))['personalization']['memory_action'] == 'DECLINED'
        await post('Đồng ý', 'confirm')
        state = await pending()
        assert state is None or state.confirmation != 'CONFIRMED'

    chat(monkeypatch, script)


def test_chat_other_owner_cannot_touch_the_pending(monkeypatch):
    async def script(post, pending, model, app):
        before = view(await opened(post, pending))
        for owner in ({'user': 'other'}, {'session': 'other'}):
            for text, decision in (('Đồng ý', 'confirm'), ('Thôi hủy', 'cancel')):
                await post(text, decision, **owner)
                assert await pending(**owner) is None
        assert view(await pending()) == before

    chat(monkeypatch, script)


def test_chat_missing_or_expired_pending_grants_nothing(monkeypatch):
    async def script(post, pending, model, app):
        await post('Đồng ý', 'confirm')
        assert await pending() is None
        await opened(post, pending)
        sessions = app.state.local_chat_sessions
        for key, item in list(sessions._items.items()):
            sessions._items[key] = (0.0, *item[1:])
        await post('Đồng ý', 'confirm')
        assert await pending() is None

    chat(monkeypatch, script)


@pytest.mark.parametrize('failure', [LLMError(LLMErrorCode.TIMEOUT), LocalLLMError('http_error')],
                         ids=['timeout', 'adapter'])
def test_chat_model_error_keeps_pending_and_session_works(monkeypatch, failure):
    async def script(post, pending, model, app):
        before = view(await opened(post, pending))
        model.failure = failure
        await post('Hừm')
        assert view(await pending()) == before
        model.failure = None
        assert (await post('Thôi hủy'))['personalization']['memory_action'] == 'DECLINED'

    chat(monkeypatch, script)
