import json
from dataclasses import replace
import pytest

from app.core.llm_config import LLMSettings
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.personal_assistant.tool_registry import native_tool_analysis, native_tool_definitions


ALLOWED = {'memory.create', 'memory.query', 'memory.update', 'memory.delete'}


def request(text):
    return LLMRequest(ConversationKey('9', 'memory-fixture', '6'), 'turn', text,
                      'System', (), LLMSettings())


def test_memory_catalog_proposals_require_grounded_subject_or_value():
    tools = {tool['function']['name']: tool['function'] for tool in
             native_tool_definitions(ALLOWED, proposals=True, controls=True)}
    assert tools['memory_create_proposal']['parameters']['required'] == ['content']
    assert tools['memory_update_proposal']['parameters']['required'] == ['target_query', 'content']
    assert 'target_query' in tools['memory_delete_proposal']['parameters']['required']
    assert tools['memory_create_proposal']['parameters']['properties']['category']['enum'] == [
        'personal_information', 'addressing', 'preference', 'habit']
    assert 'memory_create_proposal' not in {tool['function']['name'] for tool in
        native_tool_definitions(ALLOWED, proposals=False, controls=True)}


def test_memory_create_proposal_maps_to_grounded_pa04_create():
    transcript = 'Hãy nhớ tôi thích uống trà xanh.'
    req = request(transcript)
    req = replace(req, tools=native_tool_definitions(ALLOWED, proposals=True, controls=True),
                  tool_choice='required')
    operation = native_tool_analysis(NativeToolCall('call', 'memory_create_proposal',
        json.dumps({'content': 'tôi thích uống trà xanh', 'category': 'preference'})),
        req, ALLOWED, proposals=True, controls=True).operations[0]
    assert (operation.feature, operation.action, operation.entities.content) == (
        'PA-04', 'create', 'tôi thích uống trà xanh')


def test_memory_update_delete_proposals_preserve_action_and_ground_target():
    cases = [
        ('Cập nhật thông tin nơi sống từ Huế thành Đà Nẵng.', 'memory_update_proposal',
         {'target_query': 'thông tin nơi sống', 'content': 'Đà Nẵng'}, 'update'),
        ('Xóa sở thích trà cà phê của tôi.', 'memory_delete_proposal',
         {'target_query': 'sở thích trà cà phê'}, 'delete'),
    ]
    for transcript, name, args, action in cases:
        req = request(transcript)
        req = replace(req, tools=native_tool_definitions(ALLOWED, proposals=True, controls=True),
                      tool_choice='required')
        operation = native_tool_analysis(NativeToolCall('call', name, json.dumps(args, ensure_ascii=False)),
            req, ALLOWED, proposals=True, controls=True).operations[0]
        assert operation.feature == 'PA-04'
        assert operation.action == action
        assert operation.entities.target_query == args['target_query']
        if action == 'update':
            assert operation.entities.content == args['content']


def test_memory_mutation_rejects_unregistered_category():
    transcript = 'Hãy nhớ tôi thích uống trà xanh.'
    req = request(transcript)
    req = replace(req, tools=native_tool_definitions(ALLOWED, proposals=True, controls=True),
                  tool_choice='required')
    with pytest.raises(ValueError):
        native_tool_analysis(NativeToolCall('call', 'memory_create_proposal',
            json.dumps({'content': 'tôi thích uống trà xanh', 'category': 'made_up'})),
            req, ALLOWED, proposals=True, controls=True)


def test_memory_update_tool_explains_preference_is_delete_and_add_only():
    tools = {tool['function']['name']: tool['function'] for tool in
             native_tool_definitions(ALLOWED, proposals=True, controls=True)}
    description = tools['memory_update_proposal']['description'].casefold()
    assert 'preference' in description or 'sở thích' in description
    assert 'delete' in description or 'xóa' in description
    assert 'habit' in description or 'thói quen' in description


def test_memory_delete_tool_maps_no_longer_liked_preference_to_confirmed_delete():
    tools = {tool['function']['name']: tool['function'] for tool in
             native_tool_definitions(ALLOWED, proposals=True, controls=True)}
    description = tools['memory_delete_proposal']['description'].casefold()
    assert 'preference' in description or 'sở thích' in description
    assert 'no longer likes' in description or 'không còn thích' in description
    assert 'confirmation' in description or 'xác nhận' in description
