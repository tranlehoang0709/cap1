"""Group III stages with contract-faithful fixtures, never live Backend claims."""
import asyncio
from dataclasses import replace
from datetime import datetime

import pytest

from app.personal_assistant.execution_contracts import BackendReceipt, ToolAvailability
from app.personal_assistant.memory_contracts import query_digest
from app.personal_assistant.schema import Analysis, Operation, Entities
from app.personal_assistant.tool_boundary import BackendToolReply, ToolExecutionBoundary, TrustedToolContext
from app.personal_assistant.tool_registry import TOOLS, get_tool
from app.personal_assistant.workflow import WorkflowOrchestrator


def ctx():
    return TrustedToolContext('u', 's', 'correlation', dialogue_ready=True, allowed_tools=frozenset(TOOLS))


def analysis(action='create', content='Tôi thích uống trà', query=None, dependencies=False):
    ops = [Operation(id='op1', intent='trí nhớ', feature='PA-04', action=action,
        source_text=content or query or 'xóa trí nhớ', entities=Entities(content=content, target_query=query))]
    if dependencies:
        ops.append(Operation(id='op2', intent='trí nhớ khác', feature='PA-04', action='create',
            source_text='Tôi thích đọc sách', entities=Entities(content='Tôi thích đọc sách'), depends_on=['op1']))
    return Analysis(scope='pa', operations=ops, raw_input='\n'.join(o.source_text for o in ops),
        reference_time=datetime.fromisoformat('2026-11-15T12:00:00+07:00'), timezone='Asia/Bangkok', model='fixture')


class MemoryAdapter:
    def __init__(self, *, ack=True, fail_at=None, wrong_owner=False):
        self.calls = []
        self.ack = ack
        self.fail_at, self.wrong_owner = fail_at, wrong_owner
        self.entered = self.release = None

    def supports(self, tool):
        return True

    def supports_idempotency(self, tool):
        return True

    def availability(self, tool):
        return ToolAvailability(status='AVAILABLE', endpoint_verified=True, contract_verified=True, auth_verified=True,
                                idempotency_verified=True, revision_verified=True)

    async def execute(self, tool, args, context, *, operation_id, idempotency_key, request_context):
        self.calls.append((tool, args.model_dump(), idempotency_key))
        if self.entered is not None and tool != 'memory.query':
            self.entered.set()
            await self.release.wait()
        if tool == 'memory.query':
            data = dict(query_digest=query_digest(args.query), items=[dict(id='m' + str(i), owner_user_id='other' if self.wrong_owner else 'u',
                category='preference', content='thích cà phê ' + str(i), consent_to_store=True,
                consent_to_use=True, active=True, sensitivity_reviewed=True, relevance=1.0, revision=1) for i in (1, 2)])
        else:
            data = dict(owner_user_id=context.user_id, memory_id=getattr(args, 'memory_id', 'new-memory'),
                        revision=getattr(args, 'expected_revision', 0) + 1, proposal_revision=args.proposal_revision)
        receipt = BackendReceipt(execution_id='fixture-' + operation_id, tool_id=tool, operation_id=operation_id,
            user_id=context.user_id, session_id=context.session_id, correlation_id=context.correlation_id,
            idempotency_key=idempotency_key)
        ack = self.ack and len(self.calls) != self.fail_at
        return BackendToolReply('SUCCESS', data, ack, receipt if ack else None)


def engine(monkeypatch, **adapter_args):
    from app.personal_assistant import tool_boundary
    monkeypatch.setattr(tool_boundary, 'get_tool', lambda tool: replace(get_tool(tool), status='AVAILABLE'))
    adapter = MemoryAdapter(**adapter_args)
    return WorkflowOrchestrator(ToolExecutionBoundary(adapter)), adapter


def test_unversioned_memory_cannot_be_confirmed_for_mutation(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch)
        original = adapter.execute

        async def without_revision(tool, *args, **kwargs):
            reply = await original(tool, *args, **kwargs)
            if tool == 'memory.query':
                for row in reply.data['items']:
                    row.pop('revision', None)
            return reply

        adapter.execute = without_revision
        wf = await service.sync_memory(analysis('update', query='đồ uống'), ctx())
        wf = await service.run(wf.id, ctx())
        wf = await service.select_memory(wf.id, ctx(), revision=wf.revision,
            operation_id='op1', record_ids=['m1'], mode='replace')
        with pytest.raises(ValueError, match='revision required'):
            await consent(service, wf)
        assert [tool for tool, _, _ in adapter.calls] == ['memory.query']
    asyncio.run(run())


