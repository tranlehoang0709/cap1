"""Run sequentially against the configured local Gemma, with a slot check per turn."""
import asyncio
from datetime import datetime
import json
from pathlib import Path
import sys
from time import monotonic
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from app.clients.local.llama import LlamaServerAdapter
from app.core.runtime_config import LocalLLMSettings
from app.models.llm import ConversationKey
from app.personal_assistant.planning import planning_control
from app.personal_assistant.planning_engine import Activity
from app.personal_assistant.planning_semantic import PlanningSemantic
from app.personal_assistant.understanding import IntentUnderstanding
from app.services.audio_context import AudioContext


def out(**data):
    print(json.dumps(data, ensure_ascii=False, default=str), flush=True)


class RecordedUnderstanding(IntentUnderstanding):
    async def structured(self, request, context, schema):
        response = await self.adapter._http().get(
            self.adapter.settings.base_url.removesuffix('/v1') + '/slots',
            headers=self.adapter._headers())
        if not response.is_success or not response.json() or any(
                slot.get('is_processing') is not False for slot in response.json()):
            raise RuntimeError('Shared Gemma slots are busy or unverifiable')
        answer = await super().structured(request, context, schema)
        out(input=request.transcript, raw_gemma=answer)
        return answer


async def main():
    load_dotenv(ROOT / '.env.local', override=False)
    adapter = LlamaServerAdapter(LocalLLMSettings())
    semantic = PlanningSemantic(RecordedUnderstanding(adapter))
    zone = ZoneInfo('Asia/Ho_Chi_Minh')
    now = datetime(2026, 11, 30, 9, tzinfo=zone)
    key = ConversationKey('pa06-test', 'semantic-probe', 'offline')
    make_context = lambda: AudioContext(deadline=monotonic() + 80)
    saved = {}
    checks = [
        ('month', 'Lên kế hoạch cho tao học tiếng Anh 10 buổi trong tháng tới.',
         lambda e: e.goal and e.session_count == 10 and e.sessions_per_week is None
         and e.start.date == '2026-12-01' and e.end.date == '2026-12-31'),
        ('weekly', 'Sắp xếp cho tao tập gym 3 buổi mỗi tuần.',
         lambda e: e.goal and e.sessions_per_week == 3 and e.session_count is None and e.end is None),
        ('deadline', 'Lên lịch luyện đàn 3 buổi trước thứ Năm, mỗi buổi 30 phút.',
         lambda e: e.goal and e.session_count == 3 and e.duration_minutes == 30
         and e.deadline.date == '2026-12-03'),
    ]
    try:
        out(model=await adapter.discover_model())
        for name, utterance, valid in checks:
            try:
                analysis, schedule = await semantic.analyze(utterance, key=key, reference_time=now,
                    timezone=zone.key, context=make_context())
                entities = analysis.operations[0].entities
                saved[name] = (analysis, schedule)
                out(case=name, contract=entities.model_dump(), result='PASS' if valid(entities) else 'FAIL')
            except Exception as error:
                out(case=name, result='BLOCKED' if 'slots' in str(error) else 'FAIL', error=str(error))
        if 'deadline' in saved:
            analysis, schedule = saved['deadline']
            for utterance, valid in (
                ('Mỗi buổi 45 phút, tao chỉ rảnh sau 6 giờ tối.',
                 lambda e, s: e.duration_minutes == 45 and str(s.earliest_time) == '18:00:00'),
                ('Đừng xếp vào thứ Bảy.', lambda e, s: s.excluded_weekdays == {5}),
                ('Tăng lên 5 buổi.', lambda e, s: e.session_count == 5 and e.sessions_per_week is None),
                ('Dời deadline thêm một tuần.', lambda e, s: e.deadline.date == '2026-12-10'),
            ):
                try:
                    analysis, schedule = await semantic.revise_plan(utterance, analysis, schedule,
                        key, now, make_context())
                    entities = analysis.operations[0].entities
                    out(case=utterance, contract=entities.model_dump(), earliest=str(schedule.earliest_time),
                        excluded=sorted(schedule.excluded_weekdays), result='PASS' if valid(entities, schedule) else 'FAIL')
                except Exception as error:
                    out(case=utterance, result='BLOCKED' if 'slots' in str(error) else 'FAIL', error=str(error))
            utterance = 'Chuyển buổi thứ hai sang ngày khác.'
            try:
                result = await semantic.revise(utterance, Activity('session-2', 'luyện đàn'), analysis.model,
                    key, now, zone.key, make_context(), current_day=now.date())
                out(case=utterance, excluded=[str(day) for day in result.excluded_dates],
                    result='PASS' if now.date() in result.excluded_dates else 'FAIL')
            except Exception as error:
                out(case=utterance, result='BLOCKED' if 'slots' in str(error) else 'FAIL', error=str(error))
        for utterance, expected in (('Đồng ý, lưu kế hoạch đi.', {'CONFIRM'}),
                                    ('Thôi, không lưu nữa.', {'REJECT', 'CANCEL'})):
            result = planning_control(utterance).value
            out(case=utterance, boundary='deterministic control', decision=result,
                result='PASS' if result in expected else 'FAIL')
    finally:
        await adapter.aclose()


if __name__ == '__main__':
    asyncio.run(main())
