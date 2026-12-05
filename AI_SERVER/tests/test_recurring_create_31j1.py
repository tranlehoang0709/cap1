import pytest

from app.services.calendar_voice import CalendarVoiceWorkflow


@pytest.mark.parametrize(('repeat', 'clock', 'frequency', 'days'), [
    ('h\u1eb1ng ng\u00e0y', '06:00', 'DAILY', None),
    ('v\u00e0o th\u1ee9 Hai, th\u1ee9 T\u01b0 v\u00e0 th\u1ee9 S\u00e1u h\u1eb1ng tu\u1ea7n', '19:00', 'WEEKLY', ('MO', 'WE', 'FR')),
])
def test_recurring_create_preserves_title_and_inclusive_end(repeat, clock, frequency, days):
    flow = CalendarVoiceWorkflow()
    end = f'{int(clock[:2]) + 1:02d}:00'
    parsed = flow._parse(f'T\u1ea1o l\u1ecbch Piano {repeat} t\u1eeb ng\u00e0y 07/12/2026 '
                         f'\u0111\u1ebfn ng\u00e0y 13/12/2026, t\u1eeb {clock} \u0111\u1ebfn {end}', partial=True)
    assert parsed['title'] == 'Piano'
    assert parsed['starts_at'] == f'2026-12-07T{clock}:00+07:00'
    assert parsed['repeat_frequency'] == frequency and parsed.get('repeat_weekdays') == days
    assert parsed['repeat_until'] == '2026-12-13'
    assert not flow._missing(parsed)
