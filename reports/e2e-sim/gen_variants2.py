"""Find Piper variants (speed/noise/silence) whose CPU-whisper proxy transcript matches the target; save best to audio/<key>.wav"""
import sys, json, wave, re, unicodedata
from pathlib import Path
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, r'f:\codecapstone\tichhopv5\AI_SERVER')
from piper import PiperVoice, SynthesisConfig
from faster_whisper import WhisperModel
H = Path(__file__).parent
M = Path(r'F:/ai-models/voice/piper/vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx')
v = PiperVoice.load(M, config_path=M.with_suffix('.onnx.json'), use_cuda=False)
w = WhisperModel('Systran/faster-whisper-small', device='cpu', compute_type='int8')
T = {
 'A2a': ['Tạo lịch họp nhóm lúc 3 giờ chiều mai', 'Tạo lịch họp nhóm lúc ba giờ chiều ngày mai.', 'Tạo lịch họp lúc 3 giờ chiều ngày mai', 'Tạo lịch họp nhóm lúc 15 giờ ngày mai'],
 'D1': ['không đồng ý', 'Không.', 'Không, không đồng ý'],
 'B3': ['Chiều mai mình rảnh không', 'Chiều mai tôi có bận gì không', 'Mai chiều mình có rảnh không nhỉ'],
 'Q2': ['Mình hay dậy sớm tập thể dục, nhớ giúp mình nhé', 'Tôi hay dậy sớm tập thể dục, hãy nhớ giúp tôi'],
 'Q3': ['Việc nộp báo cáo cuối tháng dời sang thứ sáu', 'Dời việc nộp báo cáo sang thứ sáu nhé'],
}
def norm(s):
    s = unicodedata.normalize('NFC', s.lower()); s = re.sub(r'\b3\b', 'ba', re.sub(r'\b8\b', 'tám', s))
    return re.sub(r'[^\w\s]', '', s).split()
best = {}
for k, phrases in T.items():
    for text in phrases:
        for ls in (1.0, 1.2, 1.4, 1.6):
            for nz in (0.667, 0.3):
                pcm = b''; sr = 22050
                for c in v.synthesize(text, SynthesisConfig(length_scale=ls, noise_scale=nz)): pcm += c.audio_int16_bytes; sr = c.sample_rate
                a = np.frombuffer(pcm, '<i2').astype(np.float32)
                p = np.clip(np.interp(np.arange(int(len(a) * 16000 / sr)) * sr / 16000, np.arange(len(a)), a), -32768, 32767).astype('<i2')
                p = np.concatenate([np.zeros(8000, '<i2'), p, np.zeros(16000, '<i2')]); p = np.concatenate([p, np.zeros((-len(p)) % 960, '<i2')])
                segs, _ = w.transcribe(p.astype(np.float32) / 32768, language='vi', beam_size=5)
                got = ' '.join(s.text.strip() for s in segs); ok = norm(got) == norm(text)
                print(k, repr(text), ls, nz, '->', got, 'MATCH' if ok else '')
                if ok and k not in best:
                    best[k] = (text, ls, nz, got)
                    with wave.open(str(H / 'audio' / f'{k}.wav'), 'wb') as f:
                        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(p.tobytes())
print('BEST', json.dumps({k: list(x) for k, x in best.items()}, ensure_ascii=False)); print('NO MATCH:', [k for k in T if k not in best])
(H / 'variants2.json').write_text(json.dumps({k: list(x) for k, x in best.items()}, ensure_ascii=False, indent=1), encoding='utf-8')
