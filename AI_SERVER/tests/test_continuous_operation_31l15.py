"""31L.15 Continuous Operation unit and regression tests."""
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.clients.backend import BackendCode, BackendError
from app.clients.local.llama import LlamaServerAdapter
from app.core.llm_config import LLMSettings
from app.core.runtime_config import LocalLLMSettings
from app.models.audio import AudioMetadata, TranscriptionResult
from app.models.backend import UsageReport
from app.models.llm import ConversationKey, LLMError, LLMRequest, Message, ProviderDelta, ProviderDone, Usage
from app.models.tts import PlaybackLimits, TTSConfig
from app.services.audio_context import AudioContext
from app.services.backend_execution import UsageReporter
from app.services.llm import Conversation, LLMRunner, _BoundedTurnIds
from app.services.local_chat import LocalChatSessions
from app.services.playback import PlaybackScheduler
from app.services.turn_input import BoundedAudioInput, HalfDuplexTurn, TurnPhase
from app.services.turn_detection import TextRules, TurnDetectionConfig, TurnDetector


def test_conversation_100_turns_sliding_window_and_duplicate_guard():
    key = ConversationKey("u1", "s1", "d1")
    conv = Conversation(key, max_turns=5, max_history_chars=4000)
    cfg = LLMSettings(_env_file=None, model="test-model", max_output_tokens=64, max_output_chars=200)
    meta = AudioMetadata("pcm", 16000, 1, 20, "s16le")

    async def run():
        for i in range(105):
            audio = BoundedAudioInput(meta, AudioContext(deadline=None), max_frames=1, max_bytes=640)
            det = TurnDetector(TurnDetectionConfig(700, 300, 15000), TextRules((".",), ()), started_at_ms=0)
            turn = HalfDuplexTurn(f"turn-{i}", det, audio, speech_activity=lambda f: False, emit=lambda e: None)
            turn.end_input(0)
            req = conv.claim(key, turn, TranscriptionResult(f"Lượt hỏi số {i}", True), "sys", cfg)
            conv.commit(req, type("R", (), {"complete": True, "text": f"Trả lời số {i}"})())
            await turn.aclose()
            conv.release(turn)
        # Duplicate turn_id must still be rejected
        audio = BoundedAudioInput(meta, AudioContext(deadline=None), max_frames=1, max_bytes=640)
        det = TurnDetector(TurnDetectionConfig(700, 300, 15000), TextRules((".",), ()), started_at_ms=0)
        dup = HalfDuplexTurn("turn-104", det, audio, speech_activity=lambda f: False, emit=lambda e: None)
        dup.end_input(0)
        with pytest.raises(LLMError, match="session_busy"):
            conv.claim(key, dup, TranscriptionResult("dup", True), "sys", cfg)
        await dup.aclose()

    asyncio.run(run())
    # Sliding window keeps at most 5 turns (10 messages) and the latest turn
    assert len(conv.history) == 10
    assert conv.history[-2].text == "Lượt hỏi số 104"
    assert conv.history[-1].text == "Trả lời số 104"


def test_local_chat_sessions_100_turns_preserves_pending():
    class FakePending:
        def __init__(self, label):
            self.label = label
        def model_dump_json(self):
            return json.dumps({"label": self.label})

    async def run():
        store = LocalChatSessions(max_sessions=4, max_turns=5, max_history_chars=400, ttl_seconds=60)
        for i in range(105):
            hist = await store.claim("u1", "s1")
            assert len(hist) // 2 <= 5
            if i == 10:
                await store.save_pending("u1", "s1", FakePending("keep-me"))
            await store.finish("u1", "s1", f"user-{i}-" + "x" * 20, f"assistant-{i}-" + "y" * 20)
        pending = await store.pending("u1", "s1")
        assert pending is not None and pending.label == "keep-me"
        final_hist = await store.claim("u1", "s1")
        assert len(final_hist) // 2 <= 5
        assert final_hist[-2].text.startswith("user-104-")

    asyncio.run(run())


