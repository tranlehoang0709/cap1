import json
import pytest
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis
from app.personal_assistant.understanding import UnderstandingError


@pytest.mark.parametrize('name,text,args', [
    ('event_update_proposal', 'Đổi tên lịch Đọc sách D4 thành Đọc sách D4 mới.',
     {'reference_text': 'Đọc sách D4', 'changes': {'title': 'Đọc sách D4 mới'}}),
    ('event_delete_proposal', 'Xóa lịch Đọc sách D4.', {'reference_text': 'Đọc sách D4'}),
])
def test_literal_name_in_reference_field_is_grounded_as_a_selector(name, text, args):
    request = LLMRequest(ConversationKey('12','fixture','7'), 'turn', text, 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', name, json.dumps(args)), request,
                                   {'event.update','event.delete'}, proposals=True, controls=True)
    operation = analysis.operations[0]
    proposal = operation.calendar_update if 'update' in name else operation.calendar_delete
    assert proposal.target_selector.title == 'Đọc sách D4'


def test_missing_selector_does_not_turn_a_pronoun_into_a_literal_name():
    request = LLMRequest(ConversationKey('12','fixture','7'), 'turn',
                        'Xóa lịch đó.', 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', 'event_delete_proposal',
        json.dumps({'reference_text':'lịch đó'})), request, {'event.delete'}, proposals=True, controls=True)
    proposal = analysis.operations[0].calendar_delete
    assert proposal.reference == 'lịch đó'
    assert proposal.target_selector.title is None


def test_ungrounded_reference_still_fails_validation():
    request = LLMRequest(ConversationKey('12','fixture','7'), 'turn',
                        'Xóa lịch Đọc sách D4.', 'System', (), LLMSettings())
    with pytest.raises((ValueError, UnderstandingError)):
        native_tool_analysis(NativeToolCall('call','event_delete_proposal',json.dumps({
            'reference_text':'Bơi lội D4'})), request, {'event.delete'}, proposals=True, controls=True)


@pytest.mark.parametrize('text,scope', [
    ('Xóa toàn bộ chuỗi lịch Thể dục D4.', 'series'),
    ('Xóa một buổi Thể dục D4 ngày 04/02/2027.', 'single'),
])
def test_occurrence_scope_reuses_verified_original_user_words(text, scope):
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', 'event_delete_proposal', json.dumps({
        'target_selector': {'title': 'Thể dục D4'}, 'occurrence_scope': scope})),
        request, {'event.delete'}, proposals=True, controls=True)
    proposal = analysis.operations[0].calendar_delete
    assert proposal.occurrence_scope == scope
    assert proposal.occurrence_scope_evidence in text


def test_update_scope_reuses_verified_user_evidence_when_model_omits_field():
    text = 'Đổi tên toàn bộ chuỗi lịch Học đàn D4 thành Học nhạc D4.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', 'event_update_proposal', json.dumps({
        'target_selector': {'title': 'Học đàn D4'}, 'changes': {'title': 'Học nhạc D4'}})),
        request, {'event.update'}, proposals=True, controls=True)
    assert analysis.operations[0].calendar_update.changes.scope_text == text


def test_grounded_full_scope_clause_reaches_existing_series_workflow():
    import asyncio
    from tests.test_recurring_update import fixture
    async def run():
        flow, context, audio, backend = fixture()
        text = 'Đổi tên toàn bộ chuỗi lịch Toán thành Văn.'
        request = LLMRequest(ConversationKey('7', 'series', '9'), 'turn', text, 'System', (), LLMSettings())
        analysis = native_tool_analysis(NativeToolCall('call', 'event_update_proposal', json.dumps({
            'target_selector': {'title': 'Toán'}, 'changes': {'title': 'Văn'}})),
            request, {'event.update'}, proposals=True, controls=True)
        reply = await flow.start_recovered_saved(analysis.operations[0], context, backend, audio)
        assert backend.prepared and backend.prepared[-1]['edit_scope'] == 'series', reply
        assert not any(tool == 'event.update' for tool, _ in backend.calls)
    asyncio.run(run())


@pytest.mark.parametrize('text,expected', [
    ('Xóa một buổi Thể dục D4 ngày 04/02/2027.', 'single'),
    ('Xóa toàn bộ chuỗi lịch Thể dục D4.', 'series'),
    ('Xóa lịch Thể dục D4.', None),
])
def test_missing_native_scope_uses_existing_unique_user_scope_only(text, expected):
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    operation = native_tool_analysis(NativeToolCall('call', 'event_delete_proposal', json.dumps({
        'target_selector': {'title': 'Thể dục D4'}})), request, {'event.delete'}, proposals=True, controls=True).operations[0]
    assert operation.calendar_delete.occurrence_scope == expected


def test_non_temporal_title_fragment_in_date_slot_reuses_verified_delete_parser():
    text = 'Xóa lịch Thử nháp D4.'
    request = LLMRequest(ConversationKey('12','fixture','7'),'turn',text,'System',(),LLMSettings())
    operation = native_tool_analysis(NativeToolCall('call','event_delete_proposal',json.dumps({
        'target_selector': {'title':'Thử nháp', 'date_text':'D4'}})),request,{'event.delete'},proposals=True,controls=True).operations[0]
    assert operation.calendar_delete.target_selector.title == 'Thử nháp D4'
    assert operation.calendar_delete.target_selector.date_text is None
