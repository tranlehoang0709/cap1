import pytest
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from app.services.device_auth import AuthorizedSession
from app.models.backend import DeviceProof, Authorization
from pydantic import SecretStr

def test_calendar_delegation_owner_and_binding():
    asyncio.run(check())

async def check():
    client = SimpleNamespace(issue_device_delegation=AsyncMock())
    session = AuthorizedSession(client, DeviceProof(deviceUid='fixture', credential=SecretStr('x'*43)),
                                Authorization(allowed=True, ownerUserId='9', deviceId='6'))
    client.issue_device_delegation.return_value = SimpleNamespace(scope='event.create', session_id=session.key.session_id,
                                                               device_id='6', delegation_token=SecretStr('token'))
    assert await session.calendar_delegation('event.create', None) == 'token'
    assert client.issue_device_delegation.call_args.kwargs['expected_owner'] == '9'
    client.issue_device_delegation.return_value.session_id = 'old'
    with pytest.raises(Exception):
        await session.calendar_delegation('event.create', None)
    session.valid = False
    with pytest.raises(Exception):
        await session.calendar_delegation('event.create', None)
