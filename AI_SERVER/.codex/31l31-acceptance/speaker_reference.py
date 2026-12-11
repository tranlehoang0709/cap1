"""One offline real-Piper/Opus reference. No device, Gemma, Backend or DB call."""
import asyncio
import json
import sys
import wave
from pathlib import Path
import numpy as np
from dotenv import load_dotenv

here = Path(__file__).resolve().parent
ai = here.parents[1]
sys.path.insert(0, str(ai))
load_dotenv(ai / '.env.local')
from app.clients.local.voice import LocalTTSAdapter
from app.core.local_tts_config import LocalTTSSettings
from app.models.llm import ConversationKey
from app.models.tts import PlaybackScope, TTSConfig, TTSRequest
from app.services.audio_context import AudioContext
from app.services.opus_codec import PCMOpusFrames, OpusCodec
from app.services.robot_transport import OPUS_FORMAT


def save_wav(name, data, rate):
    with wave.open(str(here / name), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data)


def stats(data):
    x = np.frombuffer(data, dtype='<i2').astype(float)
    return {'samples': len(x), 'rms': round(float(np.sqrt(np.mean(x*x))), 2),
            'peak': int(np.max(np.abs(x))), 'fullscale_pct': round(float(np.mean(np.abs(x) >= 32767) * 100), 5)}


async def main():
    settings = LocalTTSSettings()
    source = bytearray()
    def encoder_factory(*args, **kwargs):
        encoder = PCMOpusFrames(*args, **kwargs)
        feed = encoder.feed
        def observe(pcm):
            source.extend(pcm)
            return feed(pcm)
        encoder.feed = observe
        return encoder
    adapter = LocalTTSAdapter(settings, encoder_factory=encoder_factory)
    request = TTSRequest(PlaybackScope(ConversationKey('offline', 'offline', 'offline'), 'speaker-reference', 'reference'),
                         0, 'Bạn hãy xác nhận hoặc hủy yêu cầu đang chờ trước.',
                         TTSConfig(settings.model, 'default', 'vi', OPUS_FORMAT))
    decoded = bytearray()
    decoder = OpusCodec(16000, 60)
    try:
        async for chunk in adapter.synthesize(request, AudioContext(deadline=None)):
            decoded.extend(decoder.decode(chunk.payload))
    finally:
        decoder.close()
    save_wav('speaker-piper-source.wav', source, settings.source_sample_rate_hz)
    save_wav('speaker-opus-decoded.wav', decoded, 16000)
    result = {'scope': 'FRESH_OFFLINE_REAL_PIPER_AND_OPUS_REFERENCE_NOT_ORIGINAL_DEVICE_TURN',
              'model': settings.model, 'text': request.text, 'piper_rate': settings.source_sample_rate_hz,
              'transport_rate': 16000, 'source': stats(source), 'opus_decoded': stats(decoded),
              'device_playback': False, 'business_mutation': False}
    (here / 'speaker-reference.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True))


asyncio.run(main())
