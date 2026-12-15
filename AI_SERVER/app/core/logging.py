"""Structured, console-only application logging with defensive redaction."""

from __future__ import annotations

import json
import hashlib
import logging
import re
import sys
import time
import traceback
import os
from contextvars import ContextVar
from pathlib import Path
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone
from typing import Any

_LOGGER_NAME = "ai_server"
voice_turn_ref = ContextVar("voice_turn_ref", default=None)
pa01_diagnostic_session_ref = ContextVar("pa01_diagnostic_session_ref", default=None)
_pa01_capture_deadline = time.monotonic() + 900
_pa01_capture_turns: set[tuple[str, str]] = set()
_pa01_capture_turn_order: list[tuple[str, str]] = []
_PA01_CAPTURE_DEFAULT_MAX_BYTES = 50_000_000
_PA01_CAPTURE_DEFAULT_BACKUPS = 5
_PA01_CAPTURE_MAX_TRACKED_TURNS = 2000
_PA01_CAPTURE_STAGES = frozenset({
    'CP02.stt_final', 'CREATE.post_stt_input', 'CREATE.routing',
    'CREATE.analyzer_loaded', 'CREATE.draft_before', 'CREATE.draft_after',
    'calendar.route_evidence', 'CREATE.parse_input', 'CREATE.parse_result',
    'CREATE.post_stt_handler', 'CP04.pre_tts_response', 'piper.input',
    'recovery.input', 'recovery.parsed', 'recovery.validated',
    'confirmation.direct', 'confirmation.fallback', 'gemma.request', 'gemma.generation',
    'playback.stop', 'playback.ack_received', 'playback.ack_wait_end', 'playback.disconnect',
    'stt.input_start', 'stt.pcm', 'gemma.shape',
    'native.call', 'native.validation', 'native.pending_result',
    'calendar.conflict',
})
_HANDLER_MARKER = "_ai_server_console_handler"
_FILE_HANDLER_MARKER = "_ai_server_file_handler"
_REDACTIONS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer\s+)?[^\s,;]+"),
    re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._~+/-]{8,}"),
    re.compile(
        r'(?i)(["\']?(?:device[_ -]?token|access[_ -]?token|refresh[_ -]?token|'
        r'api[_ -]?key|secret|password)["\']?\s*[:=]\s*["\']?)[^\s,;"\']+'
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
)
_SAFE_CONTEXT = {"connection_id", "session_ref", "device_ref", "close_code", "reason", "error_type",
                 "notify_capable", "notify_origin_valid",
                 "turn_ref", "state", "stage", "latency_ms", "session_valid", "config_present",
                 "gemini_provider", "credential_present", "credential_reference", "system_prompt",
                 "model", "error_code", "http_status", "audio_bytes", "audio_frames", "frame_count",
                 "protocol_version", "timestamp_gaps", "last_frame_gap_ms",
                 "provider", "status", "latency_ms", "ack_state", "request_id", "outcome",
                 "elapsed_ms", "candidate_count", "intent", "state_before", "state_after",
                 "error_category", "stage_name", "pending_state", "transcript_chars", "reason_code",
                 "role_counts", "selector_fields", "ambiguity_count", "has_temporal_reference",
                 "reply_type", "reply_chars", "replacement_char_count", "operation", "endpoint",
                 "http_status", "owner_bound", "owner_ref", "expected_count", "returned_count",
                 "readback_match", "consent_valid", "inserted_count", "updated_count",
                 "dispatch_count", "confirmation", "workflow_state", "response_status",
                 "buffered_bytes", "buffered_frames", "max_input_bytes", "max_input_frames",
                 "response_source", "execution_authority"}
_SECRET_KEY = re.compile(
    r"(?i)^(?:authorization|device[_ -]?token|access[_ -]?token|refresh[_ -]?token|"
    r"api[_ -]?key|secret|password)$"
)


def redact_sensitive(value: Any) -> Any:
    """Redact common credential forms recursively without exposing raw payloads."""
    if isinstance(value, str):
        for pattern in _REDACTIONS:
            value = pattern.sub(r"\1[REDACTED]" if pattern.groups else "[REDACTED]", value)
        return value
    if isinstance(value, bytes):
        return "[BINARY REDACTED]"
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]" if _SECRET_KEY.fullmatch(str(key)) else redact_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_sensitive(item) for item in value]
    return value


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        event = getattr(record, "event", None) or _event_from_message(record.getMessage())
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "event": event,
            "message": redact_sensitive(record.getMessage()),
        }
        for field in _SAFE_CONTEXT:
            if hasattr(record, field):
                entry[field] = redact_sensitive(getattr(record, field))
        if record.exc_info:
            frames = traceback.extract_tb(record.exc_info[2])
            stack = "".join(
                f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}\n'
                for frame in frames
            )
            error_name = getattr(record.exc_info[0], "__name__", "Exception")
            entry["exception"] = redact_sensitive(f"{stack}{error_name}: [exception message redacted]")
        return json.dumps(entry, ensure_ascii=False, separators=(",", ":"))


