import pytest
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.personal_assistant.semantic_roles import extract_calendar_roles, grounded_calendar_title


@pytest.mark.parametrize("operation", ["query", "update", "delete"])
@pytest.mark.parametrize("title", ["học tiếng Anh", "tập piano", "họp dự án"])
def test_date_connector_is_not_part_of_target(operation, title):
    prefix = {"query": "Xem", "update": "Dời", "delete": "Xóa"}[operation]
    text = f"{prefix} lịch {title} của ngày mai"
    flow = CalendarVoiceWorkflow()
    spans = flow._calendar_temporal_spans(text, "ngay mai")
    roles = extract_calendar_roles(text, operation, spans)
    assert grounded_calendar_title(roles, text) == title
