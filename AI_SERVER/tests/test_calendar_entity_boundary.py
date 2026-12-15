import asyncio
import hashlib
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services import calendar_voice
from app.services.live_local import handle_local_voice_transcript
from tests.test_voice_memory_create_fsm import audio_context

# Backend contract: SHA-256 of the conflict set; these fixtures report no conflict.
NO_CONFLICT_VERSION = hashlib.sha256(b'[]').hexdigest()


CONTEXT = TrustedToolContext('7', 'boundary', 'test', delegation_token='fixture', device_id='9')
DELETE_CONTEXT = TrustedToolContext('7', 'boundary', 'test', delegation_token='fixture',
                                    device_id='9', dialogue_ready=True)


def workflow():
    return calendar_voice.CalendarVoiceWorkflow(clock=lambda: datetime(2026, 11, 26, 8))


class RecordingSchedule:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.calls = []
        self.payload = None

    async def execute(self, tool, args, context, **kwargs):
        self.calls.append((tool, args))
        data = {'items': self.rows, 'has_conflict': False, 'conflict_version': NO_CONFLICT_VERSION}
        if tool == 'event.create':
            data = {'id': 'created'}
            self.rows.append({
                'id': 'created', 'title': args['title'],
                'starts_at': args['starts_at'], 'ends_at': args['ends_at'],
            })
        return SimpleNamespace(status='SUCCESS', backend_confirmed=True, data=data)

    async def prepare_confirmation(self, operation, payload, context, request_context):
        self.payload = dict(payload)
        return {'pending_id': 'pending'}

    async def confirm_confirmation(self, pending_id, payload, context, request_context):
        assert payload == self.payload
        return {'confirmation_proof': 'proof'}


@pytest.fixture
def raw_roles(monkeypatch):
    results = []
    extract = calendar_voice.extract_calendar_roles

    def record(*args, **kwargs):
        representation = extract(*args, **kwargs)
        results.append(representation.roles)
        return representation

    monkeypatch.setattr(calendar_voice, 'extract_calendar_roles', record)
    return results


@pytest.mark.parametrize('utterance,title', [
    ('Tạo lịch ăn sáng vào 7 giờ sáng mai', 'ăn sáng'),
    ('Tôi muốn tập thể dục lúc 9 giờ sáng mai', 'tập thể dục'),
    ('Tạo lịch học tiếng Anh cho tôi vào ngày mai', 'học tiếng Anh'),
    ('Ngày mai lúc 8 giờ tạo lịch họp nhóm cho tôi', 'họp nhóm'),
    ('Tạo lịch học lịch sử ngày mai', 'học lịch sử'),
    ('Tạo lịch có tên Lịch công tác', 'Lịch công tác'),
    ('Tạo lịch có tên Tôi yêu tiếng Anh', 'Tôi yêu tiếng Anh'),
    ('Tạo lịch có tên Tôi muốn học ngày mai lúc 9 giờ', 'Tôi muốn học ngày mai lúc 9 giờ'),
])
def test_create_keeps_evidenced_title_when_collecting_missing_time(utterance, title, raw_roles):
    flow, schedule = workflow(), RecordingSchedule()
    reply = asyncio.run(flow.handle(utterance, CONTEXT, schedule, audio_context()))
    assert [role.text for role in raw_roles[0] if role.role == 'TARGET_ENTITY'] == [title]
    assert flow._drafts[flow._key(CONTEXT)]['title'] == title
    assert '?' in reply and not schedule.calls and not schedule.payload


