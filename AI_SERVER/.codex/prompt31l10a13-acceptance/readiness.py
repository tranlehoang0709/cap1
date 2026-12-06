import asyncio, hashlib, json, os, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
import httpx
from pydantic import SecretStr
from app.clients.backend import BackendClient, ServiceTokens, ClientLimits
from app.models.backend import DeviceProof, Authorization
from app.models.llm import ConversationKey
from app.services.device_auth import AuthorizedSession
from app.services.audio_context import AudioContext
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.tool_contracts import QueryArgs
from app.personal_assistant.schema import Temporal
OUT=Path(__file__).parent
responses=[]
send=httpx.AsyncClient.send
async def traced_send(self, request, *args, **kwargs):
    response=await send(self,request,*args,**kwargs)
    if request.url.path.startswith('/internal/tool-execution/'):
        responses.append({'path':request.url.path,'status':response.status_code,'body':response.json()})
    return response
httpx.AsyncClient.send=traced_send

async def main():
    creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
    b=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
    manifest=json.loads((ROOT/'.codex/prompt31l10a13-evidence/changes.json').read_text())
    hashes=[{'file':r['file'],'matches_tested_source':hashlib.sha256((ROOT/r['file']).read_bytes()).hexdigest()==r['sha256']} for r in manifest]
    result={'source':hashes,'owner':b['owner'],'device':b['device'],'session':b['session'],'grants':b['grants']}
    async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as backend:
        session=AuthorizedSession(backend,DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'))
        session.key=ConversationKey('9',b['session'],'6')
        session.delegation_token=await session.calendar_delegation('schedule.query',AudioContext(deadline=time.monotonic()+15))
        ctx=TrustedToolContext('9',b['session'],b['websocket_session'],device_id='6',dialogue_ready=True,delegation_token=session.delegation_token)
        adapter=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
        query=QueryArgs(query='Lịch từ ngày 06/12/2026 đến ngày 12/12/2026',timezone='Asia/Ho_Chi_Minh',
            start=Temporal(raw='06/12/2026',date='2026-12-06',time='00:00'),end=Temporal(raw='13/12/2026',date='2026-12-13',time='00:00'))
        reply=await adapter.execute('schedule.query',query,ctx,operation_id='op1',request_context=AudioContext(deadline=time.monotonic()+15))
        result['schedule']={'status':reply.status,'data':reply.data}
        result['slots']=[]
        for hour in (13,16,20):
            payload={'title':'Kiểm tra khung giờ, không tạo lịch','starts_at':f'2026-12-06T{hour:02}:00:00+07:00',
                'ends_at':f'2026-12-06T{hour+1:02}:00:00+07:00','timezone':'Asia/Ho_Chi_Minh','recurrence_rule':'FREQ=DAILY;UNTIL=20261212T165959Z'}
            checked=await adapter.execute('event.check_conflict',payload,ctx,operation_id='op2',request_context=AudioContext(deadline=time.monotonic()+15))
            result['slots'].append({'start':payload['starts_at'],'end':payload['ends_at'],'recurrence_rule':payload['recurrence_rule'],
                'status':checked.status,'result':checked.data})
        result['http_trace']=adapter.http_trace
        result['backend_responses']=responses
    (OUT/'readiness.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    print(json.dumps({'source_matches':all(r['matches_tested_source'] for r in hashes),'session':b['session'],
        'schedule_status':result['schedule']['status'],'slots':result['slots']},ensure_ascii=False,default=str))

asyncio.run(main())

