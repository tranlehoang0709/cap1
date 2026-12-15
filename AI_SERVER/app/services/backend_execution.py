"""Quota admission and usage settlement for isolated mocks or authenticated Gemini."""

import asyncio
import logging
import sys
import time
import json
from hashlib import sha256
from uuid import uuid4

from app.clients.backend import BackendCode, BackendError
from app.models import backend as dto
from app.models.audio import AudioError, ErrorCode, positive_int
from app.models.llm import LLMError, LLMErrorCode, ProviderDone, ProviderToolCall, Message
from app.services.llm import _BoundedTurnIds
from app.services.mock_llm import MockLLMAdapter
from app.services.user_rate_limit import UserRateLimit
from app.core.logging import get_logger, log_event

logger = get_logger("backend_execution")


class UsageReporter:
    """Bounded, in-memory, coalesced reports. NOT a durable accounting outbox.

    Ambiguous failure/cancel is retained: no blind automatic resend. Backend
    does support identical report idempotency, for explicit reconciliation.
    """
    def __init__(self, client, *, max_entries: int):
        if not positive_int(max_entries):
            raise ValueError("Explicit report retention bound required")
        self.client, self.max_entries = client, max_entries
        self._entries = {}
        self.pending = set()
        self.rate_limit = UserRateLimit()

    def reserve(self, request_id):
        if request_id in self._entries:
            raise BackendError(BackendCode.DUPLICATE)
        if len(self._entries) >= self.max_entries:
            # Evict oldest settled (non-pending) entries so long-running processes
            # never hit a hard 10,000-request ceiling while retaining all in-flight
            # or ambiguous unsettled reports for idempotency/reconciliation.
            for existing_id in list(self._entries):
                if existing_id not in self.pending:
                    del self._entries[existing_id]
                    if len(self._entries) < self.max_entries:
                        break
        if len(self._entries) >= self.max_entries:
            raise BackendError(BackendCode.LIMIT)
        self._entries[request_id] = (None, None)
        self.pending.add(request_id)

    async def submit(self, report: dto.UsageReport, context):
        if report.requestId not in self._entries:
            self.reserve(report.requestId)
        previous, task = self._entries[report.requestId]
        if previous is not None:
            if previous != report:
                raise BackendError(BackendCode.CONFLICT)
            return await asyncio.shield(task)
        # Record immutable body BEFORE scheduling HTTP; concurrent duplicates coalesce.
        task = asyncio.create_task(self.client.report_usage(report, context))
        self._entries[report.requestId] = (report, task)
        try:
            result = await task
            self.pending.discard(report.requestId)
            return result
        except BaseException:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise


