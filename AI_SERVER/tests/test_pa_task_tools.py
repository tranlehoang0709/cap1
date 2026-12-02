import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import httpx
import pytest

from app.personal_assistant.backend_schedule import BackendScheduleAdapter, _report_window
from app.personal_assistant.tool_boundary import ToolCall, ToolExecutionBoundary, TrustedToolContext
from app.personal_assistant.tool_registry import get_tool


def _ctx(allowed):
    return TrustedToolContext(
        user_id='42',
        session_id='sess-pa-1',
        correlation_id='corr-1',
        delegation_token='delegation-jwt-token',
        device_id='dev-1',
        dialogue_ready=True,
        allowed_tools=frozenset(allowed),
    )


_ORIG_ASYNC_CLIENT = httpx.AsyncClient


def _mock_client(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    real_client = _ORIG_ASYNC_CLIENT

    def factory(*args, **kwargs):
        kwargs['transport'] = transport
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, 'AsyncClient', factory)


def test_pa15_pa18_pa22_registered_available_and_readonly():
    for tool_id, pa_code in (
        ('task.unfinished_query', 'PA-15'),
        ('report.generate', 'PA-18'),
        ('deadline.query', 'PA-22'),
    ):
        spec = get_tool(tool_id)
        assert spec is not None
        assert spec.status == 'AVAILABLE'
        assert spec.access == 'READ'
        assert pa_code in spec.pa_codes


def test_pa15_unfinished_query_filters_completed_and_handles_empty(monkeypatch):
    captured = []

    def handler(request: httpx.Request):
        captured.append((request.url.path, dict(request.url.params), dict(request.headers)))
        if 'empty' in request.url.params.get('session_id', ''):
            return httpx.Response(200, json={'events': [], 'tasks': []})
        return httpx.Response(
            200,
            json={
                'events': [],
                'tasks': [
                    {
                        'id': 101,
                        'title': 'Nộp báo cáo đồ án',
                        'status': 'pending',
                        'priority': 'HIGH',
                        'due_at': '2026-12-02T10:00:00Z',
                        'progress_percent': 20,
                    },
                    {
                        'id': 102,
                        'title': 'Đã hoàn thành không được lọt',
                        'status': 'completed',
                        'priority': 'LOW',
                    },
                    {
                        'id': 103,
                        'title': 'Ôn tập thuyết trình',
                        'status': 'in_progress',
                        'priority': 'MEDIUM',
                        'progress_percent': 50,
                    },
                ],
            },
        )

    _mock_client(monkeypatch, handler)
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token')
    boundary = ToolExecutionBoundary(adapter)

    call = ToolCall(
        operation_id='op1',
        tool_id='task.unfinished_query',
        feature='PA-15',
        arguments={'query': 'Tôi còn công việc nào chưa làm?', 'timezone': 'Asia/Ho_Chi_Minh'},
    )
    res = asyncio.run(boundary.execute(call, _ctx({'task.unfinished_query'})))
    assert res.status == 'SUCCESS'
    assert res.executed is True
    assert len(res.data['items']) == 2
    assert [i['id'] for i in res.data['items']] == ['101', '103']
    assert res.data['items'][0]['priority'] == 'HIGH'
    assert 'Nộp báo cáo đồ án' in res.data['summary']
    assert captured[0][0] == '/internal/tool-execution/assistant-summary'
    assert captured[0][1]['mode'] == 'incomplete'
    assert captured[0][2]['x-ai-tool-service'] == 'svc-token'

    empty_ctx = TrustedToolContext(
        user_id='42',
        session_id='empty-sess',
        correlation_id='corr-2',
        delegation_token='delegation-jwt-token',
        dialogue_ready=True,
        allowed_tools=frozenset({'task.unfinished_query'}),
    )
    res_empty = asyncio.run(boundary.execute(call, empty_ctx))
    assert res_empty.status == 'SUCCESS'
    assert res_empty.data['items'] == []
    assert 'không có công việc' in res_empty.data['summary'].lower()


