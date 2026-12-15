import asyncio
from datetime import datetime
from urllib.parse import parse_qs
import httpx
from app.personal_assistant.schema import generation_schema
from app.personal_assistant.tool_contracts import QueryArgs
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_boundary import TrustedToolContext

def test_generation_schema_excludes_pa_without_operations():
    schema = generation_schema(server_operation_ids=True, strict_scope_contract=True)
    variants = schema.get('anyOf', [])
    assert variants, 'Gemma grammar must encode the same scope/operations invariant as Interpretation'
    assert all('operations' in v['required'] for v in variants)
    for variant in variants:
        if 'pa' in variant['properties']['scope'].get('enum', []):
            assert variant['properties']['operations']['minItems'] == 1

def test_schedule_day_uses_local_midnight_and_exclusive_end(monkeypatch):
    requests = []
    def reply(request):
        requests.append(request)
        return httpx.Response(200, json={'items':[]})
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: original(**kw, transport=httpx.MockTransport(reply)))
    async def run():
        adapter = BackendScheduleAdapter('http://backend.test','test-service')
        args = QueryArgs(query='hôm nay', timezone='Asia/Ho_Chi_Minh',
            start={'raw':'hôm nay','date':'2026-12-13'},end={'raw':'hôm nay','date':'2026-12-13'})
        result = await adapter.execute('schedule.query', args,
            TrustedToolContext('u','s','r',dialogue_ready=True,delegation_token='test-delegation'),operation_id='op1',request_context=None)
        assert result.status == 'SUCCESS'
    asyncio.run(run())
    params = parse_qs(requests[0].url.query.decode())
    assert datetime.fromisoformat(params['from'][0]).isoformat() == '2026-12-12T17:00:00+00:00'
    assert datetime.fromisoformat(params['to'][0]).isoformat() == '2026-12-13T17:00:00+00:00'

def test_web_schedule_uses_verified_workflow_and_shared_formatter(monkeypatch):
    from types import SimpleNamespace
    from datetime import timezone
    from test_local_chat import local_app, TOKEN
    from app.personal_assistant.schema import Analysis, Operation, Entities, Temporal
    from app.personal_assistant.understanding import IntentUnderstanding
    from app.personal_assistant.workflow import WorkflowOrchestrator
    from app.personal_assistant.workflow_store import WorkflowStore
    from app.personal_assistant.tool_boundary import ToolExecutionBoundary
    app, _ = local_app(monkeypatch)
    monkeypatch.setenv('AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN', TOKEN)
    text = 'hôm nay tôi có lịch gì'
    analysis = Analysis(scope='pa', operations=[Operation(id='op1',intent=text,source_text=text,
        feature='PA-08',action='query',entities=Entities(
            start=Temporal(raw='hôm nay',date='2026-12-13'),end=Temporal(raw='hôm nay',date='2026-12-13')))],
        raw_input=text,reference_time=datetime(2026,12,13,tzinfo=timezone.utc),timezone='Asia/Ho_Chi_Minh',model='test')
    async def analyze(*args, **kwargs): return analysis
    monkeypatch.setattr(IntentUnderstanding,'analyze',analyze)
    app.state.pa_workflows=WorkflowOrchestrator(
        boundary=ToolExecutionBoundary(BackendScheduleAdapter('http://backend.test',TOKEN)),store=WorkflowStore())
    requests=[]
    original_get=httpx.AsyncClient.get
    async def get(client,url,*args,**kwargs):
        if str(url).startswith('http://backend.test/'):
            requests.append(kwargs)
            return httpx.Response(200,json={'items':[{'id':'17','title':'Khám bệnh',
                'starts_at':'2026-12-13T01:00:00Z','ends_at':'2026-12-13T02:00:00Z'}]},request=httpx.Request('GET',url))
        return await original_get(client,url,*args,**kwargs)
    monkeypatch.setattr(httpx.AsyncClient,'get',get)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            response=await client.post('/internal/pa08-chat',headers={'X-AI-Tool-Service':TOKEN},
                json={'user_id':'u','session_id':'web_conv_8','content':text,'delegation':'bounded-read-grant'})
            assert response.status_code==200,response.text
            body=response.json()
            assert body['grounded'] is True and body['tool']=='schedule.query'
            assert 'Khám bệnh' in body['content']
            assert requests[0]['params']['session_id']=='web_conv_8'
            assert requests[0]['headers']['Authorization']=='Bearer bounded-read-grant'
    asyncio.run(run())

def test_text_chat_has_budget_for_complete_planning_answers(monkeypatch):
    from test_local_chat import local_app, TOKEN
    app, fake = local_app(monkeypatch)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            response=await client.post('/local/chat',headers={'Authorization':'Bearer '+TOKEN},
                json={'user_id':'u','session_id':'s','content':'giup toi tao ke hoach hoc python'})
            assert response.status_code==200
            assert fake.requests[-1].config.max_output_tokens >= 1024
    asyncio.run(run())
