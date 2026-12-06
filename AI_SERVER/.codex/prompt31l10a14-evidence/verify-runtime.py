import asyncio,json,os,sys,time
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from pydantic import SecretStr
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits,BackendError
from app.models.backend import DeviceProof,Authorization
from app.models.llm import ConversationKey
from app.services.device_auth import AuthorizedSession
from app.services.audio_context import AudioContext
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.backend_schedule import BackendScheduleAdapter

async def main():
    creds=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
    binding=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
    proof=DeviceProof(deviceUid=creds['deviceUid'],credential=SecretStr(creds['credential']))
    result={'owner':binding['owner'],'device':binding['device'],'session':binding['session']}
    async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as backend:
        session=AuthorizedSession(backend,proof,Authorization(allowed=True,ownerUserId='9',deviceId='6'))
        session.key=ConversationKey('9',binding['session'],'6')
        ctx=AudioContext(deadline=time.monotonic()+20)
        token=await session.calendar_delegation('reminder.delivery',ctx)
        result['delivery_delegation_valid']=bool(token)
        try:
            await backend.issue_device_delegation(proof,binding['session'],uuid4().hex,'reminder.delivery',ctx,expected_owner='10')
            result['owner_mismatch_rejected']=False
        except BackendError as error:
            result['owner_mismatch_rejected']=True;result['owner_mismatch_code']=str(error.code)
        adapter=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
        trusted=TrustedToolContext('9',binding['session'],binding['websocket_session'],device_id='6',dialogue_ready=True)
        payload={'title':'Kiểm tra giờ trống, không tạo lịch','starts_at':'2026-12-06T16:00:00+07:00',
            'ends_at':'2026-12-06T17:00:00+07:00','timezone':'Asia/Ho_Chi_Minh','recurrence_rule':'FREQ=DAILY;UNTIL=20261212T165959Z'}
        checked=await adapter.execute('event.check_conflict',payload,trusted,operation_id='op1',request_context=AudioContext(deadline=time.monotonic()+15))
        result['free_slot']={'status':checked.status,'data':checked.data}
        reminders=await adapter.reminder_exchange('query',{},trusted,AudioContext(deadline=time.monotonic()+15))
        result['reminder_query']=reminders
        result['http_trace']=adapter.http_trace
    (Path(__file__).parent/'runtime-authorization.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='reminder_query'},ensure_ascii=False,default=str))

asyncio.run(main())
