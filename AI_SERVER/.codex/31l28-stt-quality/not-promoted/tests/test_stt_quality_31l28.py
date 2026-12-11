import asyncio
from types import SimpleNamespace

import pytest

from app.clients.local import stt as module
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
from app.models.audio import AudioFrame, AudioMetadata
from app.services.audio_context import AudioContext
from app.services.audio_input import BoundedAudioInput
from app.services.stt import transcribe


@pytest.mark.parametrize('text', ['hủy', 'đồng ý', 'Có', 'Lúc 8 giờ sáng'])
def test_controls_are_not_filtered_by_length_and_native_quality_policy_is_preserved(text, monkeypatch):
    seen=[]
    class Model:
        def transcribe(self, samples, **options):
            assert options['no_speech_threshold']==0.6
            assert options['log_prob_threshold']==-1
            assert options['word_timestamps'] is True
            assert options['hallucination_silence_threshold']==2
            return iter([SimpleNamespace(text=text,start=0,end=.2,
                no_speech_prob=.1,avg_logprob=-.3,compression_ratio=1,
                words=[SimpleNamespace(word=word,start=i*.04,end=i*.04+.03)
                       for i,word in enumerate(text.split())])]), SimpleNamespace(duration_after_vad=.2)
    adapter=LocalSTTAdapter(LocalSTTSettings(_env_file=None))
    monkeypatch.setattr(adapter,'_load_sync',lambda:Model())
    monkeypatch.setattr(module,'pa01_delete_diagnostic',lambda stage,**fields:seen.append((stage,fields)))
    assert adapter._transcribe_sync(b'\0\0'*3200)==text
    assert seen[0][0]=='stt.quality'
    assert seen[0][1]['segments'][0]['no_speech_prob']==.1
    assert 'text' not in seen[0][1]['segments'][0]


def test_stt_pcm_is_not_reused_between_turns(monkeypatch):
    seen=[]
    class Model:
        def transcribe(self,samples,**kwargs):
            seen.append(samples.copy())
            return iter([SimpleNamespace(text='hủy')]), None
    adapter=LocalSTTAdapter(LocalSTTSettings(_env_file=None))
    monkeypatch.setattr(adapter,'_load_sync',lambda:Model())
    async def turn(pcm):
        context=AudioContext(deadline=None)
        audio=BoundedAudioInput(AudioMetadata('pcm',16000,1,60,'s16le'),context,max_frames=4,max_bytes=6400)
        audio.feed(AudioFrame(pcm),metadata=audio.metadata);audio.finish()
        result=await transcribe(adapter,audio,context)
        assert audio.buffered_frames==audio.buffered_bytes==0
        return result.text
    async def run():
        assert await turn((1000).to_bytes(2,'little',signed=True)*1600)=='hủy'
        assert await turn(b'\0\0'*1600)==''
        assert len(seen)==1
        assert await turn((2000).to_bytes(2,'little',signed=True)*800)=='hủy'
        assert len(seen)==2 and len(seen[1])==800
        assert float(seen[1][0])==2000/32768
    asyncio.run(run())


def test_speaking_mic_frames_do_not_pollute_next_turn():
    from tests.test_llm import make_turn
    turn=make_turn()
    turn.end_input(0);turn.speaking()
    assert not turn.microphone(AudioFrame(b'late speaker echo'),metadata=turn.audio.metadata,at_ms=1)
    assert turn.audio.buffered_frames==0
    asyncio.run(turn.aclose())


def test_quality_trace_remains_in_existing_device_scoped_capture():
    from app.core.logging import _PA01_CAPTURE_STAGES
    assert 'stt.quality' in _PA01_CAPTURE_STAGES


def test_transcript_without_majority_word_alignment_is_not_sent_to_gemma(monkeypatch):
    class Model:
        def transcribe(self,samples,**kwargs):
            # Reproduce the structural failure: a long phrase assigned almost
            # entirely to one instant, despite superficially good decoder scores.
            words=[SimpleNamespace(word='word',start=.2,end=.3)]*3 + [
                SimpleNamespace(word='word',start=.3,end=.3)]*11
            return iter([SimpleNamespace(text='ungrounded generated phrase',words=words)]),None
    adapter=LocalSTTAdapter(LocalSTTSettings(_env_file=None))
    monkeypatch.setattr(adapter,'_load_sync',lambda:Model())
    assert adapter._transcribe_sync(b'\0\0'*16000)==''


@pytest.mark.parametrize('values',[{'no_speech_threshold':1.1},{'log_prob_threshold':float('nan')}])
def test_invalid_quality_policy_rejected(values):
    with pytest.raises(ValueError):LocalSTTSettings(_env_file=None,**values)
