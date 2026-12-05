import asyncio
import pytest
from app.services.voice_memory import handle_voice_memory, may_be_personal_memory_query, voice_memory_create
from app.services.audio_context import AudioContext
from tests.test_memory_acceptance_31l import session


@pytest.mark.parametrize('prefix',['','Hello? '])
@pytest.mark.parametrize('text,expected',[
    ('Bạn nhớ gì về tôi?','Nguyễn Minh'),
    ('Bạn biết những gì về tôi?','Nguyễn Minh'),
    ('Bạn đã lưu những thông tin nào về tôi?','Nguyễn Minh'),
    ('Hiện tại, tôi đang sống ở đâu?','Đà Nẵng'),
    ('Tôi, đang sinh sống ở đâu?','Đà Nẵng'),
    ('Tôi thích những gì?','cầu lông'),
    ('Tôi thường làm những việc gì?','thức dậy'),
    ('Tôi thường dậy lúc mấy giờ?','06:00'),
    ('Mấy giờ tôi thường đi ngủ?','23:00'),
    ('Bạn đang ghi nhớ những gì về tôi?','Nguyễn Minh'),
    ('Tên của tôi là gì?','Nguyễn Minh'),
    ('Tôi có những sở thích gì?','đọc sách'),
    ('Tôi có những thói quen gì?','thức dậy'),
    ('Xem thông tin cá nhân của tôi.','Đà Nẵng'),
])
def test_query_variants_are_direct_backend_reads(prefix,text,expected):
    async def run():
        query=prefix+text
        assert may_be_personal_memory_query(query)
        assert expected in await handle_voice_memory(session(),query,AudioContext(deadline=None))
    asyncio.run(run())


@pytest.mark.parametrize('text,value',[
    ('Tôi thường ngủ dậy lúc 6 giờ sáng.','ngủ dậy lúc 6 giờ sáng'),
    ('Hằng ngày tôi thức dậy lúc 7 giờ.','thức dậy lúc 7 giờ'),
    ('Tôi thường đi ngủ lúc 11 giờ tối.','đi ngủ lúc 11 giờ tối'),
    ('Tôi thích đọc sách.','đọc sách'),
    ('Tôi đang sống ở Đà Nẵng.','Đà Nẵng'),
    ('Hello! Tôi, thích chơi Cầu Lâm.','chơi Cầu Lâm'),
])
def test_statement_proposes_verbatim_fact(text,value):
    proposed=voice_memory_create(text,'Asia/Ho_Chi_Minh')
    assert proposed and value in proposed[1].values()
    assert not proposed[0].executed


def test_natural_daily_habits_feed_existing_planning_reader():
    from app.models import backend as dto
    from app.personal_assistant.planning_context import _memory
    from datetime import time
    result=dto.DevicePersonalMemoryResult(saved=False,name=None,residence=None,items=[
        dict(key='habit.item.1111111111111111',value='ngủ dậy lúc 6 giờ sáng'),
        dict(key='habit.item.2222222222222222',value='đi ngủ lúc 11 giờ tối')])
    facts=_memory(result)
    assert facts['wake_time']==time(6) and facts['sleep_time']==time(23)
