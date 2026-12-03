"""Offline transcript PROXY: faster-whisper small CPU int8 over sent audio and reply audio (not the server's own STT)."""
import sys, json, wave
import numpy as np
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8')
from faster_whisper import WhisperModel
H = Path(__file__).parent
m = WhisperModel('Systran/faster-whisper-small', device='cpu', compute_type='int8', download_root=str(Path.home()/'.cache'/'huggingface'/'hub'))
out = {}
for d in ('audio', 'audio_out'):
    for f in sorted((H/d).glob('*.wav')):
        if d == 'audio' and f.stem in ('M1','M2'): pass
        segs, _ = m.transcribe(np.frombuffer(wave.open(str(f)).readframes(10**9),dtype='<i2').astype(np.float32)/32768, language='vi', beam_size=5)
        out[f'{d}/{f.stem}'] = ' '.join(s.text.strip() for s in segs)
        print(d, f.stem, '=>', out[f'{d}/{f.stem}'])
(H/'proxy_stt.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
