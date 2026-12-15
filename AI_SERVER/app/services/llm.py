"""Provider-neutral runner with bounded output, isolated history and half duplex."""

import asyncio
from collections import deque
from collections.abc import AsyncIterator
import re
import logging
import time
import json
from dataclasses import replace
from datetime import datetime, timezone
from typing import Protocol

from app.core.llm_config import LLMSettings
from app.models.audio import AudioError, ErrorCode, TranscriptionResult, positive_int
from app.models.llm import (
    ConversationKey, LLMError, LLMErrorCode, LLMRequest, LLMResult, Message,
    ProviderDelta, ProviderDone, ProviderToolCall, TextChunk,
)
from app.services.audio_context import AudioContext
from app.services.turn_input import HalfDuplexTurn, TurnPhase
from app.core.logging import get_logger, log_event, trace_event

logger = get_logger("llm_runner")


class LLMAdapter(Protocol):
    def stream(self, request: LLMRequest, context: AudioContext) -> AsyncIterator[ProviderDelta | ProviderToolCall | ProviderDone]: ...


class _BoundedTurnIds:
    """Bounded duplicate-turn tracker so long-running sessions never leak memory."""
    def __init__(self, max_size: int = 4096):
        self._max_size = max_size
        self._order: deque[str] = deque()
        self._seen: set[str] = set()

    def __contains__(self, item: str) -> bool:
        return item in self._seen

    def __len__(self) -> int:
        return len(self._seen)

    def add(self, item: str) -> None:
        if item in self._seen:
            return
        if len(self._order) >= self._max_size:
            evicted = self._order.popleft()
            self._seen.discard(evicted)
        self._order.append(item)
        self._seen.add(item)


def _message_chars(item: Message) -> int:
    return len(item.text) + sum(len(c.arguments) for c in item.tool_calls)


def _split_history_turns(history: tuple[Message, ...]) -> list[tuple[Message, ...]]:
    """Group messages into atomic turns starting at each user message."""
    turns: list[tuple[Message, ...]] = []
    current: list[Message] = []
    for item in history:
        if item.role == "user" and current:
            turns.append(tuple(current))
            current = [item]
        else:
            current.append(item)
    if current:
        turns.append(tuple(current))
    return turns


def _trim_history_window(history: tuple[Message, ...], *, max_turns: int, max_chars: int) -> tuple[Message, ...]:
    """Keep the most recent complete turns fitting within turn and character budgets."""
    if not history or max_chars <= 0:
        return ()
    turns = _split_history_turns(history)
    if len(turns) > max_turns:
        turns = turns[-max_turns:]
    total = sum(_message_chars(m) for t in turns for m in t)
    while turns and total > max_chars:
        dropped = turns.pop(0)
        total -= sum(_message_chars(m) for m in dropped)
    return tuple(m for t in turns for m in t)


