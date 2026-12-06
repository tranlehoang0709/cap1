import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv(ROOT / '.env.local')
from app.core.runtime_config import LocalLLMSettings
from app.clients.local.llama import LlamaServerAdapter
from app.models.llm import ConversationKey
from app.personal_assistant.understanding import IntentUnderstanding
from app.services.audio_context import AudioContext


async def main():
    settings = LocalLLMSettings()
    adapter = LlamaServerAdapter(settings)
    understanding = IntentUnderstanding(adapter)
    key = ConversationKey('9', uuid.uuid4().hex, '6')
    pending_operation = 'memory.create'
    rows = []
    for utterance in ('Tôi không đồng ý', 'Không cần lưu', 'Không muốn lưu'):
        context = AudioContext(deadline=time.monotonic() + settings.timeout_seconds)
        result = await understanding.analyze_confirmation(
            utterance, key=key, pending_domain='memory',
            pending_operation=pending_operation, context=context)
        rows.append({
            'utterance': utterance,
            'decision': result.decision if result else None,
            'speech_act': result.speech_act if result else None,
            'validated': result is not None,
        })
    report = {
        'method': '31L.10D LlamaServerAdapter + existing IntentUnderstanding.analyze_confirmation',
        'scope': 'interpretation only; no workflow dispatch, credentials, Backend request, or mutation',
        'cases': rows,
        'status': 'PASS' if all(r['decision'] == 'REJECT' for r in rows) else 'FAIL',
    }
    out = Path(__file__).parent / 'gemma-consent-refusal.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    await adapter.aclose()


asyncio.run(main())
