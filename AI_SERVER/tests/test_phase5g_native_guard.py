"""Phase 5G.1B: a native tool call is never the user's confirmation.

The model stand-in always emits the label under test. Only the user's own words
may authorize a write or withdraw a proposal.
"""

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.personal_assistant.tool_registry import native_pending_turn, native_tool_definitions
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript, handle_native_tool_calls
from tests import test_phase5g_confirmation_safety as domains

NEGATIVE = ['Đừng.', 'Dừng.', 'Đừng làm vậy.', 'Đừng xóa.', 'Đừng cập nhật.', 'Đừng lưu.', 'Đừng hủy.',
            'Không phải.', 'Không xóa nữa.', 'Không cần lưu.', 'Đúng nhưng đừng lưu.', 'Đồng ý, à thôi hủy.']
AMBIGUOUS = ['dung', 'dung roi', 'dung luu', 'dung xoa di', 'Để xem đã', 'Cái đó thì sao nhỉ', 'Hừm']
ACCEPTS = ['Đúng.', 'Đúng rồi.', 'Đồng ý.', 'Xác nhận.']
# Nothing here says the proposal should be withdrawn.
KEEP = ['Đừng hủy.', 'Đừng làm vậy.', 'Không phải.', 'Đừng bỏ.', 'Không hủy đâu', 'dung', 'dung roi',
        'Để xem đã', 'Hừm', 'Đúng.']
WITHDRAW = ['Tôi không đồng ý phương án này', 'Tôi từ chối phương án đó', 'Tôi muốn hủy cái này']


@pytest.fixture(autouse=True)
def _tool_patch(monkeypatch):
    monkeypatch.setattr(domains, '_PATCH', monkeypatch)


def _decide(text, kind, operation='calendar.delete'):
    snapshot = {'domain': operation.split('.')[0], 'operation': operation, 'state': 'WAITING_CONFIRMATION',
                'conflict': kind == 'confirm_conflict'}
    tools = native_tool_definitions(set(), controls=True, pending=snapshot)
    request = LLMRequest(ConversationKey('9', 'guard', '6'), 'turn', text, 'System', (), LLMSettings(),
                         tools=tools, tool_choice='required')
    call = NativeToolCall('c', 'pending_response', json.dumps({'kind': kind}))
    try:
        return native_pending_turn(call, request, snapshot).kind
    except ValueError:
        return 'blocked'


@pytest.mark.parametrize('kind', ['confirm', 'confirm_conflict'])
@pytest.mark.parametrize('text', NEGATIVE + AMBIGUOUS)
def test_model_confirm_is_blocked(text, kind):
    for operation in ('calendar.create', 'calendar.update', 'calendar.delete', 'memory.create', 'task.create'):
        assert _decide(text, kind, operation) in ('clarify', 'blocked'), operation


@pytest.mark.parametrize('kind', ['reject', 'cancel'])
@pytest.mark.parametrize('text', KEEP)
def test_model_cannot_withdraw_without_the_users_words(text, kind):
    assert _decide(text, kind) == 'clarify'


@pytest.mark.parametrize('kind', ['reject', 'cancel'])
@pytest.mark.parametrize('text', WITHDRAW + ['Không đồng ý', 'Thôi hủy', 'Đừng lưu'])
def test_clear_withdrawal_keeps_the_model_label(text, kind):
    assert _decide(text, kind) == kind


@pytest.mark.parametrize('text', ACCEPTS + ['Đồng ý lưu dù trùng lịch'])
def test_clear_acceptance_keeps_the_model_label(text):
    assert _decide(text, 'confirm', 'calendar.create') == 'confirm'
    assert _decide(text, 'confirm_conflict', 'calendar.create') == 'confirm_conflict'


@pytest.mark.parametrize('kind', ['explain', 'clarify', 'correct', 'supplement'])
def test_non_authorizing_kinds_are_unchanged(kind):
    assert _decide('Bạn đọc lại giúp tôi', kind) == kind