def _event_from_message(message: str) -> str:
    known = {"AI Server startup": "app.startup", "AI Server shutdown": "app.shutdown"}
    return known.get(message, "application.event")


def configure_logging(log_level: str) -> logging.Logger:
    """Configure idempotent console and rotating file handlers."""
    logger = logging.getLogger(_LOGGER_NAME)
    level = 5 if log_level == "trace" else getattr(logging, log_level.upper())
    logger.setLevel(level)
    logger.propagate = False
    handler = next((item for item in logger.handlers if getattr(item, _HANDLER_MARKER, False)), None)
    if handler is None:
        handler = logging.StreamHandler()
        setattr(handler, _HANDLER_MARKER, True)
        logger.addHandler(handler)
    handler.setFormatter(_JsonFormatter())
    handler.setLevel(logging.NOTSET)
    log_dir = Path(os.getenv("AI_SERVER_LOG_DIR", str(Path(__file__).resolve().parents[2] / "logs")))
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = next((item for item in logger.handlers if getattr(item, _FILE_HANDLER_MARKER, False)), None)
        if file_handler is None:
            file_handler = RotatingFileHandler(log_dir / "ai_server.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
            setattr(file_handler, _FILE_HANDLER_MARKER, True)
            logger.addHandler(file_handler)
        file_handler.setFormatter(_JsonFormatter())
        file_handler.setLevel(logging.NOTSET)
    except OSError:
        # Console logging remains available if the log directory is unavailable.
        pass
    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Return the shared application logger or a child logger."""
    return logging.getLogger(_LOGGER_NAME if not name else f"{_LOGGER_NAME}.{name}")


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    message: str,
    *,
    exc_info: Any = None,
    **context: Any,
) -> None:
    """Emit an allowlisted structured event; logging failures never escape."""
    try:
        safe_context = {}
        if voice_turn_ref.get():
            safe_context["turn_ref"] = voice_turn_ref.get()
        for key, value in context.items():
            if key == "session_id":
                safe_context["session_ref"] = _reference(value)
            elif key == "device_ref":
                safe_context[key] = _reference(value)
            elif key in _SAFE_CONTEXT:
                safe_context[key] = redact_sensitive(value)
        logger.log(level, redact_sensitive(message), extra={"event": event, **safe_context}, exc_info=exc_info)
    except Exception:
        # Logging must not interfere with WebSocket/resource cleanup.
        return


def _reference(value: Any) -> str:
    """Hash opaque identifiers so accidentally supplied credentials are not logged."""
    digest = hashlib.sha256(str(value).encode("utf-8", errors="replace")).hexdigest()
    return digest[:16]


def pa01_voice_session_ref(transport_session_id: str) -> str:
    """Match the safe `robot.ws.session_opened` session reference."""
    return _reference(transport_session_id)


def pa01_delete_diagnostic_status(session_ref: str | None) -> str:
    """Return only a fixed admission code, never selector contents or paths."""
    if os.getenv('PA01_DELETE_DIAG_ENABLE', '').lower() not in {'true', '1'}:
        return 'disabled'
    selector = os.getenv('PA01_DELETE_DIAG_SELECTOR')
    if not selector:
        return 'selector_not_configured'
    if not session_ref:
        return 'missing_transport_session'
    try:
        with Path(selector).open('rb') as file:
            data = file.read(65)
            age = time.time() - os.fstat(file.fileno()).st_mtime
    except (OSError, ValueError):
        return 'selector_unreadable'
    selected = data.strip()
    if len(data) > 64 or not re.fullmatch(rb'[0-9a-f]{16}', selected):
        return 'selector_invalid'
    if not 0 <= age < 300:
        return 'selector_expired'
    if selected.decode('ascii') != session_ref:
        return 'selector_mismatch'
    try:
        if not sys.stderr or not sys.stderr.isatty():
            return 'stderr_not_interactive'
    except (AttributeError, OSError, ValueError):
        return 'stderr_not_interactive'
    return 'ready'


def _capture_unlimited(raw: str | None) -> bool:
    return (raw or '').strip().lower() in {'0', 'unlimited', 'none', 'continuous'}


def _capture_turn_limit() -> int | None:
    raw = os.getenv('PA01_DIAG_CAPTURE_TURNS', '20').strip()
    if _capture_unlimited(raw):
        return None
    if re.fullmatch(r'[1-9][0-9]{0,5}', raw):
        return int(raw)
    return 20


def _capture_active(capture_path: Path) -> bool:
    if (capture_path.parent / 'stop-capture').exists():
        return False
    if _capture_unlimited(os.getenv('PA01_DIAG_CAPTURE_SECONDS')):
        return True
    return time.monotonic() < _pa01_capture_deadline


def _rotate_capture_file(path: Path) -> None:
    max_bytes_raw = os.getenv('PA01_DIAG_CAPTURE_MAX_BYTES', str(_PA01_CAPTURE_DEFAULT_MAX_BYTES)).strip()
    backups_raw = os.getenv('PA01_DIAG_CAPTURE_BACKUPS', str(_PA01_CAPTURE_DEFAULT_BACKUPS)).strip()
    max_bytes = int(max_bytes_raw) if max_bytes_raw.isdigit() and int(max_bytes_raw) >= 1024 else _PA01_CAPTURE_DEFAULT_MAX_BYTES
    backups = int(backups_raw) if backups_raw.isdigit() and int(backups_raw) <= 20 else _PA01_CAPTURE_DEFAULT_BACKUPS
    if not path.exists() or path.stat().st_size < max_bytes:
        return
    if backups <= 0:
        path.write_text('', encoding='utf-8')
        return
    for index in range(backups - 1, 0, -1):
        src = path.with_name(f'{path.name}.{index}')
        dst = path.with_name(f'{path.name}.{index + 1}')
        if src.exists():
            src.replace(dst)
    path.replace(path.with_name(f'{path.name}.1'))


def _track_capture_turn(binding: tuple[str, str], unlimited: bool) -> None:
    if binding in _pa01_capture_turns:
        return
    if unlimited:
        while len(_pa01_capture_turns) >= _PA01_CAPTURE_MAX_TRACKED_TURNS and _pa01_capture_turn_order:
            old = _pa01_capture_turn_order.pop(0)
            _pa01_capture_turns.discard(old)
        _pa01_capture_turn_order.append(binding)
    _pa01_capture_turns.add(binding)


def pa01_delete_diagnostic(stage: str, *, session_ref: str | None = None,
                           turn_ref: str | None = None, request_id: str | None = None,
                           capture_device_id: str | None = None,
                           **payload: Any) -> None:
    """Write diagnostic JSON to the selected console or an opted-in local capture."""
    session_ref = session_ref or pa01_diagnostic_session_ref.get()
    turn_ref = turn_ref or voice_turn_ref.get()
    try:
        capture = os.getenv('PA01_DIAG_CAPTURE_FILE')
        target_path = diagnostic_path(capture) if capture else None
        if (target_path is not None and stage in _PA01_CAPTURE_STAGES and session_ref and turn_ref
                and _capture_active(target_path)):
            binding = (session_ref, turn_ref)
            limit = _capture_turn_limit()
            within_limit = limit is None or len(_pa01_capture_turns) < limit
            new_turn = (stage in ('stt.input_start', 'CP02.stt_final') and within_limit
                        and capture_device_id is not None
                        and _reference(capture_device_id) == os.getenv('PA01_DIAG_CAPTURE_DEVICE_REF'))
            known_turn = binding in _pa01_capture_turns
            if new_turn or known_turn:
                record = {'timestamp': datetime.now(timezone.utc).isoformat(),
                          'event': 'pa01.delete.diagnostic', 'stage': stage,
                          'session_ref': session_ref, 'turn_ref': turn_ref,
                          'semantic_request_ref': _reference(request_id) if request_id else None,
                          **redact_sensitive(payload)}
                line = json.dumps(record, ensure_ascii=False, separators=(',', ':'),
                                  default=lambda model: model.model_dump(mode='json'))
                _rotate_capture_file(target_path)
                mode = 'a' if target_path.exists() or _pa01_capture_turns else 'x'
                with target_path.open(mode, encoding='utf-8') as file:
                    file.write(line + '\n')
                _track_capture_turn(binding, unlimited=limit is None)
                return
        reason = pa01_delete_diagnostic_status(session_ref)
        if stage == 'CP02.stt_final' and reason != 'disabled':
            logger = get_logger('pa01_trace')
            log_event(logger, max(logging.INFO, logger.getEffectiveLevel()),
                      'pa01.delete.diagnostic.gate', 'PA-01 DELETE console diagnostic admission',
                      session_ref=session_ref, turn_ref=turn_ref, request_id=turn_ref,
                      reason_code=reason if turn_ref else 'missing_turn_reference')
        if reason != 'ready' or not turn_ref:
            return
        console = sys.stderr
        if not console or not console.isatty():
            return
        record = {'timestamp': datetime.now(timezone.utc).isoformat(), 'event': 'pa01.delete.diagnostic',
                  'stage': stage, 'session_ref': session_ref, 'turn_ref': turn_ref,
                  'request_id': turn_ref,
                  'semantic_request_ref': _reference(request_id) if request_id else None, **payload}
        line = json.dumps(record, ensure_ascii=False, separators=(',', ':'),
                          default=lambda model: model.model_dump(mode='json'))
        try:
            console.write(line + '\n')
        except UnicodeEncodeError:
            console.write(json.dumps(record, ensure_ascii=True, separators=(',', ':'),
                                     default=lambda model: model.model_dump(mode='json')) + '\n')
        console.flush()
    except Exception:
        # This console diagnostic cannot affect STT, model inference, or calendar execution.
        return


def diagnostic_path(value):
    """Reject DOS device aliases even with extensions, on every host platform."""
    from pathlib import PureWindowsPath
    for part in PureWindowsPath(str(value)).parts:
        if re.match(r'^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)(?:\.|$)',
                    part.rstrip(' .'), re.I):
            raise ValueError('Reserved device name is not a diagnostic file')
    return Path(value)


def capture_stt_pcm(pcm: bytes) -> None:
    """Save exactly the STT input in the opt-in device-scoped capture directory."""
    session_ref = pa01_diagnostic_session_ref.get()
    turn_ref = voice_turn_ref.get()
    try:
        capture = os.getenv('PA01_DIAG_CAPTURE_FILE')
        base = diagnostic_path(capture) if capture else None
        if (base is None or (session_ref, turn_ref) not in _pa01_capture_turns
                or not _capture_active(base)):
            return
        path = base.with_name(f'{base.stem}-{session_ref}-{turn_ref}.wav')
        import wave
        with path.open('xb') as file, wave.open(file, 'wb') as audio:
            audio.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            audio.writeframes(pcm)
        pa01_delete_diagnostic('stt.pcm', file=path.name, sample_rate=16000, channels=1,
                               samples=len(pcm) // 2)
    except Exception:
        return


def trace_event(stage: str, outcome: str, *, started_at: float | None = None,
                request_id: str | None = None, context: Any = None,
                error: BaseException | None = None, **fields: Any) -> None:
    """Emit bounded opt-in PA runtime diagnostics without raw user data."""
    if stage == 'gemma.calendar_delete.analysis' and 'reason_code' in fields:
        pa01_delete_diagnostic('CP04.analysis_reason', request_id=request_id,
                               outcome=outcome, reason_code=fields['reason_code'])
    if os.getenv("PA01_TRACE_DEBUG", "").strip().lower() != "true":
        return
    if error is not None:
        code = str(getattr(getattr(error, "code", None), "value", "")).lower()
        if (isinstance(error, TimeoutError) or "timeout" in code or "deadline" in code
                or "timeout" in type(error).__name__.lower()):
            outcome = "TIMEOUT"
    if not stage or outcome not in {"START", "END", "ERROR", "TIMEOUT", "CANCELLED", "CLOSED", "DISCONNECTED"}:
        return
    elapsed_ms = None
    if started_at is not None:
        import time
        elapsed_ms = round(max(0.0, time.monotonic() - started_at) * 1000, 3)
    safe = {"stage_name": stage, "outcome": outcome,
            "request_id": _reference(request_id) if request_id else voice_turn_ref.get()}
    selected_session = pa01_diagnostic_session_ref.get()
    if selected_session:
        safe["session_ref"] = selected_session
    if elapsed_ms is not None:
        safe["elapsed_ms"] = elapsed_ms
    if error is not None:
        safe["error_type"] = type(error).__name__
        code = getattr(getattr(error, "code", None), "value", None)
        safe["error_category"] = ("timeout" if outcome == "TIMEOUT" else code or "exception")
    allowed = {"candidate_count", "intent", "state_before", "state_after", "pending_state",
               "status", "error_category", "close_code", "reason", "reason_code", "audio_frames", "ack_state",
               "transcript_chars", "role_counts", "selector_fields", "ambiguity_count",
               "has_temporal_reference", "reply_type", "reply_chars", "replacement_char_count",
               "operation", "endpoint", "http_status", "owner_bound", "owner_ref", "expected_count",
               "returned_count", "readback_match", "consent_valid", "inserted_count", "updated_count",
               "dispatch_count", "confirmation", "workflow_state", "response_status",
               "schema_bytes", "finish_reason", "input_tokens", "output_tokens",
               "route_source", "semantic_route", "business_status", "db_verified"}
    safe.update({key: redact_sensitive(value) for key, value in fields.items() if key in allowed})
    try:
        level = logging.ERROR if outcome in {"ERROR", "TIMEOUT"} else logging.INFO
        log_event(get_logger("pa01_trace"), level,
                  f"pa01.trace.{stage}.{outcome.lower()}", stage,
                  session_id=getattr(context, "session_id", None), **safe)
    except Exception:
        # Diagnostics are observational and may never affect business execution.
        return
