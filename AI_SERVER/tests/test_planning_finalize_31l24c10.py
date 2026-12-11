import asyncio
import json
from types import SimpleNamespace
from app.models.llm import LLMRequest, NativeToolCall, ConversationKey
from app.core.llm_config import LLMSettings
from app.personal_assistant.tool_registry import native_tool_analysis
from app.services.calendar_voice import CalendarVoiceWorkflow


def test_unfinished_native_query_alias_retains_grounded_target():
    request=LLMRequest(ConversationKey('2','fixture','3'),'t',
        'Kế hoạch luyện đàn còn buổi nào chưa hoàn thành?','System',(),LLMSettings())
    result=native_tool_analysis(NativeToolCall('q','task_unfinished_query',json.dumps({
        'query':'luyện đàn'})),request,{'task.unfinished_query'},controls=True)
    assert result.operations[0].entities.target_query=='luyện đàn'


def test_unfinished_plan_uses_verified_identity_not_substring_or_other_owner():
    async def run():
        from app.personal_assistant.schema import Entities
        workflow=CalendarVoiceWorkflow()
        class Adapter:
            def supports(self,tool):return True
            async def execute(self,tool,*args,**kwargs):
                if tool=='plan.query':
                    return SimpleNamespace(status='SUCCESS',data={'plans':[
                        {'id':'1','user_id':'2','title':'luyện đàn','status':'active','sessions':[
                            {'id':'11','title':'Buổi đúng','status':'pending'},
                            {'id':'12','title':'Buổi xong','status':'completed'}]},
                        {'id':'2','user_id':'99','title':'luyện đàn','status':'active','sessions':[
                            {'id':'13','title':'Owner khác','status':'pending'}]}]})
                return SimpleNamespace(status='SUCCESS',data={'items':[
                    {'id':'11','title':'Buổi đúng','status':'pending','plan_title':'luyện đàn'},
                    {'id':'14','title':'Sai kế hoạch','status':'pending','plan_title':'luyện đàn nâng cao'}]})
        operation=SimpleNamespace(source_text='Buổi chưa hoàn thành',entities=Entities(target_query='luyện đàn'))
        reply=await workflow.query_unfinished_tasks('Buổi chưa hoàn thành',
            SimpleNamespace(user_id='2',device_id='3',session_id='fixture'),Adapter(),None,operation=operation)
        assert 'Buổi đúng' in reply
        assert 'Sai kế hoạch' not in reply and 'Owner khác' not in reply and 'Buổi xong' not in reply
    asyncio.run(run())