def test_pa18_report_window_monday_start_and_execution(monkeypatch):
    # Wednesday 2026-12-02 10:00 Asia/Ho_Chi_Minh -> week starts Monday 2026-11-30 00:00 +07:00
    now_vn = datetime(2026, 12, 2, 10, 0, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')).astimezone(timezone.utc)
    period, tz_name, start_utc, end_utc = _report_window(
        {'query': 'Tuần này tôi đã hoàn thành bao nhiêu công việc?', 'timezone': 'Asia/Ho_Chi_Minh'},
        now_vn,
    )
    assert period == 'week'
    assert tz_name == 'Asia/Ho_Chi_Minh'
    assert start_utc.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%Y-%m-%d %H:%M') == '2026-11-30 00:00'
    assert end_utc.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%Y-%m-%d %H:%M') == '2026-12-07 00:00'

    def handler(request: httpx.Request):
        assert request.url.path == '/internal/tool-execution/assistant-report'
        assert 'from' in request.url.params and 'to' in request.url.params
        return httpx.Response(
            200,
            json={
                'items': [{'id': '1', 'status': 'completed'}, {'id': '2', 'status': 'pending'}],
                'total_tasks': 2,
                'completed_tasks': 1,
                'incomplete_tasks': 1,
                'completion_percent': 50,
            },
        )

    _mock_client(monkeypatch, handler)
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token')
    boundary = ToolExecutionBoundary(adapter)
    call = ToolCall(
        operation_id='op1',
        tool_id='report.generate',
        feature='PA-18',
        arguments={'query': 'Tổng kết tiến độ công việc tuần này.', 'timezone': 'Asia/Ho_Chi_Minh'},
    )
    res = asyncio.run(boundary.execute(call, _ctx({'report.generate'})))
    assert res.status == 'SUCCESS'
    assert res.data['total_tasks'] == 2
    assert res.data['completed_tasks'] == 1
    assert res.data['incomplete_tasks'] == 1
    assert res.data['completion_percent'] == 50
    assert res.data['source_ids'] == ['1', '2']
    assert '50%' in res.data['content']


def test_pa22_deadline_query_overdue_and_upcoming_dedup(monkeypatch):
    now = datetime.now(timezone.utc)
    overdue_iso = (now - timedelta(hours=3)).isoformat()
    soon_iso = (now + timedelta(hours=12)).isoformat()

    def handler(request: httpx.Request):
        mode = request.url.params.get('mode')
        if mode == 'overdue':
            return httpx.Response(
                200,
                json={
                    'events': [],
                    'tasks': [
                        {'id': '201', 'title': 'Task quá hạn', 'status': 'pending', 'priority': 'HIGH', 'due_at': overdue_iso},
                        {'id': '202', 'title': 'Task xong', 'status': 'completed', 'due_at': overdue_iso},
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                'events': [],
                'tasks': [
                    {'id': '201', 'title': 'Task quá hạn', 'status': 'pending', 'priority': 'HIGH', 'due_at': overdue_iso},
                    {'id': '203', 'title': 'Task sắp đến hạn', 'status': 'in_progress', 'priority': 'MEDIUM', 'due_at': soon_iso},
                ],
            },
        )

    _mock_client(monkeypatch, handler)
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token')
    boundary = ToolExecutionBoundary(adapter)

    call = ToolCall(
        operation_id='op1',
        tool_id='deadline.query',
        feature='PA-22',
        arguments={'query': 'Trong ba ngày tới tôi có deadline nào và có việc quá hạn không?', 'timezone': 'Asia/Ho_Chi_Minh'},
    )
    res = asyncio.run(boundary.execute(call, _ctx({'deadline.query'})))
    assert res.status == 'SUCCESS'
    assert [i['id'] for i in res.data['items']] == ['201', '203']
    assert res.data['items'][0]['deadline_state'] == 'overdue'
    assert res.data['items'][1]['deadline_state'] == 'within_1_day'


@pytest.mark.parametrize(
    ('http_status', 'expected_status'),
    [(401, 'FORBIDDEN'), (403, 'FORBIDDEN'), (404, 'NOT_FOUND'), (409, 'CONFLICT'), (500, 'UNAVAILABLE')],
)
def test_pa_task_tools_error_handling_and_auth_boundary(monkeypatch, http_status, expected_status):
    def handler(request: httpx.Request):
        return httpx.Response(http_status, json={'message': 'error'})

    _mock_client(monkeypatch, handler)
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token')
    boundary = ToolExecutionBoundary(adapter)
    call = ToolCall(
        operation_id='op1',
        tool_id='task.unfinished_query',
        feature='PA-15',
        arguments={'query': 'Hôm nay tôi còn việc gì?', 'timezone': 'Asia/Ho_Chi_Minh'},
    )
    res = asyncio.run(boundary.execute(call, _ctx({'task.unfinished_query'})))
    assert res.status == expected_status
    assert res.executed is False

    # Unauthorized tool not in allowed_tools must be blocked before any Backend call
    blocked = asyncio.run(boundary.execute(call, _ctx(set())))
    assert blocked.status == 'FORBIDDEN'
    assert blocked.executed is False


def test_pa_task_tools_timeout_maps_to_timeout(monkeypatch):
    def handler(request: httpx.Request):
        raise httpx.ReadTimeout('timed out')

    _mock_client(monkeypatch, handler)
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token')
    boundary = ToolExecutionBoundary(adapter)
    call = ToolCall(
        operation_id='op1',
        tool_id='report.generate',
        feature='PA-18',
        arguments={'query': 'Báo cáo công việc hôm nay.', 'timezone': 'Asia/Ho_Chi_Minh'},
    )
    res = asyncio.run(boundary.execute(call, _ctx({'report.generate'})))
    assert res.status == 'TIMEOUT'
    assert res.executed is False


def test_dialogue_and_workflow_orchestrator_route_pa15_pa18_pa22(monkeypatch):
    """Verify PA-15, PA-18, PA-22 are planned and dispatched via DialogueManager + WorkflowOrchestrator."""
    import json
    from app.models.llm import ConversationKey, ProviderDelta, ProviderDone
    from app.personal_assistant.dialogue import DialogueManager
    from app.personal_assistant.understanding import IntentUnderstanding
    from app.personal_assistant.workflow import WorkflowOrchestrator, WorkflowStore

    def backend_handler(request: httpx.Request):
        if request.url.path == '/internal/tool-execution/assistant-report':
            return httpx.Response(200, json={
                'items': [{'id': '11', 'status': 'completed'}],
                'total_tasks': 1, 'completed_tasks': 1, 'incomplete_tasks': 0, 'completion_percent': 100,
            })
        return httpx.Response(200, json={
            'events': [],
            'tasks': [{'id': '9', 'title': 'Ôn tập chương 3', 'status': 'pending', 'priority': 'HIGH', 'due_at': '2026-12-02T09:00:00Z'}],
        })

    _mock_client(monkeypatch, backend_handler)

    class MockUnderstandingAdapter:
        async def discover_model(self):
            return 'mock-llm'

        async def stream(self, request, context, *, response_schema):
            t = request.transcript
            if 'báo cáo' in t.lower():
                feat, act = 'PA-18', 'query'
            elif 'hạn' in t.lower():
                feat, act = 'PA-22', 'query'
            else:
                feat, act = 'PA-15', 'query'
            payload = {
                'scope': 'pa',
                'operations': [{
                    'id': 'op1', 'intent': t, 'feature': feat, 'action': act,
                    'source_text': t, 'entities': {},
                }],
            }
            yield ProviderDelta(json.dumps(payload, ensure_ascii=False))
            yield ProviderDone(True, 'completed')

    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token')
    workflows = WorkflowOrchestrator(ToolExecutionBoundary(adapter), WorkflowStore())
    dialogue = DialogueManager(IntentUnderstanding(MockUnderstandingAdapter()), workflows)
    key = ConversationKey('42', 'sess-pa-1', 'dev-1')
    trusted = _ctx({'task.unfinished_query', 'report.generate', 'deadline.query'})

    from dataclasses import replace
    for utterance, expected_tool in (
        ('Tôi còn công việc nào chưa làm?', 'task.unfinished_query'),
        ('Báo cáo công việc hôm nay.', 'report.generate'),
        ('Tôi có công việc nào quá hạn không?', 'deadline.query'),
    ):
        state = asyncio.run(dialogue.turn(
            utterance, key=key, timezone='Asia/Ho_Chi_Minh', context=None, trusted_context=trusted,
        ))
        assert state.workflow_id is not None and state.workflow_status == 'READY', f'{utterance} -> {state}'
        run_ctx = replace(trusted, correlation_id=state.correlation_id)
        wf = asyncio.run(workflows.run(state.workflow_id, run_ctx))
        assert wf.state == 'COMPLETED'
        assert wf.steps[0].call.tool_id == expected_tool
        assert wf.steps[0].result is not None and wf.steps[0].result.status == 'SUCCESS'


def _pa10_update_harness(monkeypatch, *, tasks_by_id, resolve_map, update_confirm_override=None,
                         readback_override=None, update_prepare_status=200, update_confirm_status=200,
                         plans=None, plan_status=200):
    calls = []
    pending_store = {}
    counter = {'n': 0}

    def handler(request: httpx.Request):
        import json
        path = request.url.path
        body = json.loads(request.content.decode()) if request.content else {}
        calls.append((request.method, path, dict(request.url.params), body))
        if path == '/internal/tool-execution/assistant-plan-progress' and request.method == 'GET':
            if plan_status != 200:
                return httpx.Response(plan_status, json={'error': 'PLAN_ERROR'})
            return httpx.Response(200, json={'plans': plans if plans is not None else []})
        if path == '/internal/tool-execution/tasks/resolve':
            ref = body.get('reference', '').casefold()
            matches = resolve_map.get(ref, [])
            if len(matches) > 1:
                return httpx.Response(409, json={'error': 'AMBIGUOUS_TASK_REFERENCE', 'candidates': matches})
            if not matches:
                return httpx.Response(404, json={'error': 'NOT_FOUND'})
            return httpx.Response(200, json={'items': [matches[0]], 'total': 1})
        if path == '/internal/tool-execution/tasks' and request.method == 'GET':
            tid = request.url.params.get('task_id')
            if tid is None:
                own = [t for t in tasks_by_id.values() if t.get('user_id') == '42']
                return httpx.Response(200, json={'items': own, 'total': len(own)})
            if readback_override is not None and tid in readback_override:
                return readback_override[tid]()
            task = tasks_by_id.get(tid)
            if not task:
                return httpx.Response(404, json={'error': 'NOT_FOUND'})
            if task.get('user_id') != '42':
                return httpx.Response(403, json={'error': 'FORBIDDEN'})
            return httpx.Response(200, json={'items': [task], 'total': 1})
        if path == '/internal/tool-execution/tasks/update-prepare':
            if update_prepare_status != 200:
                return httpx.Response(update_prepare_status, json={'error': 'PREPARE_FAILED'})
            tid = body['task_id']
            task = tasks_by_id.get(tid)
            if not task:
                return httpx.Response(404, json={'error': 'NOT_FOUND'})
            if task.get('user_id') != '42':
                return httpx.Response(403, json={'error': 'FORBIDDEN'})
            if task['version'] != body['expected_version']:
                return httpx.Response(409, json={'error': 'VERSION_CONFLICT'})
            counter['n'] += 1
            pid = f"00000000-0000-4000-8000-{counter['n']:012d}"
            action_scope = body.get('action') or ('priority' if 'priority' in body else 'update')
            pending_store[pid] = {'task_id': tid, 'scope': action_scope,
                                  'changes': {k: v for k, v in body.items()
                                              if k in ('title', 'description', 'due_at', 'status', 'action', 'priority')},
                                  'used': False}
            return httpx.Response(200, json={'pending_id': pid, 'payload_hash': 'a' * 64,
                                             'expires_at': '2026-12-02T12:00:00Z'})
        if path == '/internal/tool-execution/tasks/update-confirm':
            if update_confirm_status != 200:
                return httpx.Response(update_confirm_status, json={'error': 'CONFIRM_FAILED'})
            if update_confirm_override is not None:
                return update_confirm_override(body, pending_store, tasks_by_id)
            pid = body['pending_id']
            req_scope = body.get('action') or 'update'
            entry = pending_store.get(pid)
            if not entry or entry['used'] or entry['scope'] != req_scope:
                return httpx.Response(409, json={'error': 'EXPIRED_OR_USED'})
            entry['used'] = True
            task = tasks_by_id[entry['task_id']]
            if req_scope == 'priority':
                task['priority'] = entry['changes']['priority']
                return httpx.Response(200, json=task)
            if req_scope == 'cancel':
                task['status'] = 'cancelled'
                return httpx.Response(200, json=task)
            if req_scope == 'delete':
                tasks_by_id.pop(entry['task_id'], None)
                return httpx.Response(200, json={'success': True, 'id': entry['task_id'], 'deleted': True})
            for k, v in entry['changes'].items():
                if k == 'status':
                    task['status'] = v
                    task['progress_percent'] = 100 if v == 'completed' else 0
                else:
                    task[k] = None if k == 'description' and v == '' else v
            return httpx.Response(200, json=task)
        return httpx.Response(404, json={})

    _mock_client(monkeypatch, handler)
    return calls


class _FakeReqCtx:
    async def run(self, fn):
        res = fn()
        return await res if asyncio.iscoroutine(res) else res


def test_pa10_task_update_single_multi_before_after_and_readback(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import (
        Entities, Operation, Temporal,
    )

    ver = 'a' * 64
    tasks = {
        '10': {
            'id': '10', 'user_id': '42', 'title': 'Nộp báo cáo',
            'description': 'Bản nháp cũ', 'status': 'pending',
            'due_at': '2026-12-03T02:00:00+00:00', 'version': ver, 'subtasks': [],
        },
    }
    calls = _pa10_update_harness(monkeypatch, tasks_by_id=tasks, resolve_map={'nộp báo cáo': [tasks['10']]})
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'task.update'})
    rc = _FakeReqCtx()

    op = Operation(
        id='op1', intent='update', feature='PA-10', action='update',
        source_text='Cập nhật công việc Nộp báo cáo: đổi tên thành Báo cáo quý 2, mô tả là Gửi cho sếp, hạn ngày 05/12/2026 lúc 10 giờ',
        entities=Entities(
            target_query='Nộp báo cáo',
            title='Báo cáo quý 2',
            content='Gửi cho sếp',
            deadline=Temporal(raw='ngày 05/12/2026 lúc 10 giờ', date='2026-12-05', time='10:00'),
        ),
    )
    prompt = asyncio.run(wf.start_task_update(op.source_text, ctx, adapter, rc, operation=op))
    assert 'từ Nộp báo cáo thành Báo cáo quý 2' in prompt
    assert 'từ Bản nháp cũ thành Gửi cho sếp' in prompt
    assert 'từ 2026-12-03 lúc 09:00 sang 2026-12-05 lúc 10:00' in prompt
    assert 'đồng ý' in prompt.lower()

    # Confirm executes update-confirm AND explicit GET readback; reminder fields are never sent.
    reply = asyncio.run(wf.continue_task_creation('Đồng ý', ctx, adapter, rc, other_pending=False))
    assert 'Đã cập nhật công việc Báo cáo quý 2' in reply
    paths = [c[1] for c in calls]
    assert '/internal/tool-execution/tasks/update-prepare' in paths
    assert '/internal/tool-execution/tasks/update-confirm' in paths
    assert paths[-1] == '/internal/tool-execution/tasks'
    prep_body = [c[3] for c in calls if c[1] == '/internal/tool-execution/tasks/update-prepare'][0]
    assert set(prep_body.keys()) == {'task_id', 'expected_version', 'title', 'description', 'due_at'}


def test_pa10_task_update_modify_before_confirm_and_reject(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation

    ver = 'b' * 64
    tasks = {
        '20': {
            'id': '20', 'user_id': '42', 'title': 'Gọi khách hàng',
            'description': None, 'status': 'pending',
            'due_at': '2026-12-04T03:00:00+00:00', 'version': ver, 'subtasks': [],
        },
    }
    calls = _pa10_update_harness(monkeypatch, tasks_by_id=tasks, resolve_map={'gọi khách hàng': [tasks['20']]})
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'task.update'})
    rc = _FakeReqCtx()

    op1 = Operation(
        id='op1', intent='update', feature='PA-10', action='update',
        source_text='Chỉnh tiêu đề mục Gọi khách hàng sang Gọi đối tác nhé',
        entities=Entities(target_query='Gọi khách hàng', title='Gọi đối tác'),
    )
    p1 = asyncio.run(wf.start_task_update(op1.source_text, ctx, adapter, rc, operation=op1))
    assert 'từ Gọi khách hàng thành Gọi đối tác' in p1

    # User changes mind before confirming (via Gemma Operation) -> re-prepares, does NOT call update-confirm yet
    op2 = Operation(
        id='op2', intent='update', feature='PA-10', action='update',
        source_text='Thôi sửa lại thành Gọi đối tác VIP đi',
        entities=Entities(title='Gọi đối tác VIP'),
    )
    p2 = asyncio.run(wf.start_task_update(op2.source_text, ctx, adapter, rc, operation=op2))
    assert 'từ Gọi khách hàng thành Gọi đối tác VIP' in p2
    assert not any(c[1] == '/internal/tool-execution/tasks/update-confirm' for c in calls)

    # User rejects -> cancels draft, never calls update-confirm
    cancel_reply = asyncio.run(wf.continue_task_creation('Không, hủy đi', ctx, adapter, rc, other_pending=False))
    assert 'Đã hủy' in cancel_reply
    assert not any(c[1] == '/internal/tool-execution/tasks/update-confirm' for c in calls)


