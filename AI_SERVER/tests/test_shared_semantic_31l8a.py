import asyncio
import json
from types import SimpleNamespace

import pytest
from app.models.llm import ConversationKey
from app.personal_assistant.dialogue import DialogueManager, RecoveryTurn, turn_schema
from app.services.audio_context import AudioContext


def test_recovery_uses_same_contract_for_every_domain():
    generic = turn_schema(compact=True, turn_type=RecoveryTurn)
    memory = turn_schema(compact=True, turn_type=RecoveryTurn, features=('PA-04',))
    assert generic == memory
    assert 'operations' in generic['properties']
    assert 'id' not in generic['$defs']['Operation']['properties']


@pytest.mark.parametrize('feature,action,entities', [
    ('PA-04', 'update', {'target_query':'thức dậy','content':'thức dậy lúc 7 giờ sáng','category':'habit'}),
    ('PA-01', 'update', {'target_query':'họp nhóm','start':{'raw':'9 giờ sáng'}}),
    ('PA-10', 'set_status', {'target_query':'báo cáo','status':'completed'}),
    ('PA-02', 'update', {'target_query':'họp nhóm','reminder_offset_minutes':15}),
    ('PA-06', 'update', {'target_query':'Ôn thi','goal':'luyện tập'}),
    ('PA-18', 'query', {'target_query':'báo cáo'}),
])
def test_all_domains_use_existing_operation_and_guard(feature, action, entities):
    async def run():
        async def model(): return 'fixture'
        async def structured(*args):
            return json.dumps({'kind':'new' if action!='query' else 'query',
                'operations':[{'feature':feature,'action':action,'entities':entities}]})
        manager=DialogueManager(SimpleNamespace(adapter=SimpleNamespace(discover_model=model),
                                                structured=structured),None)
        text='thức dậy lúc 7 giờ sáng, họp nhóm 9 giờ sáng, báo cáo Ôn thi luyện tập'
        turn=await manager.resolve_recovery(text,{'domain':'dialogue','state':'IDLE'},
            ConversationKey('owner','session','device'),AudioContext(deadline=None))
        assert turn.independent_analysis.operations[0].feature==feature
        assert turn.independent_analysis.operations[0].action==action
        assert not turn.independent_analysis.executed
    asyncio.run(run())


def test_multi_intent_reuses_operations_without_model_ids():
    async def run():
        async def model(): return 'fixture'
        async def structured(*args):
            return json.dumps({'kind':'new','operations':[
                {'feature':'PA-01','action':'query','entities':{}},
                {'feature':'PA-10','action':'query','entities':{}}]})
        manager=DialogueManager(SimpleNamespace(adapter=SimpleNamespace(discover_model=model),structured=structured),None)
        turn=await manager.resolve_recovery('Xem lịch và công việc',{'state':'IDLE'},
            ConversationKey('owner','session','device'),AudioContext(deadline=None))
        assert [op.id for op in turn.independent_analysis.operations]==['op1','op2']
    asyncio.run(run())


def test_query_cannot_be_promoted_to_mutation_by_memory_metadata():
    async def run():
        async def model(): return 'fixture'
        async def structured(*args):
            return json.dumps({'kind':'query','operations':[{
                'feature':'PA-04','action':'query',
                'entities':{'target_query':'thức dậy','content':'7 giờ sáng'},
                'memory':{'interaction':'update_request'}}]})
        manager=DialogueManager(SimpleNamespace(adapter=SimpleNamespace(discover_model=model),structured=structured),None)
        turn=await manager.resolve_recovery('thức dậy 7 giờ sáng',{'state':'IDLE'},
            ConversationKey('owner','session','device'),AudioContext(deadline=None))
        assert turn.kind=='clarify' and turn.independent_analysis is None
    asyncio.run(run())


