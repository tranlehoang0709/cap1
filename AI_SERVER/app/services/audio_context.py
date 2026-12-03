"""One event-loop-local cancellation/deadline scope per transcription turn."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import math
import time
from typing import TypeVar

from app.models.audio import AudioError, ErrorCode

T = TypeVar("T")

@dataclass(frozen=True)
class VoiceDeadlines:
    response: float
    inference_cutoff: float
    simple: float
    ambiguous: float
    complex: float


class AudioContext:
    def __init__(self, *, deadline: float | None):
        """deadline is an absolute time.monotonic() value, never wall time."""
        if deadline is not None and (type(deadline) not in (int, float) or not math.isfinite(deadline)):
            raise ValueError("A finite monotonic deadline is required")
        self.deadline = deadline
        self._cancelled = asyncio.Event()
        self._callbacks: set[Callable[[], None]] = set()
        self.response_started_at: float | None = None
        self.inference_timeout: str | None = None
        self._voice_deadlines: VoiceDeadlines | None = None
        self._parent: AudioContext | None = None
        self._timeout_reason = ''
        self._structured_analysis_started = False
        self._recovery_claimed = False
        self._validated_recovery_analysis = None

    def note_structured_analysis(self) -> None:
        turn = self._parent or self
        turn._structured_analysis_started = True

    def claim_recovery_analysis(self) -> bool:
        self.check()
        turn = self._parent or self
        if turn._structured_analysis_started or turn.inference_timeout:
            return False
        turn._structured_analysis_started = True
        return True

    def remember_recovery_analysis(self, binding, result) -> None:
        turn = self._parent or self
        turn._validated_recovery_analysis = (binding, result)

    def recovery_analysis(self, binding):
        turn = self._parent or self
        saved = turn._validated_recovery_analysis
        return saved[1] if saved and saved[0] == binding and not turn.inference_timeout else None

    def claim_semantic_recovery(self, *, reuse=False) -> bool:
        """Reserve recovery once, without repeating an earlier structured analysis."""
        self.check()
        turn = self._parent or self
        if (turn._recovery_claimed or (turn._structured_analysis_started and not reuse)
                or turn.inference_timeout):
            return False
        turn._recovery_claimed = True
        return True

    @property
    def is_business_inference(self) -> bool:
        return self._parent is not None

    def begin_response(self, started_at: float, limits: VoiceDeadlines) -> None:
        self.response_started_at = started_at
        self._voice_deadlines = limits
        self.deadline = started_at + limits.response

    def for_inference(self, profile: str = 'simple') -> 'AudioContext':
        limits, started = self._voice_deadlines, self.response_started_at
        if limits is None or started is None or self.deadline is None or self.is_business_inference:
            return self
        deadline, reason = min(
            (time.monotonic() + getattr(limits, profile), f'inference_{profile}'),
            (started + limits.inference_cutoff, 'inference_cutoff'),
            (self.deadline - min(2, limits.response / 4), 'response_reserve'),
        )
        if self.inference_timeout:
            deadline, reason = time.monotonic(), self.inference_timeout
        child = AudioContext(deadline=deadline)
        child._parent, child._timeout_reason = self, reason
        return child

    def can_run_followup_inference(self, profile: str = 'simple') -> bool:
        """Admit a distinct second analysis only if its full budget still fits."""
        self.check()
        if self.inference_timeout:
            return False
        limits = self._voice_deadlines
        if limits is None:
            return True
        child = self.for_inference(profile)
        return child._timeout_reason == f'inference_{profile}'

    def check(self) -> None:
        if self._parent is not None:
            self._parent.check()
        if self._cancelled.is_set():
            raise AudioError(ErrorCode.CANCELLED)
        if self.deadline is not None and time.monotonic() >= self.deadline:
            if self._parent is not None:
                self._parent.inference_timeout = self._timeout_reason
            raise AudioError(ErrorCode.DEADLINE_EXCEEDED)

    def on_cancel(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._callbacks.add(callback)
        if self._cancelled.is_set():
            callback()
        return lambda: self._callbacks.discard(callback)

    def cancel(self) -> None:
        self._cancelled.set()
        callbacks = tuple(self._callbacks)
        self._callbacks.clear()
        for callback in callbacks:
            callback()

    async def run(self, operation: Callable[[], Awaitable[T]]) -> T:
        """Race a cooperative operation against cancellation and total deadline."""
        self.check()
        work = asyncio.ensure_future(operation())
        cancelled = asyncio.create_task(self._cancelled.wait())
        unsubscribe = self._parent.on_cancel(self.cancel) if self._parent else None
        try:
            while True:
                timeout = None if self.deadline is None else max(0, self.deadline - time.monotonic())
                done, _ = await asyncio.wait(
                    (work, cancelled), timeout=timeout,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                self.check()  # Cancellation/deadline wins a simultaneous completion.
                if work in done:
                    return work.result()
                # Capture may have switched to the response deadline while waiting.
        finally:
            if unsubscribe is not None:
                unsubscribe()
            for task in (work, cancelled):
                if not task.done():
                    task.cancel()
            await asyncio.gather(work, cancelled, return_exceptions=True)
