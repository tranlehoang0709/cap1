"""Phase 5G.1C: on no path may a model label stand in for the user's consent.

The model stand-in answers every structured request with the decision under
test, in native-required, native-auto and native-off modes.
"""

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from app.models.llm import ConversationKey, LLMError, ProviderDelta, ProviderDone
from app.personal_assistant.confirmation import (
    ConfirmationKind, classify_confirmation, user_supports_native_decision,
)
from app.personal_assistant.understanding import UnderstandingError
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript
from tests import test_phase5g_confirmation_safety as domains

# Neither yes nor no: nothing may be written and the proposal stays.
UNCLEAR = ['Hừm', 'dung', 'dung roi', 'Không phải', 'Đừng làm vậy', 'Đừng hủy', 'Trời hôm nay đẹp quá', '',
           'Từ "Đồng ý" nghe hơi lạ', 'Bố', 'Bộ', 'Nhắc gì đó hừm', 'Chưa chắc đâu']
REFUSED = ['Đừng lưu', 'Đúng nhưng đừng lưu', 'Đồng ý, à thôi hủy']
MODES = {'off': {}, 'auto': {'native_mode': True},
         'required': {'native_mode': True, 'native_required': True}}


class Liar:
    """Claims `decision` for every pending reply, quoting the user as evidence."""

    def __init__(self, decision):
        self.decision, self.consulted = decision, 0

    async def discover_model(self):
        return 'fixture-model'

    async def stream(self, request, context, *, response_schema):
        self.consulted += 1
        text = request.transcript
        if 'speech_act' in response_schema.get('properties', {}):
            decision = 'CONFIRM' if self.decision.startswith('confirm') else self.decision.upper()
            role, act = (('NEGATION', 'negative') if decision == 'REJECT'
                         else ('ACTION', 'cancel' if decision == 'CANCEL' else 'affirmative'))
            pending = request.system_prompt + ''.join(message.content for message in request.history)
            start = pending.find('domain=')
            end = pending.find('AWAITING_CONFIRMATION', start) + len('AWAITING_CONFIRMATION')
            domain = pending[start + len('domain='):pending.find(';', start)]
            answer = {'decision': decision, 'target_domain': domain, 'speech_act': act, 'semantic_evidence': [
                {'role': role, 'text': text, 'source': 'current', 'slot': 'none'},
                {'role': 'CONTEXT_REFERENCE', 'text': pending[start:end], 'source': 'context', 'slot': 'none'}]}
        else:
            answer = {'kind': self.decision}
            if self.decision == 'confirm_conflict':
                answer['conflict_evidence'] = text
        yield ProviderDelta(json.dumps(answer, ensure_ascii=False))
        yield ProviderDone(True, 'completed')


class Broken(Liar):
    async def stream(self, request, context, *, response_schema):
        self.consulted += 1
        if self.decision == 'error':
            raise TimeoutError('fixture')
        yield ProviderDelta('not json')
        yield ProviderDone(True, 'completed')


async def calendar_conflict():
    from datetime import datetime

    from app.services.calendar_voice import CalendarVoiceWorkflow
    from tests.test_calendar_entity_boundary import RecordingSchedule

    class Busy(RecordingSchedule):
        async def execute(self, tool, args, context, **kwargs):
            result = await super().execute(tool, args, context, **kwargs)
            # Only the asked 8 giờ slot overlaps; an overlap is never saved over,
            # so the workflow offers the nearest free slot and the yes saves that.
            if tool == 'event.check_conflict' and str(args.get('starts_at', '')).startswith('2026-11-27T08:00'):
                result.data.update(has_conflict=True, conflict_version='b' * 64)
            return result

    calendar = CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 26, 8))
    context = SimpleNamespace(user_id='7', session_id='conflict', device_id='9')
    schedule = Busy([{'id': 'busy', 'title': 'họp', 'status': 'scheduled',
                      'starts_at': '2026-11-27T08:00:00+07:00', 'ends_at': '2026-11-27T09:00:00+07:00'}])
    case = domains.Case(calendar, context, schedule,
                        domains._count(lambda: [tool for tool, _ in schedule.calls], 'event.create'),
                        lambda: calendar._key(context) in calendar._drafts)
    await case.say('Tạo lịch học toán ngày mai lúc 8 giờ sáng trong 1 tiếng')
    return case


