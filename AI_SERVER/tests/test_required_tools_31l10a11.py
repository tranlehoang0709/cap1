import asyncio
import json
from dataclasses import replace
import httpx
import pytest
from pydantic import SecretStr
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.core.llm_config import LLMSettings
from app.models.audio import TranscriptionResult
from app.models.llm import LLMRequest, LLMError, ProviderToolCall, ProviderDone, NativeToolCall
from app.personal_assistant.tool_registry import native_tool_definitions, native_conversation_result
from app.services.audio_context import AudioContext
from app.services.llm import LLMRunner
from tests.test_llm import make_conversation, make_turn
from app.personal_assistant.tool_registry import native_tool_analysis
from app.models.llm import Message
from app.personal_assistant.understanding import UnderstandingError


@pytest.mark.parametrize('text,start,end',[
    ('Tạo lịch đọc sách lúc 05:00 ngày 11/05/2027, xong lúc 06:00.',5,6),
    ('Ngày 11/05/2027 tạo lịch đọc sách lúc năm giờ sáng, sáu giờ sáng kết thúc.',5,6),
    ('Ngày tôi chọn là 11/05/2027.\nGiờ bắt đầu là 07:00.\nKết thúc vào 08:00.',7,8),
    ('Ngày 11/05/2027.\n07:00 sáng nhé.\n08:00 thì kết thúc.',7,8),
    ('Ngày 11/05/2027.\nTôi chọn bảy giờ sáng.\nĐến tám giờ sáng.',7,8),
    ('Ngày 11/05/2027.\nBắt đầu 7 giờ sáng.\nMột giờ sau kết thúc.',7,8),
    ('Ngày 11/05/2027 07:00 sáng, kéo dài 60 phút.',7,8),
])
def test_calendar_temporal_evidence_grammatical_forms(text,start,end,monkeypatch):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.services import calendar_voice
    trace=[]
    monkeypatch.setattr(calendar_voice,'pa01_delete_diagnostic',lambda stage,**kw:trace.append((stage,kw)))
    parsed=CalendarVoiceWorkflow()._parse(text,partial=True)
    assert parsed.get('starts_at')==f'2027-05-11T{start:02d}:00:00+07:00',trace
    assert parsed.get('ends_at')==f'2027-05-11T{end:02d}:00:00+07:00'


def test_independent_reminder_native_catalog_uses_existing_scoped_operations():
    names=lambda scopes:{t['function']['name'] for t in native_tool_definitions(scopes,proposals=True,controls=True)}
    assert {'reminder_create_proposal','reminder_delete_proposal'} <= names({'reminder.create','reminder.delete'})
    assert 'reminder_create_proposal' not in names({'reminder.query'})
    assert 'reminder_delete_proposal' not in names({'reminder.query'})


def test_independent_reminder_native_argument_evidence_reaches_existing_validator():
    request=LLMRequest(make_conversation().key,'reminder','Nhắc tôi uống nước ngày 25/12/2026 lúc 15:30.','System',(),LLMSettings())
    allowed={'reminder.create'}
    request=replace(request,tools=native_tool_definitions(allowed,proposals=True,controls=True),tool_choice='required')
    call=NativeToolCall('reminder','reminder_create_proposal',json.dumps({'content':'uống nước','period_text':'ngày 25/12/2026 lúc 15:30'},ensure_ascii=False))
    result=native_tool_analysis(call,request,allowed,proposals=True,controls=True)
    op=result.operations[0]
    assert (op.feature,op.action)==('PA-02','create')
    assert op.entities.content=='uống nước'
    assert op.entities.start.date=='2026-12-25'
    assert op.entities.start.time=='15:30'


def test_required_contract_and_default_auto():
    c=make_conversation()
    request=LLMRequest(c.key,'turn','hello','System',(),LLMSettings())
    assert request.tool_choice=='auto'
    tools=native_tool_definitions(set(),controls=True)
    assert len(tools)==3 and replace(request,tools=tools,tool_choice='required').tool_choice=='required'
    for choice in ('required',{'type':'function','function':{'name':'conversation_reply'}},'none'):
        with pytest.raises(LLMError):replace(request,tool_choice=choice)


