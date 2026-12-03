"""/ws/dev-robot (ai_mode=local, development-mock Backend) must run the Hybrid Router.

Fake STT/LLM/TTS only: no llama-server, no network, no real DB, no Backend.
Acceptance IDs: see AC-xx markers in test names/docstrings.
"""
import json
import math
import re
import struct

import pytest
from fastapi.testclient import TestClient

from app.models.audio import AudioFrame, TranscriptionResult
from app.models.llm import ProviderDelta, ProviderDone
from app.protocol.audio_framing import FramingConfig, encode_audio_frame
from app.services.opus_codec import OpusCodec
from tests.test_robot_gateway import TOKEN, configured, headers, hello

SUCCESS_CLAIM = re.compile(r"đã (tạo|lưu|thêm|xóa|xoá|cập nhật|đặt)|thành công", re.IGNORECASE)
BUSINESS = "tạo lịch họp ngày mai lúc 9 giờ"
CHAT = "kể cho tôi nghe một câu chuyện cười"


class Spy:
    def __init__(self):
        self.transcripts = []   # queue consumed by fake STT
        self.llm_calls = []     # every FakeLLM.stream call (transcript text)
        self.tts_texts = []     # text sent to fake TTS (what would be spoken)
        self.orch_inits = []    # transcript_handler kwarg per AIOrchestrator()
        self.router_calls = []  # (transcript, session_obj_id, workflow_obj_id)
        self.analysis_calls = []  # FakeLLM.stream calls that carry a response_schema (IntentUnderstanding)
        self.analysis_answer = None  # JSON text the fake analyzer returns


