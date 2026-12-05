"""Process-local smoke wiring only. Does not edit production defaults or endpoints."""
import hashlib,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
OUT=Path(__file__).parent
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local',override=False)
os.environ.update(AI_RUNTIME='local',AI_SERVER_BACKEND_MODE='integrated',
 AI_SERVER_BACKEND_URL='http://127.0.0.1:43000',AI_SERVER_BACKEND_ALLOW_LOCAL_HTTP='true',
 AI_SERVER_BACKEND_DEVICE_TOKEN='c'*43,AI_SERVER_BACKEND_CONFIG_TOKEN='d'*43,
 AI_SERVER_BACKEND_QUOTA_TOKEN='e'*43,AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN='b'*43,
 CALENDAR_VOICE_WRITES_ENABLED='false',AI_SERVER_LOG_DIR=str(OUT/'logs'),PA01_TRACE_DEBUG='true',
 PA01_DIAG_CAPTURE_FILE=str(OUT/'turn.jsonl'),PA01_DIAG_CAPTURE_TURNS='20',
 PA01_DIAG_CAPTURE_DEVICE_REF=hashlib.sha256(os.getenv('SMOKE_TEST_DEVICE_ID','4').encode()).hexdigest()[:16])

import httpx
READ_SCOPES=frozenset({'schedule.query','event.query','event.check_conflict','task.query','reminder.query'})
READ_TOOLS=frozenset({'schedule.query','event.query','event.check_conflict','memory.query','task.query',
 'task.unfinished_query','reminder.query','plan.query','report.generate','report.query','assistant.query','planning.context'})
CONTROL_POSTS=frozenset({'/internal/devices/authorize','/internal/devices/heartbeat',
 '/internal/devices/personal-memory','/auth/tool-delegations/device','/internal/ai/resolve-config',
 '/internal/ai/authorize-request','/internal/ai/usage','/internal/ai/turns/start',
 '/internal/ai/turns/user-message','/internal/ai/turns/assistant-message','/internal/ai/turns/complete',
 '/internal/ai/memories/context'})
original_send=httpx.AsyncClient.send
async def guarded_send(self,request,*args,**kwargs):
    url=request.url
    if url.port==8001 and url.path.endswith('/chat/completions'):
        from app.core.logging import pa01_delete_diagnostic
        pa01_delete_diagnostic('native.request',body=json.loads(request.content))
    if url.port==3000:
        raise PermissionError('Production Backend forbidden in isolated smoke')
    if url.port==43000 and request.method not in ('GET','HEAD') and url.path not in CONTROL_POSTS:
        raise PermissionError('Unapproved write endpoint in read-only smoke')
    if url.path.startswith(('/internal/','/auth/tool-delegations')):
        if url.host!='127.0.0.1' or url.port!=43000:
            raise PermissionError('Backend origin outside isolated smoke')
        if url.path.startswith('/internal/tool-execution') and request.method not in ('GET','HEAD'):
            raise PermissionError('Business mutation forbidden in read-only smoke')
        body=json.loads(request.content) if request.content else {}
        if url.path=='/auth/tool-delegations/device' and body.get('scope') not in READ_SCOPES:
            raise PermissionError('Write delegation forbidden in read-only smoke')
        if url.path=='/internal/devices/personal-memory' and body.get('write') is not None:
            raise PermissionError('Memory mutation forbidden in read-only smoke')
        # Only local diagnostic payloads; never headers, proof or service tokens.
        if url.path.startswith('/internal/tool-execution'):
            from app.core.logging import pa01_diagnostic_session_ref,voice_turn_ref
            session_ref=pa01_diagnostic_session_ref.get();turn_ref=voice_turn_ref.get()
            response=await original_send(self,request,*args,**kwargs)
            if session_ref and turn_ref:
                record={'stage':'backend.read','session_ref':session_ref,'turn_ref':turn_ref,
                    'method':request.method,'path':url.path,'query':dict(url.params),'http':response.status_code}
                # Do not consume an SSE/streaming response owned by the caller.
                if not kwargs.get('stream'):
                    try:record['result']=response.json()
                    except ValueError:pass
                from app.core.logging import pa01_delete_diagnostic
                pa01_delete_diagnostic('native.backend_read',**record)
            return response
    return await original_send(self,request,*args,**kwargs)

def create_app():
    httpx.AsyncClient.send=guarded_send
    import app.services.live_local as live
    import app.personal_assistant.tool_registry as registry
    import app.api.lan_robot as lan
    from app.personal_assistant.backend_schedule import BackendScheduleAdapter
    original_definitions=registry.native_tool_definitions
    class ReadOnlyAdapter(BackendScheduleAdapter):
        def supports(self,tool):return tool in READ_TOOLS and super().supports(tool)
        async def execute(self,tool,*args,**kwargs):
            if tool not in READ_TOOLS:raise PermissionError('Mutation disabled')
            return await super().execute(tool,*args,**kwargs)
    live.BackendScheduleAdapter=ReadOnlyAdapter
    registry.native_tool_definitions=lambda allowed,**kw:original_definitions(frozenset(allowed)&READ_TOOLS,proposals=False)
    original_factory=live.create_local_robot
    def native_factory(*args,**kwargs):
        kwargs['enable_native_tools']=True
        result=original_factory(*args,**kwargs)
        assert all('proposal' not in t['function']['name'] for t in result[0].native_tools)
        return result
    lan.create_local_robot=native_factory
    from app.main import create_app as existing_factory
    app=existing_factory()
    import app.core.logging as diagnostic
    diagnostic._PA01_CAPTURE_STAGES |= {'native.request','native.response','native.backend_read'}
    original_lines=app.state.local_llm._lines
    async def lines(response,context):
        async for line in original_lines(response,context):
            if line.startswith('data:'):
                diagnostic.pa01_delete_diagnostic('native.response',packet=line)
            yield line
    app.state.local_llm._lines=lines
    return app

if __name__=='__main__':
    import uvicorn
    uvicorn.run(create_app(),host='127.0.0.1',port=48002,proxy_headers=False,access_log=False)
