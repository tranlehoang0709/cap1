"""Authorize explicit provisioned proof. No MAC mapping or firmware token guessing."""

from datetime import datetime, timezone
import hmac
from uuid import uuid4
from pydantic import SecretStr

from app.clients.backend import BackendClient, BackendCode, BackendError
from app.models import backend as dto
from app.models.llm import ConversationKey
from app.services.orchestrator import Control


def validate_local_device_credential(credentials, uid: str, credential: str) -> bool:
    """Validate a provisioned local credential; UID/MAC alone is never proof."""
    if isinstance(credential, SecretStr):
        credential = credential.get_secret_value()
    if not isinstance(uid, str) or not isinstance(credential, str):
        return False
    expected = credentials.get(uid)
    if expected is None:
        return False
    return hmac.compare_digest(expected.get_secret_value().encode("utf-8"), credential.encode("utf-8"))


class AuthorizedSession:
    def __init__(self, client: BackendClient, proof: dto.DeviceProof, authorization: dto.Authorization, delegation_token: str | None = None):
        self.client, self._proof, self.authorization = client, proof, authorization
        self.key = ConversationKey(authorization.ownerUserId, uuid4().hex, authorization.deviceId)
        self.delegation_token = delegation_token
        self.config = None
        self.orchestrator = None
        self.valid = True

    def bind(self, orchestrator):
        if not self.valid or orchestrator.key != self.key or self.orchestrator is not None:
            raise BackendError(BackendCode.BINDING)
        self.orchestrator = orchestrator

    def start_turn(self, turn_id: str):
        if not self.valid or self.config is None or self.orchestrator is None:
            raise BackendError(BackendCode.BINDING)
        return self.orchestrator.start_turn(turn_id)

    def microphone(self, turn_id, frame):
        if not self.valid or self.config is None or self.orchestrator is None:
            return False
        return self.orchestrator.microphone(turn_id, frame)

    async def invalidate(self, command=Control.REVOKE):
        self.valid = False
        if self.orchestrator is not None and self.orchestrator.turn is not None:
            await self.orchestrator.control(command, key=self.key, turn_id=self.orchestrator.turn.turn_id)

    async def resolve(self, context, *, include_credential=False,
                      provider_id: str | None = None, model_id: str | None = None):
        if not self.valid:
            raise BackendError(BackendCode.BINDING)
        try:
            self.config = await self.client.resolve_config(dto.ConfigRequest(
                userId=self.key.user_id, deviceId=self.key.device_id,
                providerId=provider_id, modelId=model_id,
                includeCredential=True if include_credential else None), context)
            return self.config
        except BackendError:
            await self.invalidate()
            raise

    async def confirm_reminder_receipt(self, reminder_id, delivery_id, context):
        if not self.valid:
            raise BackendError(BackendCode.BINDING)
        return await self.client.confirm_reminder_receipt(dto.DeviceReminderReceiptRequest(
            deviceUid=self._proof.deviceUid, credential=self._proof.credential,
            expectedOwner=self.authorization.ownerUserId, reminderId=reminder_id, deliveryId=delivery_id), context)

    async def personal_memory(self, context, *, write=None, habit_metadata=None):
        if not self.valid:
            raise BackendError(BackendCode.BINDING)
        return await self.client.device_personal_memory(dto.DevicePersonalMemoryRequest(
            deviceUid=self._proof.deviceUid, credential=self._proof.credential,
            expectedOwner=self.authorization.ownerUserId, write=write,
            habitMetadata=habit_metadata), context)

    async def calendar_delegation(self, scope, context):
        if not self.valid:
            raise BackendError(BackendCode.BINDING)
        task_scope = scope in ('task.query', 'task.create', 'task.update', 'reminder.query', 'reminder.create', 'reminder.update', 'reminder.delete', 'reminder.delivery')
        options = {'expected_owner': self.key.user_id} if task_scope else {}
        result = await self.client.issue_device_delegation(
            self._proof, self.key.session_id, uuid4().hex, scope, context, **options)
        if task_scope and (not self.valid or
                (result.scope, result.session_id, result.device_id) !=
                (scope, self.key.session_id, self.key.device_id)):
            raise BackendError(BackendCode.BINDING)
        return result.delegation_token.get_secret_value()

    async def heartbeat_received(self, context, *, telemetry: dto.Telemetry | None = None, received_at: datetime | None = None):
        """Call only for an approved direct robot heartbeat, NEVER WS Ping/Pong.

        Timestamp is server receipt time; callers retrying must preserve it. No
        timer/telemetry source is invented. No automatic retries are performed.
        """
        if not self.valid:
            raise BackendError(BackendCode.BINDING)
        received_at = datetime.now(timezone.utc) if received_at is None else received_at
        if received_at.tzinfo is None or received_at.utcoffset().total_seconds() != 0:
            raise ValueError("UTC server receipt timestamp required")
        request = dto.Heartbeat(deviceUid=self._proof.deviceUid, credential=self._proof.credential,
            observedAt=received_at.replace(microsecond=0).isoformat().replace("+00:00", "Z"), telemetry=telemetry)
        try:
            result = await self.client.heartbeat(request, context)
            if result.deviceId != self.key.device_id:
                raise BackendError(BackendCode.BINDING)
            return result
        except BackendError:
            await self.invalidate()
            raise


async def authorize_device(client: BackendClient, proof: dto.DeviceProof, context, *, expected_device_id: str | None = None):
    """Proof/optional ID must come from approved provisioning, not self-declared MAC."""
    authorization = await client.authorize(proof, context)
    if expected_device_id is not None and authorization.deviceId != expected_device_id:
        raise BackendError(BackendCode.BINDING)
    session = AuthorizedSession(client, proof, authorization)
    issue = getattr(client, 'issue_device_delegation', None) if getattr(client, '_device_delegation', False) else None
    if issue is not None:
        delegation = await issue(proof, session.key.session_id, uuid4().hex, "schedule.query", context)
        session.delegation_token = delegation.delegation_token.get_secret_value()
    return session
