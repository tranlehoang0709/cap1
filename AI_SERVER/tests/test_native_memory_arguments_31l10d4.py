import json
import pytest
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.understanding import UnderstandingError
from app.personal_assistant.tool_registry import native_tool_analysis, native_tool_definitions


def request(text):
    return LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())


def test_memory_target_alias_uses_only_quoted_user_evidence():
    analysis = native_tool_analysis(NativeToolCall('call', 'memory_delete_proposal', json.dumps({
        'query': 'sở thích chơi cầu lông', 'category': 'preference'})),
        request('Xóa sở thích chơi cầu lông của tôi.'), {'memory.delete'}, proposals=True, controls=True)
    assert analysis.operations[0].entities.target_query == 'sở thích chơi cầu lông'


def test_memory_target_alias_does_not_invent_an_object():
    with pytest.raises((ValueError, UnderstandingError)):
        native_tool_analysis(NativeToolCall('call', 'memory_delete_proposal', json.dumps({
            'query': 'sở thích bơi lội', 'category': 'preference'})),
            request('Xóa sở thích chơi cầu lông.'), {'memory.delete'}, proposals=True, controls=True)


def test_preference_update_is_not_a_published_capability():
    tool = native_tool_definitions({'memory.update'}, proposals=True)[0]['function']
    assert 'preference' not in tool['parameters']['properties']['category']['enum']


def test_memory_query_normalizes_known_attribute_label_using_user_scope():
    operation = native_tool_analysis(NativeToolCall('call', 'memory_query', json.dumps({
        'query': 'địa chỉ hiện tại', 'target_query': 'address'})),
        request('Hiện tại tôi đang sống ở đâu?'), {'memory.query'}, controls=True).operations[0]
    assert operation.entities.category == 'personal_information'
    assert operation.entities.target_query == 'Hiện tại tôi đang sống ở đâu?'


def test_memory_update_uses_quoted_query_when_target_is_paraphrased():
    operation = native_tool_analysis(NativeToolCall('call', 'memory_update_proposal', json.dumps({
        'category': 'personal_information', 'content': 'Huế', 'query': 'nơi sống',
        'target_query': 'địa chỉ hiện tại'})),
        request('Tôi đã chuyển đến sống ở Huế, hãy cập nhật nơi sống của tôi.'),
        {'memory.update'}, proposals=True, controls=True).operations[0]
    assert operation.entities.target_query == 'nơi sống'


def test_full_first_person_memory_value_reuses_speaker_normalization():
    from app.services.voice_memory import voice_memory_create_from_semantic_analysis
    operation = native_tool_analysis(NativeToolCall('call', 'memory_create_proposal', json.dumps({
        'category': 'preference', 'content': 'Tôi thích chơi cầu lông.'})),
        request('Hãy ghi nhớ tôi thích chơi cầu lông.'),
        {'memory.create'}, proposals=True, controls=True)
    result = voice_memory_create_from_semantic_analysis(operation)
    assert result and list(result[1].values()) == ['thích chơi cầu lông']


@pytest.mark.parametrize('value,valid', [
    ('thức dậy lúc 7 giờ sáng', True),
    ('thức dậy lúc 8 giờ sáng', False),
    ('đi ngủ lúc 7 giờ sáng', False),
    ('thức dậy lúc 7 giờ sáng chỉ vào chủ nhật', False),
])
def test_habit_update_reuses_existing_clock_and_change_normalization(value, valid):
    call = NativeToolCall('call', 'memory_update_proposal', json.dumps({
        'category': 'habit', 'content': value, 'query': 'giờ thức dậy', 'target_query': 'thói quen cá nhân'}))
    req = request('Hãy đổi giờ thức dậy của tôi thành 7 giờ sáng.')
    if not valid:
        with pytest.raises((ValueError, UnderstandingError)):
            native_tool_analysis(call, req, {'memory.update'}, proposals=True, controls=True)
    else:
        operation = native_tool_analysis(call, req, {'memory.update'}, proposals=True, controls=True).operations[0]
        assert operation.entities.content == 'thức dậy lúc 07:00'