@pytest.mark.parametrize('name',['conversation_reply','clarification_request','unsupported_request'])
def test_dialogue_choices_are_terminal_without_backend_authority(name):
    call=NativeToolCall('call',name,json.dumps({'text':'A useful reply.'}))
    with pytest.raises(ValueError):native_conversation_result(call)
    result=native_conversation_result(call,enabled=True)
    assert result['terminal'] and not result['mutated']
    with pytest.raises(ValueError):native_conversation_result(NativeToolCall('bad',name,'{"text":"ok","confirmed":true}'),enabled=True)


def test_provider_sends_required_and_rejects_text_only_success():
    async def run():
        seen=[]
        async def respond(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'Done.'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n\n')
        adapter=LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr('offline')))
        adapter._model_id='fixture';adapter._client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
        request=LLMRequest(make_conversation().key,'turn','hello','System',(),LLMSettings(),tools=native_tool_definitions(set(),controls=True),tool_choice='required')
        try:
            with pytest.raises(LLMError):
                _=[e async for e in adapter.stream(request,AudioContext(deadline=None))]
            assert seen[0]['tool_choice']=='required'
        finally:await adapter.aclose()
    asyncio.run(run())


def test_required_dialogue_uses_one_inference_and_preserves_tool_history():
    async def run():
        requests=[]
        class Adapter:
            async def stream(self,request,context):
                requests.append(request)
                yield ProviderToolCall(NativeToolCall('call','conversation_reply','{"text":"A helpful answer."}'))
                yield ProviderDone(True,'tool_calls')
        async def handler(request,calls,context):
            assert request.tool_choice=='required'
            return [native_conversation_result(calls[0],enabled=True)]
        c=make_conversation();turn=make_turn()
        events=[e async for e in LLMRunner(LLMSettings()).stream(Adapter(),c,c.key,turn,
            TranscriptionResult('hello',True),'System',turn.audio.context,
            tools=native_tool_definitions(set(),controls=True),tool_handler=handler,tool_choice='required')]
        assert len(requests)==1 and events[-1].text=='A helpful answer.'
        await turn.aclose();c.release(turn)
        assert [m.role for m in c.history]==['user','assistant','tool','assistant']
    asyncio.run(run())


def test_required_sparse_create_and_case_grounding():
    tools=native_tool_definitions({'event.create','schedule.query'},proposals=True,controls=True)
    definition=next(t for t in tools if t['function']['name']=='event_create_proposal')
    assert 'start' not in definition['function']['parameters']['properties']
    req=LLMRequest(make_conversation().key,'turn','Ngày mai tôi có lịch gì?','System',(),LLMSettings(),tools=tools,tool_choice='required')
    result=native_tool_analysis(NativeToolCall('read','schedule_query','{"period_text":"ngày mai"}'),req,{'schedule.query'},controls=True)
    assert result.operations[0].entities.start.raw=='Ngày mai'


def test_voice_plan_title_contract_does_not_change_default_catalog():
    def fields(voice):
        tools=native_tool_definitions({'plan.create'},proposals=True,controls=True,voice_dialogue=voice)
        return next(t['function']['parameters'] for t in tools if t['function']['name']=='plan_create_proposal')
    assert 'title' in fields(True)['required']
    assert 'target_query' not in fields(True)['properties']
    assert 'target_query' in fields(False)['properties']


@pytest.mark.parametrize('text,hour',[
    ('Tạo lịch chạy bộ ngày mai buổi sáng từ 5g tới 6g',5),
    ('Chiều mai tôi họp lúc 2 giờ, kéo dài một tiếng',14),
    ('Tối thứ Sáu tuần này tôi học guitar từ tám giờ đến chín giờ',20),
])
def test_clock_period_can_qualify_the_day_or_range(text,hour):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    parsed=CalendarVoiceWorkflow()._parse(text,partial=True)
    assert parsed.get('starts_at') and int(parsed['starts_at'][11:13])==hour
    assert parsed.get('ends_at') and int(parsed['ends_at'][11:13])==hour+1


def test_bare_spoken_hours_survive_accumulated_user_context():
    from app.services.calendar_voice import CalendarVoiceWorkflow
    parsed=CalendarVoiceWorkflow()._parse(
        'Tôi muốn tạo lịch "Yoga".\nNgày 10/02/2027.\nBảy giờ sáng nhé.\nTám giờ sáng thì xong.',partial=True)
    assert parsed['starts_at']=='2027-02-10T07:00:00+07:00'
    assert parsed['ends_at']=='2027-02-10T08:00:00+07:00'


