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


def _mock_client(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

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
