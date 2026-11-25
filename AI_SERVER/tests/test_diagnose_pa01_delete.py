import asyncio
from io import BytesIO
import json
from types import SimpleNamespace
import wave

import pytest

from app.models.audio import TranscriptionResult
from app.models.llm import ProviderDelta, ProviderDone, Usage
from scripts import diagnose_pa01_delete as cli


ISR = {'version': 2, 'intent': 'calendar.delete', 'scope': 'single', 'action': {'text': 'Xóa'},
       'object_type': 'event', 'object_type_text': {'text': 'lịch'},
       'target_name': {'text': cli.FIXTURE_TITLE}, 'date': {'text': 'ngày mai'}}


@pytest.mark.parametrize('show', [False, True])
def test_stt_displays_transcript_only_with_explicit_flag(monkeypatch, capsys, show):
    class FakeSTT:
        settings = SimpleNamespace(timeout_seconds=1)

        async def transcribe(self, audio, context):
            assert audio.metadata.sample_rate_hz == 16000
            assert (await audio.read()).payload == b'\x00\x00'
            yield TranscriptionResult('Nội dung thử nghiệm', True, 'vi')

    source = BytesIO()
    with wave.open(source, 'wb') as output:
        output.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        output.writeframes(b'\x00\x00')
    source.seek(0)
    open_wave = wave.open

    def open_input(path, mode):
        assert (path, mode) == ('test.wav', 'rb')
        return open_wave(source, mode)

    monkeypatch.setattr(cli.wave, 'open', open_input)
    monkeypatch.setattr(cli, 'create_local_stt_adapter', FakeSTT)
    monkeypatch.setattr(cli, 'load_dotenv', lambda *args, **kwargs: None)
    argv = ['stt', '--audio', 'test.wav']
    assert cli.main(argv + (['--show-transcript'] if show else [])) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['transcript_chars'] == len('Nội dung thử nghiệm')
    assert result.get('transcript') == ('Nội dung thử nghiệm' if show else None)


def test_semantic_observer_uses_production_schema_and_single_stream(monkeypatch):
    class FakeGemma:
        def __init__(self):
            self.requests = []
            self.closed = False

        async def discover_model(self):
            return 'configured-gemma'

        async def stream(self, request, context, *, response_schema):
            self.requests.append(request)
            assert response_schema['title'] == 'DeleteSemanticRepresentation'
            yield ProviderDelta(json.dumps(ISR))
            yield ProviderDone(True, 'completed', Usage(20, 10, 30))

        async def aclose(self):
            self.closed = True

    adapter = FakeGemma()
    monkeypatch.setattr(cli, 'LlamaServerAdapter', lambda settings: adapter)
    monkeypatch.setattr(cli, 'LocalLLMSettings', object)
    result = asyncio.run(cli.inspect_semantic(cli.FIXTURE_TEXT))
    assert adapter.closed and len(adapter.requests) == 1
    assert adapter.requests[0].transcript == cli.FIXTURE_TEXT
    assert result['model'] == 'configured-gemma'
    assert result['isr'] == ISR
    assert result['usage'] == {'input_tokens': 20, 'output_tokens': 10, 'total_tokens': 30}
    assert result['model_seconds'] >= 0
    assert result['mapped_fields'] == ['date_text', 'title']
    assert result['proposal']['ambiguities'] == []


def test_mapping_is_offline_and_keeps_source_date(monkeypatch, capsys):
    def unexpected(*args, **kwargs):
        pytest.fail('mapping initialized a live component')

    monkeypatch.setattr(cli, 'LlamaServerAdapter', unexpected)
    monkeypatch.setattr(cli, 'create_local_stt_adapter', unexpected)
    monkeypatch.setattr(cli, 'load_dotenv', unexpected)
    def read_fixture(path, *, encoding):
        assert (path.name, encoding) == ('isr.json', 'utf-8-sig')
        return json.dumps(ISR, ensure_ascii=False)

    monkeypatch.setattr(cli.Path, 'read_text', read_fixture)
    assert cli.main(['mapping', '--text', cli.FIXTURE_TEXT, '--isr', 'isr.json']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['proposal']['target_selector'] == {'title': cli.FIXTURE_TITLE,
                                                      'date_text': 'ngày mai'}


@pytest.mark.parametrize('scenario,expected_calls,state', [
    ('none', ['event.query'], None),
    ('single', ['event.query', 'prepare_confirmation'], 'WAITING_CONFIRMATION'),
    ('multiple', ['event.query'], 'SELECTING_EVENT'),
])
def test_workflow_stops_before_confirmation(scenario, expected_calls, state):
    result = asyncio.run(cli.inspect_workflow(scenario))
    assert [call['tool'] for call in result['calls']] == expected_calls
    assert result['draft_state'] == state


def test_clarification_uses_exact_voice_boundary_text():
    result = asyncio.run(cli.inspect_clarification())
    assert result['voice_reply'] == ('Chưa đủ thông tin để xác định lịch cần xóa. '
                                     'Bạn hãy nêu rõ tên hoạt động hoặc thời gian của lịch.')
    assert result['replacement_char_count'] == 0
    assert result['calls'] == []
