"""Phase 5B item 3: unsupported native arguments fail closed instead of being trimmed."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.personal_assistant.tool_registry import (
    native_pending_turn, native_tool_analysis, native_tool_definitions,
)
from app.personal_assistant.understanding import UnderstandingError
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_native_tool_calls

REJECTED = (ValueError, UnderstandingError)
ALLOWED = {'memory.delete', 'memory.update', 'event.delete', 'event.update',
           'plan.create', 'plan.update', 'plan.cancel'}


def request(text, **extra):
    return LLMRequest(ConversationKey('9', 'fixture', '6'), 'turn', text, 'System', (),
                      LLMSettings(), **extra)


def analyse(text, name, args):
    req = request(text, tools=native_tool_definitions(ALLOWED, proposals=True, controls=True),
                  tool_choice='required')
    return native_tool_analysis(NativeToolCall('c', name, json.dumps(args, ensure_ascii=False)),
                                req, ALLOWED, proposals=True, controls=True).operations[0]


@pytest.mark.parametrize('field', ['query', 'target_query'])
@pytest.mark.parametrize('text,value', [
    ('Xóa sở thích chơi cầu lông.', 'sở thích bơi lội'),
    ('Xóa sở thích chơi cầu lông.', 'bơi lội'),
    ('Xóa sở thích chơi cầu lông.', 'sở thích chơi bóng đá'),
    ('Xóa cái đó đi.', 'sở thích chơi cầu lông'),
])
def test_memory_delete_never_broadens_a_mismatched_target(field, text, value):
    with pytest.raises(REJECTED):
        analyse(text, 'memory_delete_proposal', {field: value, 'category': 'preference'})


@pytest.mark.parametrize('value', ['sở thích chơi cầu lông', 'chơi cầu lông', 'cầu lông'])
def test_memory_delete_keeps_a_supported_target(value):
    operation = analyse('Xóa sở thích chơi cầu lông.', 'memory_delete_proposal',
                        {'target_query': value, 'category': 'preference'})
    assert operation.entities.target_query == value


def test_missing_memory_delete_target_is_rejected():
    with pytest.raises(REJECTED):
        analyse('Xóa sở thích chơi cầu lông.', 'memory_delete_proposal', {'category': 'preference'})


@pytest.mark.parametrize('name,args', [
    ('plan_delete_proposal', {'target_query': 'kế hoạch bơi lội'}),
    ('event_delete_proposal', {'target_query': 'lịch bơi lội'}),
])
def test_other_destructive_targets_are_not_trimmed(name, args):
    text = ('Hủy kế hoạch học đàn.' if name.startswith('plan') else 'Xóa lịch học đàn.')
    with pytest.raises(REJECTED):
        analyse(text, name, args)


@pytest.mark.parametrize('args', [
    {'target_query': 'Capstone', 'goal': 'học Python'},
    {'title': 'học Python', 'goal': 'học Python'},
    {'title': 'Capstone', 'goal': 'học Python'},
    {'goal': 'học Python'},
])
def test_plan_keeps_the_name_the_user_gave(args):
    operation = analyse('Lập kế hoạch tên Capstone, mục tiêu học Python',
                        'plan_create_proposal', args)
    assert operation.entities.title == 'Capstone'
    assert operation.entities.goal == 'học Python'


@pytest.mark.parametrize('args', [
    {'goal': 'học đàn', 'title': 'Dự án Alpha'},
    {'goal': 'học đàn', 'target_query': 'Dự án Alpha'},
    {'goal': 'học đàn', 'sessions_per_week': 1},
    {'goal': 'học đàn', 'duration_minutes': 300},
])
def test_plan_create_rejects_invented_facts(args):
    with pytest.raises(REJECTED):
        analyse('Lập kế hoạch học đàn 3 buổi từ ngày 28/12/2026', 'plan_create_proposal',
                {'session_count': 3, **args})


PENDING = {'domain': 'planning', 'operation': 'plan.create', 'state': 'PLANNING_DRAFT',
           'revision': 1, 'fields': {'goal': 'Python'}, 'missing': ['duration_minutes']}


def pending_patch(planning_arguments, text='Mỗi buổi 45 phút'):
    req = request(text, tools=native_tool_definitions(
        ALLOWED, proposals=True, controls=True, pending=PENDING), tool_choice='required')
    call = NativeToolCall('p', 'pending_response', json.dumps(
        {'kind': 'supplement', 'planning_arguments': planning_arguments}))
    return native_pending_turn(call, req, PENDING)


@pytest.mark.parametrize('arguments', [
    {'duration_minutes': 300}, {'duration_minutes': 4}, {'session_count': 7},
    {'duration_minutes': 45, 'session_count': 7},
])
def test_pending_plan_patch_rejects_invented_values(arguments):
    with pytest.raises(REJECTED):
        pending_patch(arguments)


def test_pending_plan_patch_accepts_the_stated_value():
    assert pending_patch({'duration_minutes': 45}).operations[0].entities.duration_minutes == 45


def test_rejected_delete_asks_for_clarification_without_touching_the_backend():
    class NoBackend:
        def __getattr__(self, name):
            raise AssertionError('Backend must not be used: ' + name)

    async def run():
        req = request('Xóa sở thích chơi cầu lông.')
        session = SimpleNamespace(key=req.key, valid=True, delegation_token='fixture')
        call = NativeToolCall('c', 'memory_delete_proposal', json.dumps(
            {'target_query': 'sở thích bơi lội', 'category': 'preference'}))
        for _ in range(2):
            (result,) = await handle_native_tool_calls(
                req, (call,), AudioContext(deadline=None), session=session, schedule=NoBackend(),
                calendar_workflow=CalendarVoiceWorkflow(), voice_session_id='fixture',
                allowed_tools=ALLOWED, proposals=True, controls=True)
            assert result['status'] == 'validation_error' and result['mutated'] is False
            assert 'nói rõ' in result['reply']

    asyncio.run(run())


@pytest.mark.parametrize('planning', [{'frequency_per_week': 5}, {'session_duration_minutes': 300}])
def test_pending_plan_patch_rejects_invented_schedule_attributes(planning):
    with pytest.raises(REJECTED):
        pending_patch({'planning': planning})


def test_memory_delete_rejects_a_category_label_that_drops_the_named_object():
    with pytest.raises(REJECTED):
        analyse('Xóa sở thích chơi cầu lông.', 'memory_delete_proposal',
                {'target_query': 'sở thích', 'category': 'preference'})


@pytest.mark.parametrize('text', ['Xóa sở thích của tôi đi.', 'Xóa sở thích.'])
def test_memory_delete_keeps_a_category_wide_request(text):
    operation = analyse(text, 'memory_delete_proposal',
                        {'target_query': 'sở thích', 'category': 'preference'})
    assert operation.entities.target_query == 'sở thích'


@pytest.mark.parametrize('extra', [{'title': 'Dự án Alpha'}, {'period_text': 'tuần sau'}])
def test_pending_plan_patch_does_not_ignore_an_invented_name_or_period(extra):
    req = request('Mỗi buổi 45 phút', tools=native_tool_definitions(
        ALLOWED, proposals=True, controls=True, pending=PENDING), tool_choice='required')
    call = NativeToolCall('p', 'pending_response', json.dumps(
        {'kind': 'supplement', 'planning_arguments': {'duration_minutes': 45}, **extra}))
    with pytest.raises(REJECTED):
        native_pending_turn(call, req, PENDING)