def test_confirmed_create_sends_title_in_prepare_and_mutation(raw_roles):
    async def exercise():
        flow, schedule = workflow(), RecordingSchedule()
        utterance = 'Ngày mai từ 8 giờ sáng đến 9 giờ sáng tạo lịch có tên "Tôi học vào ngày mai"'
        assert 'Bạn xác nhận lưu chứ?' in await flow.handle(utterance, CONTEXT, schedule, audio_context())
        assert [role.text for role in raw_roles[0] if role.role == 'TARGET_ENTITY'] == ['Tôi học vào ngày mai']
        assert schedule.payload['title'] == 'Tôi học vào ngày mai'
        assert 'event.create' not in [tool for tool, _ in schedule.calls]
        assert 'Đã lưu lịch.' in await flow.handle('Xác nhận', CONTEXT, schedule, audio_context())
        mutation = next(args for tool, args in schedule.calls if tool == 'event.create')
        assert mutation['title'] == schedule.payload['title']
        assert mutation['confirmation_proof'] == 'proof'

    asyncio.run(exercise())


@pytest.mark.parametrize('utterance', [
    'Tôi không muốn tạo lịch học ngày mai từ 8 giờ sáng đến 9 giờ sáng',
    'Tôi muốn không tạo lịch học ngày mai từ 8 giờ sáng đến 9 giờ sáng',
    'Tạo lịch ăn sáng vào',
    'Tạo lịch đó ngày mai từ 8 giờ sáng đến 9 giờ sáng',
])
def test_negated_or_unresolved_create_does_not_prepare(utterance, raw_roles):
    flow, schedule = workflow(), RecordingSchedule()
    assert asyncio.run(flow.handle(utterance, CONTEXT, schedule, audio_context()))
    assert not schedule.calls and not schedule.payload
    assert not [role for role in raw_roles[0] if role.role == 'TARGET_ENTITY'] or any(
        role.role == 'NEGATION' for role in raw_roles[0])


def test_named_query_filters_the_backend_read_without_changing_contract(raw_roles):
    flow = workflow()
    schedule = RecordingSchedule([{'title': 'Học tiếng Anh'}, {'title': 'Ăn sáng'}])
    reply = asyncio.run(flow.query('Ngày mai tôi có lịch học tiếng Anh không', CONTEXT, schedule, audio_context()))
    assert [role.text for role in raw_roles[0] if role.role == 'TARGET_ENTITY'] == ['học tiếng Anh']
    assert 'Học tiếng Anh' in reply and 'Ăn sáng' not in reply
    assert len(schedule.calls) == 1
    tool, args = schedule.calls[0]
    assert tool == 'schedule.query'
    assert vars(args) == {'from_iso': '2026-11-27T00:00:00+07:00', 'to_iso': '2026-11-28T00:00:00+07:00'}


def test_move_keeps_title_from_the_selected_row(raw_roles):
    flow = workflow()
    schedule = RecordingSchedule([{
        'id': 'selected', 'version': 'v1', 'title': 'Tập thể dục',
        'starts_at': '2026-11-28T08:00:00+07:00', 'ends_at': '2026-11-28T09:00:00+07:00',
    }])
    reply = asyncio.run(flow.handle('Dời lịch tập thể dục sang 9 giờ sáng mai', CONTEXT, schedule, audio_context()))
    assert [role.text for role in raw_roles[0] if role.role == 'TARGET_ENTITY'] == ['tập thể dục']
    assert 'Tập thể dục' in reply
    assert schedule.payload['title'] == 'Tập thể dục'
    assert schedule.payload['event_id'] == 'selected'
    assert schedule.payload['starts_at'] == '2026-11-27T09:00:00+07:00'
    assert schedule.payload['ends_at'] == '2026-11-27T10:00:00+07:00'
    assert [tool for tool, _ in schedule.calls] == ['event.query', 'event.check_conflict']


@pytest.mark.parametrize('utterance,title,day', [
    ('Ngày mai tôi không muốn ăn sáng nữa, hãy xóa đi.', 'ăn sáng', 'Ngày mai'),
    ('Ngày mai lịch ăn sáng, hãy xóa đi.', 'ăn sáng', 'Ngày mai'),
    ('Hãy xóa lịch ăn sáng ngày mai của tôi đi.', 'ăn sáng', 'ngày mai'),
    ('Xóa sự kiện họp nhóm ngày mai.', 'họp nhóm', 'ngày mai'),
    ('Tôi muốn xóa lịch học tiếng Anh.', 'học tiếng Anh', None),
    ('Xóa lịch học lịch sử.', 'học lịch sử', None),
    ('Xóa lịch có tên “Lịch”.', 'Lịch', None),
    ('Xóa lịch có tên “Sự kiện mùa hè”.', 'Sự kiện mùa hè', None),
])
def test_delete_shared_roles_ground_title_action_and_date(utterance, title, day):
    proposal = workflow()._parse_delete_selector(utterance)
    assert proposal.can_lookup
    assert proposal.target_selector.title == title
    assert proposal.target_selector.date_text == day
    assert proposal.action_evidence in utterance