async def consent(service, wf):
    wf = await service.memory_readback(wf.id, ctx(), revision=wf.revision)
    return await service.confirm(wf.id, ctx(), revision=wf.revision)


def test_save_readback_consent_ack_and_repeat_do_not_repeat_success(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch)
        source = analysis(dependencies=True)
        wf = await service.sync_memory(source, ctx())
        assert wf.state == 'WAITING_FOR_CONFIRMATION'
        assert 'Tôi thích uống trà' in str(wf.questions)
        with pytest.raises(ValueError, match='readback'):
            await service.confirm(wf.id, ctx(), revision=wf.revision)
        await service.run(wf.id, ctx())
        assert not adapter.calls
        wf = await consent(service, wf)
        result = await service.run(wf.id, ctx())
        assert result.state == 'COMPLETED'
        assert all(o.stage == 'ACKNOWLEDGED' for o in result.memory_operations)
        assert result.steps[1].call.depends_on == ['op1']
        assert all(s.result.executed for s in result.steps)
        repeat = await service.confirm(wf.id, ctx(), revision=wf.revision)
        await service.run(wf.id, ctx())
        assert repeat.id == wf.id and repeat.revision == wf.revision and len(adapter.calls) == 2
    asyncio.run(run())


@pytest.mark.parametrize('mode', ['append', 'replace'])
def test_update_verified_before_mode_and_after(monkeypatch, mode):
    async def run():
        service, adapter = engine(monkeypatch)
        wf = await service.sync_memory(analysis('update', query='đồ uống'), ctx())
        wf = await service.run(wf.id, ctx())
        assert [c[0] for c in adapter.calls] == ['memory.query']
        with pytest.raises(ValueError, match='verified memory'):
            await service.select_memory(wf.id, ctx(), revision=wf.revision, operation_id='op1', record_ids=['invented'])
        wf = await service.select_memory(wf.id, ctx(), revision=wf.revision, operation_id='op1', record_ids=['m1'])
        assert wf.memory_operations[0].stage == 'SELECT_MODE'
        with pytest.raises(ValueError):
            await service.confirm(wf.id, ctx(), revision=wf.revision)
        previous_revision = wf.revision
        wf = await service.select_memory(wf.id, ctx(), revision=wf.revision, operation_id='op1', record_ids=['m1'], mode=mode)
        assert wf.revision > previous_revision
        assert 'trước: thích cà phê 1' in str(wf.questions)
        assert 'sau:' in str(wf.questions)
        wf = await consent(service, wf)
        wf = await service.run(wf.id, ctx())
        assert wf.state == 'COMPLETED'
        sent = adapter.calls[-1][1]
        assert sent['memory_id'] == 'm1' and sent['expected_revision'] == 1
        assert sent['update_mode'] == mode
        assert sent['content'] == 'Tôi thích uống trà'
        assert wf.steps[-1].call.depends_on == [wf.memory_operations[0].lookup_operation_id]
        await service.run(wf.id, ctx())
        assert len(adapter.calls) == 2
    asyncio.run(run())


def test_delete_group_confirms_exact_scope_and_never_repeats_completed_delete(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch)
        wf = await service.sync_memory(analysis('delete', content=None, query='đồ uống'), ctx())
        wf = await service.run(wf.id, ctx())
        wf = await service.select_memory(wf.id, ctx(), revision=wf.revision, operation_id='op1', record_ids=['m1', 'm2'])
        assert 'm1' in str(wf.questions) and 'm2' in str(wf.questions) and '(xóa)' in str(wf.questions)
        wf = await consent(service, wf)
        wf = await service.run(wf.id, ctx())
        assert wf.state == 'COMPLETED'
        assert [c[1]['memory_id'] for c in adapter.calls[1:]] == ['m1', 'm2']
        await service.confirm(wf.id, ctx(), revision=wf.revision)
        await service.run(wf.id, ctx())
        assert len(adapter.calls) == 3
    asyncio.run(run())