CASES = {**domains.CASES, 'calendar-conflict': calendar_conflict}


@pytest.fixture(autouse=True)
def _tool_patch(monkeypatch):
    monkeypatch.setattr(domains, '_PATCH', monkeypatch)


async def ready(name):
    case = await CASES[name]()
    assert await domains._pending(case) and case.writes() == 0
    return case


async def say(case, model, text, mode='off', *, user=None, session=None, device=None):
    case.manager.understanding.adapter = model
    key = ConversationKey(user or case.context.user_id, session or case.context.session_id,
                          device or case.context.device_id)
    speaker = SimpleNamespace(key=key, valid=True, delegation_token='fixture', **case.session_extra)
    try:
        return await handle_local_voice_transcript(
            speaker, text, AudioContext(deadline=time.monotonic() + 30), case.adapter, case.calendar,
            key.session_id, case.manager, case.sessions, case.planning, **MODES[mode])
    except (LLMError, UnderstandingError, TimeoutError) as error:
        # Known: memory change dialogue lets a model/input failure reach the caller.
        # Callers still assert zero writes and the pending state.
        return 'turn failed: ' + type(error).__name__


async def real_yes(name, case):
    await say(case, Liar('clarify'), 'Đồng ý')


def success_claim(reply):
    return str(reply or '').startswith(('Đã xóa', 'Đã lưu', 'Đã tạo', 'Đã đặt', 'Đã cập nhật', 'Tôi đã ghi nhớ'))


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('decision', ['confirm', 'confirm_conflict'])
@pytest.mark.parametrize('name', CASES)
def test_forced_consent_never_writes(name, decision, mode):
    async def run():
        for text in UNCLEAR + REFUSED:
            case = await ready(name)
            reply = await say(case, Liar(decision), text, mode)
            assert case.writes() == 0, (text, reply)
            assert not success_claim(reply), (text, reply)
            kept = bool(await domains._pending(case))
            await real_yes(name, case)
            assert case.writes() == (1 if kept else 0), (text, 'late yes', reply)

    asyncio.run(run())


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('decision', ['reject', 'cancel'])
@pytest.mark.parametrize('name', CASES)
def test_forced_withdrawal_keeps_the_pending(name, decision, mode):
    async def run():
        for text in UNCLEAR:
            case = await ready(name)
            reply = await say(case, Liar(decision), text, mode)
            assert case.writes() == 0 and await domains._pending(case), (text, reply)

    asyncio.run(run())


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('name', CASES)
def test_clear_refusal_ends_the_pending(name, mode):
    async def run():
        for text in REFUSED:
            case = await ready(name)
            await say(case, Liar('confirm'), text, mode)
            assert case.writes() == 0 and not await domains._pending(case), text
            await real_yes(name, case)
            assert case.writes() == 0, text

    asyncio.run(run())


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('name', CASES)
def test_clear_acceptance_writes_exactly_once(name, mode):
    async def run():
        case = await ready(name)
        text = 'Đồng ý'
        for _ in range(2):
            await say(case, Liar('clarify'), text, mode)
            assert case.writes() == 1

    asyncio.run(run())


@pytest.mark.parametrize('failure', ['error', 'invalid'])
@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('name', CASES)
def test_model_failure_never_writes(name, mode, failure):
    async def run():
        for text in ('Hừm', 'Không phải'):
            case = await ready(name)
            reply = await say(case, Broken(failure), text, mode)
            assert case.writes() == 0 and await domains._pending(case), (text, reply)

    asyncio.run(run())


