"""Provider-neutral text streaming contract; all identity is trusted caller input."""

from dataclasses import dataclass
from enum import StrEnum
import json
from datetime import datetime

from app.core.llm_config import LLMSettings


class LLMErrorCode(StrEnum):
    INVALID_INPUT = "invalid_input"
    INVALID_STREAM = "invalid_stream"
    EMPTY_RESPONSE = "empty_response"
    RATE_LIMIT = "rate_limit"
    SERVICE_UNAVAILABLE = "service_unavailable"
    AUTHENTICATION = "authentication_failed"
    PERMISSION = "permission_denied"
    NOT_FOUND = "not_found"
    NETWORK_FAILURE = "network_failure"
    PROVIDER_ERROR = "provider_error"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    OVERLOADED = "overloaded"
    SESSION_BUSY = "session_busy"
    CONTEXT_LIMIT = "context_limit"


class LLMError(Exception):
    def __init__(self, code: LLMErrorCode):
        self.code = code
        super().__init__(code.value)


@dataclass(frozen=True)
class ConversationKey:
    user_id: str
    session_id: str
    device_id: str

    def __post_init__(self):
        if any(not isinstance(value, str) or not value.strip()
               for value in (self.user_id, self.session_id, self.device_id)):
            raise LLMError(LLMErrorCode.INVALID_INPUT)


@dataclass(frozen=True)
class NativeToolCall:
    id: str
    name: str
    arguments: str

    def __post_init__(self):
        if (not isinstance(self.id, str) or not 0 < len(self.id) <= 128
                or not isinstance(self.name, str) or not 0 < len(self.name) <= 128
                or not isinstance(self.arguments, str) or len(self.arguments) > 16000):
            raise LLMError(LLMErrorCode.INVALID_STREAM)
        try:
            def unique_object(pairs):
                result = {}
                for key, item in pairs:
                    if key in result:
                        raise ValueError('Duplicate argument key')
                    result[key] = item
                return result

            def invalid_constant(value):
                raise ValueError('Non-JSON numeric constant')

            value = json.loads(self.arguments, object_pairs_hook=unique_object,
                               parse_constant=invalid_constant)
        except (ValueError, TypeError, RecursionError):
            raise LLMError(LLMErrorCode.INVALID_STREAM) from None
        if not isinstance(value, dict):
            raise LLMError(LLMErrorCode.INVALID_STREAM)


@dataclass(frozen=True)
class Message:
    role: str
    text: str
    tool_calls: tuple[NativeToolCall, ...] = ()
    tool_call_id: str | None = None

    def __post_init__(self):
        if (self.role not in ("user", "assistant", "tool") or not isinstance(self.text, str)
                or not isinstance(self.tool_calls, tuple) or len(self.tool_calls) > 4
                or any(not isinstance(call, NativeToolCall) for call in self.tool_calls)
                or (self.tool_calls and self.role != 'assistant')
                or ((self.role == 'tool') != bool(self.tool_call_id))
                or (self.tool_call_id is not None and (not isinstance(self.tool_call_id, str)
                                                       or len(self.tool_call_id) > 128))):
            raise LLMError(LLMErrorCode.INVALID_INPUT)


@dataclass(frozen=True)
class LLMRequest:
    key: ConversationKey
    turn_id: str
    transcript: str
    system_prompt: str
    history: tuple[Message, ...]
    config: LLMSettings
    tools: tuple[dict, ...] = ()
    tool_choice: str = 'auto'
    continuation: bool = False
    # Trusted Server time for one logical native turn, preserved on continuation.
    reference_time: datetime | None = None
    # Server data for this turn only; never authenticated user speech/history.
    pending_context: str | None = None

    def __post_init__(self):
        if (not isinstance(self.key, ConversationKey) or not isinstance(self.turn_id, str) or not self.turn_id.strip()
            or not isinstance(self.transcript, str) or not self.transcript.strip()
            or not isinstance(self.system_prompt, str) or not isinstance(self.history, tuple)
            or any(not isinstance(message, Message) for message in self.history)
            or not isinstance(self.config, LLMSettings)
            or not isinstance(self.tools, tuple) or len(self.tools) > 32
            or self.tool_choice not in ('auto', 'required') or type(self.continuation) is not bool
            or (self.tool_choice == 'required' and not self.tools)
            or (self.pending_context is not None and (not isinstance(self.pending_context,str)
                or not self.pending_context.strip() or len(self.pending_context)>16000))
            or (self.reference_time is not None and (
                not isinstance(self.reference_time, datetime) or self.reference_time.utcoffset() is None))
            or (self.continuation and (not self.history or self.history[-1].role != 'tool'))):
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        names = []
        for tool in self.tools:
            function = tool.get('function') if isinstance(tool, dict) else None
            if (not isinstance(function, dict) or tool.get('type') != 'function'
                    or not isinstance(function.get('name'), str) or not function['name']
                    or not isinstance(function.get('parameters'), dict)):
                raise LLMError(LLMErrorCode.INVALID_INPUT)
            names.append(function['name'])
        if len(set(names)) != len(names):
            raise LLMError(LLMErrorCode.INVALID_INPUT)


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    total_tokens: int

    def __post_init__(self):
        if any(type(value) is not int or value < 0
               for value in (self.input_tokens, self.output_tokens, self.total_tokens)):
            raise LLMError(LLMErrorCode.INVALID_STREAM)
        if self.total_tokens != self.input_tokens + self.output_tokens:
            raise LLMError(LLMErrorCode.INVALID_STREAM)


@dataclass(frozen=True)
class ProviderDelta:
    text: str

    def __post_init__(self):
        if not isinstance(self.text, str):
            raise LLMError(LLMErrorCode.INVALID_STREAM)


@dataclass(frozen=True)
class ProviderToolCall:
    call: NativeToolCall

    def __post_init__(self):
        if not isinstance(self.call, NativeToolCall):
            raise LLMError(LLMErrorCode.INVALID_STREAM)


@dataclass(frozen=True)
class ProviderDone:
    complete: bool
    reason: str
    usage: Usage | None = None

    def __post_init__(self):
        if (type(self.complete) is not bool or self.reason not in ("completed", "tool_calls", "token_limit", "incomplete", "output_limit")
            or self.complete != (self.reason in ("completed", "tool_calls"))
            or (self.usage is not None and not isinstance(self.usage, Usage))):
            raise LLMError(LLMErrorCode.INVALID_STREAM)


@dataclass(frozen=True)
class TextChunk:
    index: int
    text: str
    tts_safe: bool


@dataclass(frozen=True)
class LLMResult:
    text: str
    complete: bool
    reason: str
    usage: Usage | None