@pytest.mark.parametrize('utterance,scope', [
    ('Ngày mai tôi không muốn ăn sáng nữa.', 'unspecified'),
    ('Tôi không thích lịch học tiếng Anh.', 'unspecified'),
    ('Tôi không muốn xóa lịch ăn sáng ngày mai.', 'unspecified'),
    ('Hãy xóa sự kiện ngày mai.', 'unspecified'),
    ('Xóa tất cả lịch ngày mai.', 'all'),
    ('Xóa hai lịch ngày mai.', 'multiple'),
    ('Xóa lịch ăn sáng và ăn trưa ngày mai.', 'multiple'),
    ('Xóa lịch đó ngày mai.', 'unspecified'),
])
def test_delete_shared_roles_blocks_unsafe_lookup(utterance, scope):
    flow, schedule = workflow(), RecordingSchedule()
    proposal = flow._parse_delete_selector(utterance)
    assert not proposal.can_lookup and proposal.scope == scope
    asyncio.run(flow.handle(utterance, DELETE_CONTEXT, schedule, audio_context()))
    assert not schedule.calls and not schedule.payload


def test_delete_fuzzy_singleton_requires_choice_then_confirmation():
    async def exercise():
        row = {'id': 'candidate', 'version': 'v1',
               'starts_at': '2026-11-27T08:00:00+07:00', 'ends_at': '2026-11-27T09:00:00+07:00'}
        utterance = 'Hãy xóa lịch ăn sáng ngày mai của tôi đi.'
        # A merely similar name is never offered or deleted.
        flow, schedule = workflow(), RecordingSchedule([{**row, 'title': 'Bữa sáng'}])
        assert 'Không tìm thấy' in await flow.handle(utterance, DELETE_CONTEXT, schedule, audio_context())
        await flow.handle('Đồng ý, xóa đi', DELETE_CONTEXT, schedule, audio_context())
        assert not schedule.payload
        assert {tool for tool, _ in schedule.calls} == {'event.query'}
        # A matching but not exact name must be chosen, then confirmed.
        flow, schedule = workflow(), RecordingSchedule([{**row, 'title': 'Ăn sáng cùng nhóm'}])
        reply = await flow.handle(utterance, DELETE_CONTEXT, schedule, audio_context())
        assert 'Ăn sáng cùng nhóm' in reply and 'chọn' in reply
        assert [tool for tool, _ in schedule.calls] == ['event.query'] and not schedule.payload
        for reply in ('Đồng ý', 'Đồng ý, xóa đi', 'Đồng ý ngày mai'):
            assert 'chọn rõ' in await flow.handle(reply, DELETE_CONTEXT, schedule, audio_context())
            assert not schedule.payload
        assert 'đúng không?' in await flow.handle('Chọn số 1', DELETE_CONTEXT, schedule, audio_context())
        assert schedule.payload['event_id'] == 'candidate'
        assert [tool for tool, _ in schedule.calls] == ['event.query']

    asyncio.run(exercise())


