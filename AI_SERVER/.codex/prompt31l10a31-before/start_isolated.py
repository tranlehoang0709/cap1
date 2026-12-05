"""Process-local smoke wiring only. Does not edit production defaults or endpoints."""
import hashlib,json,os,sys,time,uuid,shutil,re
from datetime import datetime,timezone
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
 PA01_DIAG_CAPTURE_TURNS='20',
 PA01_DIAG_CAPTURE_DEVICE_REF=hashlib.sha256(os.getenv('SMOKE_TEST_DEVICE_ID','4').encode()).hexdigest()[:16])

import httpx

def configure_capture(root=None):
    """Arm the existing capture gate with a fresh private file per AI process."""
    root=Path(root) if root else Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/business-capture'
    root.mkdir(parents=True,exist_ok=True)
    # These are only directories created by this diagnostic, never credentials.
    for old in root.glob('capture-*'):
        if old.is_dir() and not old.is_symlink() and time.time()-old.stat().st_mtime>86400:
            shutil.rmtree(old)
    folder=root/('capture-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    folder.mkdir()
    target=folder/'turn.jsonl'
    os.environ['PA01_DIAG_CAPTURE_FILE']=str(target)
    (OUT/'active-capture.json').write_text(json.dumps({'file':str(target),'created_at':datetime.now(timezone.utc).isoformat(),
        'capture_seconds':900,'max_turns':20,'retention_seconds':86400,'pid':os.getpid()},indent=2),encoding='utf-8')
    return folder

def capture_safe(value):
    """Credential fields/known environment secrets never enter private traces."""
    if isinstance(value,dict):
        return {str(k):'[REDACTED]' if re.fullmatch(r'(?i)(?:.*credential.*|authorization|.*secret.*|password|api[_-]?key|access[_-]?token|refresh[_-]?token|delegation[_-]?token)',str(k)) else capture_safe(v)
                for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [capture_safe(x) for x in value]
    if isinstance(value,str):
        for key,secret in os.environ.items():
            if re.search(r'(?i)(secret|password|credential|api_key|service_token|chat_token)',key) and len(secret)>=20:
                value=value.replace(secret,'[REDACTED]')
        from app.core.logging import redact_sensitive
        return redact_sensitive(value)
    return value

def capture(stage,**payload):
    try:
        from app.core.logging import pa01_delete_diagnostic
        pa01_delete_diagnostic(stage,**capture_safe(payload))
    except Exception:
        # Instrumentation cannot change a successful workflow into failure.
        pass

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
        capture('native.request',body=json.loads(request.content))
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
                record={'session_ref':session_ref,'turn_ref':turn_ref,
                    'method':request.method,'path':url.path,'query':dict(url.params),'http':response.status_code}
                # Do not consume an SSE/streaming response owned by the caller.
                if not kwargs.get('stream'):
                    try:record['result']=response.json()
                    except ValueError:pass
                capture('native.backend_read',**record)
            return response
    return await original_send(self,request,*args,**kwargs)

def create_app():
    folder=configure_capture()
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
            started=time.monotonic()
            result=await super().execute(tool,*args,**kwargs)
            arguments=args[0] if args else None
            capture('native.workflow_backend',tool=tool,arguments=arguments.model_dump(mode='json') if hasattr(arguments,'model_dump') else None,
                status=result.status,result=result.data,backend_confirmed=result.backend_confirmed,elapsed_ms=(time.monotonic()-started)*1000)
            return result
        async def reminder_exchange(self,action,payload,*args,**kwargs):
            started=time.monotonic()
            result=await super().reminder_exchange(action,payload,*args,**kwargs)
            capture('native.reminder_backend',action=action,arguments=payload,result=result,elapsed_ms=(time.monotonic()-started)*1000)
            return result
    live.BackendScheduleAdapter=ReadOnlyAdapter
    registry.native_tool_definitions=lambda allowed,**kw:original_definitions(frozenset(allowed)&READ_TOOLS,proposals=False)
    original_factory=live.create_local_robot
    def native_factory(*args,**kwargs):
        kwargs['enable_native_tools']=True
        result=original_factory(*args,**kwargs)
        assert all('proposal' not in t['function']['name'] for t in result[0].native_tools)
        orch=result[0]
        transcribe=orch._transcribe
        async def traced_transcribe(turn):
            final=await transcribe(turn)
            capture('native.turn',session_ref=orch.pa01_session_ref,turn_ref=orch._ref(),
                session_id=args[3],dialogue_session_id=args[2].key.session_id,turn_id=turn.turn_id,
                device_id=args[2].key.device_id,owner_id=args[2].key.user_id,transcript=final.text)
            return final
        orch._transcribe=traced_transcribe
        return result
    lan.create_local_robot=native_factory
    from app.main import create_app as existing_factory
    app=existing_factory()
    import app.core.logging as diagnostic
    diagnostic._PA01_CAPTURE_STAGES |= {'native.request','native.response','native.backend_read','native.turn',
        'native.validation','native.workflow_result','native.workflow_backend','native.reminder_backend',
        'native.provider_done','native.provider_call','native.provider_error','native.memory_backend'}
    native_analysis=registry.native_tool_analysis
    def traced_analysis(call,request,*args,**kwargs):
        try:
            result=native_analysis(call,request,*args,**kwargs)
        except Exception as error:
            capture('native.validation',tool=call.name,arguments=json.loads(call.arguments),status='rejected',error_type=type(error).__name__)
            raise
        capture('native.validation',tool=call.name,arguments=json.loads(call.arguments),status='accepted',analysis=result.model_dump(mode='json'))
        return result
    registry.native_tool_analysis=traced_analysis
    native_handler=live.handle_native_tool_calls
    async def traced_handler(request,calls,*args,**kwargs):
        started=time.monotonic();result=await native_handler(request,calls,*args,**kwargs)
        capture('native.workflow_result',calls=[{'name':c.name,'arguments':json.loads(c.arguments)} for c in calls],
            results=result,elapsed_ms=(time.monotonic()-started)*1000)
        return result
    live.handle_native_tool_calls=traced_handler
    backend_post=app.state.backend_client._post
    async def traced_post(path,request,*args,**kwargs):
        started=time.monotonic();result=await backend_post(path,request,*args,**kwargs)
        if path in ('/internal/devices/personal-memory','/internal/ai/memories/context'):
            capture('native.memory_backend',path=path,arguments=request.model_dump(mode='json'),
                result=result.model_dump(mode='json'),elapsed_ms=(time.monotonic()-started)*1000)
        return result
    app.state.backend_client._post=traced_post
    original_lines=app.state.local_llm._lines
    async def lines(response,context):
        async for line in original_lines(response,context):
            if line.startswith('data:'):
                # Parse JSON before redaction so nested secret keys are removed.
                raw=line[5:].strip()
                capture('native.response',packet=json.loads(raw) if raw!='[DONE]' else '[DONE]')
            yield line
    app.state.local_llm._lines=lines
    provider=app.state.local_llm.stream
    async def traced_provider(request,context,**options):
        from app.models.llm import ProviderDone,ProviderToolCall
        started=time.monotonic();text_chars=0
        stream=provider(request,context,**options)
        try:
            async for event in stream:
                if isinstance(event,ProviderDone):
                    capture('native.provider_done',complete=event.complete,reason=event.reason,
                        text_chars=text_chars,elapsed_ms=(time.monotonic()-started)*1000)
                elif isinstance(event,ProviderToolCall):
                    capture('native.provider_call',name=event.call.name,arguments=json.loads(event.call.arguments))
                else:text_chars+=len(getattr(event,'text',''))
                yield event
        except Exception as error:
            capture('native.provider_error',error_type=type(error).__name__,code=str(getattr(error,'code','')),
                elapsed_ms=(time.monotonic()-started)*1000)
            raise
        finally:
            await stream.aclose()
    app.state.local_llm.stream=traced_provider
    # Reuse the existing event loop for expiry, no polling worker. Also purge
    # expired capture directories on the next startup if the process was off.
    from contextlib import asynccontextmanager
    original_lifespan=app.router.lifespan_context
    @asynccontextmanager
    async def retain_private_capture(application):
        import asyncio
        asyncio.get_running_loop().call_later(86400,lambda:shutil.rmtree(folder,ignore_errors=True))
        async with original_lifespan(application):yield
    app.router.lifespan_context=retain_private_capture
    return app

if __name__=='__main__':
    import uvicorn
    uvicorn.run(create_app(),host='127.0.0.1',port=48002,proxy_headers=False,access_log=False)