async def native_say(case, text, kind):
    """One robot turn in required mode; returns whether the model was consulted."""
    key = ConversationKey(case.context.user_id, case.context.session_id, case.context.device_id)
    speaker = SimpleNamespace(key=key, valid=True, delegation_token='fixture', **case.session_extra)
    audio = AudioContext(deadline=time.monotonic() + 30)
    reply = await handle_local_voice_transcript(
        speaker, text, audio, case.adapter, case.calendar, key.session_id, case.manager, case.sessions,
        case.planning, native_mode=True, native_required=True)
    offered = reply is None and getattr(audio, 'native_pending_snapshot', None)
    tools = native_tool_definitions(set(), controls=True, pending=offered or {'domain': 'calendar'})
    request = LLMRequest(key, 'turn', text, 'System', (), LLMSettings(), tools=tools, tool_choice='required')
    (result,) = await handle_native_tool_calls(
        request, (NativeToolCall('c', 'pending_response', json.dumps({'kind': kind})),), audio,
        session=speaker, schedule=case.adapter, calendar_workflow=case.calendar, voice_session_id=key.session_id,
        memory_dialogue=case.manager, memory_sessions=case.sessions, planning_flow=case.planning,
        allowed_tools=set(), controls=True)
    return bool(offered), result


@pytest.mark.parametrize('text', NEGATIVE + AMBIGUOUS)
@pytest.mark.parametrize('name', domains.CASES)
def test_forced_confirm_never_writes(name, text):
    async def run():
        case = await domains._ready(name)
        _, result = await native_say(case, text, 'confirm')
        assert case.writes() == 0, result
        assert not result['mutated'], result
        if await domains._pending(case):
            # Still the same proposal: a real yes executes it exactly once.
            await case.say('Đồng ý')
            assert case.writes() == 1
        else:
            await case.say('Đồng ý')
            assert case.writes() == 0

    asyncio.run(run())


@pytest.mark.parametrize('kind', ['reject', 'cancel'])
@pytest.mark.parametrize('text', ['Đừng hủy.', 'Đừng làm vậy.', 'Không phải.', 'dung'])
@pytest.mark.parametrize('name', domains.CASES)
def test_forced_withdrawal_keeps_the_pending(name, text, kind):
    async def run():
        case = await domains._ready(name)
        _, result = await native_say(case, text, kind)
        assert case.writes() == 0, result
        assert await domains._pending(case), result

    asyncio.run(run())


@pytest.mark.parametrize('text', ['Đừng lưu.', 'Không cần lưu.', 'Đồng ý, à thôi hủy.', 'Không xóa nữa.'])
@pytest.mark.parametrize('name', domains.CASES)
def test_clear_refusal_invalidates_the_pending(name, text):
    async def run():
        case = await domains._ready(name)
        await native_say(case, text, 'confirm')
        assert not await domains._pending(case) and case.writes() == 0
        await native_say(case, 'Đồng ý', 'confirm')
        assert case.writes() == 0

    asyncio.run(run())


@pytest.mark.parametrize('text', ACCEPTS)
@pytest.mark.parametrize('name', domains.CASES)
def test_clear_acceptance_writes_exactly_once(name, text):
    async def run():
        case = await domains._ready(name)
        await native_say(case, text, 'confirm')
        assert case.writes() == 1
        await native_say(case, text, 'confirm')
        assert case.writes() == 1

    asyncio.run(run())


@pytest.mark.parametrize('name', domains.CASES)
def test_forced_confirm_actually_reaches_the_guard(name):
    async def run():
        case = await domains._ready(name)
        offered, result = await native_say(case, 'Để xem đã', 'confirm')
        if not offered:
            pytest.fail('model not consulted: ' + str(result))

    asyncio.run(run())


@pytest.mark.parametrize('name', ['calendar-delete', 'task-create', 'reminder-update'])
def test_native_refusal_from_another_device_keeps_the_owner_pending(name):
    async def run():
        case = await domains._ready(name)
        owner = case.context
        case.context = SimpleNamespace(user_id=owner.user_id, session_id=owner.session_id, device_id='foreign')
        await native_say(case, 'Đừng lưu.', 'cancel')
        case.context = owner
        assert await domains._pending(case) and case.writes() == 0

    asyncio.run(run())