def test_calendar_bridge_normalizes_quoted_time_without_model_clock(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Operation, Entities, Temporal
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        flow=CalendarVoiceWorkflow(schedule_query_only=False)
        context=TrustedToolContext('owner','session','correlation',device_id='device',dialogue_ready=True)
        source='Buổi họp nhóm cần bắt đầu lúc 9 giờ sáng.'
        operation=Operation(id='op1',intent=source,feature='PA-01',action='update',source_text=source,
                            entities=Entities(target_query='họp nhóm',start=Temporal(raw='9 giờ sáng')))
        async def patch(title,day,clock,changes,*args):
            assert title=='họp nhóm' and changes.start_text=='9 giờ sáng'
            return 'proposal'
        async def reparse(*args,**kwargs):
            pytest.fail('Semantic operation must not be sent back through action parser')
        monkeypatch.setattr(flow,'_start_update_patch',patch)
        monkeypatch.setattr(flow,'_begin_saved',reparse)
        assert await flow.start_recovered_saved(operation,context,None,AudioContext(deadline=None))=='proposal'
    asyncio.run(run())


def test_reminder_bridge_validates_selected_offset_span(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Operation, Entities
    async def run():
        flow=CalendarVoiceWorkflow(schedule_query_only=False)
        source='Nhắc buổi họp nhóm trước 15 phút thay vì 30 phút nhé.'
        operation=Operation(id='op1',intent=source,feature='PA-02',action='update',source_text=source,
            entities=Entities(target_query='họp nhóm',content='trước 15 phút',reminder_offset_minutes=15))
        calls=[]
        async def request(action,target,offset,*args,**kwargs):
            calls.append((action,target,offset))
            return 'proposal'
        monkeypatch.setattr(flow.reminders,'request',request)
        result=await flow.reminders.from_operation(operation,None,None,AudioContext(deadline=None))
        assert result=='proposal' and calls==[('update','họp nhóm',15)]
    asyncio.run(run())


def test_task_bridge_accepts_validated_completion_without_command_verb(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Operation, Entities
    from app.personal_assistant.tool_boundary import TrustedToolContext, BackendToolReply
    async def run():
        flow=CalendarVoiceWorkflow(schedule_query_only=False)
        context=TrustedToolContext('owner','session','correlation',device_id='device',dialogue_ready=True)
        source='Bản báo cáo đã xong rồi.'
        operation=Operation(id='op1',intent=source,feature='PA-10',action='set_status',source_text=source,
                            entities=Entities(target_query='báo cáo',status='completed'))
        async def read(*args,**kwargs):
            return BackendToolReply('SUCCESS',{'items':[{'id':'21','title':'báo cáo'}]})
        async def prepare(draft,task_id,*args):
            assert task_id=='21' and draft['update']=={'transition':'complete'}
            return 'proposal'
        monkeypatch.setattr(flow,'_read_task_tool',read)
        monkeypatch.setattr(flow,'_prepare_task_update',prepare)
        adapter=SimpleNamespace(supports=lambda tool: tool=='task.update')
        assert await flow.start_task_update(source,context,adapter,AudioContext(deadline=None),operation=operation)=='proposal'
    asyncio.run(run())


def test_scoped_calendar_read_uses_semantic_temporal_span(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Operation, Entities, Temporal
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        flow=CalendarVoiceWorkflow(schedule_query_only=False)
        context=TrustedToolContext('owner','session','correlation',device_id='device',
                                   dialogue_ready=True,delegation_token='fixture')
        source='Cho tôi biết lịch ngày mai và những công việc còn dang dở.'
        operation=Operation(id='op1',intent=source,feature='PA-08',action='query',source_text=source,
                            entities=Entities(start=Temporal(raw='ngày mai')))
        async def read(start,end,label,title,*args,**kwargs):
            assert title is None and end-start==__import__('datetime').timedelta(days=1)
            return 'readback'
        monkeypatch.setattr(flow,'_read_schedule',read)
        assert await flow.scoped_read(operation,source,context,None,AudioContext(deadline=None))=='readback'
    asyncio.run(run())


def test_reminder_lookup_scopes_query_to_verified_event(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    async def run():
        flow=CalendarVoiceWorkflow(schedule_query_only=False)
        async def events(*args,**kwargs):return [{'id':'21'}]
        async def exchange(action,args,*rest):
            assert action=='query' and args=={'event_id':'21'}
            return {'items':[],'total':0}
        monkeypatch.setattr(flow.reminders,'_events',events)
        context=SimpleNamespace(user_id='owner',device_id='device',session_id='session')
        await flow.reminders._request_change('update','họp nhóm',15,None,context,
            SimpleNamespace(reminder_exchange=exchange),AudioContext(deadline=None))
    asyncio.run(run())


def test_planning_bridge_accepts_grounded_end_date(monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.schema import Operation, Entities, Temporal
    from app.personal_assistant.tool_boundary import TrustedToolContext
    async def run():
        flow=CalendarVoiceWorkflow(schedule_query_only=False)
        source='Kế hoạch Ôn thi cần kéo dài tới 25/12/2032.'
        op=Operation(id='op1',intent=source,feature='PA-06',action='update',source_text=source,
            entities=Entities(target_query='Ôn thi',end=Temporal(raw='25/12/2032')))
        context=TrustedToolContext('owner','session','correlation',device_id='device',dialogue_ready=True)
        async def prepare(draft,*args,**kwargs):
            assert draft['saved_plan']=={'reference':'Ôn thi','end_date':'2032-12-25'}
            return 'proposal'
        monkeypatch.setattr(flow,'_prepare_saved_plan',prepare)
        adapter=SimpleNamespace(supports=lambda tool: tool=='planning.commit')
        assert await flow.start_saved_plan_update(source,context,adapter,AudioContext(deadline=None),operation=op)=='proposal'
    asyncio.run(run())