class Conversation:
    """One trusted User/Session/Device scope, never a global shared chat history.

    Retention budgets define the sliding history window (not a hard session
    termination cap). Single-turn inputs exceeding the budget still reject.
    """
    def __init__(self, key: ConversationKey, *, max_turns: int, max_history_chars: int):
        if not isinstance(key, ConversationKey) or not positive_int(max_turns) or not positive_int(max_history_chars):
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        self._key = key
        self.max_turns, self.max_history_chars = max_turns, max_history_chars
        self._history: tuple[Message, ...] = ()
        self._attempted = _BoundedTurnIds()
        self._turn: HalfDuplexTurn | None = None
        self._pending: dict[str, tuple[LLMRequest, LLMResult | None]] = {}
        self._tool_history: dict[str, tuple[Message, ...]] = {}

    @property
    def key(self):
        return self._key

    @property
    def history(self):
        return self._history

    def restore_history(self, key, history):
        if key!=self.key or self._turn is not None or self._history:
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        self._history=_trim_history_window(tuple(history),max_turns=self.max_turns,max_chars=self.max_history_chars)

    def claim(self, key: ConversationKey, turn: HalfDuplexTurn, transcript: TranscriptionResult,
              prompt: str, config: LLMSettings) -> LLMRequest:
        if key != self.key or not isinstance(transcript, TranscriptionResult) or not transcript.is_final:
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        if not transcript.text.strip() or not isinstance(prompt, str):
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        if turn.phase != TurnPhase.PROCESSING or self._turn is not None or turn.turn_id in self._attempted:
            raise LLMError(LLMErrorCode.SESSION_BUSY)
        reserved = len(transcript.text) + config.max_output_chars
        if reserved > self.max_history_chars:
            raise LLMError(LLMErrorCode.CONTEXT_LIMIT)
        # Apply sliding window so long sessions trim oldest turns instead of failing.
        self._history = _trim_history_window(
            self._history, max_turns=self.max_turns, max_chars=self.max_history_chars - reserved,
        )
        self._turn = turn
        self._attempted.add(turn.turn_id)
        request = LLMRequest(key, turn.turn_id, transcript.text, prompt, self.history, config)
        self._pending[turn.turn_id] = (request, None)
        return request

    def commit(self, request: LLMRequest, result: LLMResult) -> None:
        pending = self._pending.get(request.turn_id)
        if pending is None or pending[0] != request:
            raise LLMError(LLMErrorCode.SESSION_BUSY)
        self._pending[request.turn_id] = (request, result if result.complete else None)

    def stage_tools(self, request, messages):
        if self._pending.get(request.turn_id, (None,))[0] != request:
            raise LLMError(LLMErrorCode.SESSION_BUSY)
        reserved = sum(_message_chars(m) for m in messages) + len(request.transcript) + request.config.max_output_chars
        if reserved > self.max_history_chars:
            raise LLMError(LLMErrorCode.CONTEXT_LIMIT)
        self._history = _trim_history_window(
            self._history, max_turns=self.max_turns, max_chars=self.max_history_chars - reserved,
        )
        self._tool_history[request.turn_id] = messages

    def release(self, turn: HalfDuplexTurn, *, interrupted: bool = False) -> None:
        """Only release after explicit close; never reopen during SPEAKING."""
        if self._turn is not turn:
            return
        if turn.phase != TurnPhase.CLOSED:
            raise LLMError(LLMErrorCode.SESSION_BUSY)
        pending = self._pending.pop(turn.turn_id, None)
        tool_history = self._tool_history.pop(turn.turn_id, ())
        if pending is not None:
            request, result = pending
            if interrupted:
                self._history += (Message("user", request.transcript),
                                  Message("assistant", "[response interrupted]"))
            elif result is not None:
                self._history += (Message("user", request.transcript),) + tool_history + (Message("assistant", result.text),)
            self._history = _trim_history_window(
                self._history, max_turns=self.max_turns, max_chars=self.max_history_chars,
            )
        self._turn = None


class SentenceOutput:
    # Wait for whitespace after punctuation; decimals split across deltas remain pending.
    _boundary = re.compile(r'[.!?…]+[”’"\)\]]*(?=\s)')
    _ending = re.compile(r'[.!?…]+[”’"\)\]]*$')

    def __init__(self, limit: int, *, complete_sentences_only=False):
        self.limit = limit
        self.pending = ""
        self.parts: list[str] = []
        self.length = 0
        self.limited = False
        self.complete_sentences_only = complete_sentences_only
        self.unfinished_tail = False

    def push(self, text: str) -> list[TextChunk]:
        if not isinstance(text, str):
            raise LLMError(LLMErrorCode.INVALID_STREAM)
        self.pending += text
        chunks = []
        search_from = 0
        while (match := self._boundary.search(self.pending, search_from)) is not None:
            sentence = self.pending[:match.end()]
            if self.complete_sentences_only and re.search(
                    r'(?i)(?:\b(?:tp|ts|ths|gs|pgs|bs|vd)\.|^\s*\d+\.)$', sentence):
                search_from = match.end()
                continue
            if self.length + len(sentence) > self.limit:
                self.limited = True
                self.pending = ""
                return chunks
            self.pending = self.pending[match.end():]
            chunks.append(self._append(sentence, True))
            search_from = 0
        if self.length + len(self.pending) > self.limit:
            self.limited = True
            self.pending = ""
        return chunks

    def finish(self, complete: bool, *, allow_nonterminal: bool = False) -> list[TextChunk]:
        tail = self.pending
        self.pending = ""
        if not tail.strip():
            return []
        # On incomplete/capped generation no unfinished tail can reach TTS.
        if (not complete or (self.complete_sentences_only and not allow_nonterminal)) and self._ending.search(tail.rstrip()) is None:
            self.unfinished_tail = True
            return []
        return [self._append(tail, complete or allow_nonterminal or self._ending.search(tail.rstrip()) is not None)]

    def _append(self, text: str, safe: bool) -> TextChunk:
        chunk = TextChunk(len(self.parts), text, safe)
        self.parts.append(text)
        self.length += len(text)
        return chunk