@pytest.mark.parametrize('secret', ['OTP của tôi là 123456', 'Mật khẩu là 123456',
    'Số thẻ thanh toán là 123456', 'CCCD của tôi là 123456', 'Bệnh án của tôi số 123456',
    'Bí mật doanh nghiệp số 123456', 'API key là 123456'])
def test_prohibited_data_is_not_retained_or_confirmable(monkeypatch, secret):
    async def run():
        service, adapter = engine(monkeypatch)
        wf = await service.sync_memory(analysis(content=secret, query=secret), ctx())
        assert wf.state == 'BLOCKED' and wf.code == 'MEMORY_STORAGE_PROHIBITED'
        assert '123456' not in wf.model_dump_json()
        with pytest.raises(ValueError):
            await consent(service, wf)
        await service.run(wf.id, ctx())
        assert not adapter.calls
    asyncio.run(run())


def test_partial_group_ack_keeps_success_and_never_replays_after_reconfirmation(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch, fail_at=3)
        wf = await service.sync_memory(analysis('delete', content=None, query='đồ uống'), ctx())
        wf = await service.run(wf.id, ctx())
        wf = await service.select_memory(wf.id, ctx(), revision=wf.revision, operation_id='op1', record_ids=['m1', 'm2'])
        wf = await consent(service, wf)
        wf = await service.run(wf.id, ctx())
        assert wf.state == 'BLOCKED'
        assert [s.state for s in wf.steps] == ['SUCCEEDED', 'SUCCEEDED', 'BLOCKED']
        await service.confirm(wf.id, ctx(), revision=wf.revision)
        await service.run(wf.id, ctx())
        assert len(adapter.calls) == 3
    asyncio.run(run())


def test_lookup_wrong_owner_never_provides_candidates(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch, wrong_owner=True)
        wf = await service.sync_memory(analysis('update', query='đồ uống'), ctx())
        wf = await service.run(wf.id, ctx())
        assert wf.code == 'MEMORY_NOT_PERMITTED_FOR_USE'
        assert not wf.memory_operations[0].candidates
        assert 'thích cà phê' not in wf.model_dump_json()
        with pytest.raises(ValueError):
            await service.select_memory(wf.id, ctx(), revision=wf.revision, operation_id='op1', record_ids=['m1'], mode='replace')
    asyncio.run(run())


def test_cancelled_write_preserves_unknown_outcome_and_cannot_replay(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch)
        adapter.entered, adapter.release = asyncio.Event(), asyncio.Event()
        wf = await service.sync_memory(analysis(), ctx())
        wf = await consent(service, wf)
        task = asyncio.create_task(service.run(wf.id, ctx()))
        await adapter.entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        persisted = await service.store.get(wf.id, ctx())
        assert persisted.steps[0].outcome_uncertain
        assert persisted.reconciliation_state == 'PENDING_RECONCILIATION'
        again = await service.run(wf.id, ctx())
        assert again.code == 'RECONCILIATION_REQUIRED' and len(adapter.calls) == 1
    asyncio.run(run())


def test_mode_change_preserves_successful_lookup_id_and_revises_readback(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch)
        source = analysis('update', query='đồ uống')
        wf = await service.sync_memory(source, ctx())
        wf = await service.run(wf.id, ctx())
        wf = await service.select_memory(wf.id, ctx(), revision=wf.revision, operation_id='op1', record_ids=['m1'], mode='replace')
        wf = await service.memory_readback(wf.id, ctx(), revision=wf.revision)
        old_revision, lookup_id = wf.revision, wf.memory_operations[0].lookup_operation_id
        wf = await service.sync_memory(source, ctx(), workflow_id=wf.id, modes={'op1': 'append'})
        assert wf.revision > old_revision and wf.memory_operations[0].lookup_operation_id == lookup_id
        assert wf.steps[0].state == 'SUCCEEDED'
        with pytest.raises(ValueError, match='readback'):
            await service.confirm(wf.id, ctx(), revision=wf.revision)
        wf = await consent(service, wf)
        wf = await service.run(wf.id, ctx())
        assert wf.state == 'COMPLETED' and len(adapter.calls) == 2
    asyncio.run(run())


def test_habit_is_only_a_proposal_until_readback_and_explicit_consent(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch)
        wf = await service.sync_memory(analysis('propose', 'Mỗi sáng tôi đi bộ'), ctx())
        for _ in range(2):
            wf = await service.run(wf.id, ctx())
        assert wf.state == 'WAITING_FOR_CONFIRMATION' and not adapter.calls
    asyncio.run(run())


