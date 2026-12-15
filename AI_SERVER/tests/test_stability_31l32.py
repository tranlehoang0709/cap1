import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.models.llm import ConversationKey
from app.models.tts import PlaybackScope
from app.services.audio_context import AudioContext
from app.services.robot_transport import RobotAudioOutput


@pytest.mark.parametrize('send_overhead', [.02, .09])
def test_transport_cost_does_not_add_a_second_frame_delay(send_overhead):
    async def run():
        async def transmit(_):
            await asyncio.sleep(send_overhead)
        socket = SimpleNamespace(send_json=AsyncMock(), send_bytes=transmit)
        output = RobotAudioOutput(socket, 's', 1)
        scope = PlaybackScope(ConversationKey('owner', 'device', 'session'), 't', 'g')
        output.scope = scope
        output.ready.set()
        loop = asyncio.get_running_loop()
        scheduled = loop.time()
        output.next_packet_at = scheduled
        await output.write(SimpleNamespace(scope=scope, chunk=SimpleNamespace(payload=b'packet')), AudioContext(deadline=None))
        # The next media frame is due 60 ms after the scheduled frame, not
        # another full 60 ms after transport/logging work has finished.
        assert output.next_packet_at <= max(scheduled + .06, loop.time()) + .005
        assert output.count == 1
    asyncio.run(run())


def test_semantic_edit_without_period_arguments_preserves_draft_and_rechecks():
    from tests.test_native_pending_31l10a14 import fixture
    from app.personal_assistant.dialogue import RecoveryTurn
    async def run():
        flow, session, ctx, adapter = await fixture()
        before = flow.pending_confirmation_context(ctx)
        text = 'Đổi thành từ 15:00 đến 16:00'
        reply = await flow.recover_pending_create(RecoveryTurn(kind='correct'), before,
            text, ctx, adapter, AudioContext(deadline=None))
        after = flow.pending_confirmation_context(ctx)
        assert reply and after['fields']['title'] == before['fields']['title']
        assert after['fields']['starts_at'].startswith('2026-12-07T15:00'), (reply, flow._parse(text, partial=True))
        assert after['fields']['ends_at'].startswith('2026-12-07T16:00')
        assert after['revision'] != before['revision']
        assert adapter.calls == ['event.check_conflict', 'event.check_conflict']
    asyncio.run(run())


def test_conflict_details_use_effective_occurrences_and_half_open_overlap():
    from tests.test_native_pending_31l10a14 import fixture
    async def run():
        flow, session, ctx, _ = await fixture()
        draft = flow._drafts[flow._key(ctx)]
        # Query contract is already expanded by Backend, including overrides.
        rows = [dict(id='1', title='Buổi đã dời', starts_at='2026-12-07T13:30:00+07:00', ends_at='2026-12-07T14:30:00+07:00'),
                dict(id='2', title='Tiếp theo', starts_at='2026-12-07T14:00:00+07:00', ends_at='2026-12-07T15:00:00+07:00'),
                dict(id='3', title='Đã hủy', status='cancelled', starts_at='2026-12-07T13:00:00+07:00', ends_at='2026-12-07T14:00:00+07:00')]
        adapter = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(status='SUCCESS', data={'items':rows})))
        hits = await flow._read_conflict_items(draft, ctx, adapter, AudioContext(deadline=None))
        assert [r['id'] for r in hits] == ['1']
        reply = flow._create_conflict_question(draft)
        assert 'Buổi đã dời' in reply and 'Tiếp theo' not in reply and 'Đã hủy' not in reply
        assert adapter.execute.call_args.args[0] == 'event.query'
    asyncio.run(run())


def test_planning_voice_summary_keeps_details_available_and_does_not_mutate():
    from tests.test_planning_engine import analysis, CTX, NOW, ZONE
    from app.personal_assistant.planning import PlanningEngine, format_draft
    from app.personal_assistant.planning_engine import Schedule
    async def run():
        reader = SimpleNamespace(read=AsyncMock(return_value=CTX))
        engine = PlanningEngine(SimpleNamespace(key=CTX.key, valid=True), reader)
        draft = await engine.propose(analysis(), Schedule('daily'), request_context=None)
        summary = format_draft(draft, max_slots=0)
        detail = format_draft(draft)
        assert '30 phút' in summary and 'lưu kế hoạch' in summary
        assert '·' not in summary and '·' in detail
        assert engine.current == draft
    asyncio.run(run())