def test_pa10_task_update_ambiguous_not_found_and_missing_info(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow

    ver = 'c' * 64
    c1 = {'id': '31', 'user_id': '42', 'title': 'Họp nhóm', 'status': 'pending', 'due_at': '2026-12-03T02:00:00+00:00', 'version': ver, 'subtasks': []}
    c2 = {'id': '32', 'user_id': '42', 'title': 'Họp nhóm', 'status': 'pending', 'due_at': '2026-12-04T02:00:00+00:00', 'version': ver, 'subtasks': []}
    tasks = {'31': c1, '32': c2}
    _pa10_update_harness(monkeypatch, tasks_by_id=tasks, resolve_map={'họp nhóm': [c1, c2]})
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'task.update'})
    rc = _FakeReqCtx()

    # Ambiguous duplicate names -> asks user to pick ordinal
    amb = asyncio.run(wf.start_task_update('Đổi tên công việc Họp nhóm thành Họp sprint', ctx, adapter, rc))
    assert 'Nhiều công việc phù hợp' in amb
    sel = asyncio.run(wf.continue_task_creation('Số 2', ctx, adapter, rc, other_pending=False))
    assert 'từ Họp nhóm thành Họp sprint' in sel
    asyncio.run(wf.continue_task_creation('Hủy', ctx, adapter, rc, other_pending=False))

    # Not found
    nf = asyncio.run(wf.start_task_update('Đổi tên công việc Không tồn tại thành Mới', ctx, adapter, rc))
    assert 'Không tìm thấy' in nf

    # Missing info
    from app.personal_assistant.schema import Entities, Operation
    missing_op = Operation(
        id='op2', intent='update', feature='PA-10', action='update',
        source_text='Sửa công việc Họp nhóm',
        entities=Entities(target_query='Họp nhóm'),
    )
    miss = asyncio.run(wf.start_task_update(missing_op.source_text, ctx, adapter, rc, operation=missing_op))
    assert 'rõ' in miss.lower() or 'sửa' in miss.lower()


