import importlib.util,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
import httpx
import pytest

pytestmark = pytest.mark.usefixtures('restore_process_environment')

def test_scoped_launcher_guards(monkeypatch,tmp_path):
 payload={'title':'fixture','starts_at':'2026-12-14T09:00:00+07:00','ends_at':'2026-12-14T10:00:00+07:00','timezone':'Asia/Ho_Chi_Minh'}
 config={'userId':'9','deviceId':'6','expiresAt':(datetime.now(timezone.utc)+timedelta(minutes=2)).isoformat(),'payloads':[payload]}
 f=tmp_path/'config.json';f.write_text(json.dumps(config));monkeypatch.setenv('CALENDAR_CREATE_TEST_CONFIG',str(f))
 spec=importlib.util.spec_from_file_location('scoped_fixture',Path('.codex/prompt31l9b2-evidence/start_isolated.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 module.CREATE_SESSIONS.add('new')
 def request(path,body,session='new',device='6'):
  return httpx.Request('POST','http://127.0.0.1:43000'+path,params={'session_id':session,'device_id':device},json=body)
 assert module.scoped_post(request('/internal/tool-execution/event-create',payload))
 for path in ['/internal/tool-execution/event-update','/internal/tool-execution/event-delete','/internal/tool-execution/planning-commit','/internal/tool-execution/reminders/create-confirm']:
  assert not module.scoped_post(request(path,payload))
 assert not module.scoped_post(request('/internal/tool-execution/event-create',payload,session='old'))
 assert not module.scoped_post(request('/internal/tool-execution/event-create',payload,device='4'))
 assert not module.scoped_post(request('/internal/tool-execution/event-create',{**payload,'title':'other'}))
 assert not module.scoped_post(request('/internal/tool-execution/event-create',{**payload,'recurrence_rule':'FREQ=DAILY'}))
 assert module.create_test_active('9','6','new')
 assert not module.create_test_active('10','6','new')
 module.CREATE_TEST['expiresAt']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
 assert not module.scoped_post(request('/internal/tool-execution/event-create',payload))