def test_delete_scopes_authorized_rows_before_exact_or_fuzzy_matching():
    async def exercise():
        def rows(inside_title):
            return [
                {'id': 'outside', 'version': 'v1', 'title': 'Ăn sáng', 'starts_at': '2026-11-27T09:00:00+07:00'},
                {'id': 'inside', 'version': 'v1', 'title': inside_title, 'starts_at': '2026-11-27T08:00:00+07:00'},
                {'id': 'wrong-day', 'version': 'v1', 'title': 'Ăn sáng', 'starts_at': '2026-11-28T08:00:00+07:00'},
            ]
        utterance = 'Xóa lịch ăn sáng ngày mai lúc 8 giờ sáng.'
        # Exact titles outside the requested scope never replace a similar one inside it.
        flow, schedule = workflow(), RecordingSchedule(rows('Bữa sáng'))
        assert 'Không tìm thấy' in await flow.handle(utterance, DELETE_CONTEXT, schedule, audio_context())
        assert not schedule.payload and not flow._drafts
        flow, schedule = workflow(), RecordingSchedule(rows('Ăn sáng cùng nhóm'))
        reply = await flow.handle(utterance, DELETE_CONTEXT, schedule, audio_context())
        assert 'Ăn sáng cùng nhóm' in reply and 'chọn' in reply
        assert not schedule.payload
        candidates = flow._drafts[flow._key(DELETE_CONTEXT)]['candidates']
        assert [row['id'] for row in candidates] == ['inside']

    asyncio.run(exercise())


@pytest.mark.parametrize('utterance,title', [
    ('Tạo lịch có tên Học tiếng Anh vào ngày mai từ 8 giờ sáng đến 9 giờ sáng', 'Học tiếng Anh'),
    ('Tạo lịch có tên Ngày Mai từ 8 giờ sáng đến 9 giờ sáng vào ngày kia', 'Ngày Mai'),
    ('Tạo lịch có tên Lịch công tác ngày mai từ 8 giờ sáng đến 9 giờ sáng', 'Lịch công tác'),
    ('Tạo lịch có tên “Học vào ngày mai” vào ngày kia từ 8 giờ sáng đến 9 giờ sáng', 'Học vào ngày mai'),
])
def test_create_separates_named_title_from_trailing_schedule(utterance, title):
    flow, schedule = workflow(), RecordingSchedule()
    reply = asyncio.run(flow.handle(utterance, CONTEXT, schedule, audio_context()))
    assert 'Bạn xác nhận lưu chứ?' in reply
    assert schedule.payload['title'] == title
    assert [tool for tool, _ in schedule.calls] == ['event.check_conflict']


def test_create_short_naming_keeps_clock_inside_quotes_out_of_schedule():
    flow, schedule = workflow(), RecordingSchedule()
    reply = asyncio.run(flow.handle('Tạo lịch tên là “Gặp lúc 9 giờ” ngày mai lúc 7 giờ sáng.',
                                    CONTEXT, schedule, audio_context()))
    draft = flow._drafts[flow._key(CONTEXT)]
    assert draft['title'] == 'Gặp lúc 9 giờ'
    assert draft['date'] == '2026-11-27'
    assert draft['starts_at'] == '2026-11-27T07:00:00+07:00'
    assert not draft['ends_at']
    assert '?' in reply and not schedule.calls and not schedule.payload