def test_llama_adapter_sliding_window_preserves_static_prefix_and_pending(monkeypatch):
    seen = []

    def respond(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gemma-4"}]})
        if request.url.path.endswith("/tokenize"):
            return httpx.Response(200, json={"tokens": [101]})
        seen.append(json.loads(request.content))
        stream = (
            'data: {"choices":[{"delta":{"content":"OK."},"finish_reason":"stop"}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":20,"completion_tokens":2,"total_tokens":22}}\n\n'
            'data: [DONE]\n\n'
        ).encode()
        return httpx.Response(200, content=stream, headers={"content-type": "text/event-stream"})

    settings = LocalLLMSettings(api_key=SecretStr("k"), max_context_tokens=512, max_retries=0)
    adapter = LlamaServerAdapter(settings)
    adapter._model_id = "gemma-4"
    adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(respond))

    # Build history that exceeds 512 tokens (~2048 chars)
    history = tuple(
        Message("user" if i % 2 == 0 else "assistant", f"msg-{i}-" + "a" * 300)
        for i in range(20)
    )
    req = LLMRequest(
        ConversationKey("u", "s", "d"),
        "t1",
        "Câu hỏi mới nhất",
        "System static prompt",
        history,
        LLMSettings(_env_file=None, model="gemma-4", max_output_tokens=64, max_output_chars=200),
        pending_context='{"action":"event.create"}',
    )

    async def run():
        try:
            events = [e async for e in adapter.stream(req, AudioContext(deadline=time.monotonic() + 5))]
            assert events[-1].complete is True
        finally:
            await adapter.aclose()

    asyncio.run(run())
    assert len(seen) == 1
    msgs = seen[0]["messages"]
    assert msgs[0]["role"] == "system" and msgs[0]["content"].startswith("System static prompt")
    assert msgs[-2]["content"].startswith("Trusted Server pending proposal")
    assert msgs[-1]["content"] == "Câu hỏi mới nhất"
    # Oldest history turns were trimmed so total fits within max_context_tokens
    assert len(msgs) < len(history) + 3


def test_usage_reporter_evicts_settled_entries_retains_pending():
    class FakeBackend:
        async def report_usage(self, report, context):
            return {"recorded": True}

    async def run():
        reporter = UsageReporter(FakeBackend(), max_entries=3)
        # Reserve & settle 20 reports (> max_entries=3)
        for i in range(20):
            rid = f"req-continuous-{i:04d}"
            reporter.reserve(rid)
            await reporter.submit(
                UsageReport(requestId=rid, providerId="1",
                            inputTokens=10, outputTokens=5, durationMs=10, status="success"),
                AudioContext(deadline=time.monotonic() + 5),
            )
        assert len(reporter._entries) <= 3
        assert len(reporter.pending) == 0

        # If all max_entries are pending (unsettled), reserve MUST still fail closed with LIMIT
        reporter2 = UsageReporter(FakeBackend(), max_entries=2)
        reporter2.reserve("p1")
        reporter2.reserve("p2")
        with pytest.raises(BackendError) as err:
            reporter2.reserve("p3")
        assert err.value.code == BackendCode.LIMIT

    asyncio.run(run())


def test_continuous_capture_over_20_turns_rotation_and_stop_file(tmp_path, monkeypatch):
    import app.core.logging as diagnostic

    capture_file = tmp_path / "turn.jsonl"
    monkeypatch.setenv("PA01_DIAG_CAPTURE_FILE", str(capture_file))
    monkeypatch.setenv("PA01_DIAG_CAPTURE_TURNS", "unlimited")
    monkeypatch.setenv("PA01_DIAG_CAPTURE_SECONDS", "0")
    monkeypatch.setenv("PA01_DIAG_CAPTURE_MAX_BYTES", "2048")
    monkeypatch.setenv("PA01_DIAG_CAPTURE_BACKUPS", "2")
    monkeypatch.setenv("PA01_DIAG_CAPTURE_DEVICE_REF", hashlib.sha256(b"6").hexdigest()[:16])
    monkeypatch.setattr(diagnostic, "_pa01_capture_turns", set())
    monkeypatch.setattr(diagnostic, "_pa01_capture_turn_order", [])
    # Expired deadline must NOT stop capture when PA01_DIAG_CAPTURE_SECONDS=0
    monkeypatch.setattr(diagnostic, "_pa01_capture_deadline", time.monotonic() - 100)

    for i in range(35):
        diagnostic.pa01_delete_diagnostic(
            "CP02.stt_final",
            session_ref="a" * 16,
            turn_ref=f"{i:016x}",
            capture_device_id="6",
            text=f"turn {i} payload " + "z" * 120,
            authorization="Bearer secret-token-1234567890",
        )
    assert capture_file.exists()
    assert (tmp_path / "turn.jsonl.1").exists()  # Rotation occurred
    content = capture_file.read_text(encoding="utf-8")
    assert "secret-token-1234567890" not in content
    assert "[REDACTED]" in content

    # Stop file immediately halts capture
    (tmp_path / "stop-capture").write_text("stop", encoding="utf-8")
    size_before = capture_file.stat().st_size
    diagnostic.pa01_delete_diagnostic(
        "CP02.stt_final",
        session_ref="a" * 16,
        turn_ref="f" * 16,
        capture_device_id="6",
        text="should not be written",
    )
    assert capture_file.stat().st_size == size_before


def test_bounded_turn_ids_evicts_oldest_and_rejects_recent():
    seen = _BoundedTurnIds(max_size=3)
    seen.add("t1")
    seen.add("t2")
    seen.add("t3")
    assert "t1" in seen and "t3" in seen
    seen.add("t4")
    assert "t1" not in seen and "t2" in seen and "t4" in seen
    assert len(seen) == 3
