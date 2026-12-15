"""One-stage PA-01 DELETE probes. Results go to stdout only."""

import argparse
import asyncio
from datetime import datetime
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import wave

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from pydantic import ValidationError

from app.clients.local.llama import LlamaServerAdapter, LocalLLMError
from app.clients.stt_factory import create_local_stt_adapter
from app.core.runtime_config import LocalLLMSettings
from app.models.audio import AudioError, AudioFrame, AudioMetadata
from app.models.llm import ConversationKey, LLMError, ProviderDone
from app.personal_assistant.delete_semantics import build_delete_v2_proposal, extract_delete_semantics
from app.personal_assistant.semantic_roles import build_delete_proposal, extract_semantic_roles
from app.personal_assistant.understanding import IntentUnderstanding, UnderstandingError
from app.services.audio_context import AudioContext
from app.services.calendar_voice import CalendarVoiceWorkflow
from app.services.live_local import handle_local_voice_transcript
from app.services.stt import transcribe


KEY = ConversationKey('pa01-diagnostic-user', 'pa01-diagnostic-session', 'pa01-diagnostic-device')
FIXTURE_TITLE = 'Học tiếng Anh'
FIXTURE_TEXT = f'Xóa lịch {FIXTURE_TITLE} ngày mai'
CLARIFICATION_TEXT = 'Xóa lịch'