def test_pa10_task_update_errors_conflict_ownership_and_readback_mismatch(monkeypatch):
    ver = 'd' * 64
    ctx = _ctx({'task.query', 'task.update'})
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    boundary = ToolExecutionBoundary(adapter)

    # 1. Expired / already-executed pending_id -> 409 CONFLICT
    tasks = {'40': {'id': '40', 'user_id': '42', 'title': 'A', 'status': 'pending', 'version': ver, 'subtasks': []}}
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={'a': [tasks['40']]},
        update_confirm_override=lambda b, ps, tb: httpx.Response(409, json={'error': 'EXPIRED'}),
    )
    res_conflict = asyncio.run(adapter.execute('task.update', {'target_id': '40', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000001', 'changes': {'title': 'B'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_conflict.status == 'CONFLICT'

    # 2. Other user's task -> 403 -> UNAVAILABLE (not confirmed)
    other_tasks = {'41': {'id': '41', 'user_id': '99', 'title': 'Secret', 'status': 'pending', 'version': ver, 'subtasks': []}}
    _pa10_update_harness(
        monkeypatch, tasks_by_id=other_tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(403, json={'error': 'FORBIDDEN'}),
    )
    res_owner = asyncio.run(adapter.execute('task.update', {'target_id': '41', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000002', 'changes': {'title': 'Hack'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_owner.status == 'UNAVAILABLE'

    # 3. Backend 500 error -> UNAVAILABLE
    _pa10_update_harness(monkeypatch, tasks_by_id=tasks, resolve_map={}, update_confirm_status=500)
    res_err = asyncio.run(adapter.execute('task.update', {'target_id': '40', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000003', 'changes': {'title': 'B'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_err.status == 'UNAVAILABLE'

    # 4. Readback mismatch -> UNAVAILABLE
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(200, json={
            'id': '40', 'user_id': '42', 'title': 'B', 'status': 'pending', 'version': ver, 'subtasks': [],
        }),
        readback_override={
            '40': lambda: httpx.Response(200, json={'items': [{
                'id': '40', 'user_id': '42', 'title': 'STILL_OLD_TITLE', 'status': 'pending', 'version': ver, 'subtasks': [],
            }], 'total': 1}),
        },
    )
    res_mismatch = asyncio.run(adapter.execute('task.update', {'target_id': '40', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000004', 'changes': {'title': 'B'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_mismatch.status == 'UNAVAILABLE'


def test_pa10_pa12_complete_and_reopen_preserves_fields_and_syncs_progress(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation

    ver = 'e' * 64
    tasks = {
        '50': {
            'id': '50', 'user_id': '42', 'title': 'Ôn tập chương 3',
            'description': 'Đọc slide', 'status': 'pending', 'progress_percent': 0,
            'due_at': '2026-12-06T02:00:00+00:00', 'version': ver, 'subtasks': [],
        },
    }
    calls = _pa10_update_harness(monkeypatch, tasks_by_id=tasks, resolve_map={'ôn tập chương 3': [tasks['50']]})
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'task.update'})
    rc = _FakeReqCtx()

    op_comp = Operation(
        id='op1', intent='complete', feature='PA-10', action='set_status',
        source_text='Chốt xong mục Ôn tập chương 3 giúp tôi',
        entities=Entities(target_query='Ôn tập chương 3', status='completed'),
    )
    # 1. COMPLETE (synonym utterance via Operation)
    p_comp = asyncio.run(wf.start_task_status_change(op_comp.source_text, ctx, adapter, rc, operation=op_comp))
    assert 'Đánh dấu hoàn thành công việc Ôn tập chương 3' in p_comp
    r_comp = asyncio.run(wf.continue_task_creation('Đồng ý', ctx, adapter, rc, other_pending=False))
    assert 'Đã đánh dấu hoàn thành công việc Ôn tập chương 3' in r_comp
    assert tasks['50']['status'] == 'completed'
    assert tasks['50']['progress_percent'] == 100
    assert tasks['50']['due_at'] == '2026-12-06T02:00:00+00:00'
    assert tasks['50']['description'] == 'Đọc slide'

    # 2. Complete an already-completed task -> rejected before prepare
    dup_comp = asyncio.run(wf.start_task_status_change(op_comp.source_text, ctx, adapter, rc, operation=op_comp))
    assert 'đã hoàn thành rồi' in dup_comp.lower()

    op_reopen = Operation(
        id='op1', intent='reopen', feature='PA-10', action='set_status',
        source_text='Cho tôi làm lại phần Ôn tập chương 3',
        entities=Entities(target_query='Ôn tập chương 3', status='not_started'),
    )
    # 3. REOPEN (synonym utterance via Operation)
    p_reopen = asyncio.run(wf.start_task_status_change(op_reopen.source_text, ctx, adapter, rc, operation=op_reopen))
    assert 'Mở lại công việc Ôn tập chương 3' in p_reopen
    r_reopen = asyncio.run(wf.continue_task_creation('Xác nhận', ctx, adapter, rc, other_pending=False))
    assert 'Đã mở lại công việc Ôn tập chương 3' in r_reopen
    assert tasks['50']['status'] == 'pending'
    assert tasks['50']['progress_percent'] == 0
    assert tasks['50']['due_at'] == '2026-12-06T02:00:00+00:00'
    assert tasks['50']['description'] == 'Đọc slide'

    # 4. Reopen an incomplete task -> rejected before prepare
    dup_reopen = asyncio.run(wf.start_task_status_change(op_reopen.source_text, ctx, adapter, rc, operation=op_reopen))
    assert 'chưa hoàn thành' in dup_reopen.lower()

    # Verify update-prepare never sent deadline/title/description overrides
    prep_bodies = [c[3] for c in calls if c[1] == '/internal/tool-execution/tasks/update-prepare']
    assert all(set(b.keys()) == {'task_id', 'expected_version', 'status'} for b in prep_bodies)


def test_pa10_pa12_complete_reopen_reject_ambiguous_not_found_and_conflicts(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation

    ver = 'f' * 64
    c1 = {'id': '61', 'user_id': '42', 'title': 'Lab 1', 'status': 'pending', 'progress_percent': 0, 'version': ver, 'subtasks': []}
    c2 = {'id': '62', 'user_id': '42', 'title': 'Lab 1', 'status': 'completed', 'progress_percent': 100, 'version': ver, 'subtasks': []}
    other = {'id': '63', 'user_id': '99', 'title': 'Other', 'status': 'pending', 'progress_percent': 0, 'version': ver, 'subtasks': []}
    tasks = {'61': c1, '62': c2, '63': other}
    calls = _pa10_update_harness(monkeypatch, tasks_by_id=tasks, resolve_map={'lab 1': [c1, c2]})
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'task.update'})
    rc = _FakeReqCtx()

    op_amb = Operation(
        id='op1', intent='complete', feature='PA-10', action='set_status',
        source_text='Xong bài Lab 1 rồi',
        entities=Entities(target_query='Lab 1', status='completed'),
    )
    # Ambiguous -> choose #1 -> reject
    amb = asyncio.run(wf.start_task_status_change(op_amb.source_text, ctx, adapter, rc, operation=op_amb))
    assert 'Nhiều công việc phù hợp' in amb
    sel = asyncio.run(wf.continue_task_creation('Số 1', ctx, adapter, rc, other_pending=False))
    assert 'Đánh dấu hoàn thành công việc Lab 1' in sel
    rej = asyncio.run(wf.continue_task_creation('Không', ctx, adapter, rc, other_pending=False))
    assert 'Đã hủy' in rej
    assert not any(c[1] == '/internal/tool-execution/tasks/update-confirm' for c in calls)

    # Not found
    op_nf = Operation(
        id='op1', intent='complete', feature='PA-10', action='set_status',
        source_text='Hoàn tất mục Không có',
        entities=Entities(target_query='Không có', status='completed'),
    )
    nf = asyncio.run(wf.start_task_status_change(op_nf.source_text, ctx, adapter, rc, operation=op_nf))
    assert 'Không tìm thấy' in nf

    # Other user / expired / replay / version conflict / readback mismatch via ToolExecutionBoundary
    boundary = ToolExecutionBoundary(adapter)
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(403, json={'error': 'FORBIDDEN'}),
    )
    res_other = asyncio.run(adapter.execute('task.update', {'target_id': '63', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000010', 'changes': {'status': 'completed'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_other.status == 'UNAVAILABLE'

    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(409, json={'error': 'EXPIRED_OR_REPLAYED'}),
    )
    res_conflict = asyncio.run(adapter.execute('task.update', {'target_id': '61', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000011', 'changes': {'status': 'completed'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_conflict.status == 'CONFLICT'

    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(200, json={
            'id': '61', 'user_id': '42', 'title': 'Lab 1', 'status': 'completed', 'progress_percent': 100, 'version': ver, 'subtasks': [],
        }),
        readback_override={
            '61': lambda: httpx.Response(200, json={'items': [{
                'id': '61', 'user_id': '42', 'title': 'Lab 1', 'status': 'pending', 'progress_percent': 0, 'version': ver, 'subtasks': [],
            }], 'total': 1}),
        },
    )
    res_mismatch = asyncio.run(adapter.execute('task.update', {'target_id': '61', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000012', 'changes': {'status': 'completed'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_mismatch.status == 'UNAVAILABLE'


def test_pa10_cancel_draft_vs_cancel_task_vs_delete_task(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation

    ver = '1' * 64
    t_cancel = {
        'id': '70', 'user_id': '42', 'title': 'Họp dự án',
        'status': 'pending', 'progress_percent': 0, 'version': ver, 'subtasks': [],
    }
    t_delete = {
        'id': '71', 'user_id': '42', 'title': 'Dọn tài liệu',
        'status': 'pending', 'progress_percent': 0, 'version': ver,
        'subtasks': [{'id': '72', 'title': 'Xóa file cũ', 'status': 'pending', 'subtasks': []}],
    }
    tasks = {'70': t_cancel, '71': t_delete}
    calls = _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks,
        resolve_map={'họp dự án': [t_cancel], 'dọn tài liệu': [t_delete]},
    )
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'task.update'})
    rc = _FakeReqCtx()

    # 1. Cancel draft vs ambiguous "Hủy công việc"
    op_upd = Operation(
        id='op1', intent='update', feature='PA-10', action='update',
        source_text='Đổi tên công việc Họp dự án thành Họp gấp',
        entities=Entities(target_query='Họp dự án', title='Họp gấp'),
    )
    p_upd = asyncio.run(wf.start_task_update(op_upd.source_text, ctx, adapter, rc, operation=op_upd))
    assert 'Họp dự án' in p_upd
    amb_cancel = asyncio.run(wf.continue_task_creation('Hủy công việc', ctx, adapter, rc, other_pending=False))
    assert 'bản nháp' in amb_cancel.lower() and 'đã lưu' in amb_cancel.lower()
    cancelled_draft = asyncio.run(wf.continue_task_creation('Hủy bản nháp', ctx, adapter, rc, other_pending=False))
    assert 'Đã hủy bản nháp' in cancelled_draft
    assert not any(c[1] == '/internal/tool-execution/tasks/update-confirm' for c in calls)

    # 2. CANCEL saved task (synonym utterance via Operation) -> keeps record with status='cancelled' + readback
    op_can = Operation(
        id='op1', intent='cancel', feature='PA-10', action='cancel',
        source_text='Bỏ không làm việc Họp dự án nữa',
        entities=Entities(target_query='Họp dự án'),
    )
    p_can = asyncio.run(wf.start_task_cancel_or_delete(op_can.source_text, ctx, adapter, rc, operation=op_can))
    assert 'trạng thái đã hủy' in p_can and 'giữ bản ghi' in p_can
    r_can = asyncio.run(wf.continue_task_creation('Đồng ý hủy công việc này', ctx, adapter, rc, other_pending=False))
    assert 'Đã hủy công việc Họp dự án' in r_can
    assert tasks['70']['status'] == 'cancelled'

    # Cancelling an already-cancelled task -> rejected before prepare
    dup_can = asyncio.run(wf.start_task_cancel_or_delete(op_can.source_text, ctx, adapter, rc, operation=op_can))
    assert 'đã ở trạng thái hủy' in dup_can.lower()

    # 3. DELETE saved task (synonym utterance via Operation) -> warns about subtasks, soft-deletes, verifies readback 404
    op_del = Operation(
        id='op1', intent='delete', feature='PA-10', action='delete',
        source_text='Gỡ bỏ hoàn toàn mục Dọn tài liệu khỏi danh sách',
        entities=Entities(target_query='Dọn tài liệu'),
    )
    p_del = asyncio.run(wf.start_task_cancel_or_delete(op_del.source_text, ctx, adapter, rc, operation=op_del))
    assert '1 công việc con' in p_del and 'xóa mềm' in p_del.lower()
    r_del = asyncio.run(wf.continue_task_creation('Đồng ý xóa công việc này', ctx, adapter, rc, other_pending=False))
    assert 'Đã xóa công việc Dọn tài liệu' in r_del
    assert '71' not in tasks


def test_pa10_cancel_delete_security_readback_and_conflicts(monkeypatch):
    ver = '2' * 64
    ctx = _ctx({'task.query', 'task.update'})
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    boundary = ToolExecutionBoundary(adapter)

    # 1. DELETE where readback still returns 200 (still active) -> UNAVAILABLE (not false success)
    tasks = {'80': {'id': '80', 'user_id': '42', 'title': 'Keep', 'status': 'pending', 'version': ver, 'subtasks': []}}
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(200, json={'success': True, 'id': '80', 'deleted': True}),
        readback_override={
            '80': lambda: httpx.Response(200, json={'items': [tasks['80']], 'total': 1}),
        },
    )
    res_still_there = asyncio.run(adapter.execute('task.update', {'target_id': '80', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000020', 'changes': {'action': 'delete'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_still_there.status == 'UNAVAILABLE'

    # 2. DELETE where readback returns 403 -> FORBIDDEN (distinguished from 404 deleted!)
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(200, json={'success': True, 'id': '80', 'deleted': True}),
        readback_override={'80': lambda: httpx.Response(403, json={'error': 'FORBIDDEN'})},
    )
    res_forbid = asyncio.run(adapter.execute('task.update', {'target_id': '80', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000021', 'changes': {'action': 'delete'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_forbid.status == 'FORBIDDEN'

    # 3. CANCEL where readback returns non-cancelled status -> UNAVAILABLE
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(200, json={
            'id': '80', 'user_id': '42', 'title': 'Keep', 'status': 'cancelled', 'version': ver, 'subtasks': [],
        }),
        readback_override={
            '80': lambda: httpx.Response(200, json={'items': [tasks['80']], 'total': 1}),
        },
    )
    res_cancel_mismatch = asyncio.run(adapter.execute('task.update', {'target_id': '80', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000022', 'changes': {'action': 'cancel'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_cancel_mismatch.status == 'UNAVAILABLE'

    # 4. Cross-scope / expired / replayed pending_id -> 409 CONFLICT
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(409, json={'error': 'SCOPE_MISMATCH_OR_EXPIRED'}),
    )
    res_cross = asyncio.run(adapter.execute('task.update', {'target_id': '80', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000023', 'changes': {'action': 'delete'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_cross.status == 'CONFLICT'


def test_pa11_priority_read_filter_update_all_four_levels_and_preserve_fields(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation

    ver = '3' * 64
    t1 = {
        'id': '90', 'user_id': '42', 'title': 'Nộp đồ án',
        'description': 'Bản cuối', 'status': 'pending', 'priority': 'MEDIUM',
        'progress_percent': 30, 'due_at': '2026-12-05T02:00:00+00:00', 'version': ver, 'subtasks': [],
    }
    t2 = {
        'id': '91', 'user_id': '42', 'title': 'Đọc tài liệu',
        'description': None, 'status': 'pending', 'priority': 'LOW',
        'progress_percent': 0, 'due_at': None, 'version': ver, 'subtasks': [],
    }
    tasks = {'90': t1, '91': t2}
    calls = _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks,
        resolve_map={'nộp đồ án': [t1], 'đọc tài liệu': [t2]},
    )
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'task.update'})
    rc = _FakeReqCtx()

    # Read current priority (read-only via Operation, no confirmation)
    op_q1 = Operation(
        id='op1', intent='query', feature='PA-11', action='query',
        source_text='Việc Nộp đồ án đang quan trọng mức nào?',
        entities=Entities(target_query='Nộp đồ án'),
    )
    q1 = asyncio.run(wf.query_task_priority(op_q1.source_text, ctx, adapter, rc, operation=op_q1))
    assert 'trung bình (MEDIUM)' in q1
    op_qf = Operation(
        id='op1', intent='query', feature='PA-11', action='query',
        source_text='Liệt kê mấy việc ít gấp',
        entities=Entities(priority='low'),
    )
    q_filter = asyncio.run(wf.query_task_priority(op_qf.source_text, ctx, adapter, rc, operation=op_qf))
    assert 'Đọc tài liệu' in q_filter
    assert not any(c[1].endswith('update-prepare') or c[1].endswith('update-confirm') for c in calls)

    # Same priority -> no duplicate write
    op_same = Operation(
        id='op1', intent='update', feature='PA-11', action='update',
        source_text='Để mức bình thường cho Nộp đồ án',
        entities=Entities(target_query='Nộp đồ án', priority='medium'),
    )
    same = asyncio.run(wf.start_task_priority_update(op_same.source_text, ctx, adapter, rc, operation=op_same))
    assert 'không cần thay đổi' in same.lower()

    # Update through HIGH -> URGENT -> LOW -> MEDIUM via Operation, preserving other fields
    for level_entity, expected_enum in (
        ('high', 'HIGH'),
        ('urgent', 'URGENT'),
        ('low', 'LOW'),
        ('medium', 'MEDIUM'),
    ):
        op_u = Operation(
            id='op1', intent='update', feature='PA-11', action='update',
            source_text=f'Đặt độ gấp của Nộp đồ án lên {level_entity}',
            entities=Entities(target_query='Nộp đồ án', priority=level_entity),
        )
        p = asyncio.run(wf.start_task_priority_update(op_u.source_text, ctx, adapter, rc, operation=op_u))
        assert expected_enum in p and 'đồng ý' in p.lower()
        r = asyncio.run(wf.continue_task_creation('Đồng ý', ctx, adapter, rc, other_pending=False))
        assert expected_enum in r
        assert tasks['90']['priority'] == expected_enum
        assert tasks['90']['status'] == 'pending'
        assert tasks['90']['progress_percent'] == 30
        assert tasks['90']['due_at'] == '2026-12-05T02:00:00+00:00'
        assert tasks['90']['description'] == 'Bản cuối'


def test_pa11_priority_propose_validation_ambiguous_ownership_and_readback_errors(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation

    ver = '4' * 64
    soon = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()
    t1 = {'id': '95', 'user_id': '42', 'title': 'Báo cáo tuần', 'status': 'pending', 'priority': 'LOW', 'due_at': soon, 'version': ver, 'subtasks': []}
    t2 = {'id': '96', 'user_id': '42', 'title': 'Báo cáo tuần', 'status': 'pending', 'priority': 'HIGH', 'due_at': None, 'version': ver, 'subtasks': []}
    other = {'id': '97', 'user_id': '99', 'title': 'Secret', 'status': 'pending', 'priority': 'LOW', 'version': ver, 'subtasks': []}
    tasks = {'95': t1, '96': t2, '97': other}
    calls = _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks,
        resolve_map={'báo cáo tuần': [t1, t2], 'báo cáo gấp': [t1]},
    )
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'task.update'})
    rc = _FakeReqCtx()

    # Propose priority (via Operation) -> explains reason, distinguishes proposed vs saved, does NOT auto-write
    op_prop = Operation(
        id='op1', intent='propose', feature='PA-11', action='propose',
        source_text='Theo bạn việc Báo cáo gấp nên đặt ưu tiên mức nào?',
        entities=Entities(target_query='Báo cáo gấp'),
    )
    prop = asyncio.run(wf.start_task_priority_update(op_prop.source_text, ctx, adapter, rc, operation=op_prop))
    assert 'khẩn cấp (URGENT)' in prop and 'mức đang lưu: thấp (LOW)' in prop
    assert tasks['95']['priority'] == 'LOW'
    assert not any(c[1] == '/internal/tool-execution/tasks/update-confirm' for c in calls)
    # Reject proposal -> still not written
    asyncio.run(wf.continue_task_creation('Không', ctx, adapter, rc, other_pending=False))
    assert tasks['95']['priority'] == 'LOW'

    # Missing priority
    op_miss = Operation(
        id='op1', intent='update', feature='PA-11', action='update',
        source_text='Chỉnh độ ưu tiên việc Báo cáo gấp',
        entities=Entities(target_query='Báo cáo gấp'),
    )
    miss = asyncio.run(wf.start_task_priority_update(op_miss.source_text, ctx, adapter, rc, operation=op_miss))
    assert 'LOW' in miss and 'URGENT' in miss

    # Ambiguous & not found
    op_amb = Operation(
        id='op1', intent='update', feature='PA-11', action='update',
        source_text='Đẩy việc Báo cáo tuần lên cao',
        entities=Entities(target_query='Báo cáo tuần', priority='high'),
    )
    amb = asyncio.run(wf.start_task_priority_update(op_amb.source_text, ctx, adapter, rc, operation=op_amb))
    assert 'Nhiều công việc phù hợp' in amb
    asyncio.run(wf.continue_task_creation('Hủy', ctx, adapter, rc, other_pending=False))
    op_nf = Operation(
        id='op1', intent='update', feature='PA-11', action='update',
        source_text='Đặt mức cao cho Không tồn tại',
        entities=Entities(target_query='Không tồn tại', priority='high'),
    )
    nf = asyncio.run(wf.start_task_priority_update(op_nf.source_text, ctx, adapter, rc, operation=op_nf))
    assert 'Không tìm thấy' in nf

    # Boundary checks: expired/replayed/version conflict (409), wrong owner (403), readback mismatch -> UNAVAILABLE
    boundary = ToolExecutionBoundary(adapter)
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(403, json={'error': 'FORBIDDEN'}),
    )
    res_other = asyncio.run(adapter.execute('task.update', {'target_id': '97', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000030', 'changes': {'priority': 'high'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_other.status == 'UNAVAILABLE'

    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(409, json={'error': 'EXPIRED_OR_VERSION'}),
    )
    res_conf = asyncio.run(adapter.execute('task.update', {'target_id': '95', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000031', 'changes': {'priority': 'high'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_conf.status == 'CONFLICT'

    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, resolve_map={},
        update_confirm_override=lambda b, ps, tb: httpx.Response(200, json={
            'id': '95', 'user_id': '42', 'title': 'Báo cáo tuần', 'status': 'pending', 'priority': 'HIGH', 'version': ver, 'subtasks': [],
        }),
        readback_override={
            '95': lambda: httpx.Response(200, json={'items': [{
                'id': '95', 'user_id': '42', 'title': 'Báo cáo tuần', 'status': 'pending', 'priority': 'LOW', 'version': ver, 'subtasks': [],
            }], 'total': 1}),
        },
    )
    res_mis = asyncio.run(adapter.execute('task.update', {'target_id': '95', 'timezone': 'Asia/Ho_Chi_Minh', 'expected_version': ver,
                   'pending_id': '00000000-0000-4000-8000-000000000032', 'changes': {'priority': 'high'}}, ctx, operation_id='op1', request_context=_FakeReqCtx()))
    assert res_mis.status == 'UNAVAILABLE'


def test_pa12_task_and_plan_progress_queries_via_parsed_operation(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation

    ver = '5' * 64
    t_zero = {'id': '101', 'user_id': '42', 'title': 'Đọc chương 1', 'status': 'pending', 'progress_percent': 0, 'version': ver, 'subtasks': []}
    t_part = {'id': '102', 'user_id': '42', 'title': 'Viết báo cáo', 'status': 'in_progress', 'progress_percent': 40, 'version': ver, 'subtasks': []}
    t_done = {'id': '103', 'user_id': '42', 'title': 'Cài môi trường', 'status': 'completed', 'progress_percent': 100, 'version': ver, 'subtasks': []}
    t_sub = {
        'id': '104', 'user_id': '42', 'title': 'Dự án lớn', 'status': 'in_progress',
        'progress_percent': 0, 'subtask_count': 2, 'active_subtask_count': 2,
        'aggregated_progress_percent': 50.0, 'version': ver,
        'subtasks': [{'id': '105', 'title': 'Phần 1', 'status': 'completed', 'subtasks': []}],
    }
    tasks = {'101': t_zero, '102': t_part, '103': t_done, '104': t_sub}
    plans = [
        {'id': '1', 'user_id': '42', 'title': 'Ôn thi IELTS', 'status': 'active',
         'total_sessions': 10, 'completed_sessions': 3, 'remaining_sessions': 7, 'progress_percent': 30, 'has_sessions': True},
        {'id': '2', 'user_id': '42', 'title': 'Tập gym', 'status': 'completed',
         'total_sessions': 5, 'completed_sessions': 5, 'remaining_sessions': 0, 'progress_percent': 100, 'has_sessions': True},
        {'id': '3', 'user_id': '42', 'title': 'Kế hoạch trống', 'status': 'active',
         'total_sessions': 0, 'completed_sessions': 0, 'remaining_sessions': 0, 'progress_percent': 0, 'has_sessions': False},
    ]
    calls = _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, plans=plans,
        resolve_map={
            'đọc chương 1': [t_zero], 'viết báo cáo': [t_part],
            'cài môi trường': [t_done], 'dự án lớn': [t_sub],
        },
    )
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'plan.query'})
    rc = _FakeReqCtx()

    # Synonym utterances handled directly via Operation (read-only, no confirmation)
    for title, expected_substr in (
        ('Đọc chương 1', '0%'),
        ('Viết báo cáo', '40%'),
        ('Cài môi trường', '100%'),
        ('Dự án lớn', '2 công việc con là 50%'),
    ):
        op = Operation(
            id='op1', intent='query', feature='PA-12', action='query',
            source_text=f'Mục {title} đi tới đâu rồi?',
            entities=Entities(target_query=title),
        )
        rep = asyncio.run(wf.query_progress(op.source_text, ctx, adapter, rc, operation=op))
        assert expected_substr in rep

    # Plan progress: partial (3/10 = 30%), completed (5/5 = 100%), empty (0 = 0%, no div-by-zero)
    op_p1 = Operation(
        id='op1', intent='query', feature='PA-12', action='query',
        source_text='Lộ trình Ôn thi IELTS được mấy phần rồi?',
        entities=Entities(target_query='Ôn thi IELTS'),
    )
    r_p1 = asyncio.run(wf.query_progress(op_p1.source_text, ctx, adapter, rc, operation=op_p1))
    assert '3/10 buổi' in r_p1 and 'còn 7 buổi' in r_p1 and '30%' in r_p1

    op_p2 = Operation(
        id='op1', intent='query', feature='PA-12', action='query',
        source_text='Tập gym xong hết chưa?',
        entities=Entities(target_query='Tập gym'),
    )
    r_p2 = asyncio.run(wf.query_progress(op_p2.source_text, ctx, adapter, rc, operation=op_p2))
    assert '5/5 buổi' in r_p2 and '100%' in r_p2

    op_p3 = Operation(
        id='op1', intent='query', feature='PA-12', action='query',
        source_text='Xem Kế hoạch trống',
        entities=Entities(target_query='Kế hoạch trống'),
    )
    r_p3 = asyncio.run(wf.query_progress(op_p3.source_text, ctx, adapter, rc, operation=op_p3))
    assert 'chưa có công việc nào (0%)' in r_p3
    assert not any(c[1].endswith('update-prepare') or c[1].endswith('update-confirm') for c in calls)


def test_pa12_progress_errors_ambiguity_ownership_and_missing_data(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation

    ver = '6' * 64
    d1 = {'id': '110', 'user_id': '42', 'title': 'Học Python', 'status': 'pending', 'progress_percent': 0, 'version': ver, 'subtasks': []}
    d2 = {'id': '111', 'user_id': '42', 'title': 'Học Python', 'status': 'completed', 'progress_percent': 100, 'version': ver, 'subtasks': []}
    no_pct = {'id': '112', 'user_id': '42', 'title': 'Không có phần trăm', 'status': 'pending', 'version': ver, 'subtasks': []}
    tasks = {'110': d1, '111': d2, '112': no_pct}
    plans = [
        {'id': '10', 'user_id': '42', 'title': 'Học Toán cơ bản', 'status': 'active', 'total_sessions': 4, 'completed_sessions': 1, 'remaining_sessions': 3, 'progress_percent': 25},
        {'id': '11', 'user_id': '42', 'title': 'Học Toán nâng cao', 'status': 'active', 'total_sessions': 4, 'completed_sessions': 2, 'remaining_sessions': 2, 'progress_percent': 50},
    ]
    _pa10_update_harness(
        monkeypatch, tasks_by_id=tasks, plans=plans,
        resolve_map={'học python': [d1, d2], 'không có phần trăm': [no_pct]},
    )
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token',
                                     delegation_provider=lambda s, rc: asyncio.sleep(0, result='tok'))
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.query', 'plan.query'})
    rc = _FakeReqCtx()

    # Ambiguous tasks
    op_amb_t = Operation(
        id='op1', intent='query', feature='PA-12', action='query',
        source_text='Tiến độ Học Python', entities=Entities(target_query='Học Python'),
    )
    assert 'Nhiều công việc phù hợp' in asyncio.run(wf.query_progress(op_amb_t.source_text, ctx, adapter, rc, operation=op_amb_t))

    # Ambiguous plans
    op_amb_p = Operation(
        id='op1', intent='query', feature='PA-12', action='query',
        source_text='Tiến độ Học Toán', entities=Entities(target_query='Học Toán'),
    )
    assert 'Nhiều kế hoạch phù hợp' in asyncio.run(wf.query_progress(op_amb_p.source_text, ctx, adapter, rc, operation=op_amb_p))

    # Not found task/plan
    op_nf = Operation(
        id='op1', intent='query', feature='PA-12', action='query',
        source_text='Tiến độ Không tồn tại', entities=Entities(target_query='Không tồn tại'),
    )
    assert 'Không tìm thấy' in asyncio.run(wf.query_progress(op_nf.source_text, ctx, adapter, rc, operation=op_nf))

    # Missing progress_percent -> does not fabricate number
    op_miss = Operation(
        id='op1', intent='query', feature='PA-12', action='query',
        source_text='Tiến độ Không có phần trăm', entities=Entities(target_query='Không có phần trăm'),
    )
    assert 'chưa có dữ liệu' in asyncio.run(wf.query_progress(op_miss.source_text, ctx, adapter, rc, operation=op_miss)).lower()

    # Backend 500 error -> does not fabricate success
    _pa10_update_harness(monkeypatch, tasks_by_id={}, resolve_map={}, plan_status=500)
    op_err = Operation(
        id='op1', intent='query', feature='PA-12', action='query',
        source_text='Tiến độ chung', entities=Entities(),
    )
    assert 'không thể truy vấn' in asyncio.run(wf.query_progress(op_err.source_text, ctx, adapter, rc, operation=op_err)).lower()


def test_pa15_query_unfinished_tasks_filters_overdue_in_progress_plan_and_errors(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation, Temporal

    past = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    captured = []

    def make_handler(rows, status=200):
        def handler(request: httpx.Request):
            captured.append((request.url.path, dict(request.url.params)))
            if status != 200:
                return httpx.Response(status, json={'error': 'ERR'})
            return httpx.Response(200, json={'events': [], 'tasks': rows})
        return handler

    rows = [
        {'id': 201, 'user_id': '42', 'title': 'Ôn IELTS buổi 1', 'status': 'pending', 'due_at': past, 'plan_title': 'IELTS'},
        {'id': 202, 'user_id': '42', 'title': 'Làm slide', 'status': 'in_progress', 'due_at': future, 'plan_title': 'Đồ án'},
        {'id': 203, 'user_id': '42', 'title': 'Đã xong', 'status': 'completed', 'due_at': past},
        {'id': 204, 'user_id': '42', 'title': 'Đã hủy', 'status': 'cancelled', 'due_at': past},
        {'id': 205, 'user_id': '42', 'title': 'Đã xóa', 'status': 'pending', 'due_at': past, 'deleted_at': past},
        {'id': 206, 'user_id': '99', 'title': 'Của người khác', 'status': 'pending', 'due_at': past},
    ]
    _mock_client(monkeypatch, make_handler(rows))
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token')
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'task.unfinished_query'})
    rc = _FakeReqCtx()

    # 1. All incomplete tasks (excludes completed, cancelled, deleted, other user)
    op_all = Operation(id='op1', intent='query', feature='PA-15', action='query',
                             source_text='Tôi còn việc gì dang dở?', entities=Entities())
    r_all = asyncio.run(wf.query_unfinished_tasks(op_all.source_text, ctx, adapter, rc, operation=op_all))
    assert '2 công việc chưa hoàn thành' in r_all
    assert 'Ôn IELTS buổi 1 (quá hạn)' in r_all and 'Làm slide (đang thực hiện)' in r_all
    assert 'Đã xong' not in r_all and 'Đã hủy' not in r_all and 'Đã xóa' not in r_all and 'Của người khác' not in r_all

    # 2. Filter by overdue, in_progress, plan, and date window (Asia/Ho_Chi_Minh)
    op_ov = Operation(id='op1', intent='query', feature='PA-15', action='query',
                            source_text='Việc nào quá hạn rồi?', entities=Entities(status='overdue'))
    r_ov = asyncio.run(wf.query_unfinished_tasks(op_ov.source_text, ctx, adapter, rc, operation=op_ov))
    assert 'Ôn IELTS buổi 1' in r_ov and 'Làm slide' not in r_ov

    op_ip = Operation(id='op1', intent='query', feature='PA-15', action='query',
                            source_text='Việc đang làm dở?', entities=Entities(status='in_progress'))
    r_ip = asyncio.run(wf.query_unfinished_tasks(op_ip.source_text, ctx, adapter, rc, operation=op_ip))
    assert 'Làm slide' in r_ip and 'Ôn IELTS buổi 1' not in r_ip

    op_plan = Operation(id='op1', intent='query', feature='PA-15', action='query',
                              source_text='Còn việc nào của kế hoạch IELTS?',
                              entities=Entities(target_query='Kế hoạch IELTS',
                                                    start=Temporal(raw='hôm nay', date='2026-12-02')))
    r_plan = asyncio.run(wf.query_unfinished_tasks(op_plan.source_text, ctx, adapter, rc, operation=op_plan))
    assert 'Ôn IELTS buổi 1' in r_plan and 'Làm slide' not in r_plan
    assert captured[-1][1].get('mode') == 'date' and 'from' in captured[-1][1]

    # 3. Empty vs 403 FORBIDDEN vs 500 UNAVAILABLE
    _mock_client(monkeypatch, make_handler([]))
    assert 'không có công việc' in asyncio.run(wf.query_unfinished_tasks(op_all.source_text, ctx, adapter, rc, operation=op_all)).lower()

    _mock_client(monkeypatch, make_handler([], status=403))
    assert 'không có quyền' in asyncio.run(wf.query_unfinished_tasks(op_all.source_text, ctx, adapter, rc, operation=op_all)).lower()

    _mock_client(monkeypatch, make_handler([], status=500))
    assert 'không thể truy vấn' in asyncio.run(wf.query_unfinished_tasks(op_all.source_text, ctx, adapter, rc, operation=op_all)).lower()


def test_pa18_combined_report_windows_aggregation_partial_failure_and_errors(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Entities, Operation, Temporal

    # 1. Verify _report_window for yesterday, last_week (Monday-start), last_month, custom range in Asia/Ho_Chi_Minh
    now_utc = datetime(2026, 12, 2, 5, 0, 0, tzinfo=timezone.utc)  # Wed 2026-12-02 12:00 +07:00
    p_y, tz_y, s_y, e_y = _report_window({'period': 'yesterday', 'timezone': 'Asia/Ho_Chi_Minh'}, now_utc)
    assert p_y == 'day' and tz_y == 'Asia/Ho_Chi_Minh'
    assert s_y.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%Y-%m-%d') == '2026-12-01'
    assert e_y.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%Y-%m-%d') == '2026-12-02'

    p_lw, _, s_lw, e_lw = _report_window({'period': 'last_week', 'timezone': 'Asia/Ho_Chi_Minh'}, now_utc)
    assert p_lw == 'week'
    assert s_lw.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).weekday() == 0  # Monday
    assert (e_lw - s_lw).days == 7

    p_lm, _, s_lm, e_lm = _report_window({'period': 'last_month', 'timezone': 'Asia/Ho_Chi_Minh'}, now_utc)
    assert p_lm == 'month'
    assert s_lm.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%Y-%m-%d') == '2026-11-01'
    assert e_lm.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%Y-%m-%d') == '2026-12-01'

    # 2. Combined Report aggregating schedule + tasks in period + backlog/overdue (PA-15) + cumulative plan progress (PA-12)
    past = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()

    def make_handler(*, report_status=200, summary_status=200, plan_status=200):
        def handler(request: httpx.Request):
            path = request.url.path
            if path == '/internal/tool-execution/assistant-report':
                if report_status != 200:
                    return httpx.Response(report_status, json={'error': 'ERR'})
                return httpx.Response(200, json={
                    'items': [{'id': '1', 'status': 'completed'}, {'id': '2', 'status': 'in_progress'}],
                    'total_tasks': 2, 'completed_tasks': 1, 'incomplete_tasks': 1, 'completion_percent': 50,
                })
            if path == '/internal/tool-execution/assistant-summary':
                if summary_status != 200:
                    return httpx.Response(summary_status, json={'error': 'ERR'})
                if request.url.params.get('mode') == 'incomplete':
                    return httpx.Response(200, json={'events': [], 'tasks': [
                        {'id': 2, 'user_id': '42', 'title': 'Task A', 'status': 'in_progress', 'due_at': past},
                    ]})
                return httpx.Response(200, json={'events': [
                    {'id': 1, 'title': 'Họp sáng', 'start_at': past, 'status': 'scheduled'},
                    {'id': 2, 'title': 'Họp chiều', 'start_at': future, 'status': 'scheduled'},
                ], 'tasks': []})
            if path == '/internal/tool-execution/assistant-plan-progress':
                if plan_status != 200:
                    return httpx.Response(plan_status, json={'error': 'ERR'})
                return httpx.Response(200, json={'plans': [
                    {'id': '10', 'title': 'IELTS', 'status': 'active', 'total_sessions': 10,
                     'completed_sessions': 3, 'remaining_sessions': 7, 'progress_percent': 30},
                ]})
            return httpx.Response(404, json={})
        return handler

    _mock_client(monkeypatch, make_handler())
    adapter = BackendScheduleAdapter('http://127.0.0.1:3002', 'svc-token')
    wf = CalendarVoiceWorkflow(timezone='Asia/Ho_Chi_Minh')
    ctx = _ctx({'report.generate', 'assistant.query', 'task.unfinished_query', 'plan.query'})
    rc = _FakeReqCtx()

    op = Operation(
        id='op1', intent='report', feature='PA-18', action='query',
        source_text='Tổng kết tình hình tuần này giúp tôi',
        entities=Entities(
            start=Temporal(raw='tuần này', date='2026-11-30'),
            end=Temporal(raw='tuần này', date='2026-12-06'),
        ),
    )
    rep = asyncio.run(wf.generate_combined_report(op.source_text, ctx, adapter, rc, operation=op))
    assert '2 sự kiện (1 đã qua, 1 sắp diễn ra)' in rep
    assert '2 công việc (1 đã hoàn thành, 1 chưa hoàn thành, 50%)' in rep
    assert 'Tồn đọng hiện tại: 1 công việc chưa hoàn thành (1 đang thực hiện, 1 quá hạn)' in rep
    assert 'Tiến độ tích lũy kế hoạch: IELTS: 3/10 (30%)' in rep

    # 3. Partial failure: plan API 500 -> reports verified sections + notes unavailable group (never turns to 0)
    _mock_client(monkeypatch, make_handler(plan_status=500))
    rep_partial = asyncio.run(wf.generate_combined_report(op.source_text, ctx, adapter, rc, operation=op))
    assert '2 công việc' in rep_partial
    assert 'chưa truy xuất được dữ liệu tiến độ kế hoạch' in rep_partial.lower()

    # 4. All FORBIDDEN vs all UNAVAILABLE
    _mock_client(monkeypatch, make_handler(report_status=403, summary_status=403, plan_status=403))
    assert 'không có quyền' in asyncio.run(wf.generate_combined_report(op.source_text, ctx, adapter, rc, operation=op)).lower()

    _mock_client(monkeypatch, make_handler(report_status=500, summary_status=500, plan_status=500))
    assert 'không thể tạo báo cáo' in asyncio.run(wf.generate_combined_report(op.source_text, ctx, adapter, rc, operation=op)).lower()