class LLMRunner:
    def __init__(self, config: LLMSettings):
        self.config = config
        self._slots = asyncio.Semaphore(config.max_concurrent_requests)

    async def stream(self, adapter: LLMAdapter, conversation: Conversation, key: ConversationKey,
                     turn: HalfDuplexTurn, transcript: TranscriptionResult, system_prompt: str,
                     context: AudioContext, *, tools=(), tool_handler=None,
                     max_tool_rounds=2, tool_choice='auto', pending_context=None) -> AsyncIterator[TextChunk | LLMResult]:
        stream = None
        acquired = False
        output = None
        rounds = 0
        try:
            context.check()
            if context is not turn.audio.context:
                raise LLMError(LLMErrorCode.INVALID_INPUT)
            slot_started = time.monotonic()
            trace_event("llm.slot_wait", "START", started_at=slot_started,
                        request_id=turn.turn_id, context=key)
            if self._slots.locked():
                trace_event("llm.slot_wait", "ERROR", started_at=slot_started,
                            request_id=turn.turn_id, context=key, status="capacity_full")
                raise LLMError(LLMErrorCode.OVERLOADED)
            # acquire doesn't suspend when a slot is available; no waiting queue.
            await self._slots.acquire()
            acquired = True
            trace_event("llm.slot_wait", "END", started_at=slot_started,
                        request_id=turn.turn_id, context=key, status="acquired")
            request = conversation.claim(key, turn, transcript, system_prompt, self.config)
            if tools and (tool_handler is None or type(max_tool_rounds) is not int or not 1 <= max_tool_rounds <= 3):
                raise LLMError(LLMErrorCode.INVALID_INPUT)
            base_request = request
            reference_time = datetime.now(timezone.utc) if tools else None
            request = replace(request, tools=tuple(tools), reference_time=reference_time, tool_choice=tool_choice,
                              pending_context=pending_context)
            tool_history = ()
            executed = {}
            tool_ids = set()
            rounds = 0
            output = SentenceOutput(self.config.max_output_chars,
                                    complete_sentences_only=self.config.voice_chat_streaming)
            # Auto tool choice has no text-only commitment before stream end.
            # Keep bounded sentence chunks private until the entire native
            # response is validated; ordinary chat keeps incremental delivery.
            native_chunks = []
            stream = adapter.stream(request, context)
            done = None
            calls = []
            terminal_tool_reply = False
            while True:
                try:
                    event = await context.run(lambda: anext(stream))
                except StopAsyncIteration:
                    break
                if turn.phase not in (TurnPhase.PROCESSING, TurnPhase.SPEAKING):
                    raise LLMError(LLMErrorCode.CANCELLED)
                if done is not None:
                    raise LLMError(LLMErrorCode.INVALID_STREAM)
                if isinstance(event, ProviderDelta):
                    for chunk in output.push(event.text):
                        if tools:
                            native_chunks.append(chunk)
                        else:
                            yield chunk
                    if output.limited:
                        done = ProviderDone(False, "output_limit")
                        break
                elif isinstance(event, ProviderDone) and type(event.complete) is bool:
                    done = event
                    if request.tool_choice == 'required' and done.reason != 'tool_calls':
                        raise LLMError(LLMErrorCode.INVALID_STREAM)
                    if done.reason == 'tool_calls':
                        if (not done.complete or not calls or rounds >= max_tool_rounds
                                or output.parts or output.pending):
                            raise LLMError(LLMErrorCode.INVALID_STREAM)
                        await stream.aclose()
                        stream = None
                        rounds += 1
                        if len({c.id for c in calls}) != len(calls) or tool_ids.intersection(c.id for c in calls):
                            raise LLMError(LLMErrorCode.INVALID_STREAM)
                        allowed = {t['function']['name'] for t in tools}
                        if any(call.name not in allowed for call in calls):
                            raise LLMError(LLMErrorCode.INVALID_INPUT)
                        results = []
                        for call in calls:
                            fingerprint = (call.name, json.dumps(json.loads(call.arguments), sort_keys=True))
                            if fingerprint not in executed:
                                value = await context.run(lambda: tool_handler(request, (call,), context))
                                if (not isinstance(value, (tuple, list)) or len(value) != 1
                                        or not isinstance(value[0], dict)
                                        or not isinstance(value[0].get('reply'), str)
                                        or not isinstance(value[0].get('status'), str)
                                        or len(json.dumps(value[0], ensure_ascii=False)) > 12000
                                        or ('terminal' in value[0] and type(value[0]['terminal']) is not bool)):
                                    raise LLMError(LLMErrorCode.INVALID_STREAM)
                                executed[fingerprint] = value[0]
                            if (executed[fingerprint].get('clarify_only') is True
                                    and (len(calls) > 1 or request.continuation)):
                                # Never follow an incomplete proposal with another action,
                                # even if the model repeats the original call verbatim.
                                executed[fingerprint] = dict(status='clarification_request',
                                    terminal=True, mutated=False, reply=executed[fingerprint]['reply'])
                            results.append(executed[fingerprint])
                            if executed[fingerprint].get('terminal') and len(calls) > 1:
                                if executed[fingerprint].get('status') == 'workflow_proposal':
                                    # A proposal owns the existing pending slot. Do
                                    # not prepare another write behind that consent.
                                    for skipped in calls[len(results):]:
                                        results.append({'status': 'not_executed', 'terminal': True,
                                            'reply': 'Hãy hoàn tất yêu cầu đang chờ trước khi xử lý phần tiếp theo.'})
                                else:
                                    for skipped in calls[len(results):]:
                                        results.append({'status': 'not_executed', 'terminal': True, 'reply': ''})
                                break
                        tool_ids.update(call.id for call in calls)
                        tool_history += (Message('assistant', '', tool_calls=tuple(calls)),) + tuple(
                            Message('tool', json.dumps(value, ensure_ascii=False), tool_call_id=call.id)
                            for call, value in zip(calls, results))
                        conversation.stage_tools(base_request, tool_history)
                        if any(value.get('terminal') for value in results):
                            # Only the workflow may voice a proposal/uncertain write result.
                            terminal_tool_reply = True
                            for chunk in output.push(' '.join(value['reply'] for value in results)):
                                native_chunks.append(chunk)
                            done = ProviderDone(True, 'completed', done.usage)
                            break
                        request = replace(base_request, tools=tuple(tools), continuation=True,
                            reference_time=reference_time,
                            history=base_request.history + (Message('user', base_request.transcript),) + tool_history)
                        calls = []
                        done = None
                        stream = adapter.stream(request, context)
                elif isinstance(event, ProviderToolCall):
                    if not tools or len(calls) >= 4:
                        raise LLMError(LLMErrorCode.INVALID_STREAM)
                    calls.append(event.call)
                else:
                    raise LLMError(LLMErrorCode.INVALID_STREAM)
            if done is None:
                raise LLMError(LLMErrorCode.INVALID_STREAM)
            for chunk in output.finish(done.complete, allow_nonterminal=terminal_tool_reply):
                if tools:
                    native_chunks.append(chunk)
                else:
                    yield chunk
            if done.complete and self.config.voice_chat_streaming and output.unfinished_tail:
                done = ProviderDone(False, 'unfinished_tail', done.usage)
            if tools and not done.complete:
                # Truncated native content may still be an unfinished tool
                # decision. It has no publishable text or executable call.
                raise LLMError(LLMErrorCode.INVALID_STREAM)
            text = "".join(output.parts)
            if done.complete and not text.strip():
                raise LLMError(LLMErrorCode.EMPTY_RESPONSE)
            result = LLMResult(text, done.complete, done.reason, done.usage)
            # Close remote HTTP/client before committing history or final delivery.
            if stream is not None:
                await stream.aclose()
            stream = None
            context.check()
            conversation.commit(base_request, result)
            for chunk in native_chunks:
                yield chunk
            yield result
        except LLMError as error:
            log_event(logger, logging.WARNING, "llm.runner_error", "LLM runner failed",
                      error_code=error.code.value, stage="llm")
            if (error.code == LLMErrorCode.CONTEXT_LIMIT and rounds == 0
                    and output is not None and not output.parts):
                text = 'Tôi chưa xử lý được lượt này vì giới hạn ngữ cảnh. Bản nháp chưa được xác nhận vẫn được giữ; bạn có thể tiếp tục hoặc hủy yêu cầu.'
                yield TextChunk(0, text, True)
                yield LLMResult(text, True, 'completed', None)
                return
            raise
        except AudioError as error:
            raise LLMError(LLMErrorCode.CANCELLED if error.code == ErrorCode.CANCELLED else LLMErrorCode.TIMEOUT) from None
        except Exception as error:
            backend_code = getattr(getattr(error, "code", None), "value", None)
            backend_status = getattr(error, "status", None)
            if backend_code is not None:
                log_event(logger, logging.WARNING, "llm.backend_error",
                          "Backend operation failed after LLM stream",
                          error_code=backend_code, http_status=backend_status,
                          stage="backend")
            if (backend_code == 'backend_resource_limit' and rounds == 0
                    and (output is None or not output.parts)):
                text = 'Tôi chưa xử lý được lượt này vì giới hạn tài nguyên. Chưa xác minh có thay đổi dữ liệu; bản nháp vẫn được giữ. Bạn có thể tiếp tục sau.'
                yield TextChunk(0, text, True)
                yield LLMResult(text, True, 'completed', None)
                return
            log_event(logger, logging.WARNING, "llm.runner_error", "LLM runner unexpected failure",
                      error_code="PROVIDER_ERROR", error_type=type(error).__name__, stage="llm")
            raise LLMError(LLMErrorCode.PROVIDER_ERROR) from None
        finally:
            try:
                if stream is not None:
                    try:
                        await stream.aclose()
                    except Exception:
                        raise LLMError(LLMErrorCode.PROVIDER_ERROR) from None
            finally:
                if acquired:
                    self._slots.release()
                    trace_event("llm.slot_release", "END", request_id=turn.turn_id,
                                context=key, status="released")
