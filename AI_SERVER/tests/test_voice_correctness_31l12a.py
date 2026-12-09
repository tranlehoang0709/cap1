"""Targeted regression tests for 31L.12A voice correctness & latency fixes."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import SecretStr

from app.clients.local.llama import LlamaServerAdapter
from app.core.llm_config import LLMSettings
from app.core.runtime_config import LocalLLMSettings
from app.models.audio import TranscriptionResult
from app.services.audio_context import AudioContext
from app.models.llm import (
    ConversationKey,
    LLMError,
    LLMErrorCode,
    LLMRequest,
    LLMResult,
    NativeToolCall,
    ProviderDone,
    ProviderToolCall,
    TextChunk,
)
from app.personal_assistant.schema import (
    Analysis,
    Entities,
    MemoryUnderstanding,
    Operation,
)
from app.personal_assistant.tool_registry import native_tool_analysis
from app.services.llm import Conversation, LLMRunner, SentenceOutput
from app.services.planning_voice import PlanningVoiceFlow
from app.services.turn_input import HalfDuplexTurn, TurnPhase
from app.services.voice_memory import voice_memory_create_from_semantic_analysis


def _make_request(*, transcript: str = "Hôm nay tôi có lịch gì?", tools: tuple[dict, ...] = (), tool_choice: str = "auto", config: LLMSettings | None = None) -> LLMRequest:
    cfg = config or LLMSettings(max_output_tokens=256, max_output_chars=4000, voice_chat_streaming=True)
    return LLMRequest(
        key=ConversationKey(user_id="12", session_id="s-31l12a", device_id="7"),
        turn_id="t-1",
        transcript=transcript,
        system_prompt="Bạn là trợ lý tiếng Việt.",
        history=(),
        config=cfg,
        tools=tools,
        tool_choice=tool_choice,
        reference_time=datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
    )


# ---------------------------------------------------------------------------
# 1. SentenceOutput unfinished_tail on complete terminal workflow replies
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "reply",
    [
        "Bạn có 2 lịch khớp:\n1. Họp nhóm lúc 09:00\n2. Đọc sách lúc 14:00",
        "Bạn muốn xóa lịch nào: 1. Họp (xóa)",
        "Danh sách ghi nhớ hiện tại:",
        "Các mục phù hợp: 1. Thói quen chạy bộ; 2. Thói quen đọc sách;",
    ],
)
def test_sentence_output_flushes_complete_nonterminal_terminal_workflow_reply(reply: str):
    out = SentenceOutput(limit=1000, complete_sentences_only=True)
    chunks = out.push(reply) + out.finish(True, allow_nonterminal=True)
    assert not out.unfinished_tail
    assert "".join(c.text for c in chunks).strip() == reply.strip()


def test_sentence_output_still_rejects_incomplete_or_unallowed_tail():
    out = SentenceOutput(limit=1000, complete_sentences_only=True)
    out.push("Đoạn văn chưa kết thúc")
    tail = out.finish(True, allow_nonterminal=False)
    assert tail == [] and out.unfinished_tail is True

    out2 = SentenceOutput(limit=1000, complete_sentences_only=True)
    out2.push("Đoạn văn bị ngắt giữa chừng")
    tail2 = out2.finish(False, allow_nonterminal=True)
    assert tail2 == [] and out2.unfinished_tail is True


def test_llm_runner_allows_nonterminal_terminal_tool_reply():
    class _FakeToolAdapter:
        async def stream(self, request, context):
            yield ProviderToolCall(
                call=NativeToolCall(id="call_1", name="schedule_delete", arguments='{"title":"Họp"}')
            )
            yield ProviderDone(complete=True, reason="tool_calls")

    async def _tool_handler(request, calls, context):
        return [
            {
                "status": "awaiting_selection",
                "terminal": True,
                "reply": "Bạn muốn xóa lịch nào:\n1. Họp lúc 14:00",
            }
        ]

    cfg = LLMSettings(max_output_tokens=256, max_output_chars=4000, voice_chat_streaming=True)
    runner = LLMRunner(cfg)
    key = ConversationKey(user_id="12", session_id="s-31l12a", device_id="7")
    conv = Conversation(key, max_turns=8, max_history_chars=16000)
    ctx = AudioContext(deadline=None)
    turn = SimpleNamespace(turn_id="t-1", phase=TurnPhase.PROCESSING, audio=SimpleNamespace(context=ctx))
    transcript = TranscriptionResult(text="Xóa lịch họp", language="vi", is_final=True)
    tool_def = {
        "type": "function",
        "function": {
            "name": "schedule_delete",
            "description": "delete",
            "parameters": {"type": "object", "properties": {}},
        },
    }

    async def _collect():
        events = [
            ev
            async for ev in runner.stream(
                _FakeToolAdapter(),
                conv,
                key,
                turn,
                transcript,
                "Bạn là trợ lý.",
                ctx,
                tools=(tool_def,),
                tool_handler=_tool_handler,
                tool_choice="required",
            )
        ]
        return events

    events = asyncio.run(_collect())
    texts = [ev.text for ev in events if isinstance(ev, TextChunk)]
    assert "".join(texts) == "Bạn muốn xóa lịch nào:\n1. Họp lúc 14:00"
    assert isinstance(events[-1], LLMResult) and events[-1].complete is True


# ---------------------------------------------------------------------------
# 2. Calendar temporal queries must not extract question words as title_filter
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "utterance,temporal_prefix",
    [
        ("Hôm nay tôi có lịch gì?", "Hôm nay"),
        ("Hôm nay tôi có bận không?", "Hôm nay"),
        ("Ngày mai tôi có bận không?", "Ngày mai"),
        ("Tuần này tôi có những công việc nào?", "Tuần này"),
        ("Chiều nay tôi rảnh không?", "Chiều nay"),
        ("Chiều nay tôi có rảnh rỗi gì không?", "Chiều nay"),
    ],
)
def test_calendar_temporal_queries_have_no_title_entity(utterance: str, temporal_prefix: str):
    from app.personal_assistant.semantic_roles import (
        extract_calendar_roles,
        grounded_calendar_title,
    )

    roles = extract_calendar_roles(utterance, "query", temporal_spans=[(0, len(temporal_prefix))])
    assert grounded_calendar_title(roles, utterance) is None
    req = _make_request(transcript=utterance)
    analysis = native_tool_analysis(
        NativeToolCall("c1", "schedule_query", json.dumps({"query": temporal_prefix.lower()})),
        req,
        {"schedule.query"},
        proposals=True,
    )
    op = analysis.operations[0]
    assert op.action == "query"
    assert op.entities.title is None


def test_calendar_named_query_still_extracts_target_title():
    from app.personal_assistant.semantic_roles import (
        extract_calendar_roles,
        grounded_calendar_title,
    )

    utterance = "Ngày 25/01/2027 tôi có lịch Đọc sách B11 không?"
    roles = extract_calendar_roles(utterance, "query", temporal_spans=[(0, len("Ngày 25/01/2027"))])
    assert grounded_calendar_title(roles, utterance) == "Đọc sách B11"


# ---------------------------------------------------------------------------
# 3. Planning UPDATE rename fallback when Gemma omits title
# ---------------------------------------------------------------------------

def test_planning_update_falls_back_to_saved_plan_update_when_only_target_query_present():
    captured: dict[str, Any] = {}

    class _FakeCalendar:
        def has_task_draft(self, tool_context):
            return False

        async def start_saved_plan_update(self, utterance, tool_context, adapter, context, **kwargs):
            captured["utterance"] = utterance
            captured["kwargs"] = kwargs
            return "Bạn muốn đổi tên kế hoạch Kế hoạch B11 thành Kế hoạch B11 mới phải không?"

    flow = PlanningVoiceFlow(engine=SimpleNamespace(current=None), calendar=_FakeCalendar())
    raw = "Đổi tên kế hoạch Kế hoạch B11 thành Kế hoạch B11 mới."
    op = Operation(
        id="op1",
        intent="Đổi tên kế hoạch",
        feature="PA-06",
        action="update",
        entities=Entities(target_query="Kế hoạch B11"),
        source_text=raw,
    )
    analysis = Analysis(
        scope="pa",
        operations=[op],
        raw_input=raw,
        reference_time=datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
        timezone="Asia/Ho_Chi_Minh",
        model="gemma-4",
    )
    reply = asyncio.run(
        flow._native_operation(
            analysis,
            context=object(),
            tool_context=object(),
            adapter=SimpleNamespace(supports=lambda cap: True),
        )
    )
    assert "Kế hoạch B11 mới" in reply
    assert captured["utterance"] == raw


# ---------------------------------------------------------------------------
# 4. Memory Habit full first-person clause normalization (consent proposal)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw_input,model_content",
    [
        ("Tôi thường chạy bộ lúc 6 giờ sáng.", "Tôi thường chạy bộ lúc 6 giờ sáng."),
        ("Tôi thường chạy bộ lúc 6 giờ sáng.", "thường chạy bộ lúc 6 giờ sáng"),
        ("Tôi thường chạy bộ lúc 6 giờ sáng.", "chạy bộ lúc 6 giờ sáng"),
        ("Hãy ghi nhớ rằng tôi thường chạy bộ lúc 6 giờ sáng.", "Tôi thường chạy bộ lúc 6 giờ sáng."),
        ("Hãy ghi nhớ rằng tôi thường chạy bộ lúc 6 giờ sáng.", "thường chạy bộ lúc 6 giờ sáng"),
        ("Hãy ghi nhớ rằng tôi thường chạy bộ lúc 6 giờ sáng.", "chạy bộ lúc 6 giờ sáng"),
    ],
)
def test_voice_memory_habit_normalizes_full_first_person_clause(raw_input: str, model_content: str):
    op = Operation(
        id="op1",
        intent="Lưu thói quen",
        feature="PA-04",
        action="create",
        entities=Entities(category="habit", content=model_content),
        memory=MemoryUnderstanding(
            interaction="statement" if "ghi nhớ" not in raw_input.lower() else "save_request",
            storage_policy="CONSENT_REQUIRED",
        ),
        source_text=raw_input,
    )
    analysis = Analysis(
        scope="pa",
        operations=[op],
        raw_input=raw_input,
        reference_time=datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
        timezone="Asia/Ho_Chi_Minh",
        model="gemma-4",
    )
    result = voice_memory_create_from_semantic_analysis(analysis)
    assert result is not None
    _, facts = result
    assert list(facts.values()) == ["chạy bộ lúc 6 giờ sáng"]


# ---------------------------------------------------------------------------
# 5. LlamaServerAdapter suppresses <|channel> token when enable_thinking=False
# ---------------------------------------------------------------------------

def test_llama_adapter_applies_channel_logit_bias_for_gemma4_when_thinking_disabled():
    seen_payloads: list[dict[str, Any]] = []
    tokenize_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal tokenize_calls
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "ggml-org/gemma-4-e4b-it-GGUF:Q4_0"}]})
        if request.url.path == "/tokenize":
            tokenize_calls += 1
            return httpx.Response(200, json={"tokens": [100]})
        if request.url.path.endswith("/chat/completions"):
            body = json.loads(request.content.decode("utf-8"))
            seen_payloads.append(body)
            sse = (
                'data: {"choices":[{"delta":{"content":"Xin chào."},"finish_reason":"stop"}]}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
        return httpx.Response(404)

    adapter = LlamaServerAdapter(LocalLLMSettings(api_key=SecretStr("test-key")))
    adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    tool_def = {
        "type": "function",
        "function": {
            "name": "schedule_query",
            "description": "q",
            "parameters": {"type": "object", "properties": {}},
        },
    }

    async def _run():
        try:
            ctx = AudioContext(deadline=None)
            req_with_tools = _make_request(tools=(tool_def,), tool_choice="auto")
            async for _ in adapter.stream(req_with_tools, ctx, enable_thinking=False):
                pass
            req_thinking_on = _make_request(tools=(tool_def,), tool_choice="auto")
            async for _ in adapter.stream(req_thinking_on, ctx, enable_thinking=True):
                pass
        finally:
            await adapter.aclose()

    asyncio.run(_run())
    assert tokenize_calls == 1
    assert len(seen_payloads) == 2
    assert seen_payloads[0].get("logit_bias") == [[100, -100]]
    assert "logit_bias" not in seen_payloads[1]