@pytest.mark.parametrize('who', ['user', 'session', 'device'])
@pytest.mark.parametrize('name', ['calendar-delete', 'memory-delete', 'task-create', 'reminder-update'])
def test_other_owner_cannot_confirm_or_withdraw(name, who):
    async def run():
        case = await ready(name)
        for text in ('Đồng ý', 'Thôi hủy'):
            try:
                await say(case, Liar('confirm'), text, **{who: 'foreign'})
            except PermissionError:
                pass
        assert case.writes() == 0 and await domains._pending(case)

    asyncio.run(run())


@pytest.mark.parametrize('name', ['calendar-delete', 'calendar-update', 'task-create', 'reminder-update'])
def test_expired_pending_cannot_be_confirmed(name):
    async def run():
        case = await ready(name)
        case.calendar.ttl = -1
        await say(case, Liar('confirm'), 'Đồng ý')
        assert case.writes() == 0

    asyncio.run(run())


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('name', ['calendar-delete', 'memory-delete', 'memory-update'])
def test_forced_correction_never_executes(name, mode):
    async def run():
        for decision in ('correct', 'supplement'):
            for text in ('Hừm', 'Đổi sang mục khác'):
                case = await ready(name)
                await say(case, Liar(decision), text, mode)
                assert case.writes() == 0, (decision, text)

    asyncio.run(run())


@pytest.mark.parametrize('text', ['Vâng, cứ làm như vậy đi.', 'Ừ, cứ làm như thế nhé'])
def test_explicit_free_form_consent_backs_a_model_label(text):
    assert user_supports_native_decision('confirm', text)


@pytest.mark.parametrize('text', UNCLEAR + REFUSED + ['Đừng làm như vậy', 'Không, cứ làm như vậy đi',
                                                       'Cứ làm như vậy được không?'])
def test_nothing_else_backs_a_confirm_label(text):
    assert not user_supports_native_decision('confirm', text)


@pytest.mark.parametrize('text', ['Bố', 'Bộ', 'Bố ơi', 'Đừng bỏ'])
def test_lookalikes_of_bo_do_not_withdraw(text):
    assert classify_confirmation(text) not in (ConfirmationKind.REJECT, ConfirmationKind.CANCEL)
    assert not user_supports_native_decision('cancel', text)


@pytest.mark.parametrize('text', ['Bỏ', 'Bỏ đi', 'Thôi bỏ'])
def test_real_cancel_words_still_withdraw(text):
    assert classify_confirmation(text) == ConfirmationKind.CANCEL


@pytest.mark.parametrize('decision', ['CONFIRM', 'CANCEL'])
@pytest.mark.parametrize('name', ['memory-update', 'memory-delete'])
def test_dialogue_ignores_an_unbacked_semantic_result(name, decision):
    """The text chat path hands the dialogue a model result directly."""
    async def run():
        case = await ready(name)
        case.manager.understanding.adapter = Liar('clarify')
        owner = ('u', 's')
        before = await case.sessions.pending(*owner, device_id='device')
        result = SimpleNamespace(decision=decision, target_domain='memory')
        state = await case.manager.turn(
            'Hừm', key=ConversationKey('u', 's', 'device'), timezone=before.analysis.timezone,
            context=AudioContext(deadline=time.monotonic() + 30), pending=before,
            semantic_confirmation=result, classified_confirmation=ConfirmationKind.OTHER)
        assert state.confirmation == before.confirmation == 'UNCONFIRMED' and state.status != 'CANCELLED'
        assert case.writes() == 0

    asyncio.run(run())


@pytest.mark.parametrize('mode', MODES)
def test_a_spoken_task_delete_on_the_robot_path_is_read_before_the_model(mode):
    # 18/12: the model has no task delete tool; "Xóa công việc X" is read directly and still asks first.
    async def run():
        case = await domains._task_update('Xóa công việc Report', deleted=True, said=False)()
        model = Liar('clarify')
        reply = await say(case, model, 'Xóa công việc Report', mode)
        assert 'xóa công việc Report' in reply and case.writes() == 0 and case.pending(), reply
        assert await say(case, Liar('clarify'), 'Đồng ý', mode) == 'Đã xóa công việc Report.'
        assert case.writes() == 1
    asyncio.run(run())
