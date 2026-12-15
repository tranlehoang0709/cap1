"""While a draft awaits confirmation, dialogue choices must not report it as existing data."""
import json

import pytest

from app.models.llm import NativeToolCall
from app.personal_assistant.tool_registry import native_conversation_result

DRAFT = {'domain': 'calendar', 'state': 'WAITING_CONFIRMATION', 'fields': {'title': 'đi khám'}}


def say(text, pending, name='conversation_reply'):
    call = NativeToolCall('call', name, json.dumps({'text': text}))
    return native_conversation_result(call, enabled=True, pending=pending)['reply']


@pytest.mark.parametrize('name', ['conversation_reply', 'clarification_request', 'unsupported_request'])
def test_draft_is_not_reported_as_saved(name):
    reply = say('Bạn có lịch đi khám vào ngày 20 tháng 12 từ 8 giờ đến 9 giờ sáng.', DRAFT, name)
    assert 'chưa được thực hiện' in reply and 'đi khám' in reply and 'Bạn có lịch' not in reply


def test_conflict_draft_and_other_domain_wording_are_guarded():
    draft = {'domain': 'task', 'state': 'WAITING_CONFLICT_CONFIRMATION', 'fields': {}}
    assert say('Công việc của bạn đã có trong danh sách.', draft).startswith('Công việc chưa được thực hiện')


@pytest.mark.parametrize('pending', [None, {'domain': 'calendar', 'state': 'COLLECTING_INFO', 'fields': {}}])
def test_replies_without_an_awaiting_draft_are_unchanged(pending):
    text = 'Bạn muốn đặt lịch vào ngày nào?'
    assert say(text, pending) == text


def test_small_talk_during_a_draft_is_unchanged():
    text = 'Bây giờ là 22 giờ 14 phút.'
    assert say(text, DRAFT) == text
