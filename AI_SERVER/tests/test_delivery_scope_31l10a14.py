import ast,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
import httpx
import pytest

pytestmark = pytest.mark.usefixtures('restore_process_environment')

def policy():
    source=Path('.codex/prompt31l9b2-evidence/start_isolated.py').read_text(encoding='utf-8-sig')
    tree=ast.parse(source)
    selected=ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)
        and n.name in ('create_test_active','approved_payload','scoped_post')],type_ignores=[])
    env={'json':json,'datetime':datetime,'timezone':timezone,'CREATE_SESSIONS':{'new'},
        'CREATE_TEST':{'mode':'development','scopes':['event.create'],'allowReconnect':True,
        'expiresAt':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
        'userId':'9','deviceId':'6','reminderDelivery':True}}
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('MEMORY_SCOPES','DEVELOPMENT_SCOPES') for t in node.targets):
            exec(compile(ast.Module(body=[node],type_ignores=[]),'policy-scopes','exec'),env)
    exec(compile(selected,'isolated-policy','exec'),env)
    return env

@pytest.mark.parametrize('action',['voice-claim','voice-ready','voice-complete'])
def test_delivery_only_for_current_device_session_and_finite_grant(action):
    p=policy()
    def allowed(device='6',session='new'):
        return p['scoped_post'](httpx.Request('POST',f'http://127.0.0.1:43000/internal/tool-execution/reminders/{action}?device_id={device}&session_id={session}',json={}))
    assert allowed()
    assert not allowed(device='7') and not allowed(session='old')
    p['CREATE_TEST']['expiresAt']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
    assert not allowed()

def test_delivery_does_not_open_reminder_create_or_other_owner_delegation():
    p=policy()
    assert not p['scoped_post'](httpx.Request('POST','http://127.0.0.1:43000/internal/tool-execution/reminders/create-confirm?device_id=6&session_id=new',json={}))
    for owner,scope,expected in [('9','reminder.delivery',True),('10','reminder.delivery',False),('9','reminder.create',False)]:
        assert p['scoped_post'](httpx.Request('POST','http://127.0.0.1:43000/auth/tool-delegations/device',
            json={'scope':scope,'expected_owner':owner,'session_id':'new'}))==expected

def test_adapter_admission_uses_its_authenticated_owner_device_session():
    from types import SimpleNamespace
    p=policy()
    tree=ast.parse(Path('.codex/prompt31l9b2-evidence/start_isolated.py').read_text(encoding='utf-8-sig'))
    cls=next(n for n in ast.walk(tree) if isinstance(n,ast.ClassDef) and n.name=='ReadOnlyAdapter')
    p['BackendScheduleAdapter']=type('Base',(),{'supports':lambda self,tool:True})
    p['READ_TOOLS']=set()
    exec(compile(ast.Module(body=[cls],type_ignores=[]),'adapter-policy','exec'),p)
    for owner,device,sid,allowed in [('9','6','new',True),('10','6','new',False),('9','7','new',False),('9','6','old',False)]:
        adapter=p['ReadOnlyAdapter']()
        adapter.delegation_provider=SimpleNamespace(__self__=SimpleNamespace(key=SimpleNamespace(user_id=owner,device_id=device,session_id=sid)))
        assert adapter.supports('reminder.delivery')==allowed