def test_voice_clarifications_preserve_only_consecutive_user_turns():
    tools=native_tool_definitions({'event.create'},proposals=True,controls=True)
    def turn(text):
        return (Message('user',text),Message('tool','{"status":"clarification_request"}',tool_call_id='clarify'),
                Message('assistant','Còn lịch học bơi?'))
    history=(Message('user','Lịch cũ'), Message('assistant','Đã kết thúc.')) + turn('Tạo lịch học đàn.') + turn('Ngày mai.')
    req=LLMRequest(make_conversation().key,'turn','Từ 14:00 đến 15:00.','System',history,LLMSettings(),tools=tools,tool_choice='required')
    call=NativeToolCall('create','event_create_proposal',json.dumps({'title':'học đàn'}))
    def analyze(r):
        return native_tool_analysis(call,r,{'event.create'},proposals=True,controls=True)
    result=analyze(req)
    assert result.raw_input=='Tạo lịch học đàn.\nNgày mai.\nTừ 14:00 đến 15:00.'
    from app.services.calendar_voice import CalendarVoiceWorkflow
    parsed=CalendarVoiceWorkflow()._parse(result.operations[0].source_text, partial=True)
    assert 'T14:00' in parsed['starts_at'] and 'T15:00' in parsed['ends_at']
    with pytest.raises((ValueError, UnderstandingError)):
        analyze(replace(req,history=history+(Message('user','Hủy'),Message('assistant','Đã hủy.'))))


@pytest.mark.parametrize('clock', ['Bốn giờ đến năm giờ chiều.', 'Từ 4g tới 5g chiều.'])
def test_voice_clock_followup_keeps_day_and_spoken_hours(clock):
    from app.services.calendar_voice import CalendarVoiceWorkflow
    flow = CalendarVoiceWorkflow()
    parsed = flow._parse('Hẹn tôi đi bơi vào chiều mai.\n' + clock, partial=True)
    assert 'T16:00' in parsed['starts_at'] and 'T17:00' in parsed['ends_at']
    unclear = flow._parse('Tạo lịch ngày mai từ bốn giờ đến năm giờ', partial=True)
    assert not unclear.get('starts_at')


@pytest.mark.parametrize('parallel', [True, False])
def test_clarification_cannot_chain_another_action_or_repeat(parallel):
    async def run():
        invoked=[]
        class Adapter:
            async def stream(self,request,context):
                yield ProviderToolCall(NativeToolCall('b' if request.continuation else 'a',
                    'event_create_proposal','{"title":"Music"}'))
                if parallel:
                    yield ProviderToolCall(NativeToolCall('c','schedule_query','{}'))
                yield ProviderDone(True,'tool_calls')
        async def handler(request,calls,context):
            invoked.append(calls[0].name)
            return [dict(status='needs_calendar_time', reply='When?', terminal=False,
                         clarify_only=True, mutated=False)]
        c=make_conversation()
        turn=make_turn()
        tools=native_tool_definitions({'event.create','schedule.query'},proposals=True,controls=True)
        events=[e async for e in LLMRunner(LLMSettings()).stream(Adapter(),c,c.key,turn,
            TranscriptionResult('Music',True),'System',turn.audio.context,
            tools=tools,tool_handler=handler,tool_choice='required')]
        assert invoked==['event_create_proposal'] and events[-1].text=='When?'
        await turn.aclose()
        c.release(turn)
    asyncio.run(run())


@pytest.mark.parametrize('status',['needs_calendar_time','needs_business_clarification'])
def test_early_voice_calendar_proposal_only_allows_a_question(status):
    from app.services.live_local import _voice_calendar_clarification
    from app.services.calendar_voice import CalendarVoiceWorkflow
    from app.personal_assistant.tool_registry import _clarified_user_turns
    flow = CalendarVoiceWorkflow()
    text = 'Hẹn tôi đi bơi vào chiều mai.'
    req = LLMRequest(make_conversation().key,'turn',text,'System',(),LLMSettings())
    call = NativeToolCall('id','event_create_proposal','{"title":"đi bơi"}')
    first = _voice_calendar_clarification(req,call,flow)
    assert first['status']=='needs_calendar_time' and not first['mutated'] and not first['terminal']
    first={**first,'status':status}
    history=(Message('user',text),Message('assistant','',tool_calls=(call,)),
             Message('tool',json.dumps(first),tool_call_id='id'))
    retry=replace(req,history=history,continuation=True)
    question = NativeToolCall('ask','clarification_request',json.dumps({'text':'Bạn đi bơi lúc nào?'}))
    reply = _voice_calendar_clarification(retry,question,flow)
    assert reply['reply']=='Bạn đi bơi lúc nào?' and reply['terminal']
    assert _clarified_user_turns(history+(Message('tool',json.dumps(reply),tool_call_id='ask'),))==text
    blocked = _voice_calendar_clarification(retry,NativeToolCall('other','event_delete_proposal','{}'),flow)
    assert blocked['terminal'] and not blocked['mutated'] and not flow._drafts
    assert _voice_calendar_clarification(replace(req,transcript=text+' Từ 4 giờ đến 5 giờ chiều.'),call,flow) is None


