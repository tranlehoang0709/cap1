import json
import pytest
from app.models.llm import LLMRequest, NativeToolCall, ConversationKey
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis


def analyze(period):
    text='Tạo công việc Ôn tập tiếng Anh, deadline ngày 11/12/2026 lúc 23:00.'
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',text,'System',(),LLMSettings())
    return native_tool_analysis(NativeToolCall('call','task_create_proposal',json.dumps({
        'title':'Ôn tập tiếng Anh','query':'Ôn tập tiếng Anh','period_text':period})),
        request,{'task.create'},proposals=True,controls=True)


@pytest.mark.parametrize('period',[
    'ngày 11/12/2026 lúc 23:00',
    'ngày 11 tháng 12 năm 2026 lúc 23 giờ',
    '23:00 ngày 11/12/2026',
])
def test_equivalent_absolute_deadline_keeps_original_evidence(period):
    op=analyze(period).operations[0]
    from app.services.calendar_voice import CalendarVoiceWorkflow
    temporal=op.entities.deadline or op.entities.start
    normalized=CalendarVoiceWorkflow()._task_deadline(temporal.raw)
    assert normalized.date=='2026-12-11'
    assert normalized.time=='23:00'
    assert '11/12/2026' in temporal.raw


@pytest.mark.parametrize('period',[
    'ngày 12 tháng 12 năm 2026 lúc 23 giờ',
    'ngày 11 tháng 12 năm 2026 lúc 22 giờ',
    'ngày 11 tháng 12 năm 2026 lúc 7 giờ',
    'ngày 11 tháng 12 năm 2026 lúc 23 giờ hằng ngày',
])
def test_unsupported_or_changed_deadline_stays_rejected(period):
    with pytest.raises(Exception):
        analyze(period)
