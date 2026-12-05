"""Dedicated loopback Gateway; WSS 8443 publication requires separate approval."""
import os,sys,importlib.util
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
os.environ['SMOKE_TEST_DEVICE_ID']='6'
spec=importlib.util.spec_from_file_location('smoke_env',ROOT/'.codex/prompt31l9b2-evidence/start_isolated.py')
env=importlib.util.module_from_spec(spec);spec.loader.exec_module(env)
os.environ['AI_SERVER_LOG_DIR']=str(Path(__file__).parent/'gateway-logs')
import httpx
import app.robot_gateway as gateway
gateway.PUBLIC_HOST='desktop-m27leua.tail022082.ts.net:8443'
gateway.PUBLIC_ORIGIN='https://'+gateway.PUBLIC_HOST
original_connect=gateway.connect
def connect(url,*args,**kwargs):
    if url!='ws://127.0.0.1:8002/ws/robot':raise PermissionError('Unexpected upstream')
    return original_connect('ws://127.0.0.1:48002/ws/robot',*args,**kwargs)
gateway.connect=connect
original_send=httpx.AsyncClient.send
async def send(self,request,*args,**kwargs):
    if request.url.host=='127.0.0.1' and request.url.port==8002:
        if request.url.path not in ('/ready','/internal/robot/reminder-audio'):raise PermissionError('Unexpected upstream')
        request.url=request.url.copy_with(port=48002)
    return await env.guarded_send(self,request,*args,**kwargs)
httpx.AsyncClient.send=send
if __name__=='__main__':
    import uvicorn
    app=gateway.create_gateway()
    # Local foundation deliberately installs a 503 placeholder. For this
    # isolated device bootstrap reuse the existing authenticated OTA route.
    app.application.router.routes=[r for r in app.application.router.routes if getattr(r,'path',None)!='/xiaozhi/ota/']
    from app.api.xiaozhi_ota import router as authenticated_bootstrap
    app.application.include_router(authenticated_bootstrap)
    class DedicatedAuthority:
        async def __call__(self,scope,receive,send):
            if scope['type']=='websocket':
                hosts=[v for k,v in scope['headers'] if k.lower()==b'host']
                from app.core.logging import get_logger,log_event
                import logging
                log_event(get_logger('gateway'),logging.INFO,'smoke.authority','Dedicated WSS authority',
                    status='firmware_host_without_port' if hosts==[b'desktop-m27leua.tail022082.ts.net'] else 'standard_or_rejected')
                # Existing ESP32 client omits non-default port in Host. Only
                # this exact pinned host on the dedicated 48081 listener maps
                # to the pinned 8443 authority; all other checks remain intact.
                if hosts==[b'desktop-m27leua.tail022082.ts.net']:
                    scope=dict(scope,headers=[(k,b'desktop-m27leua.tail022082.ts.net:8443' if k.lower()==b'host' else v) for k,v in scope['headers']])
            return await app(scope,receive,send)
    uvicorn.run(DedicatedAuthority(),host='127.0.0.1',port=48081,proxy_headers=False,access_log=False,
        ws_max_size=4096,ws_max_queue=16,ws_ping_interval=20,ws_ping_timeout=20)
