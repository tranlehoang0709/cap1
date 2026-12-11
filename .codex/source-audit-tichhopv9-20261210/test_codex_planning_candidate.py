import pytest
from tests.test_native_planning_31l10d import analysis


def test_numbered_session_update_uses_existing_ordinal_evidence_when_tool_omits_scope():
    result=analysis('Dời buổi thứ 2 của kế hoạch Luyện vẽ vào ngày 12/02/2027 từ 16:00 đến 16:30.',
        'plan_update_proposal', {'session_number':2,'target_query':'Luyện vẽ',
        'changes':{'start_text':'12/02/2027 16:00','end_text':'12/02/2027 16:30'}})
    operation=result.operations[0]
    assert operation.planning['session_number']==2
    assert operation.entities.start.date=='2027-02-12'
    assert operation.entities.start.time=='16:00'
    assert operation.entities.end.time=='16:30'


@pytest.mark.parametrize('source',[
    'Dời buổi thứ 3 của kế hoạch Luyện vẽ vào ngày 12/02/2027 từ 16:00 đến 16:30.',
    'Dời buổi thứ 2 hoặc buổi thứ 3 của kế hoạch Luyện vẽ vào ngày 12/02/2027 từ 16:00 đến 16:30.',
    'Dời kế hoạch Luyện vẽ vào ngày 12/02/2027 từ 16:00 đến 16:30.',
])
def test_session_number_cannot_be_grounded_by_an_unrelated_date_or_ambiguous_scope(source):
    with pytest.raises(Exception):
        analysis(source,'plan_update_proposal',{'session_number':2,'target_query':'Luyện vẽ',
            'changes':{'start_text':'12/02/2027 16:00','end_text':'12/02/2027 16:30'}})
