import asyncio
from datetime import datetime, timezone
import pytest
from app.services.voice_memory import voice_memory_change
from tests.test_pa_memory_workflow import engine,ctx,analysis


@pytest.mark.parametrize('text,action,target,content',[
    ('Tôi chuyển đến sống ở Huế rồi.','update','nơi sống','Huế'),
    ('Mình chuyển đến sống tại Hà Nội.','update','nơi sống','Hà Nội'),
    ('Hãy đổi giờ thức dậy của tôi thành 7 giờ sáng.','update','thức dậy','thức dậy lúc 07:00'),
    ('Bây giờ tôi thường đi ngủ lúc 10 giờ 30 tối.','update','đi ngủ','đi ngủ lúc 22:30'),
    ('Tôi không còn thích cầu lông nữa, hãy cập nhật thành bơi lội.','update','sở thích cầu lông','bơi lội'),
    ('Hãy quên thông tin nơi tôi sống.','delete','thông tin nơi tôi sống',None),
    ('Xóa sở thích cầu lông của tôi.','delete','sở thích cầu lông của tôi',None),
    ('Xóa toàn bộ sở thích đã ghi nhớ.','delete','toàn bộ sở thích đã ghi nhớ',None),
])
def test_direct_change_uses_existing_operation_contract(text,action,target,content):
    result=voice_memory_change(text,'Asia/Ho_Chi_Minh')
    op=result.operations[0]
    assert op.action==action and op.entities.target_query==target and op.entities.content==content
    assert not result.executed


@pytest.mark.parametrize('text', ['Tôi thường đi ngủ lúc 23:00.',
    'Hãy đổi giờ thức dậy của tôi thành 29 giờ sáng.',
    'Xóa lịch học ngày mai.', 'Hủy bản nháp ghi nhớ.', 'Mẹ tôi chuyển đến sống ở Huế.'])
def test_other_scope_or_invalid_time_is_not_memory_mutation(text):
    assert voice_memory_change(text,'Asia/Ho_Chi_Minh') is None


def test_expired_workflow_cannot_mint_confirmation_or_dispatch(monkeypatch):
    async def run():
        service,backend=engine(monkeypatch)
        context=ctx()
        wf=await service.sync_memory(analysis('update',content='uống trà',query='đồ uống'),context)
        wf=await service.run(wf.id,context)
        wf=await service.select_memory(wf.id,context,revision=wf.revision,operation_id='op1',record_ids=['m1'],mode='replace')
        wf=await service.memory_readback(wf.id,context,revision=wf.revision)
        async with service.store.edit(wf.id,context) as current:
            current.memory_operations[0].expires_at='2000-01-01T00:00:00+00:00'
        before=len(backend.calls)
        with pytest.raises(ValueError,match='Expired'):
            await service.confirm_memory(wf.id,context,revision=wf.revision)
        assert len(backend.calls)==before
    asyncio.run(run())
