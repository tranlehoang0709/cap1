"""Async management client; explicit credentials, bounded resources, zero retries."""

import asyncio
from dataclasses import dataclass, field
from enum import StrEnum
import ipaddress
import json
import math
import re
import time
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr, TypeAdapter, ValidationError

from app.models import backend as dto
from app.models.audio import AudioError, ErrorCode, positive_int
from app.services.audio_context import AudioContext
from app.core.logging import trace_event, voice_turn_ref, pa01_diagnostic_session_ref


class BackendCode(StrEnum):
    TIMEOUT = "backend_timeout"
    NETWORK = "backend_network_error"
    HTTP = "backend_http_denied"
    INVALID_RESPONSE = "backend_invalid_response"
    CANCELLED = "backend_cancelled"
    CLOSED = "backend_closed"
    BINDING = "backend_identity_mismatch"
    BLOCKED = "integration_blocked"
    DUPLICATE = "duplicate_execution"
    CONFLICT = "usage_report_conflict"
    LIMIT = "backend_resource_limit"


class BackendError(Exception):
    def __init__(self, code: BackendCode, *, status: int | None = None, reason: str | None = None):
        self.code, self.status, self.reason = code, status, reason
        super().__init__(code.value)  # Never interpolate backend body or secret.

    @property
    def transient(self):
        """A failed control-plane call is not proof that device authority was revoked."""
        return (self.code in (BackendCode.NETWORK, BackendCode.TIMEOUT)
                or self.code == BackendCode.HTTP and (
                    self.status == 429 or self.status is not None and self.status >= 500
                    or self.status == 409 and self.reason in ('AUTHORIZATION_RETRY', 'HEARTBEAT_CONFLICT')))


@dataclass(frozen=True)
class ServiceTokens:
    device: SecretStr = field(repr=False)
    config: SecretStr = field(repr=False)
    quota: SecretStr = field(repr=False)

    def __post_init__(self):
        for value in (self.device, self.config, self.quota):
            dto.validate_credential(value)
        if len({v.get_secret_value() for v in (self.device, self.config, self.quota)}) != 3:
            raise ValueError("Separate service credentials required")


@dataclass(frozen=True)
class ClientLimits:
    timeout_seconds: float
    max_connections: int
    max_response_bytes: int

    def __post_init__(self):
        if (type(self.timeout_seconds) not in (float, int) or not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0
            or not positive_int(self.max_connections) or not positive_int(self.max_response_bytes)):
            raise ValueError("Explicit positive HTTP budgets required")


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


