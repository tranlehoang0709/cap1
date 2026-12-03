import sys, wave
from pathlib import Path
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')
from piper import PiperVoice, SynthesisConfig
H = Path(__file__).parent
M = Path(r'F:/ai-models/voice/piper/vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx')
v = PiperVoice.load(M, config_path=M.with_suffix('.onnx.json'), use_cuda=False)
for k, text, ls, nz in [('A2a', 'Tạo lịch họp nhóm lúc ba giờ chiều ngày mai.', 1.0, 0.3), ('B3', 'Chiều mai mình rảnh không', 1.0, 0.3),
                        ('Q2', 'Mình hay dậy sớm tập thể dục, nhớ giúp mình nhé', 1.6, 0.3), ('Q3', 'Việc nộp báo cáo cuối tháng dời sang thứ sáu', 1.2, 0.3),
                        ('D1', 'không đồng ý', 1.0, 0.667)]:
    pcm = b''; sr = 22050
    for c in v.synthesize(text, SynthesisConfig(length_scale=ls, noise_scale=nz)): pcm += c.audio_int16_bytes; sr = c.sample_rate
    a = np.frombuffer(pcm, '<i2').astype(np.float32)
    p = np.clip(np.interp(np.arange(int(len(a) * 16000 / sr)) * sr / 16000, np.arange(len(a)), a), -32768, 32767).astype('<i2')
    p = np.concatenate([np.zeros(8000, '<i2'), p, np.zeros(16000, '<i2')]); p = np.concatenate([p, np.zeros((-len(p)) % 960, '<i2')])
    with wave.open(str(H / 'audio' / f'{k}.wav'), 'wb') as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(p.tobytes())
    print('saved', k)
