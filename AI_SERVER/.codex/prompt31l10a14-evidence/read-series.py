import asyncio,json,os,sys,time
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from pydantic import SecretStr
from app.clients.backend import BackendClient,ServiceTokens,ClientLimits
from app.models.backend import DeviceProof,Authorization
from app.models.llm import ConversationKey
from app.services.device_auth import AuthorizedSession
from app.services.audio_context import AudioContext
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.personal_assistant.backend_schedule import BackendScheduleAdapter
async def main():
    credentials=json.loads((Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev/credentials.json').read_text(encoding='utf-8-sig'))
    binding=json.loads((ROOT/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
    async with BackendClient('http://127.0.0.1:43000',ServiceTokens(SecretStr('c'*43),SecretStr('d'*43),SecretStr('e'*43)),ClientLimits(8,2,65536),allow_local_http=True) as backend:
        session=AuthorizedSession(backend,DeviceProof(deviceUid=credentials['deviceUid'],credential=SecretStr(credentials['credential'])),Authorization(allowed=True,ownerUserId='9',deviceId='6'))
        session.key=ConversationKey('9',binding['session'],'6')
        adapter=BackendScheduleAdapter('http://127.0.0.1:43000','b'*43,delegation_provider=session.calendar_delegation)
        ctx=TrustedToolContext('9',binding['session'],binding['websocket_session'],device_id='6',dialogue_ready=True)
        reply=await adapter.execute('schedule.query',SimpleNamespace(query='lịch tuần',timezone='Asia/Ho_Chi_Minh',
            from_iso='2026-12-06T00:00:00+07:00',to_iso='2026-12-13T00:00:00+07:00'),ctx,operation_id='op1',request_context=AudioContext(deadline=time.monotonic()+15))
        rows=[r for r in (reply.data or {}).get('items',[]) if str(r.get('id'))=='91' or str(r.get('series_id'))=='91']
        result={'status':reply.status,'master_id':91,'occurrences':rows,'http_trace':adapter.http_trace}
        (Path(__file__).parent/'series-readback.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'status':reply.status,'master_id':91,'occurrence_count':len(rows),'starts':[r.get('starts_at') for r in rows]}))
asyncio.run(main())