class BackendClient:
    def __init__(self, base_url: str, tokens: ServiceTokens, limits: ClientLimits, *, allow_local_http=False,
                 transport: httpx.AsyncBaseTransport | None = None, device_delegation=False):
        parts = urlsplit(base_url)
        local = parts.hostname == "localhost"
        try:
            local = local or ipaddress.ip_address(parts.hostname or "").is_loopback
        except ValueError:
            pass
        if (parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/")
            or not parts.hostname or parts.scheme not in ("https", "http")
            or (parts.scheme == "http" and not (allow_local_http is True and local))):
            raise ValueError("HTTPS Backend origin required; local HTTP requires explicit opt-in")
        self._tokens, self._limits = tokens, limits
        self._device_delegation = device_delegation
        self._slots = asyncio.Semaphore(limits.max_connections)
        self._closed = False
        self._client = httpx.AsyncClient(base_url=base_url, trust_env=False, follow_redirects=False,
            timeout=httpx.Timeout(limits.timeout_seconds),
            limits=httpx.Limits(max_connections=limits.max_connections, max_keepalive_connections=limits.max_connections),
            transport=transport)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.aclose()

    async def aclose(self):
        self._closed = True
        await self._client.aclose()

    async def _post(self, path, request, token, result_type, context, *, extra_headers=None):
        if self._closed:
            raise BackendError(BackendCode.CLOSED)
        try:
            payload = request.model_dump(mode="json", exclude_none=True)
            if isinstance(request, (dto.DeviceProof, dto.DeviceToolDelegationRequest)):
                payload["credential"] = request.credential.get_secret_value()
            async def exchange():
                async with self._slots:
                    headers={"Authorization": "Bearer " + token.get_secret_value(), "Accept": "application/json"}
                    if extra_headers:
                        headers.update(extra_headers)
                    async with self._client.stream("POST", path, json=payload, headers=headers) as response:
                        data = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(data) + len(chunk) > self._limits.max_response_bytes:
                                raise BackendError(BackendCode.INVALID_RESPONSE)
                            data.extend(chunk)
                        if response.status_code != 200:
                            reasons = {"SERVICE_UNAUTHORIZED", "CONTRACT_NOT_APPROVED", "DEVICE_UNAUTHORIZED",
                                "DEVICE_ACCESS_DENIED", "AUTHORIZATION_RETRY", "AUTHORIZATION_UNAVAILABLE", "INVALID_INPUT",
                                "PROVIDER_UNAVAILABLE", "MODEL_UNAVAILABLE", "PROFILE_NOT_CONFIGURED", "MODEL_REQUIRED",
                                "CREDENTIAL_REQUIRED", "CREDENTIAL_UNAVAILABLE", "SYSTEM_SCOPE_NOT_ALLOWED",
                                "HEARTBEAT_FROM_FUTURE", "HEARTBEAT_CONFLICT", "INVALID_HEARTBEAT_TIMEOUT", "MONITORING_UNAVAILABLE", "QUOTA_BLOCKED", "QUOTA_EXCEEDED",
                                "QUOTA_POLICY_MISSING", "QUOTA_SCHEMA_NOT_READY", "QUOTA_UNAVAILABLE", "REQUEST_CONTEXT_CONFLICT",
                                "TOKEN_RESERVATION_REQUIRED", "USAGE_CONTEXT_CONFLICT", "USAGE_REPORT_CONFLICT",
                                "USAGE_REPORT_TIMEOUT_NOT_CONFIGURED", "QUOTA_REQUEST_CONFLICT"}
                            reason = None
                            try:
                                body = json.loads(data.decode("utf-8"), object_pairs_hook=_object)
                                if isinstance(body, dict):
                                    candidate = body.get("reason", body.get("message"))
                                    if isinstance(candidate, str) and candidate in reasons:
                                        reason = candidate
                            except (ValueError, UnicodeError):
                                pass
                            raise BackendError(BackendCode.HTTP, status=response.status_code, reason=reason)
                        if response.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                            raise BackendError(BackendCode.INVALID_RESPONSE)
                        decoded = json.loads(data.decode("utf-8"), object_pairs_hook=_object,
                                             parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
                        return TypeAdapter(result_type).validate_python(decoded, strict=True)
            # Finite total timeout covers slot wait, all chunks and HTTP operations.
            async with asyncio.timeout(self._limits.timeout_seconds):
                return await context.run(exchange)
        except BackendError:
            raise
        except (TimeoutError, httpx.TimeoutException):
            raise BackendError(BackendCode.TIMEOUT) from None
        except AudioError as error:
            raise BackendError(BackendCode.CANCELLED if error.code == ErrorCode.CANCELLED else BackendCode.TIMEOUT) from None
        except httpx.RequestError:
            raise BackendError(BackendCode.NETWORK) from None
        except (ValueError, ValidationError, TypeError):
            raise BackendError(BackendCode.INVALID_RESPONSE) from None

    async def authorize(self, request: dto.DeviceProof, context: AudioContext):
        return await self._post("/internal/devices/authorize", request, self._tokens.device, dto.Authorization, context)

    async def issue_device_delegation(self, request: dto.DeviceProof, session_id: str, nonce: str,
                                      scope: str, context: AudioContext, *, expected_owner=None):
        delegation = dto.DeviceToolDelegationRequest(device_uid=request.deviceUid, credential=request.credential,
            session_id=session_id, proof_nonce=nonce, scope=scope, expected_owner=expected_owner)
        return await self._post("/auth/tool-delegations/device", delegation, self._tokens.device, dto.ToolDelegation, context)

    async def heartbeat(self, request: dto.Heartbeat, context: AudioContext):
        return await self._post("/internal/devices/heartbeat", request, self._tokens.device, dto.HeartbeatResult, context)

    async def device_personal_memory(self, request: dto.DevicePersonalMemoryRequest, context: AudioContext):
        path = "/internal/devices/personal-memory"
        operation = "memory.create" if request.write else "memory.read"
        headers = {}
        request_id = voice_turn_ref.get()
        session_ref = pa01_diagnostic_session_ref.get()
        if request_id and re.fullmatch(r"[0-9a-f]{16}", request_id):
            headers["X-Request-ID"] = request_id
        if session_ref and re.fullmatch(r"[0-9a-f]{16}", session_ref):
            headers["X-Session-Ref"] = session_ref
        started = time.monotonic()
        trace_event("pa04.memory.backend_request", "START", started_at=started,
                    context=context, operation=operation, endpoint=path,
                    expected_count=len(request.write or {}))
        try:
            result = await self._post(path, request, self._tokens.device,
                                      dto.DevicePersonalMemoryResult, context,
                                      extra_headers=headers)
            trace_event("pa04.memory.backend_request", "END", started_at=started,
                        context=context, operation=operation, endpoint=path,
                        http_status=200, returned_count=len(result.items),
                        readback_match=result.saved is True)
            return result
        except asyncio.CancelledError:
            trace_event("pa04.memory.backend_request", "CANCELLED", started_at=started,
                        context=context, operation=operation, endpoint=path)
            raise
        except BackendError as error:
            trace_event("pa04.memory.backend_request", "ERROR", started_at=started,
                        context=context, operation=operation, endpoint=path,
                        http_status=error.status, error=error)
            raise
        except Exception as error:
            trace_event("pa04.memory.backend_request", "ERROR", started_at=started,
                        context=context, operation=operation, endpoint=path, error=error)
            raise

    async def confirm_reminder_receipt(self, request: dto.DeviceReminderReceiptRequest, context: AudioContext):
        result = await self._post("/internal/devices/reminder-receipt", request,
                                  self._tokens.device, dto.DeviceReminderReceiptResult, context)
        if (result.reminderId, result.deliveryId) != (request.reminderId, request.deliveryId):
            raise BackendError(BackendCode.BINDING)
        return result

    async def resolve_config(self, request: dto.ConfigRequest, context: AudioContext):
        result = await self._post("/internal/ai/resolve-config", request, self._tokens.config, dto.ResolvedConfig, context)
        if result.userId != request.userId:
            raise BackendError(BackendCode.BINDING)
        if (request.providerId is not None and result.provider.id != request.providerId
                or request.modelId is not None and result.model.id != request.modelId):
            raise BackendError(BackendCode.BINDING)
        return result

    async def admit(self, request: dto.Admission, context: AudioContext):
        result = await self._post("/internal/ai/authorize-request", request, self._tokens.quota,
                                  dto.AdmissionResult | dto.AdmissionReplay, context)
        if result.requestId != request.requestId or result.providerId != request.providerId:
            raise BackendError(BackendCode.BINDING)
        return result

    async def report_usage(self, request: dto.UsageReport, context: AudioContext):
        result = await self._post("/internal/ai/usage", request, self._tokens.quota, dto.UsageResult, context)
        if result.requestId != request.requestId or result.status.lower() != request.status:
            raise BackendError(BackendCode.BINDING)
        return result

    async def start_turn(self, request: dto.TurnStart, context: AudioContext):
        return await self._post('/internal/ai/turns/start', request, self._tokens.config, dto.TurnResult, context)

    async def record_user_message(self, user_id: str, session_id: str, content: str, context: AudioContext):
        return await self._post('/internal/ai/turns/user-message',
            dto.TurnUserMessage(userId=user_id, sessionId=session_id, content=content),
            self._tokens.config, dto.TurnMessageSaved, context)

    async def record_assistant_message(self, user_id: str, session_id: str, content: str, provider_id: str, context: AudioContext):
        return await self._post('/internal/ai/turns/assistant-message',
            dto.TurnAssistantMessage(userId=user_id, sessionId=session_id, content=content, providerId=provider_id),
            self._tokens.config, dto.TurnMessageSaved, context)

    async def complete_turn(self, request: dto.TurnComplete, context: AudioContext):
        result = await self._post('/internal/ai/turns/complete', request, self._tokens.config, dto.TurnSaved, context)
        if result.sessionId != request.sessionId:
            raise BackendError(BackendCode.BINDING)
        return result

    async def complete_history_turn(self,user_id,session_id,context):
        return await self._post('/internal/ai/turns/history-complete',
            dto.TurnHistoryComplete(userId=user_id,sessionId=session_id),self._tokens.config,dto.TurnSaved,context)

    async def memory_context(self, user_id: str, device_id: str, context: AudioContext):
        request = dto.MemoryContextRequest(userId=user_id, deviceId=device_id)
        result = await self._post('/internal/ai/memories/context', request, self._tokens.config,
                                  dto.MemoryContextResult, context)
        if result.userId != user_id:
            raise BackendError(BackendCode.BINDING)
        return result

    async def upsert_memories(self, user_id: str, device_id: str, memories, context: AudioContext):
        request = dto.MemoryUpsertRequest(userId=user_id, deviceId=device_id,
            memories=tuple(dto.MemoryUpsertItem(key=item.key, value=item.value) for item in memories))
        result = await self._post('/internal/ai/memories/upsert', request, self._tokens.config,
                                  dto.MemoryUpsertResult, context)
        if result.userId != user_id or {item.key for item in result.saved} != {item.key for item in request.memories}:
            raise BackendError(BackendCode.BINDING)
        return result

    async def selective_memory_update(self, request: dto.SelectiveMemoryUpdateRequest,
                                      context: AudioContext):
        """Execute only with a trusted confirmation proof from the consent workflow."""
        return await self._post('/internal/ai/memories/update', request,
                                self._tokens.device, dto.SelectiveMemoryUpdateResult, context)

    async def selective_memory_delete(self, request: dto.SelectiveMemoryDeleteRequest,
                                      context: AudioContext):
        """Execute a delete only with trusted confirmation proof."""
        return await self._post('/internal/devices/personal-memory/delete', request,
                                self._tokens.device, dto.SelectiveMemoryDeleteResult, context)