def test_missing_backend_keeps_blocked_and_same_workflow_across_turns():
    async def run():
        service = WorkflowOrchestrator()
        source = analysis('update', query='đồ uống')
        wf = await service.sync_memory(source, ctx())
        changed = await service.sync_memory(source, ctx(), workflow_id=wf.id, modes={'op1': 'replace'})
        assert changed.id == wf.id and changed.revision == wf.revision + 1
        repeat = await service.sync_memory(source, ctx(), workflow_id=wf.id, modes={'op1': 'replace'})
        assert repeat.revision == changed.revision
        result = await service.run(wf.id, ctx())
        assert result.state == 'BLOCKED' and not any(s.result and s.result.executed for s in result.steps)
    asyncio.run(run())


def test_missing_ack_is_not_success_and_cannot_be_reexecuted(monkeypatch):
    async def run():
        service, adapter = engine(monkeypatch, ack=False)
        wf = await service.sync_memory(analysis(), ctx())
        wf = await consent(service, wf)
        wf = await service.run(wf.id, ctx())
        assert wf.state == 'BLOCKED' and wf.steps[0].outcome_uncertain
        assert not wf.steps[0].result.executed
        await service.confirm(wf.id, ctx(), revision=wf.revision)
        again = await service.run(wf.id, ctx())
        assert again.code == 'RECONCILIATION_REQUIRED' and len(adapter.calls) == 1
    asyncio.run(run())

def test_pa04_memory_update_all_five_categories_confirm_and_readback():
    from types import SimpleNamespace
    from app.personal_assistant.memory_workflow import MemoryUpdateCoordinator, _memory_type_for_update
    from app.personal_assistant.schema import Entities, Operation
    from app.services.memory_confirmation import MemoryConfirmationIssuer

    rows = [
        {'id': '1', 'owner_user_id': 'u1', 'category': 'addressing', 'memory_key': 'addressing.item.aaaaaaaaaaaaaaaa', 'content': 'gọi tôi là anh Nam', 'revision': 1, 'active': True, 'consent_to_store': True, 'consent_to_use': True},
        {'id': '2', 'owner_user_id': 'u1', 'category': 'communication_style', 'memory_key': 'communication_style.item.bbbbbbbbbbbbbbbb', 'content': 'trả lời ngắn gọn', 'revision': 1, 'active': True, 'consent_to_store': True, 'consent_to_use': True},
        {'id': '3', 'owner_user_id': 'u1', 'category': 'preference', 'memory_key': 'preference.item.cccccccccccccccc', 'content': 'uống cà phê đen', 'revision': 1, 'active': True, 'consent_to_store': True, 'consent_to_use': True},
        {'id': '4', 'owner_user_id': 'u1', 'category': 'habit', 'memory_key': 'habit.item.dddddddddddddddd', 'content': 'chạy bộ lúc 6 giờ', 'revision': 1, 'active': True, 'consent_to_store': True, 'consent_to_use': True},
        {'id': '5', 'owner_user_id': 'u1', 'category': 'personal_information', 'memory_key': 'personal_information.item.eeeeeeeeeeeeeeee', 'content': 'làm kỹ sư phần mềm', 'revision': 1, 'active': True, 'consent_to_store': True, 'consent_to_use': True},
    ]
    coord = MemoryUpdateCoordinator(confirmation_issuer=MemoryConfirmationIssuer('test-secret-1234567890'))
    writes = []

    async def fetch():
        return [dict(r) for r in rows]

    async def exec_upd(payload):
        writes.append(payload)
        for r in rows:
            if r['id'] == payload['memory_id']:
                r['content'] = payload['content']
                r['memory_key'] = _memory_type_for_update(payload['expected_memory_type'], payload['content'])
                r['revision'] += 1
        return SimpleNamespace(status='SUCCESS', backend_confirmed=True, data={'updated': True, 'memory_id': payload['memory_id'], 'content': payload['content']})

    updates = [
        ('addressing', 'gọi tôi là anh Nam', 'gọi tôi là Hoàng'),
        ('communication_style', 'trả lời ngắn gọn', 'trả lời chi tiết'),
        ('preference', 'uống cà phê đen', 'uống trà xanh'),
        ('habit', 'chạy bộ lúc 6 giờ', 'chạy bộ lúc 7 giờ'),
        ('personal_information', 'làm kỹ sư phần mềm', 'làm kiến trúc sư hệ thống'),
    ]
    for cat, old_val, new_val in updates:
        op = Operation(
            id='op1', intent='update', feature='PA-04', action='update',
            source_text=f'Chỉnh lại mục {cat}',
            entities=Entities(category=cat, target_query=old_val, content=new_val),
        )
        prep = asyncio.run(coord.prepare_update(
            owner_user_id='u1', device_id='d1', session_id='s1',
            operation=op, fetch_records=fetch, consent_granted=True,
        ))
        assert prep['status'] == 'CONFIRM_REQUIRED'
        assert prep['before'] == old_val and prep['after'] == new_val
        res = asyncio.run(coord.confirm_update(
            owner_user_id='u1', device_id='d1', session_id='s1',
            pending_id=prep['pending_id'], execute_update=exec_upd, consent_granted=True,
        ))
        assert res['status'] == 'SUCCESS' and res['content'] == new_val
    assert len(writes) == 5 and len(rows) == 5  # Updated in place, never created new rows


