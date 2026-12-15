import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.usefixtures('restore_process_environment')


def test_memory_endpoints_require_exact_development_grant_and_live_binding(monkeypatch, tmp_path):
    scopes = ['memory.create', 'memory.query', 'memory.update', 'memory.delete']
    config = {
        'userId': '9', 'deviceId': '6', 'mode': 'development', 'scopes': scopes,
        'allowReconnect': True,
        'expiresAt': (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
    }
    path = tmp_path / 'grant.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    monkeypatch.setenv('CALENDAR_CREATE_TEST_CONFIG', str(path))
    spec = importlib.util.spec_from_file_location(
        'isolated_memory_fixture', Path('.codex/prompt31l9b2-evidence/start_isolated.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.CREATE_SESSIONS.add('active')

    from app.personal_assistant.tool_registry import native_tool_definitions
    catalog = native_tool_definitions(frozenset(scopes), proposals=True, controls=True)
    names = {tool['function']['name'] for tool in catalog}
    assert {'memory_query', 'memory_create_proposal', 'memory_update_proposal',
            'memory_delete_proposal', 'conversation_reply', 'clarification_request',
            'unsupported_request'} <= names

    def request(endpoint, body):
        return httpx.Request('POST', 'http://127.0.0.1:43000' + endpoint, json=body)

    endpoints = {
        'memory.create': ('/internal/devices/personal-memory',
                           {'expectedOwner': '9', 'deviceUid': 'fixture-device', 'write': {'preference': 'fixture'}}),
        'memory.query': ('/internal/devices/personal-memory',
                         {'expectedOwner': '9', 'deviceUid': 'fixture-device', 'write': None}),
        'memory.update': ('/internal/ai/memories/update',
                          {'expectedOwner': '9', 'deviceUid': 'fixture-device', 'memory_id': 'fixture'}),
        'memory.delete': ('/internal/devices/personal-memory/delete',
                          {'expectedOwner': '9', 'deviceUid': 'fixture-device', 'memory_id': 'fixture'}),
    }
    for scope, (endpoint, body) in endpoints.items():
        assert module.scoped_post(request(endpoint, body)), scope
        module.CREATE_TEST['scopes'].remove(scope)
        assert not module.scoped_post(request(endpoint, body)), scope
        module.CREATE_TEST['scopes'].append(scope)
        assert not module.scoped_post(request(endpoint, {**body, 'expectedOwner': '10'})), scope
        assert not module.scoped_post(request(endpoint, {**body, 'deviceUid': ''})), scope

    module.CREATE_SESSIONS.clear()
    assert not module.scoped_post(request(*endpoints['memory.delete']))
    module.CREATE_TEST['scopes'].append('memory.*')
    assert not module.create_test_active('9', '6', 'active')