@pytest.mark.parametrize('utterance,title,needs_followup', [
    ('Tạo lịch ăn sáng vào 7 giờ sáng đến 8 giờ sáng ngày mai', 'ăn sáng', False),
    ('Tạo lịch ăn sáng từ 7 giờ đến 8 giờ sáng ngày mai', 'ăn sáng', False),
    ('Ngày mai từ 7 giờ đến 8 giờ sáng tôi muốn ăn sáng', 'ăn sáng', False),
    ('Tạo lịch vào 7 giờ sáng ngày mai', 'ăn sáng', True),
    ('Tạo lịch học lịch sử từ 7 giờ đến 8 giờ sáng ngày mai', 'học lịch sử', False),
])
def test_create_five_cases_through_voice_handler(utterance, title, needs_followup, raw_roles):
    async def exercise():
        flow, schedule = workflow(), RecordingSchedule()
        session = SimpleNamespace(
            key=SimpleNamespace(user_id=CONTEXT.user_id, session_id=CONTEXT.session_id,
                                device_id=CONTEXT.device_id),
            delegation_token=CONTEXT.delegation_token, valid=True)
        key = flow._key(CONTEXT)

        reply = await handle_local_voice_transcript(session, utterance, audio_context(), schedule, flow, 'test')
        draft = flow._drafts[key]
        assert draft['operation'] == 'create'
        assert draft['date'] == '2026-11-27'
        assert draft['starts_at'] == '2026-11-27T07:00:00+07:00'
        target_roles = [role.text for role in raw_roles[0] if role.role == 'TARGET_ENTITY']
        if needs_followup:
            assert not draft['title'] and 'tên' in reply
            assert not target_roles and not draft['ends_at']
            assert draft['state'] == 'COLLECTING_INFO' and not schedule.calls
            reply = await handle_local_voice_transcript(session, title, audio_context(), schedule, flow, 'test')
            draft = flow._drafts[key]
            assert draft['title'] == title and draft['date'] == '2026-11-27'
            assert draft['starts_at'] == '2026-11-27T07:00:00+07:00'
            assert not draft['ends_at']
            assert [role.text for role in raw_roles[-1] if role.role == 'TARGET_ENTITY'] == [title]
            assert 'kết thúc' in reply and draft['state'] == 'COLLECTING_INFO'
            assert not schedule.calls and not schedule.payload
            return

        assert draft['title'] == title and draft['ends_at'] == '2026-11-27T08:00:00+07:00'
        assert target_roles == [title]
        assert draft['state'] == 'WAITING_CONFIRMATION' and 'Bạn xác nhận lưu chứ?' in reply
        assert schedule.payload['title'] == title
        assert [tool for tool, _ in schedule.calls] == ['event.check_conflict']

    asyncio.run(exercise())


@pytest.mark.parametrize('title', ['Tôi yêu tiếng Anh', 'Tôi không muốn xóa lịch ngày mai'])
def test_post_stt_explicit_titles_do_not_enter_memory_or_delete(title):
    flow, schedule = workflow(), RecordingSchedule()
    session = SimpleNamespace(
        key=SimpleNamespace(user_id='7', session_id='boundary', device_id='9'),
        delegation_token='fixture', valid=True)
    reply = asyncio.run(handle_local_voice_transcript(
        session, f'Tạo lịch có tên {title}', audio_context(), schedule, flow, 'test'))
    assert '?' in reply
    assert flow._drafts[flow._key(CONTEXT)]['title'] == title
    assert not schedule.calls and not schedule.payload


def test_explicit_name_survives_missing_date_and_both_clock_turns():
    async def exercise():
        flow, schedule = workflow(), RecordingSchedule()
        assert 'ngày nào' in await flow.handle(
            'Tạo lịch có tên Tôi yêu tiếng Anh', CONTEXT, schedule, audio_context())
        assert 'bắt đầu' in await flow.handle('Ngày mai', CONTEXT, schedule, audio_context())
        assert 'kết thúc' in await flow.handle('8 giờ sáng', CONTEXT, schedule, audio_context())
        assert 'Bạn xác nhận lưu chứ?' in await flow.handle('9 giờ sáng', CONTEXT, schedule, audio_context())
        assert schedule.payload['title'] == 'Tôi yêu tiếng Anh'
        assert schedule.payload['starts_at'] == '2026-11-27T08:00:00+07:00'
        assert schedule.payload['ends_at'] == '2026-11-27T09:00:00+07:00'

    asyncio.run(exercise())


def test_negated_delete_never_reaches_semantic_inference_or_backend():
    class UnexpectedInference:
        async def analyze_calendar_delete(self, *args, **kwargs):
            pytest.fail('Negation directly governs the deletion action.')

    async def exercise():
        flow, schedule = workflow(), RecordingSchedule()
        flow.delete_understanding = UnexpectedInference()
        reply = await flow.handle('Tôi không muốn xóa lịch họp nhóm ngày mai', CONTEXT, schedule, audio_context())
        assert 'Yêu cầu xóa đã dừng' in reply
        await flow.handle('Xác nhận', CONTEXT, schedule, audio_context())
        assert not schedule.calls and not schedule.payload

    asyncio.run(exercise())