def test_pa04_memory_update_edge_cases_security_and_readback_mismatch():
    from types import SimpleNamespace
    from app.personal_assistant.memory_workflow import MemoryUpdateCoordinator
    from app.personal_assistant.schema import Entities, Operation
    from app.services.memory_confirmation import MemoryConfirmationIssuer

    now = {'t': 100.0}
    rows = [
        {'id': '10', 'owner_user_id': 'u1', 'category': 'preference', 'memory_key': 'preference.item.1111111111111111', 'content': 'uống cà phê đen', 'revision': 1, 'active': True, 'consent_to_store': True},
        {'id': '11', 'owner_user_id': 'u1', 'category': 'preference', 'memory_key': 'preference.item.2222222222222222', 'content': 'uống cà phê sữa', 'revision': 1, 'active': True, 'consent_to_store': True},
        {'id': '12', 'owner_user_id': 'u2', 'category': 'preference', 'memory_key': 'preference.item.3333333333333333', 'content': 'bí mật người khác', 'revision': 1, 'active': True, 'consent_to_store': True},
        {'id': '13', 'owner_user_id': 'u1', 'category': 'habit', 'memory_key': 'habit.item.4444444444444444', 'content': 'đọc sách tối', 'deleted_at': '2026-12-01T00:00:00Z'},
    ]
    coord = MemoryUpdateCoordinator(
        confirmation_issuer=MemoryConfirmationIssuer('test-secret-1234567890'),
        ttl_seconds=60.0, clock=lambda: now['t'],
    )

    async def fetch():
        return [dict(r) for r in rows]

    # 1. Missing/revoked consent -> fail-closed
    op_ok = Operation(id='op1', intent='update', feature='PA-04', action='update', source_text='Đổi',
                            entities=Entities(category='preference', target_query='uống cà phê đen', content='uống trà'))
    assert asyncio.run(coord.prepare_update(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_ok, fetch_records=fetch, consent_granted=None,
    ))['status'] == 'CONSENT_REQUIRED'

    # 2. Ambiguous -> disambiguate; not found; deleted; other user; missing/invalid/no-op content
    op_amb = Operation(id='op1', intent='update', feature='PA-04', action='update', source_text='Đổi',
                             entities=Entities(category='preference', target_query='uống cà phê', content='uống trà'))
    assert asyncio.run(coord.prepare_update(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_amb, fetch_records=fetch, consent_granted=True,
    ))['status'] == 'DISAMBIGUATE'

    for target, content, expected in (
        ('không tồn tại', 'mới', 'NOT_FOUND'),
        ('đọc sách tối', 'mới', 'NOT_FOUND'),
        ('bí mật người khác', 'mới', 'NOT_FOUND'),
        ('uống cà phê đen', None, 'MISSING_CONTENT'),
        ('uống cà phê đen', 'x' * 121, 'INVALID_CONTENT'),
        ('uống cà phê đen', 'uống cà phê đen', 'NO_CHANGE'),
    ):
        op = Operation(id='op1', intent='update', feature='PA-04', action='update', source_text='Đổi',
                             entities=Entities(target_query=target, content=content))
        assert asyncio.run(coord.prepare_update(
            owner_user_id='u1', device_id='d1', session_id='s1', operation=op, fetch_records=fetch, consent_granted=True,
        ))['status'] == expected

    # 3. Modify before confirm invalidates old pending; cross-session confirm rejected; cancel does not write
    p1 = asyncio.run(coord.prepare_update(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_ok, fetch_records=fetch, consent_granted=True,
    ))
    op_rev = Operation(id='op1', intent='update', feature='PA-04', action='update', source_text='Đổi lại',
                             entities=Entities(content='uống nước ép'))
    p2 = asyncio.run(coord.prepare_update(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_rev, fetch_records=fetch, consent_granted=True,
    ))
    assert p2['status'] == 'CONFIRM_REQUIRED' and p2['pending_id'] != p1['pending_id'] and p2['after'] == 'uống nước ép'
    assert asyncio.run(coord.confirm_update(
        owner_user_id='u1', device_id='d1', session_id='s-other', pending_id=p2['pending_id'],
        execute_update=lambda p: asyncio.sleep(0), consent_granted=True,
    ))['status'] == 'NOT_FOUND'
    assert coord.cancel_pending(owner_user_id='u1', device_id='d1', session_id='s1')['status'] == 'CANCELLED'

    # 4. Expired pending, replay, conflict (stale revision), readback mismatch (UNVERIFIED)
    p3 = asyncio.run(coord.prepare_update(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_ok, fetch_records=fetch, consent_granted=True,
    ))
    now['t'] += 120.0
    assert asyncio.run(coord.confirm_update(
        owner_user_id='u1', device_id='d1', session_id='s1', pending_id=p3['pending_id'],
        execute_update=lambda p: asyncio.sleep(0), consent_granted=True,
    ))['status'] == 'EXPIRED'

    p4 = asyncio.run(coord.prepare_update(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_ok, fetch_records=fetch, consent_granted=True,
    ))
    res_conf = asyncio.run(coord.confirm_update(
        owner_user_id='u1', device_id='d1', session_id='s1', pending_id=p4['pending_id'],
        execute_update=lambda p: asyncio.sleep(0, result=SimpleNamespace(status='CONFLICT', backend_confirmed=False)),
        consent_granted=True,
    ))
    assert res_conf['status'] == 'CONFLICT'
    # Replay same pending_id -> rejected
    assert asyncio.run(coord.confirm_update(
        owner_user_id='u1', device_id='d1', session_id='s1', pending_id=p4['pending_id'],
        execute_update=lambda p: asyncio.sleep(0), consent_granted=True,
    ))['status'] == 'NOT_FOUND'

    p5 = asyncio.run(coord.prepare_update(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_ok, fetch_records=fetch, consent_granted=True,
    ))
    res_unv = asyncio.run(coord.confirm_update(
        owner_user_id='u1', device_id='d1', session_id='s1', pending_id=p5['pending_id'],
        execute_update=lambda p: asyncio.sleep(0, result=SimpleNamespace(
            status='UNAVAILABLE', backend_confirmed=False, data={'write_attempted': True, 'readback_verified': False},
        )),
        consent_granted=True,
    ))
    assert res_unv['status'] == 'UNVERIFIED'