@pytest.mark.parametrize('end,accepted',[('8',True),('9',False)])
def test_reordered_calendar_time_must_match_all_original_evidence(end,accepted):
    tools=native_tool_definitions({'event.create'},proposals=True,controls=True)
    source='Tạo lịch đọc sách ngày 24/01/2027.\nBắt đầu 7 giờ sáng.\nKết thúc 8 giờ sáng.'
    req=LLMRequest(make_conversation().key,'turn',source,'System',(),LLMSettings(),tools=tools,tool_choice='required')
    call=NativeToolCall('c','event_create_proposal',json.dumps(
        {'title':'đọc sách','period_text':f'24/01/2027 từ 7 giờ sáng đến {end} giờ sáng'}))
    if accepted:
        result=native_tool_analysis(call,req,{'event.create'},proposals=True,controls=True)
        assert result.raw_input==source
    else:
        with pytest.raises((ValueError,UnderstandingError)):
            native_tool_analysis(call,req,{'event.create'},proposals=True,controls=True)


def test_clarification_context_uses_only_user_evidence():
    tools=native_tool_definitions({'event.create'},proposals=True,controls=True)
    history=(Message('user','Tạo lịch học nhiếp ảnh.'),Message('tool','{"status":"clarification_request"}',tool_call_id='clarify'),Message('assistant','Bạn muốn học bơi lúc nào?'))
    req=LLMRequest(make_conversation().key,'turn','Ngày 22/12/2026 từ 14:00 đến 15:00.','System',history,LLMSettings(),tools=tools,tool_choice='required')
    result=native_tool_analysis(NativeToolCall('create','event_create_proposal','{"title":"học nhiếp ảnh"}'),req,{'event.create'},proposals=True,controls=True)
    assert result.operations[0].entities.title=='học nhiếp ảnh'
    with pytest.raises((ValueError, UnderstandingError)):
        native_tool_analysis(NativeToolCall('bad','event_create_proposal','{"title":"học bơi"}'),req,{'event.create'},proposals=True,controls=True)


def test_partial_calendar_time_normalization_keeps_verified_title_and_missing_end():
    history=(Message('user','Mình muốn lên lịch đọc tiểu thuyết nhưng chưa nói thời gian.'),
             Message('tool','{"status":"clarification_request"}',tool_call_id='a'),
             Message('user','Ngày tôi chọn là 22/06/2027.'),
             Message('tool','{"status":"clarification_request"}',tool_call_id='b'))
    req=LLMRequest(make_conversation().key,'partial','07:00 sáng nhé.','System',history,LLMSettings(),
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True),tool_choice='required')
    call=NativeToolCall('create','event_create_proposal',json.dumps({'title':'đọc tiểu thuyết',
        'period_text':'22/06/2027 lúc 07:00 sáng'},ensure_ascii=False))
    result=native_tool_analysis(call,req,{'event.create'},proposals=True,controls=True)
    assert result.operations[0].entities.title=='đọc tiểu thuyết'
    assert 'end.time_or_duration' in result.operations[0].missing_fields


def test_calendar_clarification_preserves_full_user_name_when_model_shortens_it():
    history=(Message('user','Lên lịch "đọc tiểu thuyết trinh thám" cho tôi.'),
        Message('tool','{"status":"clarification_request"}',tool_call_id='q'))
    req=LLMRequest(make_conversation().key,'name','Ngày 22/06/2027 từ 07:00 đến 08:00.','System',history,LLMSettings(),
        tools=native_tool_definitions({'event.create'},proposals=True,controls=True),tool_choice='required')
    result=native_tool_analysis(NativeToolCall('c','event_create_proposal',json.dumps({'title':'đọc tiểu thuyết'})),
        req,{'event.create'},proposals=True,controls=True)
    assert result.operations[0].entities.title=='đọc tiểu thuyết trinh thám'
