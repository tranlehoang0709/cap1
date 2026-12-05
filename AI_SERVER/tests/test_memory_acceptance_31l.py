import asyncio
from types import SimpleNamespace
import pytest
from app.models import backend as dto
from app.models.llm import ConversationKey
from app.services.audio_context import AudioContext
from app.services.voice_memory import handle_voice_memory, may_be_personal_memory_query
from tests.test_multi_intent_dispatch import Fixture, task


def session():
    data = [('profile.name','Nguyễn Minh'), ('profile.residence','Đà Nẵng'),
        ('preference.item.1111111111111111','cầu lông'), ('preference.item.2222222222222222','đọc sách'),
        ('habit.item.3333333333333333','thức dậy lúc 06:00'),
        ('habit.item.4444444444444444','đi ngủ lúc 23:00'),
        ('habit.item.5555555555555555','học tiếng Anh từ 19:00 đến 20:00')]
    async def read(context, **kw):
        assert not kw.get('write')
        return dto.DevicePersonalMemoryResult(saved=False, name='Nguyễn Minh', residence='Đà Nẵng',
            items=[dict(key=k,value=v) for k,v in data])
    return SimpleNamespace(key=ConversationKey('7','memory-31l','9'), valid=True, personal_memory=read)


@pytest.mark.parametrize('prefix',['','Hello. '])
@pytest.mark.parametrize('punctuation',[True,False])
@pytest.mark.parametrize('text,expected,excluded',[
    ('Tên tôi là gì?','Nguyễn Minh','Đà Nẵng'),
    ('Hiện tại tôi đang sống ở đâu?','Đà Nẵng','Nguyễn Minh'),
    ('Tôi có những sở thích gì?','cầu lông','thức dậy'),
    ('Tôi có những thói quen gì?','thức dậy','cầu lông'),
    ('Tôi thường thức dậy lúc mấy giờ?','06:00','23:00'),
    ('Tôi thường đi ngủ lúc mấy giờ?','23:00','06:00'),
    ('Tôi thường học tiếng Anh khi nào?','19:00','thức dậy'),
    ('Bạn đang ghi nhớ những gì về tôi?','Nguyễn Minh','NOT_A_FACT')])
def test_read_requested_memory_only(prefix,punctuation,text,expected,excluded):
    async def run():
        query=prefix+(text if punctuation else text.rstrip('?'))
        assert may_be_personal_memory_query(query)
        answer=await handle_voice_memory(session(),query,AudioContext(deadline=None))
        assert expected in answer and excluded not in answer,answer
    asyncio.run(run())


def test_memory_read_preserves_calendar_draft_and_uses_no_analyzer():
    async def run():
        voice=Fixture([task(1,'Fixture')])
        voice.session.personal_memory=session().personal_memory
        await voice.say('Tạo lịch gặp đối tác ngày mai')
        before={key:dict(value) for key,value in voice.calendar._drafts.items()}
        answer=await voice.say('Hello. Hiện tại tôi đang sống ở đâu?')
        assert 'Đà Nẵng' in answer and voice.calendar._drafts==before
        assert voice.analyzer_calls==0
    asyncio.run(run())


def test_planning_reads_consented_daily_habits_without_profile_key_invention():
    from datetime import time
    from app.personal_assistant.planning_context import _memory
    async def run():
        result=await session().personal_memory(AudioContext(deadline=None))
        facts=_memory(result)
        assert facts['wake_time']==time(6) and facts['sleep_time']==time(23)
        assert 'cầu lông' in facts['preferences']
        result.items.append(dict(key='habit.item.6666666666666666',value='thức dậy lúc 07:00'))
        assert _memory(result)['wake_time'] is None
        result.items[:]=[row for row in result.items if not row['key'].startswith('habit.')]
        assert _memory(result)['wake_time'] is None and not _memory(result)['habits']
    asyncio.run(run())


@pytest.mark.parametrize('invalidate',['owner','session','device','valid'])
def test_changed_binding_during_read_never_reveals_facts(invalidate):
    async def run():
        target=session()
        reader=target.personal_memory
        async def rebound(context,**kw):
            result=await reader(context,**kw)
            values=['7','memory-31l','9']
            if invalidate=='valid':target.valid=False
            else:
                values[['owner','session','device'].index(invalidate)]='other'
                target.key=ConversationKey(*values)
            return result
        target.personal_memory=rebound
        answer=await handle_voice_memory(target,'Tên tôi là gì?',AudioContext(deadline=None))
        assert 'Nguyễn Minh' not in answer
    asyncio.run(run())