def test_pa04_memory_delete_all_five_categories_context_invalidation_and_revoked_consent():
    from types import SimpleNamespace
    from app.personal_assistant.memory_workflow import MemoryMutationCoordinator
    from app.personal_assistant.schema import Entities, Operation
    from app.services.memory_confirmation import MemoryConfirmationIssuer

    rows = [
        {'id': '201', 'owner_user_id': 'u1', 'category': 'addressing', 'memory_key': 'addressing.item.aaaaaaaaaaaaaaaa', 'content': 'gọi tôi là anh Nam', 'revision': 1, 'active': True, 'consent_to_store': True},
        {'id': '202', 'owner_user_id': 'u1', 'category': 'communication_style', 'memory_key': 'communication_style.item.bbbbbbbbbbbbbbbb', 'content': 'trả lời ngắn gọn', 'revision': 1, 'active': True, 'consent_to_store': True},
        {'id': '203', 'owner_user_id': 'u1', 'category': 'preference', 'memory_key': 'preference.item.cccccccccccccccc', 'content': 'uống cà phê đen', 'revision': 1, 'active': True, 'consent_to_store': True},
        {'id': '204', 'owner_user_id': 'u1', 'category': 'habit', 'memory_key': 'habit.item.dddddddddddddddd', 'content': 'chạy bộ lúc 6 giờ', 'revision': 1, 'active': True, 'consent_to_store': True},
        {'id': '205', 'owner_user_id': 'u1', 'category': 'personal_information', 'memory_key': 'personal_information.item.eeeeeeeeeeeeeeee', 'content': 'làm kỹ sư phần mềm', 'revision': 1, 'active': True, 'consent_to_store': True},
        # Revoked consent record: user still retains right to delete their own data
        {'id': '206', 'owner_user_id': 'u1', 'category': 'preference', 'memory_key': 'preference.item.ffffffffffffffff', 'content': 'thích nghe nhạc jazz', 'active': False, 'consent_revoked_at': '2026-12-01T00:00:00Z', 'consent_to_store': False},
        # Untouched record belonging to u1
        {'id': '207', 'owner_user_id': 'u1', 'category': 'preference', 'memory_key': 'preference.item.9999999999999999', 'content': 'thích đọc sách', 'active': True, 'consent_to_store': True},
    ]
    coord = MemoryMutationCoordinator(confirmation_issuer=MemoryConfirmationIssuer('test-secret-1234567890'))
    deleted_ids = []
    cache_cleared = []

    async def fetch():
        return [dict(r) for r in rows]

    async def exec_del(payload):
        deleted_ids.append(payload['memory_id'])
        for r in rows:
            if r['id'] == payload['memory_id']:
                r['deleted_at'] = '2026-12-02T00:00:00Z'
                r['active'] = False
        return SimpleNamespace(status='SUCCESS', backend_confirmed=True, data={'deleted': True, 'memory_id': payload['memory_id']})

    targets = [
        ('addressing', 'gọi tôi là anh Nam', True),
        ('communication_style', 'trả lời ngắn gọn', True),
        ('preference', 'uống cà phê đen', True),
        ('habit', 'chạy bộ lúc 6 giờ', True),
        ('personal_information', 'làm kỹ sư phần mềm', True),
        ('preference', 'thích nghe nhạc jazz', False),  # revoked consent
    ]
    for cat, val, consent_flag in targets:
        op = Operation(
            id='op1', intent='delete', feature='PA-04', action='delete',
            source_text=f'Quên thông tin {val} giúp tôi',
            entities=Entities(category=cat, target_query=val),
        )
        prep = asyncio.run(coord.prepare_delete(
            owner_user_id='u1', device_id='d1', session_id='s1',
            operation=op, fetch_records=fetch, consent_granted=consent_flag,
        ))
        assert prep['status'] == 'CONFIRM_REQUIRED' and prep['operation'] == 'memory.delete'
        res = asyncio.run(coord.confirm_delete(
            owner_user_id='u1', device_id='d1', session_id='s1',
            pending_id=prep['pending_id'], execute_delete=exec_del,
            on_deleted=lambda mid: cache_cleared.append(mid),
        ))
        assert res['status'] == 'SUCCESS'
        # Deleted memory invalidated from selection store (never reused from cache)
        entry = coord.selection_store.get('u1', 'd1', 's1')
        assert entry is None or (entry.last_resolved is None or entry.last_resolved.memory_id != prep['memory_id'])

    assert len(deleted_ids) == 6 and len(cache_cleared) == 6
    # Unrelated memory 207 remains intact
    assert any(r['id'] == '207' and not r.get('deleted_at') for r in rows)
    # Deleting already-deleted record returns NOT_FOUND
    op_again = Operation(id='op1', intent='delete', feature='PA-04', action='delete',
                               source_text='Xóa lại', entities=Entities(category='preference', target_query='uống cà phê đen'))
    assert asyncio.run(coord.prepare_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_again, fetch_records=fetch,
    ))['status'] == 'NOT_FOUND'