class WaveInput:
    """Expose mono PCM16 WAV frames through the existing AudioInput protocol."""

    def __init__(self, source):
        if source.getnchannels() != 1 or source.getsampwidth() != 2:
            raise ValueError('unsupported_wav_format')
        sample_rate = source.getframerate()
        self.source = source
        self.metadata = AudioMetadata('pcm', sample_rate, 1, 20, 's16le')
        self.samples_per_frame = max(1, sample_rate // 50)

    async def read(self):
        data = self.source.readframes(self.samples_per_frame)
        return AudioFrame(data) if data else None

    async def aclose(self):
        self.source.close()


async def inspect_stt(path, show_transcript):
    adapter = create_local_stt_adapter()
    context = AudioContext(deadline=time.monotonic() + adapter.settings.timeout_seconds)
    with wave.open(str(path), 'rb') as source:
        audio = WaveInput(source)
        result = await transcribe(adapter, audio, context)
    payload = {'source': 'local_stt', 'language': result.language,
               'is_final': result.is_final, 'transcript_chars': len(result.text)}
    if show_transcript:
        payload['transcript'] = result.text
    return payload


class ObservedGemma:
    def __init__(self, adapter):
        self.adapter = adapter
        self.model_seconds = None
        self.usage = None

    async def discover_model(self):
        return await self.adapter.discover_model()

    async def stream(self, request, context, *, response_schema):
        start = time.perf_counter()
        try:
            async for event in self.adapter.stream(request, context, response_schema=response_schema):
                if isinstance(event, ProviderDone) and event.usage is not None:
                    self.usage = {'input_tokens': event.usage.input_tokens,
                                  'output_tokens': event.usage.output_tokens,
                                  'total_tokens': event.usage.total_tokens}
                yield event
        finally:
            self.model_seconds = round(time.perf_counter() - start, 3)


class ObservedDeleteUnderstanding(IntentUnderstanding):
    """Observe the result of the production structured transport once."""

    def __init__(self, adapter):
        super().__init__(adapter)
        self.isr = None
        self.model = None

    async def structured(self, request, context, schema):
        self.model = request.config.model
        self.isr = await super().structured(request, context, schema)
        return self.isr


def describe_mapping(text, representation, proposal):
    return {'test_input': text, 'isr': representation.model_dump(mode='json'),
            'mapped_fields': sorted(proposal.target_selector.model_fields_set),
            'proposal': proposal.model_dump(mode='json', exclude_none=True)}


async def inspect_semantic(text):
    adapter = LlamaServerAdapter(LocalLLMSettings())
    observed_adapter = ObservedGemma(adapter)
    observer = ObservedDeleteUnderstanding(observed_adapter)
    try:
        proposal = await observer.analyze_calendar_delete(text, key=KEY)
    except UnderstandingError as error:
        # Show the fixed production reason and structured model output, if available.
        result = {'source': 'local_gemma', 'model': observer.model, 'test_input': text,
                  'error': str(error), 'model_seconds': observed_adapter.model_seconds,
                  'usage': observed_adapter.usage}
        if observer.isr and observer.isr.strip():
            try:
                result['isr'] = json.loads(observer.isr)
            except json.JSONDecodeError:
                pass
        return result
    finally:
        await adapter.aclose()
    return {'source': 'local_gemma', 'model': observer.model,
            'model_seconds': observed_adapter.model_seconds, 'usage': observed_adapter.usage,
            **describe_mapping(text, extract_delete_semantics(observer.isr), proposal),
            'isr': json.loads(observer.isr)}


def inspect_mapping(text, path):
    raw = path.read_text(encoding='utf-8-sig')
    data = json.loads(raw)
    if isinstance(data, dict) and 'version' in data:
        representation = extract_delete_semantics(raw)
        proposal = build_delete_v2_proposal(representation, text)
    else:
        representation = extract_semantic_roles(raw)
        proposal = build_delete_proposal(representation, text)
    return {'source': 'supplied_isr', **describe_mapping(text, representation, proposal)}


class FakeDeleteUnderstanding:
    def __init__(self, **fields):
        self.representation = extract_delete_semantics(json.dumps({
            'version': 2, 'intent': 'calendar.delete', 'action': {'text': 'Xóa'}, **fields}))

    async def analyze_calendar_delete(self, text, *, key, context=None):
        return build_delete_v2_proposal(self.representation, text)


class FakeSchedule:
    """Fake event.query and prepare only; a mutation call is always a test error."""

    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = []

    async def execute(self, tool, args, context, **kwargs):
        if tool != 'event.query':
            raise AssertionError('unexpected_fake_tool')
        self.calls.append({'tool': tool, 'range': vars(args)})
        return SimpleNamespace(status='SUCCESS', data={'items': self.candidates})

    async def prepare_confirmation(self, operation, payload, context, request_context=None):
        if operation != 'delete':
            raise AssertionError('unexpected_fake_prepare')
        self.calls.append({'tool': 'prepare_confirmation', 'operation': operation,
                           'event_id': payload['event_id']})
        return {'pending_id': 'diagnostic-pending'}


async def inspect_workflow(scenario):
    candidates = [
        {'id': f'fixture-{index}', 'title': FIXTURE_TITLE, 'version': '1',
         'starts_at': f'2026-11-25T{9 + index:02d}:00:00+07:00',
         'ends_at': f'2026-11-25T{10 + index:02d}:00:00+07:00'}
        for index in range({'none': 0, 'single': 1, 'multiple': 2}[scenario])
    ]
    fake = FakeSchedule(candidates)
    workflow = CalendarVoiceWorkflow(
        clock=lambda: datetime.fromisoformat('2026-11-24T12:00:00+07:00'),
        delete_understanding=FakeDeleteUnderstanding(
            scope='single', object_type='event', object_type_text={'text': 'lịch'},
            target_name={'text': FIXTURE_TITLE}, date={'text': 'ngày mai'}))
    reply = await handle_local_voice_transcript(SimpleNamespace(key=KEY), FIXTURE_TEXT,
                                              AudioContext(deadline=time.monotonic() + 30), fake, workflow, KEY.session_id)
    draft = next(iter(workflow._drafts.values()), {})
    return {'source': 'fake_backend', 'scenario': scenario, 'test_input': FIXTURE_TEXT,
            'candidate_count': len(candidates), 'calls': fake.calls,
            'draft_state': draft.get('state'), 'voice_reply': reply}


async def inspect_clarification():
    fake = FakeSchedule([])
    workflow = CalendarVoiceWorkflow(delete_understanding=FakeDeleteUnderstanding())
    reply = await handle_local_voice_transcript(SimpleNamespace(key=KEY), CLARIFICATION_TEXT,
                                              AudioContext(deadline=time.monotonic() + 30), fake, workflow, KEY.session_id)
    if not isinstance(reply, str) or fake.calls:
        raise AssertionError('unexpected_clarification_boundary')
    return {'source': 'fake_inference', 'test_input': CLARIFICATION_TEXT,
            'boundary': 'local_voice_transcript_handler', 'voice_reply': reply,
            'reply_chars': len(reply), 'replacement_char_count': reply.count('\ufffd'),
            'calls': fake.calls}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    stt = modes.add_parser('stt', help='run real Local STT on a mono PCM16 WAV file')
    stt.add_argument('--audio', required=True, type=Path)
    stt.add_argument('--show-transcript', action='store_true',
                     help='explicitly display the STT transcript in stdout')
    semantic = modes.add_parser('semantic', help='send supplied test text to configured local Gemma')
    semantic.add_argument('--text', required=True)
    mapping = modes.add_parser('mapping', help='map a supplied ISR JSON file offline')
    mapping.add_argument('--text', required=True)
    mapping.add_argument('--isr', required=True, type=Path)
    workflow = modes.add_parser('workflow', help='exercise candidate lookup and prepare with fixtures')
    workflow.add_argument('--scenario', choices=('none', 'single', 'multiple'), default='single')
    modes.add_parser('clarification', help='show the exact offline voice handler clarification')
    return parser.parse_args(argv)


async def run(args):
    if args.mode in ('stt', 'semantic'):
        load_dotenv(ROOT / '.env.local', override=False)
    if args.mode == 'stt':
        return await inspect_stt(args.audio, args.show_transcript)
    if args.mode == 'semantic':
        return await inspect_semantic(args.text)
    if args.mode == 'mapping':
        return inspect_mapping(args.text, args.isr)
    if args.mode == 'workflow':
        return await inspect_workflow(args.scenario)
    return await inspect_clarification()


def main(argv=None):
    args = parse_args(argv)
    try:
        result = asyncio.run(run(args))
    except (AudioError, LocalLLMError, LLMError) as error:
        result = {'error': str(error)}
    except (ValidationError, OSError, ValueError, EOFError, wave.Error, TimeoutError) as error:
        result = {'error': type(error).__name__}
    print(json.dumps({'mode': args.mode, **result}, ensure_ascii=False, indent=2))
    return 1 if 'error' in result else 0


if __name__ == '__main__':
    raise SystemExit(main())
