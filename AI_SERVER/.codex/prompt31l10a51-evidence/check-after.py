import json,os,time,uuid
from pathlib import Path
import httpx
root=Path(__file__).resolve().parents[2];private=Path(os.environ['LOCALAPPDATA'])/'AIVA-IoT/native-dev'
old=json.loads((private/'authorization-reconnect-check.json').read_text());creds=json.loads((private/'credentials.json').read_text(encoding='utf-8-sig'))
for _ in range(40):
 b=json.loads((root/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text())
 if b['session']!=old['session']:break
 time.sleep(1)
else:raise RuntimeError('No new real Xiaozhi session')
client=httpx.Client(base_url='http://127.0.0.1:43000',timeout=8)
proof={'device_uid':creds['deviceUid'],'credential':creds['credential'],'session_id':b['session'],'proof_nonce':uuid.uuid4().hex,'scope':'event.create','expected_owner':'9'}
def issue(**changes):
 p={**proof,**changes,'proof_nonce':uuid.uuid4().hex}
 return client.post('/auth/tool-delegations/device',json=p,headers={'X-AI-Device-Service':'c'*43})
new=issue();assert new.status_code==200,new.status_code
body={'confirmed':True,'confirmation_proof':'x'*43,'allow_conflict':False,'conflict_version':'a'*64,'idempotency_key':'auth-nonmutation-'+uuid.uuid4().hex,'title':'Authorization-only diagnostic','starts_at':'2027-01-20T07:00:00+07:00','ends_at':'2027-01-20T08:00:00+07:00','timezone':'Asia/Ho_Chi_Minh'}
def denied(token,sid):return client.post('/internal/tool-execution/event-create',params={'session_id':sid,'device_id':'6','scope':'event.create'},json=body,headers={'Authorization':'Bearer '+token,'X-AI-Tool-Service':'b'*43})
rnew=denied(new.json()['delegation_token'],b['session']);rold=denied(old['token'],old['session'])
result={'old_session':old['session'],'new_session':b['session'],'new_delegation':new.status_code,'new_grant_check_invalid_proof':{'http':rnew.status_code,'result':rnew.json()},'old_delegation_request':issue(session_id=old['session']).status_code,'old_token':{'http':rold.status_code,'result':rold.json()},'wrong_owner':issue(expected_owner='10').status_code,'wrong_device_uid':issue(device_uid='not-this-device').status_code,'expiry_unchanged':b['grants'][0]['expiresAt'],'mutation_attempted':False}
(root/'.codex/prompt31l10a51-evidence/runtime-authorization.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
(private/'authorization-reconnect-check.json').unlink()