def test_pa04_memory_delete_security_cross_operation_and_errors():
    from types import SimpleNamespace
    from app.personal_assistant.memory_workflow import MemoryMutationCoordinator
    from app.personal_assistant.schema import Entities, Operation
    from app.services.memory_confirmation import MemoryConfirmationIssuer

    now = {'t': 200.0}
    rows = [
        {'id': '301', 'owner_user_id': 'u1', 'category': 'preference', 'memory_key': 'preference.item.1111111111111111', 'content': 'uống cà phê đen', 'active': True, 'consent_to_store': True},
        {'id': '302', 'owner_user_id': 'u1', 'category': 'preference', 'memory_key': 'preference.item.2222222222222222', 'content': 'uống cà phê sữa', 'active': True, 'consent_to_store': True},
        {'id': '303', 'owner_user_id': 'u2', 'category': 'preference', 'memory_key': 'preference.item.3333333333333333', 'content': 'của người khác', 'active': True, 'consent_to_store': True},
    ]
    coord = MemoryMutationCoordinator(
        confirmation_issuer=MemoryConfirmationIssuer('test-secret-1234567890'),
        ttl_seconds=60.0, clock=lambda: now['t'],
    )

    async def fetch():
        return [dict(r) for r in rows]

    # 1. Ambiguous -> disambiguate -> select #1 -> reject (no write)
    op_amb = Operation(id='op1', intent='delete', feature='PA-04', action='delete', source_text='Xóa cà phê',
                             entities=Entities(category='preference', target_query='uống cà phê'))
    assert asyncio.run(coord.prepare_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_amb, fetch_records=fetch,
    ))['status'] == 'DISAMBIGUATE'
    sel = asyncio.run(coord.select_and_prepare_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', index=1, fetch_records=fetch,
    ))
    assert sel['status'] == 'CONFIRM_REQUIRED'
    assert coord.cancel_pending(owner_user_id='u1', device_id='d1', session_id='s1')['status'] == 'CANCELLED'

    # 2. Cross-operation protection: UPDATE pending cannot be confirmed via confirm_delete & vice versa
    op_upd = Operation(id='op1', intent='update', feature='PA-04', action='update', source_text='Đổi',
                             entities=Entities(category='preference', target_query='uống cà phê đen', content='uống trà'))
    p_upd = asyncio.run(coord.prepare_update(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_upd, fetch_records=fetch, consent_granted=True,
    ))
    assert asyncio.run(coord.confirm_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', pending_id=p_upd['pending_id'],
        execute_delete=lambda p: asyncio.sleep(0),
    ))['status'] == 'CONFLICT'

    # 3. Switching target to DELETE invalidates old UPDATE pending; cross-session confirm rejected
    op_del = Operation(id='op1', intent='delete', feature='PA-04', action='delete', source_text='Xóa',
                             entities=Entities(category='preference', target_query='uống cà phê đen'))
    p_del = asyncio.run(coord.prepare_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_del, fetch_records=fetch,
    ))
    assert asyncio.run(coord.confirm_update(
        owner_user_id='u1', device_id='d1', session_id='s1', pending_id=p_del['pending_id'],
        execute_update=lambda p: asyncio.sleep(0), consent_granted=True,
    ))['status'] == 'CONFLICT'
    assert asyncio.run(coord.confirm_delete(
        owner_user_id='u1', device_id='d1', session_id='s-other', pending_id=p_del['pending_id'],
        execute_delete=lambda p: asyncio.sleep(0),
    ))['status'] == 'NOT_FOUND'

    # 4. Expired pending, stale conflict, unverified readback, wrong owner
    now['t'] += 120.0
    assert asyncio.run(coord.confirm_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', pending_id=p_del['pending_id'],
        execute_delete=lambda p: asyncio.sleep(0),
    ))['status'] == 'EXPIRED'

    p_del2 = asyncio.run(coord.prepare_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_del, fetch_records=fetch,
    ))
    assert asyncio.run(coord.confirm_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', pending_id=p_del2['pending_id'],
        execute_delete=lambda p: asyncio.sleep(0, result=SimpleNamespace(
            status='UNAVAILABLE', backend_confirmed=False, data={'write_attempted': True, 'readback_verified': False},
        )),
    ))['status'] == 'UNVERIFIED'

    op_other = Operation(id='op1', intent='delete', feature='PA-04', action='delete', source_text='Xóa',
                               entities=Entities(category='preference', target_query='của người khác'))
    assert asyncio.run(coord.prepare_delete(
        owner_user_id='u1', device_id='d1', session_id='s1', operation=op_other, fetch_records=fetch,
    ))['status'] == 'NOT_FOUND'


