import asyncio
from datetime import datetime
from types import SimpleNamespace
import unicodedata

import pytest

from app.models.llm import ConversationKey
from app.personal_assistant.delete_semantics import (
    DeleteSemanticRepresentation, DeleteSpan, build_delete_v2_proposal, recover_delete_span,
)
from app.personal_assistant.semantic_roles import SemanticRepresentation, build_delete_proposal
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from scripts.diagnose_pa01_delete import FakeSchedule
from tests.test_voice_memory_create_fsm import audio_context


KEY = ConversationKey('u', 's', 'd')


def v2(**fields):
    return DeleteSemanticRepresentation.model_validate({
        'version': 2, 'intent': 'calendar.delete', 'action': {'text': 'xóa'}, **fields})


@pytest.mark.parametrize('utterance,title,day,explicit', [
    ('Ngày mai tôi không muốn ăn sáng nữa, hãy xóa đi.', 'ăn sáng', 'Ngày mai', False),
    ('Hãy xóa lịch ăn sáng ngày mai của tôi đi.', 'ăn sáng', 'ngày mai', False),
    ('Xóa sự kiện họp nhóm ngày mai.', 'họp nhóm', 'ngày mai', False),
    ('Xóa lịch học tiếng Anh.', 'học tiếng Anh', None, False),
    ('Xóa lịch học lịch sử.', 'học lịch sử', None, False),
    ('Xóa lịch kiểm tra lịch sử.', 'kiểm tra lịch sử', None, False),
    ('Xóa lịch có tên “Lịch công tác”.', 'Lịch công tác', None, True),
    ('Xóa lịch có tên “Sự kiện mùa hè”.', 'Sự kiện mùa hè', None, True),
])
def test_v2_retains_original_titles_and_stated_dates(utterance, title, day, explicit):
    type_name = 'sự kiện' if 'Xóa sự kiện' in utterance else 'lịch'
    object_type = 'activity' if utterance.startswith('Ngày mai') else 'event'
    type_span = {'text': 'không muốn ăn sáng nữa' if object_type == 'activity' else type_name}
    # "lịch" occurs twice in history-related titles and may also occur in a named title.
    if utterance.casefold().count('lịch') > 1:
        type_span['anchor'] = 'Xóa lịch'
    proposal = build_delete_v2_proposal(v2(
        object_type=object_type, object_type_text=type_span,
        target_name={'text': title, 'anchor': f'“{title}”' if explicit else None},
        scope='single', explicit_name=explicit,
        date={'text': day} if day else None), utterance)
    assert proposal.can_lookup
    assert proposal.target_selector.title == title
    assert proposal.target_selector.date_text == day
    assert proposal.action_evidence in utterance


def test_v2_grounds_nfc_casefold_to_source_and_retains_date_and_time():
    original = unicodedata.normalize('NFD', 'XÓA lịch Ăn sáng Ngày mai lúc 8 giờ')
    proposal = build_delete_v2_proposal(v2(scope='single', object_type='event', object_type_text={'text': 'lịch'},
                                          target_name={'text': 'ăn sáng'},
                                          date={'text': 'ngày mai'}, time={'text': '8 giờ'}), original)
    assert proposal.can_lookup
    assert proposal.action_evidence == unicodedata.normalize('NFD', 'XÓA')
    assert proposal.target_selector.title == unicodedata.normalize('NFD', 'Ăn sáng')
    assert proposal.target_selector.date_text == unicodedata.normalize('NFD', 'Ngày mai')
    assert proposal.target_selector.time_text == unicodedata.normalize('NFD', '8 giờ')


@pytest.mark.parametrize('quote,text', [
    ('an sáng', 'Xóa lịch ăn sáng'),
    ('ăn sáng', 'Xóa lịch nhăn sáng'),
    ('ăn sáng', 'Xóa lịch ăn sáng và lịch ăn sáng'),
    ('S', 'ß'),
])
def test_v2_rejects_unmatched_partial_or_repeated_evidence(quote, text):
    with pytest.raises(ValueError, match='delete_evidence'):
        recover_delete_span(DeleteSpan(text=quote), text)


def test_v2_context_requires_an_explicit_trusted_source():
    span = DeleteSpan(text='Ăn sáng', source='context')
    with pytest.raises(ValueError, match='ungrounded_delete_evidence'):
        recover_delete_span(span, 'Ăn sáng')
    assert recover_delete_span(span, 'Xóa lịch đó', ('Lịch Ăn sáng',)) == 'Ăn sáng'