@pytest.mark.parametrize('text', ['Đổi thành từ 7 giờ đến 8 giờ', 'Đổi thành từ 10 giờ đến 16 giờ chiều'])
def test_unresolved_range_never_mixes_new_start_with_old_end(text):
    from tests.test_native_pending_31l10a14 import fixture
    from app.personal_assistant.dialogue import RecoveryTurn
    async def run():
        flow, session, ctx, adapter = await fixture()
        before = flow.pending_confirmation_context(ctx)
        reply = await flow.recover_pending_create(RecoveryTurn(kind='correct'), before,
            text, ctx, adapter, AudioContext(deadline=None))
        assert 'chưa rõ' in reply
        assert flow.pending_confirmation_context(ctx) == before
        assert adapter.calls == ['event.check_conflict']
    asyncio.run(run())


def test_conflict_detail_read_failure_does_not_replay_stale_details_or_drop_draft():
    from tests.test_native_pending_31l10a14 import fixture
    from app.personal_assistant.dialogue import RecoveryTurn
    async def run():
        flow, _, ctx, _ = await fixture()
        before = flow.pending_confirmation_context(ctx)
        adapter = SimpleNamespace(execute=AsyncMock(side_effect=PermissionError('read unavailable')))
        reply = await flow.recover_pending_create(RecoveryTurn(kind='explain', detail='conflicts'), before,
            'Trùng với lịch nào?', ctx, adapter, AudioContext(deadline=None))
        assert 'Chưa đọc được' in reply
        assert flow.pending_confirmation_context(ctx) == before
    asyncio.run(run())


def test_pending_conflict_empty_read_keeps_exact_proposal_revision():
    from tests.test_native_pending_31l10a14 import fixture
    from app.personal_assistant.dialogue import RecoveryTurn
    async def run():
        flow,_,ctx,_=await fixture();before=flow.pending_confirmation_context(ctx)
        backend=SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(status='SUCCESS',data={'items':[]})))
        reply=await flow.recover_pending_create(RecoveryTurn(kind='explain',detail='conflicts'),before,
            'Bản nháp có trùng lịch không?',ctx,backend,AudioContext(deadline=None))
        assert 'Không thấy lịch trùng' in reply
        assert flow.pending_confirmation_context(ctx)==before
    asyncio.run(run())


def test_calendar_read_dispositions_do_not_expand_other_pending_catalogs():
    from app.personal_assistant.tool_registry import native_tool_definitions
    for domain in ('calendar', 'planning', 'memory', 'task'):
        tool = next(t['function'] for t in native_tool_definitions(set(), controls=True,
            pending={'domain':domain}) if t['function']['name']=='pending_response')
        choices = tool['parameters']['properties']['kind']['enum']
        assert ('explain_conflicts' in choices) == (domain == 'calendar')
        assert ('explain_availability' in choices) == (domain == 'calendar')


def test_recurring_conflict_metadata_is_read_without_local_recurrence_expansion():
    from tests.test_native_pending_31l10a14 import fixture
    async def run():
        flow, _, ctx, _ = await fixture()
        draft = dict(flow._drafts[flow._key(ctx)], recurrence_rule='FREQ=DAILY;COUNT=2')
        item = dict(event_id='7', occurrence_id='7@2026-12-08T06:00:00Z', title='Buổi đã dời',
            starts_at='2026-12-08T13:30:00+07:00', ends_at='2026-12-08T14:30:00+07:00',
            proposed_starts_at='2026-12-08T13:00:00+07:00', proposed_ends_at='2026-12-08T14:00:00+07:00')
        adapter = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(status='SUCCESS', data={
            'has_conflict':True,'conflict_version':'a'*64,'conflicts':[item],
            'total_occurrences':2,'conflicting_occurrences':1,'suggest_alternative':True})))
        assert await flow._conflict(draft, ctx, adapter, AudioContext(deadline=None)) is True
        assert draft['conflict_items'] == [item]
        assert 'Buổi đã dời' in flow._conflict_description(draft)
        assert adapter.execute.await_count == 1
    asyncio.run(run())
