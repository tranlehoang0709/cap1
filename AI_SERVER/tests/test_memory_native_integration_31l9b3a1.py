import asyncio,json
import pytest
from app.models.llm import NativeToolCall,LLMRequest,ConversationKey
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis,native_tool_definitions
from app.services.voice_memory import handle_semantic_memory_query
from app.services.audio_context import AudioContext
from app.models.backend import DevicePersonalMemoryResult

def analysis(args):
    request=LLMRequest(ConversationKey('9','test','6'),'turn','Thông tin đã lưu của tôi.','System',(),LLMSettings())
    return native_tool_analysis(NativeToolCall('id','memory_query',json.dumps(args)),request,{'memory.query'}).operations[0]

def test_defaults_are_general_read_content():
    op=analysis({})
    assert op.entities.category=='all' and op.memory.query_fields==['content']
    assert op.memory.storage_policy=='READ_ONLY' and not op.confirmation_required

@pytest.mark.parametrize('category',['personal_information','addressing','preference','habit'])
def test_supported_group_defaults_content(category):
    op=analysis({'category':category})
    assert op.entities.category==category and op.memory.query_fields==['content']

@pytest.mark.parametrize('args',[
    {'category':'unknown'},{'category':None},{'query_fields':[]},{'query_fields':['id']},
    {'query_fields':'content'},{'query_fields':['content','content']},
    {'category':'preference','query_fields':['time']},
    {'category':'all','query_fields':['time']},{'owner_id':'10'},
    {'category':'personal_information','query_fields':['frequency']}])
def test_invalid_scope_rejected_before_lookup(args):
    with pytest.raises(ValueError):analysis(args)

def test_habit_explicit_fields_preserved():
    assert analysis({'category':'habit','query_fields':['content','time']}).memory.query_fields==['content','time']

def test_catalog_publishes_supported_memory_scope():
    schema=native_tool_definitions({'memory.query'})[0]['function']['parameters']['properties']
    assert schema['category']['enum']==['all','personal_information','addressing','preference','habit']
    assert schema['query_fields']['items']['enum']==['content','period','time','frequency','recurrence']

@pytest.mark.parametrize('category',['all','personal_information','addressing','preference','habit'])
def test_each_group_reuses_authenticated_reader(category):
    async def run():
        class Session:
            key=ConversationKey('9','test','6');valid=True;reads=0
            async def personal_memory(self,context,*,write=None):
                assert write is None;self.reads+=1
                return DevicePersonalMemoryResult(saved=False,name=None,residence=None,items=[])
        s=Session();reply=await handle_semantic_memory_query(s,analysis({'category':category}),AudioContext(deadline=None))
        assert s.reads==1 and reply
        assert 'muốn hỏi' not in reply and 'tần suất của thông tin' not in reply
    asyncio.run(run())
