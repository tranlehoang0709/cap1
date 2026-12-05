import asyncio
import pytest
from app.services.voice_memory import unresolved_memory_statement
from app.personal_assistant.dialogue import DialogueManager
from tests.test_multi_intent_dispatch import Fixture,task

@pytest.mark.parametrize('text',[
    'Dạo trước tôi thức dậy lúc 6 giờ, nhưng bây giờ tôi thường thức dậy lúc 7 giờ sáng.',
    'Dạo trước thì tôi có thức dạy lúc 6h sáng, nhưng bây giờ tôi thường thức dạy lúc 7h sáng hơn.',
    'Trước đây tôi thích cầu lông, giờ tôi thích bơi lội hơn.',
    'Trước kia tôi sống ở Đà Nẵng nhưng hiện nay tôi sống tại Huế.',
    'Gần đây tôi thường đi ngủ lúc 22 giờ.',
    'Hôm nay tôi thường thức dậy sớm hơn.',
    'Sau này tôi thường đi ngủ sớm.',
    'Có lẽ tôi thường thức dậy lúc 7 giờ.',
])
def test_unresolved_information_is_semantic_admission_not_authority(text):
    assert unresolved_memory_statement(text)

@pytest.mark.parametrize('text',['Tên tôi là gì?','Tôi thích đọc sách.','Tạo lịch họp ngày mai',
    'Đổi nhắc nhở trước 15 phút','Tạo công việc báo cáo','Xem kế hoạch Ôn thi'])
def test_working_direct_or_other_domains_are_not_redirected(text):
    assert not unresolved_memory_statement(text)

def test_dispatcher_attempts_shared_recovery_once_and_fails_closed(monkeypatch):
    async def run():
        voice=Fixture([task(1,'Fixture')]);calls=[]
        async def recover(self,content,snapshot,key,context):
            assert context.claim_semantic_recovery()
            calls.append((content,snapshot))
            raise TimeoutError('fixture semantic deadline')
        monkeypatch.setattr(DialogueManager,'resolve_recovery',recover)
        answer=await voice.say('Trước đây tôi thức dậy lúc 6 giờ, bây giờ tôi thường thức dậy lúc 7 giờ sáng.')
        assert len(calls)==1 and calls[0][1]['domain']=='memory'
        assert 'thói quen' in answer and 'Hãy nhớ' not in answer
        assert not voice.calls and not voice.calendar._drafts
    asyncio.run(run())
