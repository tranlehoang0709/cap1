"""Read-only investigation: real handle_local_voice_transcript + real Gemma, sequential.
Backend is unavailable (adapter raises). No application source is modified; wrappers are
applied in-process only."""
import asyncio, json, os, sys, time, traceback, subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(r'f:\codecapstone\tichhopv5\AI_SERVER')
OUT = Path(r'f:\codecapstone\tichhopv5\reports\analyzer-investigation')
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding='utf-8')
from dotenv import load_dotenv
load_dotenv(ROOT / '.env.local', override=False)
os.environ['AI_RUNTIME'] = 'local'

from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.models.llm import ConversationKey
from app.personal_assistant.dialogue import DialogueManager
from app.personal_assistant.understanding import IntentUnderstanding
from app.personal_assistant.workflow import WorkflowOrchestrator
from app.personal_assistant.tool_boundary import ToolExecutionBoundary, UnavailableBackendAdapter
from app.personal_assistant.planning import PlanningEngine
from app.personal_assistant.planning_context import PlanningContextReader
from app.personal_assistant.planning_semantic import PlanningSemantic
from app.services.planning_voice import PlanningVoiceFlow
from app.services.local_chat import LocalChatSessions
from app.services.live_local import handle_local_voice_transcript
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.audio_context import AudioContext

CASES = [
    ('A1 clear-calendar-query', 'Hôm nay tôi có lịch gì'),
    ('A2 clear-memory-read', 'Tôi thích uống gì'),
    ('A3 clear-calendar-create', 'Tạo lịch họp nhóm lúc 3 giờ chiều ngày mai'),
    ('A4 clear-memory-save', 'Ghi nhớ tôi thích uống cà phê buổi sáng'),
    ('B1 natural-schedule', 'Chiều mai mình rảnh không, có gì vướng không nhỉ'),
    ('B2 natural-plan', 'Tuần tới tôi muốn học tiếng Anh ba buổi, mỗi buổi 30 phút, xếp giúp tôi'),
    ('B3 natural-memory', 'Mình hay dậy sớm tập thể dục, nhớ giúp mình điều đó nhé'),
    ('B4 natural-task', 'Việc nộp báo cáo cuối tháng dời sang thứ sáu nhé'),
    ('B5 natural-reminder', 'Nhắc mình uống thuốc lúc tám giờ tối'),
    ('B6 compound', 'Tạo lịch họp lúc 9 giờ rồi nhắc tôi mang laptop'),
    ('C1 chat', 'Xin chào, bạn khỏe không'),
    ('C2 chat-explain', 'Giải thích cho tôi về quang hợp'),
]

stats = {'llm_calls': 0, 'schemas': [], 'analyze': [], 'raw': []}


def gpu():
    try:
        return subprocess.run(['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader'],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception as e:
        return 'n/a ' + type(e).__name__


class RejectingAdapter(UnavailableBackendAdapter):
    def __init__(self):
        self.calls = []

    async def execute(self, *a, **k):
        self.calls.append('execute')
        raise AssertionError('Backend forbidden')


async def main():
    llm = LlamaServerAdapter(LocalLLMSettings(timeout_seconds=300, max_output_tokens=2048))
    real_stream = llm.stream

    def counting_stream(request, context, **kw):
        stats['llm_calls'] += 1
        stats['schemas'].append((kw.get('response_schema') or {}).get('title') or ('schema' if kw.get('response_schema') else 'plain'))
        return real_stream(request, context, **kw)
    llm.stream = counting_stream

    # in-process wrappers to capture the real exception swallowed by semantic_fallback
    real_analyze = IntentUnderstanding.analyze
    real_structured = IntentUnderstanding.structured

    async def analyze_w(self, content, **kw):
        t = time.monotonic()
        try:
            r = await real_analyze(self, content, **kw)
            stats['analyze'].append({'ok': True, 's': round(time.monotonic() - t, 2),
                                     'scope': r.scope, 'ops': [(o.feature, o.action, o.state) for o in r.operations]})
            return r
        except BaseException as e:
            cause = e.__cause__
            stats['analyze'].append({'ok': False, 's': round(time.monotonic() - t, 2),
                                     'error_type': type(e).__name__, 'error': str(e)[:200],
                                     'cause': (type(cause).__name__ + ': ' + str(cause)[:600]) if cause else None,
                                     'tb': traceback.format_exc()[-1500:]})
            raise

    async def structured_w(self, request, context, schema):
        ans = await real_structured(self, request, context, schema)
        stats['raw'].append(ans[:1500])
        return ans
    IntentUnderstanding.analyze = analyze_w
    IntentUnderstanding.structured = structured_w

    sessions = LocalChatSessions(max_sessions=10, max_turns=20, max_history_chars=64000, ttl_seconds=3600)
    understanding = IntentUnderstanding(llm, timeout_seconds=300)
    manager = DialogueManager(understanding, WorkflowOrchestrator(ToolExecutionBoundary(RejectingAdapter())))
    backend = RejectingAdapter()
    results = []
    try:
        print('MODEL', await llm.discover_model(), flush=True)
        for label, text in CASES:
            sid = 'inv-' + uuid4().hex
            session = SimpleNamespace(key=ConversationKey('2', sid, '3'), valid=True)
            calendar = CalendarVoiceWorkflow(schedule_query_only=True)
            planning = PlanningVoiceFlow(PlanningEngine(
                session, PlanningContextReader(backend, planning_context_api=True), PlanningSemantic(understanding)))
            stats.update(llm_calls=0, schemas=[], analyze=[], raw=[])
            vram0 = gpu()
            t = time.monotonic()
            err = None
            reply = None
            try:
                reply = await handle_local_voice_transcript(
                    session, text, AudioContext(deadline=time.monotonic() + 300), backend, calendar, sid,
                    manager, sessions, planning, understanding=understanding)
            except BaseException as e:
                err = type(e).__name__ + ': ' + str(e)[:300]
            el = round(time.monotonic() - t, 2)
            row = {'label': label, 'text': text, 'reply': reply, 'handler_exception': err, 'seconds': el,
                   'llm_calls': stats['llm_calls'], 'schemas': list(stats['schemas']),
                   'analyze': list(stats['analyze']), 'raw_json_head': [r[:600] for r in stats['raw']],
                   'backend_calls': list(backend.calls), 'gpu_before': vram0, 'gpu_after': gpu()}
            results.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
            await asyncio.sleep(1)
    finally:
        await llm.aclose()
    (OUT / 'results.json').write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding='utf-8')

asyncio.run(main())
