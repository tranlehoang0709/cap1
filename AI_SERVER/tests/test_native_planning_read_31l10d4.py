import json
import pytest
from app.personal_assistant.understanding import UnderstandingError
from app.models.llm import ConversationKey, LLMRequest, NativeToolCall
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis


def test_planning_range_reuses_calendar_independent_temporal_boundaries():
    text = 'Xem các buổi kế hoạch từ ngày 24/01/2027 đến ngày 26/01/2027.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', 'planning_query', json.dumps({
        'period_text': 'từ ngày 24/01/2027 đến ngày 26/01/2027', 'attribute': 'sessions'})),
        request, {'plan.query'}, controls=True)
    entity = analysis.operations[0].entities
    assert (entity.start.date, entity.end.date) == ('2027-01-24', '2027-01-26')


def test_planning_update_normalizes_calendar_style_changes_without_new_authority():
    text = 'Đổi tên kế hoạch FixturePlanningD4 thành FixturePlanningD4 mới.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    analysis = native_tool_analysis(NativeToolCall('call', 'plan_update_proposal', json.dumps({
        'target_query': 'FixturePlanningD4', 'changes': {'title': 'FixturePlanningD4 mới'}})),
        request, {'plan.update'}, proposals=True, controls=True)
    entity = analysis.operations[0].entities
    assert entity.title == 'FixturePlanningD4 mới'
    assert entity.target_query == 'FixturePlanningD4'


@pytest.mark.parametrize('changes,flat', [
    ({'target_query': 'Other plan'}, {}),
    ({'owner_id': '9'}, {}),
    ({'title': 'Invented title'}, {}),
    ({'title': 'FixturePlanningD4 mới'}, {'title': 'Different title'}),
])
def test_planning_changes_wrapper_cannot_change_target_or_bypass_grounding(changes, flat):
    text = 'Đổi tên kế hoạch FixturePlanningD4 thành FixturePlanningD4 mới.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    with pytest.raises((ValueError, UnderstandingError)):
        native_tool_analysis(NativeToolCall('call', 'plan_update_proposal', json.dumps({
            'target_query': 'FixturePlanningD4', 'changes': changes, **flat})),
            request, {'plan.update'}, proposals=True, controls=True)


@pytest.mark.parametrize('end_text,valid', [('28/01/2027 16:30', True), ('29/01/2027 16:30', False)])
def test_numbered_planning_session_uses_shared_calendar_time_evidence(end_text, valid):
    text = 'Dời buổi thứ 2 của kế hoạch FixturePlanningD4 vào ngày 28/01/2027 từ 16:00 đến 16:30.'
    request = LLMRequest(ConversationKey('12', 'fixture', '7'), 'turn', text, 'System', (), LLMSettings())
    call = NativeToolCall('call', 'plan_update_proposal', json.dumps({
        'scope_text': 'buổi thứ 2 của kế hoạch FixturePlanningD4', 'session_number': 2,
        'target_query': 'FixturePlanningD4',
        'changes': {'start_text': '28/01/2027 16:00', 'end_text': end_text}}))
    if not valid:
        with pytest.raises((ValueError, UnderstandingError)):
            native_tool_analysis(call, request, {'plan.update'}, proposals=True, controls=True)
    else:
        operation = native_tool_analysis(call, request, {'plan.update'}, proposals=True, controls=True).operations[0]
        assert (operation.entities.start.date, operation.entities.start.time, operation.entities.end.time) == ('2027-01-28', '16:00', '16:30')