@pytest.fixture
def spy(monkeypatch):
    import app.clients.local.llama as llama_module
    import app.clients.local.stt as stt_module
    import app.clients.local.voice as voice_module
    import app.services.live_local as live_local
    import app.services.orchestrator as orch_module
    from app.models.tts import TTSAudioChunk
    from app.services.robot_transport import OPUS_FORMAT

    s = Spy()
    monkeypatch.setenv("LOCAL_LLM_API_KEY", "fixture-local-llm-key")
    monkeypatch.delenv("CALENDAR_VOICE_WRITES_ENABLED", raising=False)

    class FakeLLM:  # replaces LlamaServerAdapter; also used if Coder reuses it for the router
        def __init__(self, *_a, **_k):
            pass

        async def stream(self, request, context, *, response_schema=None, enable_thinking=False):
            if response_schema is not None:
                s.analysis_calls.append(request.transcript)
                yield ProviderDelta(s.analysis_answer or "{}")
                yield ProviderDone(True, "completed")
                return
            s.llm_calls.append(request.transcript)
            yield ProviderDelta("Gemma chat reply. ")
            yield ProviderDone(True, "completed")

        async def discover_model(self):
            return "fake-local-gemma"

        async def aclose(self):
            pass

    class FakeSTT:
        def __init__(self, *_a, **_k):
            pass

        async def load(self, context=None):
            pass

        async def transcribe(self, audio, context):
            while await context.run(audio.read) is not None:
                pass
            yield TranscriptionResult(s.transcripts.pop(0), True, "vi")

    pcm = struct.pack("<960h", *(int(3000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(960)))

    class FakeTTS:
        def __init__(self, *_a, **_k):
            pass

        async def load(self, context=None):
            pass

        async def synthesize(self, request, context):
            s.tts_texts.append(request.text)
            codec = OpusCodec(16000, 60)
            try:
                yield TTSAudioChunk(0, codec.encode(pcm), OPUS_FORMAT)
            finally:
                codec.close()

    monkeypatch.setattr(llama_module, "LlamaServerAdapter", FakeLLM)
    monkeypatch.setattr(stt_module, "LocalSTTAdapter", FakeSTT)
    monkeypatch.setattr(voice_module, "LocalTTSAdapter", FakeTTS)

    real_init = orch_module.AIOrchestrator.__init__

    def init_spy(self, *a, **k):
        s.orch_inits.append(k.get("transcript_handler"))
        real_init(self, *a, **k)
    monkeypatch.setattr(orch_module.AIOrchestrator, "__init__", init_spy)

    real_router = live_local.handle_local_voice_transcript

    async def router_spy(session, transcript, ctx, schedule, workflow, *a, **k):
        s.router_calls.append((transcript, id(session), id(workflow)))
        return await real_router(session, transcript, ctx, schedule, workflow, *a, **k)
    # Patch both the defining module and any `from ... import` copy (raising=False).
    monkeypatch.setattr(live_local, "handle_local_voice_transcript", router_spy)
    import app.api.robot_websocket as rw
    monkeypatch.setattr(rw, "handle_local_voice_transcript", router_spy, raising=False)
    return s


def _app(monkeypatch):
    return configured(monkeypatch, ai_mode="local")


def _turn(ws, session, spy_obj, transcript):
    """One manual listen turn through the real /ws/dev-robot; returns spoken TTS texts."""
    spy_obj.transcripts.append(transcript)
    before = len(spy_obj.tts_texts)
    ws.send_json({"type": "listen", "state": "start", "mode": "manual", "session_id": session})
    listening = ws.receive_json()
    while listening.get("state") == "complete":  # trailing status of the previous turn, if emitted
        listening = ws.receive_json()
    assert listening["type"] == "status" and listening["state"] == "listening"
    codec = OpusCodec(16000, 60)
    try:
        pcm = struct.pack("<960h", *(int(4000 * math.sin(i * .15)) for i in range(960)))
        ws.send_bytes(encode_audio_frame(AudioFrame(codec.encode(pcm), 0), FramingConfig(1, 4096)))
    finally:
        codec.close()
    ws.send_json({"type": "listen", "state": "stop", "session_id": session})
    assert ws.receive_json()["state"] == "processing"
    start = ws.receive_json()
    assert start["type"] == "tts" and start["state"] == "start"
    proof = {k: start[k] for k in ("session_id", "turn_id", "playback_id")}
    ws.send_json(proof | {"type": "playback", "state": "ready", "audio_chunks": 0})
    count = 0
    while True:
        item = ws.receive()
        if item.get("bytes") is not None:
            count += 1
        else:
            assert json.loads(item["text"])["state"] == "stop"
            break
    ws.send_json(proof | {"type": "playback", "state": "complete", "audio_chunks": count})
    # dev-robot emits no trailing "complete" status; the next turn tolerates one if present.
    return " ".join(spy_obj.tts_texts[before:])


def _client(monkeypatch):
    return TestClient(_app(monkeypatch), client=("127.0.0.1", 1234))


def test_ac01_orchestrator_gets_transcript_handler_on_dev_robot_local(monkeypatch, spy):
    """AC-01: local branch builds ONE orchestrator WITH a transcript_handler."""
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        hello(ws)
    assert len(spy.orch_inits) == 1, "exactly one orchestrator per session (no duplicate init)"
    assert spy.orch_inits[0] is not None, "transcript_handler is None: Hybrid Router bypassed"
    assert callable(spy.orch_inits[0])


def test_ac02_clear_business_goes_through_local_parser_without_llm(monkeypatch, spy):
    """AC-02/AC-03: business utterance -> real handle_local_voice_transcript, LLM calls == 0."""
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        session = hello(ws)
        spoken = _turn(ws, session, spy, BUSINESS)
    assert [t for t, *_ in spy.router_calls] == [BUSINESS]
    assert spy.llm_calls == [], "Local Parser must not call Gemma for clear business intent"
    assert spy.analysis_calls == [], "clear intent must not reach IntentUnderstanding"
    assert spoken.strip() and "Gemma chat reply" not in spoken
    assert not SUCCESS_CLAIM.search(spoken), "no Backend: must not claim a write succeeded"


def test_ac04_missing_backend_reports_unavailable_not_success(monkeypatch, spy):
    """AC-04: Backend-dependent READ with no Backend -> 'chưa khả dụng', no fabricated data/success."""
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        session = hello(ws)
        spoken = _turn(ws, session, spy, "hôm nay tôi có lịch gì")
    assert spy.router_calls, "router must have been consulted"
    assert spy.llm_calls == []
    assert re.search(r"chưa (khả dụng|sẵn sàng|kết nối)|không khả dụng", spoken, re.IGNORECASE), spoken
    assert not SUCCESS_CLAIM.search(spoken)


def test_ac05_general_chat_calls_chat_llm_exactly_once(monkeypatch, spy):
    """AC-05: ordinary chat -> router returns None -> Gemma chat exactly once."""
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        session = hello(ws)
        spoken = _turn(ws, session, spy, CHAT)
    assert [t for t, *_ in spy.router_calls] == [CHAT]
    assert spy.llm_calls == [CHAT]
    assert "Gemma chat reply" in spoken


def test_ac06_cancel_with_pending_draft_is_state_machine_no_llm(monkeypatch, spy):
    """AC-06: after a pending draft, 'hủy' is handled by the state machine, LLM == 0."""
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        session = hello(ws)
        _turn(ws, session, spy, BUSINESS)
        spoken = _turn(ws, session, spy, "hủy")
    assert spy.llm_calls == []
    assert "Gemma chat reply" not in spoken and spoken.strip()
    assert not SUCCESS_CLAIM.search(spoken)


def test_ac07_reject_with_pending_draft_no_llm_no_success(monkeypatch, spy):
    """AC-07: 'không, đừng tạo' / confirm with pending never reaches Gemma or fakes success."""
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        session = hello(ws)
        _turn(ws, session, spy, BUSINESS)
        spoken = _turn(ws, session, spy, "không đừng tạo nữa")
        assert not SUCCESS_CLAIM.search(spoken)
        _turn(ws, session, spy, BUSINESS)
        spoken = _turn(ws, session, spy, "đồng ý")
    assert spy.llm_calls == []
    assert not SUCCESS_CLAIM.search(spoken), "writes unavailable without Backend: no success on confirm"


def test_ac08_multi_turn_shares_one_orchestrator_session_and_workflow(monkeypatch, spy):
    """AC-08: same session object + same CalendarVoiceWorkflow across turns; one orchestrator."""
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        session = hello(ws)
        _turn(ws, session, spy, BUSINESS)
        _turn(ws, session, spy, "hủy")
        _turn(ws, session, spy, CHAT)
    assert len(spy.orch_inits) == 1
    assert len(spy.router_calls) == 3
    assert len({sid for _, sid, _ in spy.router_calls}) == 1
    assert len({wid for _, _, wid in spy.router_calls}) == 1
    assert spy.llm_calls == [CHAT]


def test_ac09_two_ws_sessions_are_isolated(monkeypatch, spy):
    """AC-09: separate connections get separate session/workflow state."""
    with _client(monkeypatch) as c:
        with c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
            _turn(ws, hello(ws), spy, BUSINESS)
        with c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
            _turn(ws, hello(ws), spy, BUSINESS)
    assert len(spy.orch_inits) == 2
    assert spy.router_calls[0][1] != spy.router_calls[1][1]
    assert spy.router_calls[0][2] != spy.router_calls[1][2]


def test_ac10_mock_mode_unchanged_no_router(monkeypatch, spy):
    """AC-10: ai_mode=mock keeps transcript_handler None and mock STT/LLM (no regression)."""
    app = configured(monkeypatch)  # default ai_mode=mock
    with TestClient(app, client=("127.0.0.1", 1234)) as c, \
            c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        hello(ws)
    assert spy.orch_inits == [None]
    assert spy.router_calls == []


def test_ac11_robot_lan_path_not_changed(monkeypatch, spy):
    """AC-11: /ws/robot (lan_robot.py) must not be rerouted by this fix; covered by running
    tests/test_robot_gateway_local_mode.py, tests/test_robot_gateway.py unchanged (see run plan)."""
    import app.api.lan_robot as lan
    assert hasattr(lan, "create_local_robot")


UNCLEAR = "đánh dấu công việc nộp báo cáo là đã hoàn thành"


def test_ac03_unclear_business_calls_intent_understanding_once_then_workflow(monkeypatch, spy):
    """AC-03: branch B. Local Parser defers -> IntentUnderstanding.analyze once (valid JSON)
    -> validation -> workflow; Backend missing -> unavailable, never success, no chat LLM."""
    spy.analysis_answer = json.dumps({"scope": "pa", "operations": [{
        "id": "op1", "intent": UNCLEAR, "feature": "PA-10", "action": "update",
        "source_text": UNCLEAR, "entities": {"title": "nộp báo cáo"}}]}, ensure_ascii=False)
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        session = hello(ws)
        spoken = _turn(ws, session, spy, UNCLEAR)
    assert [t for t, *_ in spy.router_calls] == [UNCLEAR]
    assert spy.analysis_calls == [UNCLEAR], f"calls={spy.analysis_calls} spoken={spoken!r}"
    assert spy.llm_calls == [], "no chat LLM call for a business utterance"
    assert spoken.strip() and "Gemma chat reply" not in spoken
    assert not SUCCESS_CLAIM.search(spoken), spoken


def test_ac03_analyzer_json_missing_operations_gives_unidentified_no_business_action(monkeypatch, spy):
    """AC-03 negative: analyzer JSON without operations ('PA input requires operations')
    -> 'Tôi chưa xác định được yêu cầu', no business action, no success claim."""
    spy.analysis_answer = json.dumps({"scope": "pa"})
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        session = hello(ws)
        spoken = _turn(ws, session, spy, UNCLEAR)
    assert len(spy.analysis_calls) == 1
    assert spy.llm_calls == []
    assert "Tôi chưa xác định được yêu cầu" in spoken, spoken
    assert not SUCCESS_CLAIM.search(spoken)


def _capture_prompts(monkeypatch):
    import app.services.orchestrator as orch_module
    prompts = []
    inner = orch_module.AIOrchestrator.__init__  # already wrapped by the spy fixture

    def cap(self, *a, **k):
        prompts.append(k.get("system_prompt"))
        inner(self, *a, **k)
    monkeypatch.setattr(orch_module.AIOrchestrator, "__init__", cap)
    return prompts


def test_ac20_dev_robot_local_prompt_has_action_honesty_policy(monkeypatch, spy):
    """AC-20: dev-robot local orchestrator system prompt carries the Action honesty policy."""
    prompts = _capture_prompts(monkeypatch)
    with _client(monkeypatch) as c, c.websocket_connect("/ws/dev-robot", headers=headers()) as ws:
        hello(ws)
    assert len(prompts) == 1
    assert "Action honesty policy" in prompts[0]
    assert "Authenticated voice identity policy" in prompts[0]


def test_ac21_local_voice_prompt_used_by_robot_path_has_policy():
    """AC-21: shared local_voice_prompt (used by create_local_robot) carries the policy."""
    from app.services.live_local import local_voice_prompt
    p = local_voice_prompt("Base.", "An")
    assert "Action honesty policy" in p
    assert "không có công cụ" in p and "chưa thực hiện được" in p


def test_ac22_identity_sections_preserved():
    """AC-22: pre-existing identity/voice sections remain verbatim."""
    from app.services.live_local import local_voice_prompt
    p = local_voice_prompt("Base.", "An")
    assert p.startswith("Base.\n\nVoice response policy:\n")
    assert "- Trợ lý là AIVA. Khi người dùng hỏi 'Bạn tên gì?', hãy tự giới thiệu là AIVA.\n" in p
    assert "- Đại từ 'tôi' trong lời người dùng chỉ người dùng đã được Backend xác thực, không chỉ trợ lý.\n" in p
    assert '"An"' in p
    assert "- Không suy đoán tên và không dùng tên từ lịch sử của người dùng khác." in p