class QuotaLLMAdapter:
    """Quota wrapper for explicitly isolated mocks or BE-authenticated Gemini.

    Live requests bind the delivered credential to admission's credential ID,
    use persisted BE conversation/session IDs, and settle provider actual usage.
    Unknown usage remains pending; it is never replaced by estimated zeroes.
    """
    def __init__(self, delegate, session, reporter: UsageReporter, *, mock_only: bool,
                 max_total_tokens: str | None, report_context_factory, execution_slots=None,
                 defer_turn_completion: bool = False, expected_system_prompt: str | None = None,
                 credential_source: str = "BACKEND", expected_provider_code: str = "GEMINI"):
        self.delegate, self.session, self.reporter = delegate, session, reporter
        self.mock_only, self.budget, self.report_context_factory = mock_only, max_total_tokens, report_context_factory
        if max_total_tokens is not None:
            dto.bigint(max_total_tokens)
        self._attempted = _BoundedTurnIds()
        self._provider_started = _BoundedTurnIds()
        self._prepared = {}
        self._pending_completions = {}
        self._native_pending = {}
        self.defer_turn_completion = defer_turn_completion
        self.expected_system_prompt = expected_system_prompt
        self.credential_source = credential_source
        self.expected_provider_code = expected_provider_code
        self.execution_slots = execution_slots
        self._initial_persisted = None
        self._history_initialized = False
        self._response_records = {}
        self._history_turns = {}

    async def restore_history(self, conversation):
        if self.mock_only or self._history_initialized:
            return
        session=self.session
        persisted=await session.client.start_turn(dto.TurnStart(userId=session.key.user_id,
            conversationId=getattr(session,'conversation_id',None),source=getattr(session,'history_source','live'),
            deviceId=None if session.key.device_id=='web' else session.key.device_id,
            channel='web' if session.key.device_id=='web' else 'robot'),self.report_context_factory())
        conversation.restore_history(session.key,tuple(Message(m.role,m.content) for m in persisted.history))
        session.conversation_id=persisted.conversationId
        self._initial_persisted=persisted
        self._history_initialized=True

    async def record_transcript(self,turn_id,transcript):
        if self.mock_only or not self.session.valid:return
        session=self.session
        persisted=self._history_turns.get(turn_id) or self._initial_persisted
        self._initial_persisted=None
        if persisted is None:
            persisted=await session.client.start_turn(dto.TurnStart(userId=session.key.user_id,
                conversationId=getattr(session,'conversation_id',None),source=getattr(session,'history_source','live'),
                deviceId=None if session.key.device_id=='web' else session.key.device_id,
                channel='web' if session.key.device_id=='web' else 'robot'),self.report_context_factory())
        session.conversation_id=persisted.conversationId
        self._history_turns[turn_id]=persisted
        await session.client.record_user_message(session.key.user_id,persisted.sessionId,transcript,self.report_context_factory())

    def _validate_mode(self):
        config = self.session.config
        if self.mock_only is True and isinstance(self.delegate, MockLLMAdapter):
            return
        env_system = (self.credential_source == "ENV_SYSTEM" and config is not None
                      and config.provider.code == 'GEMINI'
                      and config.credentialScope == 'SYSTEM'
                      and config.credentialSource == 'ENV_SYSTEM'
                      and config.credentialReference is None and config.credential is None)
        backend_credential = (self.credential_source != "ENV_SYSTEM" and config is not None
                      and config.credential is not None and config.credential.get_secret_value().strip()
                      and config.credentialReference is not None)
        local_env = (self.credential_source == "LOCAL_ENV" and config is not None
                     and config.provider.code == "LOCAL"
                     and config.credentialScope == "NONE" and config.credentialSource == "NONE"
                     and config.credentialReference is None and config.credential is None)
        if self.expected_provider_code == "GEMINI":
            from app.clients.gemini_llm import GeminiLLMAdapter
            delegate_valid = isinstance(self.delegate, GeminiLLMAdapter)
        elif self.expected_provider_code == "LOCAL":
            from app.clients.local.llama import LlamaServerAdapter
            delegate_valid = isinstance(self.delegate, LlamaServerAdapter)
        else:
            delegate_valid = False
        if (self.mock_only is not False or not delegate_valid
                or config is None or config.provider.code != self.expected_provider_code
                or not (local_env or env_system or backend_credential)
                or self.budget is None or int(self.budget) <= 0):
            raise BackendError(BackendCode.BLOCKED)

    async def prepare(self, turn_id, context, *, continuation=False, previous_persisted=None):
        self._validate_mode()
        session, config = self.session, self.session.config
        if not session.valid or config is None or turn_id in self._prepared:
            raise BackendError(BackendCode.DUPLICATE)
        request_id = str(uuid4())
        self.reporter.rate_limit.claim(session.key.user_id)
        self.reporter.reserve(request_id)
        persisted = previous_persisted if continuation else None
        if not continuation and turn_id in self._history_turns:
            persisted=self._history_turns[turn_id]
        elif not continuation and self._initial_persisted is not None:
            persisted=self._initial_persisted
            self._initial_persisted=None
        elif not self.mock_only and not continuation:
            persisted = await session.client.start_turn(dto.TurnStart(userId=session.key.user_id,
                conversationId=getattr(session, 'conversation_id', None),
                source=getattr(session, 'history_source', 'live'),
                deviceId=None if session.key.device_id == 'web' else session.key.device_id,
                channel='web' if session.key.device_id == 'web' else 'robot'), context)
            session.conversation_id = persisted.conversationId
        admission = await session.client.admit(dto.Admission(requestId=request_id,
            userId=session.key.user_id, deviceId=None if session.key.device_id == 'web' else session.key.device_id,
            providerId=config.provider.id, modelId=config.model.id, maxTotalTokens=self.budget,
            sessionId=persisted.sessionId if persisted else None,
            conversationId=persisted.conversationId if persisted else None), context)
        if not admission.allowed or not admission.executionAllowed:
            raise BackendError(BackendCode.DUPLICATE)
        if admission.reservedTokens != self.budget:
            raise BackendError(BackendCode.BINDING)
        if (not self.mock_only and self.credential_source in ("ENV_SYSTEM", "LOCAL_ENV")
                and admission.credentialId is not None):
            raise BackendError(BackendCode.BINDING)
        if (not self.mock_only and self.credential_source not in ("ENV_SYSTEM", "LOCAL_ENV")
                and (config.credentialReference is None or admission.credentialId != config.credentialReference.id)):
            # Rotation/revocation between resolve and admission must never cause
            # execution under a key different from the ledger credential.
            raise BackendError(BackendCode.BINDING)
        self._prepared[turn_id] = (request_id, persisted)
        return request_id

    async def settle_unused(self, turn_id):
        """Release a prepared admission only when no LLM call was attempted.

        This is used for empty/STT-failed/cancelled audio turns. Once the
        provider stream starts, usage may be ambiguous and must remain pending
        unless Gemini supplies actual usage.
        """
        if turn_id in self._provider_started:
            return False
        prepared = self._prepared.pop(turn_id, None)
        if prepared is None:
            return False
        request_id, _persisted = prepared
        await self.reporter.submit(dto.UsageReport(
            requestId=request_id, providerId=self.session.config.provider.id,
            status="cancelled", inputTokens=0, outputTokens=0,
            durationMs=0), self.report_context_factory())
        return True

    async def finish_turn(self, turn_id, *, played: bool):
        """Persist a completed answer only after the output sink confirms playback."""
        pending = self._pending_completions.pop(turn_id, None)
        self._native_pending.pop(turn_id, None)
        self._prepared.pop(turn_id, None)
        self._history_turns.pop(turn_id,None)
        if pending is None or not played or self.mock_only:
            return False
        session, persisted, request_id, transcript, answer = pending
        if persisted is None or not 0 < len(answer) <= 16000:
            return False
        await session.client.complete_turn(dto.TurnComplete(userId=session.key.user_id,
            sessionId=persisted.sessionId, requestId=request_id,
            content=transcript, response=answer), self.report_context_factory())
        return True

    async def record_response(self, turn_id, transcript, answer):
        """Persist the final Server/runner response, never provider tool fragments."""
        if self.mock_only or not answer or not self.session.valid:
            return
        session=self.session
        fingerprint=sha256(json.dumps([transcript,answer],ensure_ascii=False).encode()).hexdigest()
        recorded=self._response_records.get(turn_id)
        if recorded:
            previous_fingerprint,persisted,saved=recorded
            if previous_fingerprint!=fingerprint:
                raise BackendError(BackendCode.CONFLICT)
            if saved:return
        prepared=self._prepared.get(turn_id)
        persisted=recorded[1] if recorded else prepared[1] if prepared else self._history_turns.get(turn_id) or self._initial_persisted
        self._initial_persisted=None
        if persisted is None:
            persisted=await session.client.start_turn(dto.TurnStart(
            userId=session.key.user_id, conversationId=getattr(session,'conversation_id',None),
            source=getattr(session,'history_source','live'),
            deviceId=None if session.key.device_id=='web' else session.key.device_id,
            channel='web' if session.key.device_id=='web' else 'robot'),self.report_context_factory())
        session.conversation_id=persisted.conversationId
        self._response_records[turn_id]=(fingerprint,persisted,False)
        await session.client.record_user_message(session.key.user_id,persisted.sessionId,transcript,self.report_context_factory())
        await session.client.record_assistant_message(session.key.user_id,persisted.sessionId,answer,
            session.config.provider.id,self.report_context_factory())
        finish_history=getattr(session.client,'complete_history_turn',None)
        if callable(finish_history):
            await finish_history(session.key.user_id,persisted.sessionId,self.report_context_factory())
        self._response_records[turn_id]=(fingerprint,persisted,True)
        while len(self._response_records)>4096:
            self._response_records.pop(next(iter(self._response_records)))
        if prepared:
            self._pending_completions[turn_id]=(session,persisted,prepared[0],transcript,answer)

    async def stream(self, request, context):
        session, config = self.session, self.session.config
        self._validate_mode()
        if (not session.valid or config is None or request.key != session.key
            or request.config.model != config.model.modelCode
            or (self.expected_system_prompt is not None and
                not (request.system_prompt == self.expected_system_prompt or
                     request.system_prompt.startswith(self.expected_system_prompt + "\n\nTrusted PA-04 memory context:")))
            or (self.expected_system_prompt is None and request.system_prompt != config.profile.systemPrompt)):
            raise BackendError(BackendCode.BINDING)
        continuation = self._native_pending.get(request.turn_id) if request.continuation else None
        if request.continuation:
            if continuation is None:
                raise BackendError(BackendCode.DUPLICATE)
            previous, issued, persisted, rounds = continuation
            prefix = previous.history + (() if previous.continuation else (Message('user', previous.transcript),))
            tail = request.history[len(prefix):]
            if (rounds > 2 or request.key != previous.key or request.transcript != previous.transcript
                    or request.system_prompt != previous.system_prompt or request.tools != previous.tools
                    or request.reference_time != previous.reference_time
                    or request.config != previous.config or request.history[:len(prefix)] != prefix
                    or len(tail) != len(issued) + 1 or tail[0] != Message('assistant', '', tool_calls=issued)
                    or any(m.role != 'tool' or m.tool_call_id != c.id for m, c in zip(tail[1:], issued))):
                raise BackendError(BackendCode.BINDING)
        elif request.turn_id in self._attempted:
            raise BackendError(BackendCode.DUPLICATE)
        # Local Provider owns template/token accounting and sliding history.
        # Comparing UTF-8 bytes to reserved tokens here prevented that trimming
        # from running, even when the real model context would fit.
        if not self.mock_only and self.expected_provider_code != 'LOCAL' and (len(request.system_prompt.encode()) + len(request.transcript.encode())
                + (len(json.dumps(request.tools).encode()) if request.tools else 0)
                + sum(len(m.text.encode()) + sum(len(c.arguments.encode()) for c in m.tool_calls)
                      for m in request.history) + request.config.max_output_tokens > int(self.budget)):
            raise BackendError(BackendCode.LIMIT)
        if continuation:
            self._native_pending.pop(request.turn_id)
            self._prepared.pop(request.turn_id, None)
            await self.prepare(request.turn_id, context, continuation=True, previous_persisted=persisted)
        if request.turn_id not in self._prepared:
            await self.prepare(request.turn_id, context)
        request_id, persisted = self._prepared[request.turn_id]
        if not self.mock_only and persisted and not request.continuation:
            # Persist the transcript as soon as STT has produced it. This is
            # independent of TTS/playback acknowledgement.
            await session.client.record_user_message(session.key.user_id, persisted.sessionId,
                request.transcript, context)
        self._attempted.add(request.turn_id)
        stream = None
        acquired = False
        usage = None
        answer = ''
        status = "failed"
        issued = []
        native_complete = False
        started = time.monotonic()
        try:
            if not self.mock_only and self.execution_slots is not None:
                await context.run(self.execution_slots.acquire)
                acquired = True
            if not self.mock_only and self.expected_provider_code == "LOCAL":
                actual_model = await self.delegate.discover_model()
                if not self.delegate.matches_model(config.model.modelCode, actual_model):
                    raise BackendError(BackendCode.BINDING)
            if not self.mock_only and self.expected_provider_code != "LOCAL":
                input_tokens = await self.delegate.count_input_tokens(request, context)
                if input_tokens + request.config.max_output_tokens > int(self.budget):
                    raise BackendError(BackendCode.LIMIT)
            stream = (self.delegate.stream(request, context, enable_thinking=False)
                      if self.expected_provider_code == "LOCAL"
                      else self.delegate.stream(request, context))
            async for event in stream:
                self._provider_started.add(request.turn_id)
                context.check()
                if isinstance(event, ProviderDone):
                    usage = event.usage
                    status = "success" if event.complete else "failed"
                    native_complete = event.complete and event.reason == 'tool_calls' and bool(issued)
                elif isinstance(event, ProviderToolCall):
                    issued.append(event.call)
                elif hasattr(event, 'text'):
                    answer = (answer + event.text)[:501]
                yield event
        finally:
            exc = sys.exc_info()[1]
            if (isinstance(exc, asyncio.CancelledError)
                or isinstance(exc, AudioError) and exc.code == ErrorCode.CANCELLED
                or isinstance(exc, LLMError) and exc.code == LLMErrorCode.CANCELLED):
                status = "cancelled"
            elif exc is not None and not (isinstance(exc, GeneratorExit) and native_complete):
                status = "failed"
            try:
                context.check()
            except AudioError as error:
                status = "cancelled" if error.code == ErrorCode.CANCELLED else "failed"
            try:
                if stream is not None:
                    await stream.aclose()
            finally:
                if acquired:
                    self.execution_slots.release()
                if (not self.defer_turn_completion and not self.mock_only and status == 'success' and persisted
                        and 0 < len(answer) <= 500):
                    try:
                        await session.client.record_assistant_message(session.key.user_id, persisted.sessionId,
                            answer, config.provider.id, self.report_context_factory())
                    except BackendError as error:
                        # Message persistence is independent of the voice
                        # playback critical path. Keep quota/usage settlement
                        # fail-closed, but do not discard an already completed
                        # provider response before TTS can play it.
                        log_event(logger, logging.WARNING, "history.assistant_persist_failed",
                                  "Assistant message persistence failed; continuing voice pipeline",
                                  error_code=error.code.value, http_status=error.status,
                                  stage="history")
                # Unknown usage MUST stay pending; never invent zero actuals.
                if usage is not None:
                    settled = await self.reporter.submit(dto.UsageReport(requestId=request_id, providerId=config.provider.id,
                        status=status, inputTokens=usage.input_tokens, outputTokens=usage.output_tokens,
                        durationMs=int((time.monotonic() - started) * 1000)),
                        self.report_context_factory())
                    if not self.mock_only:
                        if settled.budgetExceeded:
                            raise BackendError(BackendCode.LIMIT)
                        if status == 'success' and persisted and 0 < len(answer) <= 500:
                            if self.defer_turn_completion:
                                self._pending_completions[request.turn_id] = (
                                    session, persisted, request_id, request.transcript, answer)
                            else:
                                await session.client.complete_turn(dto.TurnComplete(userId=session.key.user_id,
                                    sessionId=persisted.sessionId, requestId=request_id,
                                    content=request.transcript, response=answer), self.report_context_factory())
                    if native_complete and status == 'success':
                        self._native_pending[request.turn_id] = (
                            request, tuple(issued), persisted, continuation[3] + 1 if continuation else 1)
                elif not self.mock_only and exc is None:
                    # Keep admission pending when Gemini supplied no actual usage.
                    raise BackendError(BackendCode.BLOCKED)
