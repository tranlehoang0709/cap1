"""A spoken save request reaches consent, and an unverified Memory draft never locks the user out."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.core.llm_config import LLMSettings
from app.models.backend import DevicePersonalMemoryResult
from app.models.llm import LLMRequest, NativeToolCall
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.tool_boundary import ToolExecutionBoundary
from app.personal_assistant.tool_registry import native_tool_definitions
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.services.audio_context import AudioContext
from app.services.live_local import handle_local_voice_transcript, handle_native_tool_calls
from app.services.local_chat import LocalChatSessions
from tests.test_native_pending_31l10a14 import fixture

MISHEARD = 'Hãy nhớ trình của tao là Hồn'


async def board():
    """An authenticated device with nothing saved and nothing pending."""
    flow, session, ctx, adapter = await fixture()
    flow.stop_draft(ctx, flow.stop_snapshot(ctx, 'calendar'))
    writes = []

    async def personal_memory(request_context, *, write=None, habit_metadata=None):
        if write is not None:
            writes.append(write)
        return DevicePersonalMemoryResult(saved=False, name=None, residence=None, items=[])

    session.personal_memory = personal_memory
    session._proof = SimpleNamespace(deviceUid='device', credential=SecretStr('x' * 43))
    sessions = LocalChatSessions(max_sessions=8, max_turns=20, max_history_chars=16000, ttl_seconds=300)
    manager = DialogueManager(SimpleNamespace(), WorkflowOrchestrator())

    async def pending():
        return await sessions.pending(session.key.user_id, session.key.session_id,
                                      device_id=session.key.device_id)

    async def say(sentence):
        audio = AudioContext(deadline=None)
        reply = await handle_local_voice_transcript(
            session, sentence, audio, adapter, flow, 'ws', manager, sessions,
            native_mode=True, native_required=True)
        return reply, audio

    async def gemma_saves(sentence, content, category='preference', **judged):
        request = LLMRequest(session.key, 'memory-unclear', sentence, 'System', (), LLMSettings(),
                             tools=native_tool_definitions({'memory.create'}, proposals=True, controls=True),
                             tool_choice='required')
        call = NativeToolCall('c', 'memory_create_proposal',
                              json.dumps({'category': category, 'content': content, **judged}))
        results = await handle_native_tool_calls(
            request, (call,), AudioContext(deadline=None), session=session, schedule=adapter,
            calendar_workflow=flow, voice_session_id='ws', allowed_tools={'memory.create'}, proposals=True,
            controls=True, memory_dialogue=manager, memory_sessions=sessions)
        return results[0]['reply']

    return SimpleNamespace(say=say, pending=pending, gemma_saves=gemma_saves, writes=writes, adapter=adapter, key=session.key, session=session,
                           flow=flow, manager=manager, sessions=sessions)


@pytest.mark.parametrize('sentence', ['Hãy nhớ, tên của tôi là Hoàng', 'Hãy nhớ tên của tôi là Hoàng'])
@pytest.mark.parametrize('after_unverified', [False, True])
def test_a_spoken_name_is_offered_for_consent(sentence, after_unverified):
    async def run():
        device = await board()
        if after_unverified:
            await device.gemma_saves(MISHEARD, 'Tên của người dùng là Hồn')
            assert (await device.pending()).uncertain
        reply, _ = await device.say(sentence)
        assert reply and 'đồng ý' in reply and 'Hoàng' in reply, reply
        draft = await device.pending()
        assert draft.voice_memory_facts == {'profile.name': 'Hoàng'} and not draft.uncertain
        assert not device.writes
    asyncio.run(run())


def test_reply_reads_back_what_was_heard_and_names_the_way_out():
    async def run():
        device = await board()
        reply = await device.gemma_saves(MISHEARD, 'Tên của người dùng là Hồn')
        assert MISHEARD in reply and 'Hủy đi' in reply
        assert 'chưa có thông tin nào được lưu' in reply.lower()
    asyncio.run(run())


@pytest.mark.parametrize('sentence', ['Hello, nghe không?', 'Tên của tôi là Hoàng', 'Hoàng'])
def test_any_new_sentence_replaces_the_unverified_draft(sentence):
    async def run():
        device = await board()
        await device.gemma_saves(MISHEARD, 'Tên của người dùng là Hồn')
        reply, audio = await device.say(sentence)
        assert await device.pending() is None
        assert getattr(audio, 'native_pending_snapshot', None) is None
        assert reply is None  # admitted to the ordinary native selection
    asyncio.run(run())


def test_consent_words_never_save_an_unverified_draft():
    async def run():
        device = await board()
        await device.gemma_saves(MISHEARD, 'Tên của người dùng là Hồn')
        await device.say('Đồng ý')
        assert (await device.pending()).uncertain and not device.writes
    asyncio.run(run())


def test_a_new_name_replaces_the_one_waiting_for_consent():
    async def run():
        device = await board()
        await device.say('Hãy nhớ tên của tôi là Hồn')
        first = await device.pending()
        reply, _ = await device.say('Hãy nhớ tên của tôi là Hoàng')
        second = await device.pending()
        assert 'Hoàng' in reply and second.voice_memory_facts == {'profile.name': 'Hoàng'}
        assert second.correlation_id != first.correlation_id and not device.writes
    asyncio.run(run())


def test_other_talk_keeps_a_verified_draft_waiting():
    async def run():
        device = await board()
        await device.say('Hãy nhớ tên của tôi là Hoàng')
        first = await device.pending()
        await device.say('Hello, nghe không?')
        assert (await device.pending()).correlation_id == first.correlation_id and not device.writes
    asyncio.run(run())


def test_a_secret_is_not_read_back():
    async def run():
        device = await board()
        reply = await device.gemma_saves('Hãy nhớ mật khẩu ngân hàng của tôi là 938271', 'Mật khẩu là 111111')
        assert '938271' not in reply
    asyncio.run(run())


def gemma_says(device, sentence, about, fact, value, content='Người dùng thích điều đó.'):
    return device.gemma_saves(sentence, content, 'addressing' if fact == 'name' else 'preference',
                              about=about, fact=fact, value=value)


@pytest.mark.parametrize('sentence,fact,value,key', [
    ('Hãy nhớ, tao thích uống cà phê', 'preference', 'uống cà phê', 'preference'),
    ('Hãy nhớ, em thích uống cà phê', 'preference', 'uống cà phê', 'preference'),
    ('Nhớ giúp con là con thích ăn phở', 'preference', 'ăn phở', 'preference'),
    ('Nhớ là thích uống trà sen', 'preference', 'uống trà sen', 'preference'),
    ('Hãy nhớ, tui tên là Hoàng', 'name', 'Hoàng', 'profile.name'),
])
def test_the_model_decides_the_speaker_and_the_user_still_consents(sentence, fact, value, key):
    async def run():
        device = await board()
        reply = await gemma_says(device, sentence, 'self', fact, value)
        assert 'đồng ý' in reply and value in reply, reply
        draft = await device.pending()
        assert [(k.split('.item.')[0], v) for k, v in draft.voice_memory_facts.items()] == [(key, value)]
        assert not draft.uncertain and not device.writes
    asyncio.run(run())


def test_a_fact_about_somebody_else_is_not_offered():
    async def run():
        device = await board()
        reply = await gemma_says(device, 'Hãy nhớ, mẹ tao thích uống trà', 'other', 'preference', 'uống trà')
        assert 'chính bạn' in reply and await device.pending() is None and not device.writes
    asyncio.run(run())


@pytest.mark.parametrize('sentence,value', [
    ('Hãy nhớ, tao thích uống cà phê', 'uống trà đá'),       # not what was said
    ('Đừng nhớ là tao thích cà phê', 'cà phê'),              # refusal
    ('Tao thích uống cà phê', 'uống cà phê'),                # no request to remember
    ('Hãy nhớ, tao thích uống cà phê', 'Hãy nhớ, tao'),      # the request itself
])
def test_an_unsupported_value_never_becomes_a_consent_question(sentence, value):
    async def run():
        device = await board()
        reply = await gemma_says(device, sentence, 'self', 'preference', value)
        draft = await device.pending()
        assert not (draft and draft.voice_memory_facts) and not device.writes, reply
    asyncio.run(run())


def test_a_secret_value_is_refused():
    async def run():
        device = await board()
        reply = await gemma_says(device, 'Hãy nhớ mật khẩu của tao là 938271', 'self', 'preference', '938271')
        draft = await device.pending()
        assert not (draft and draft.voice_memory_facts) and not device.writes and '938271' not in reply
    asyncio.run(run())


def test_the_tool_asks_the_model_who_the_fact_is_about():
    tools = native_tool_definitions({'memory.create'}, proposals=True, controls=True)
    schema = next(t['function']['parameters'] for t in tools
                  if t['function']['name'] == 'memory_create_proposal')
    assert schema['properties']['about']['enum'] == ['self', 'other']
    assert {'fact', 'value'} <= set(schema['properties']) and schema['required'] == ['content']


def test_a_new_command_replaces_the_memory_draft_waiting_for_consent():
    async def run():
        device = await board()
        await device.say('Hãy nhớ tên của tôi là Hoàng')
        assert await device.pending() is not None
        reply, _ = await device.say(
            'Tạo giúp mình lịch đi khám ngày 22 tháng 1 năm 2027 từ 9 giờ sáng đến 10 giờ sáng.')
        assert await device.pending() is None and not device.writes
        assert reply and 'đi khám' in reply and 'Tạo giúp' not in reply, reply
    asyncio.run(run())


def test_a_spoken_reminder_is_offered_without_the_model():
    async def run():
        device = await board()
        sent = []

        async def reminder_exchange(action, arguments, *_):
            sent.append((action, arguments['message']))
            return {'pending_id': 'standalone-1'}

        device.adapter.reminder_exchange = reminder_exchange
        device.adapter.supports = lambda tool: True
        reply, _ = await device.say('Chán quá, mà nhắc mình uống nước lúc 8 giờ tối mai nhé.')
        assert sent == [('standalone-prepare', 'uống nước')], (sent, reply)
        assert 'uống nước' in reply
    asyncio.run(run())


def test_free_talk_with_a_business_word_goes_to_the_model():
    async def run():
        device = await board()
        reply, audio = await device.say('Sao mình hay quên lịch thế nhỉ?')
        assert reply is None and audio.general_chat_admission
    asyncio.run(run())


def test_a_removal_that_found_nothing_does_not_lock_the_next_sentence():
    async def run():
        device = await board()
        sentence = 'Quên chuyện mình dị ứng tôm đi.'
        request = LLMRequest(device.key, 'memory-missing', sentence, 'System', (), LLMSettings(),
                             tools=native_tool_definitions({'memory.delete'}, proposals=True, controls=True),
                             tool_choice='required')
        call = NativeToolCall('c', 'memory_delete_proposal', json.dumps({'target_query': 'dị ứng tôm'}))
        await handle_native_tool_calls(
            request, (call,), AudioContext(deadline=None), session=device.session, schedule=device.adapter,
            calendar_workflow=device.flow, voice_session_id='ws', allowed_tools={'memory.delete'}, proposals=True,
            controls=True, memory_dialogue=device.manager, memory_sessions=device.sessions)
        assert (await device.pending()).questions == ['Chưa tìm thấy thông tin phù hợp đã ghi nhớ.']
        await device.say('Đồng ý')
        assert await device.pending() is None and not device.writes
    asyncio.run(run())


def test_renaming_myself_is_asked_for_consent():
    async def run():
        device = await board()
        reply, _ = await device.say('Đổi tên mình thành Hoàng.')
        assert reply and 'đồng ý' in reply.lower() and 'Hoàng' in reply, reply
        assert (await device.pending()).voice_memory_facts == {'profile.name': 'Hoàng'} and not device.writes
    asyncio.run(run())


@pytest.mark.parametrize('sentence', ['Hãy nhớ tên mình là Thắng.', 'Nhắc mình 15 phút nữa tắt bếp.'])
def test_a_task_still_missing_its_deadline_gives_way_to_another_command(sentence):
    async def run():
        from app.personal_assistant.tool_boundary import TrustedToolContext
        b = await board()
        key = b.flow._key(TrustedToolContext(b.key.user_id, b.key.session_id, 'ws', device_id=b.key.device_id))
        b.flow._task_drafts[key] = {'created': b.flow._now(), 'title': 'mua sữa', 'deadline': None, 'parent': None,
                                    'child': False, 'content': None, 'priority': None,
                                    'source_text': 'Tạo công việc mua sữa.', 'source_operation': None}
        await b.say(sentence)
        assert key not in b.flow._task_drafts

    asyncio.run(run())


@pytest.mark.parametrize('model_target', ['tên của người dùng', 'tên', 'họ tên người dùng'])
def test_forgetting_my_name_finds_the_saved_name(model_target):
    async def run():
        b = await board()

        async def personal_memory(request_context, *, write=None, habit_metadata=None):
            return DevicePersonalMemoryResult(saved=False, name='thắng', residence=None, items=[
                {'key': 'profile.name', 'value': 'thắng', 'id': '11', 'updated_at': '2026-12-14T00:00:00+07:00'}])

        b.session.personal_memory = personal_memory
        # Built as the running server builds it, so the lookup reads the saved records.
        manager = DialogueManager(SimpleNamespace(), WorkflowOrchestrator(
            boundary=ToolExecutionBoundary(BackendScheduleAdapter('https://fixture.invalid', 'fixture'))))
        request = LLMRequest(b.key, 'memory-forget', 'Quên tên mình đi.', 'System', (), LLMSettings(),
                             tools=native_tool_definitions({'memory.delete'}, proposals=True, controls=True),
                             tool_choice='required')
        call = NativeToolCall('c', 'memory_delete_proposal',
                              json.dumps({'category': 'personal_information', 'target_query': model_target}))
        results = await handle_native_tool_calls(
            request, (call,), AudioContext(deadline=None), session=b.session, schedule=b.adapter,
            calendar_workflow=b.flow, voice_session_id='ws', allowed_tools={'memory.delete'}, proposals=True,
            controls=True, memory_dialogue=manager, memory_sessions=b.sessions)
        assert 'Bạn có đồng ý xóa ghi nhớ “thắng' in results[0]['reply'] and '(xóa)' not in results[0]['reply'], results[0]

    asyncio.run(run())
