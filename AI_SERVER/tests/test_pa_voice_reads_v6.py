import asyncio
from types import SimpleNamespace

from app.personal_assistant.tool_boundary import BackendToolReply, TrustedToolContext
from app.services.calendar_voice import CalendarVoiceWorkflow


def _context():
    return TrustedToolContext(
        user_id='42', session_id='sess-read', correlation_id='corr-read',
        delegation_token='delegation', device_id='device-1', dialogue_ready=True,
        allowed_tools=frozenset({'task.query', 'task.unfinished_query', 'plan.query'}),
    )


def _operation(feature, action='query', *, target=None, status=None, priority=None):
    return SimpleNamespace(
        feature=feature, action=action, source_text='query',
        entities=SimpleNamespace(target_query=target, status=status, priority=priority,
                                 start=None, end=None),
    )


class _Adapter:
    def __init__(self, results):
        self.results = results
        self.calls = []

    def supports(self, tool_id):
        return tool_id in self.results or (tool_id in ('task.query', 'task.unfinished_query') and any(k == 'task.unfinished_query' for k in self.results))

    async def execute(self, tool_id, arguments, context, **kwargs):
        self.calls.append((tool_id, arguments))
        key = 'task.unfinished_query' if tool_id == 'task.query' and tool_id not in self.results else tool_id
        return self.results[key]


def test_pa15_voice_query_includes_missed_session_warning_from_backend():
    adapter = _Adapter({
        'task.unfinished_query': BackendToolReply('SUCCESS', {
            'items': [{'id': '7', 'title': 'Ôn tiếng Anh', 'status': 'pending'}],
            'missed_plans': [{'plan_id': '13', 'consecutive_missed_sessions': 3,
                              'first_missed_task_id': '7'}],
        }),
    })
    flow = CalendarVoiceWorkflow()
    adapter.results['task.query'] = BackendToolReply('SUCCESS', {'items': [
        {'id': '7', 'title': 'Ôn tiếng Anh', 'status': 'pending'},
    ]})

    reply = asyncio.run(flow.query_unfinished_tasks(
        'Tôi còn việc nào chưa làm?', _context(), adapter, None, operation=_operation('PA-15'),
    ))

    assert 'Ôn tiếng Anh' in reply
    assert '3 buổi' in reply
    assert 'task.unfinished_query' in [tool_id for tool_id, _ in adapter.calls]


def test_pa11_priority_query_reads_only_the_selected_task():
    adapter = _Adapter({'task.query': BackendToolReply('SUCCESS', {'items': [
        {'id': '8', 'title': 'Báo cáo', 'status': 'pending', 'priority': 'HIGH'},
    ]})})
    flow = CalendarVoiceWorkflow()

    reply = asyncio.run(flow.query_task_priority(
        'Mức ưu tiên của Báo cáo?', _context(), adapter, None,
        operation=_operation('PA-11', target='Báo cáo'),
    ))

    assert 'Báo cáo' in reply and 'cao' in reply
    assert adapter.calls[0][0] == 'task.query'


def test_pa12_progress_query_uses_backend_plan_progress():
    adapter = _Adapter({'plan.query': BackendToolReply('SUCCESS', {'plans': [
        {'id': '9', 'title': 'Tiếng Anh', 'status': 'active', 'total_sessions': 10,
         'completed_sessions': 3, 'remaining_sessions': 7, 'progress_percent': 30},
    ]})})
    flow = CalendarVoiceWorkflow()

    reply = asyncio.run(flow.query_progress(
        'Tiến độ Tiếng Anh?', _context(), adapter, None,
        operation=_operation('PA-12', target='Tiếng Anh'),
    ))

    assert '3/10' in reply and '30%' in reply
    assert adapter.calls[0][0] == 'plan.query'



