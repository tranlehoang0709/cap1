import json,os,uuid
from pathlib import Path
import httpx
root=Path(__file__).resolve().parents[2]
private=Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev'
creds=json.loads((private/'credentials.json').read_text(encoding='utf-8-sig'))
binding=json.loads((root/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
headers={'X-AI-Device-Service':'c'*43}
# Match the existing authenticated device-delegation contract; never print credentials/tokens.
proof={'device_uid':creds['deviceUid'],'credential':creds['credential'],'session_id':binding['session'],'proof_nonce':uuid.uuid4().hex,'scope':'event.create','expected_owner':'9'}
r=httpx.post('http://127.0.0.1:43000/auth/tool-delegations/device',json=proof,headers=headers,timeout=10)
print(json.dumps({'stage':'current_session_delegation','session':binding['session'],'http':r.status_code,'response_fields':list(r.json())}))
if r.status_code==200:
 (private/'authorization-reconnect-check.json').write_text(json.dumps({'session':binding['session'],'token':r.json()['delegation_token']}))
else: print(r.text[:500])