def test_v2_anchors_repeat_to_explicit_title_not_type_noun():
    proposal = build_delete_v2_proposal(v2(
        object_type='event', object_type_text={'text': 'lịch', 'anchor': 'Xóa lịch có tên'},
        scope='single', explicit_name=True, target_name={'text': 'lịch', 'anchor': '“Lịch”'}),
        'Xóa lịch có tên “Lịch”.')
    assert proposal.can_lookup and proposal.target_selector.title == 'Lịch'
    assert proposal.explicit_name


def test_v2_generic_type_and_legacy_modifier_fail_closed():
    generic = build_delete_v2_proposal(v2(
        object_type='event', object_type_text={'text': 'lịch'}, target_name={'text': 'lịch'},
        scope='single', date={'text': 'ngày mai'}), 'Xóa lịch ngày mai.')
    assert generic.ambiguities and generic.target_selector.title is None and not generic.can_lookup
    old = SemanticRepresentation(intent='calendar.delete', roles=[
        {'role': role, 'text': text, 'source': 'current', 'slot': 'none'}
        for role, text in [('ACTION', 'Xóa'), ('MODIFIER', 'tất cả'), ('SOURCE_DATE', 'ngày mai')]])
    legacy = build_delete_proposal(old, 'Xóa tất cả lịch ngày mai')
    assert 'tất cả' in {item.evidence for item in legacy.ambiguities}
    assert not legacy.can_lookup


def test_v2_unspecified_type_cannot_turn_generic_noun_into_a_target():
    proposal = build_delete_v2_proposal(v2(scope='single', target_name={'text': 'lịch'},
                                          date={'text': 'ngày mai'}), 'Xóa lịch ngày mai')
    assert not proposal.can_lookup and proposal.ambiguities
    assert proposal.target_selector.title is None


@pytest.mark.parametrize('fields', [
    {'scope': 'all', 'scope_evidence': {'text': 'tất cả'}},
    {'scope': 'multiple'},
    {'scope': 'unspecified'},
    {'scope': 'single', 'target_name': None},
    {'scope': 'single', 'action': {'text': 'hủy'}},
    {'scope': 'single', 'object_type': 'other'},
    {'scope': 'single', 'reference': {'text': 'đó'}},
    {'scope': 'single', 'ambiguities': [{'text': 'đó'}]},
])
def test_v2_workflow_blocks_unsafe_proposals_before_candidate_query(fields):
    utterance = 'Xóa tất cả lịch ăn sáng đó ngày mai'
    representation = v2(**({'target_name': {'text': 'ăn sáng'}, 'date': {'text': 'ngày mai'},
                            'object_type': 'event', 'object_type_text': {'text': 'lịch'}} | fields))
    proposal = build_delete_v2_proposal(representation, utterance)

    async def analyze(*args, **kwargs):
        return proposal

    fake = FakeSchedule([])
    workflow = CalendarVoiceWorkflow(delete_understanding=SimpleNamespace(analyze_calendar_delete=analyze))
    reply = asyncio.run(handle_local_voice_transcript(SimpleNamespace(key=KEY), utterance,
                                                     audio_context(), fake, workflow, KEY.session_id))
    assert 'Chưa đủ thông tin' in reply
    assert not fake.calls and not workflow._drafts
    if fields.get('scope') in ('all', 'multiple'):
        assert proposal.scope == fields['scope']


def test_v2_valid_workflow_queries_and_prepares_only():
    async def analyze(text, **kwargs):
        return build_delete_v2_proposal(v2(scope='single', object_type='event', object_type_text={'text': 'lịch'},
                                           target_name={'text': 'ăn sáng'},
                                           date={'text': 'ngày mai'}), text)

    schedule = FakeSchedule([{'id': 'fixture', 'version': '1', 'title': 'ăn sáng',
                              'starts_at': '2026-11-25T09:00:00+07:00'}])
    workflow = CalendarVoiceWorkflow(clock=lambda: datetime.fromisoformat('2026-11-24T12:00:00+07:00'),
                                     delete_understanding=SimpleNamespace(analyze_calendar_delete=analyze))
    reply = asyncio.run(handle_local_voice_transcript(SimpleNamespace(key=KEY), 'Xóa lịch ăn sáng ngày mai',
                                                     audio_context(), schedule, workflow, KEY.session_id))
    assert 'đúng không?' in reply
    assert [call['tool'] for call in schedule.calls] == ['event.query', 'prepare_confirmation']
