"""Generate real Vietnamese test utterances with Piper -> 16 kHz mono -> 60 ms Opus frames (RAM) saved as .json/.pcm."""
import sys, json, wave
from pathlib import Path
ROOT = Path(r'f:\codecapstone\tichhopv5\AI_SERVER'); OUT = Path(__file__).parent / 'audio'
sys.path.insert(0, str(ROOT)); sys.stdout.reconfigure(encoding='utf-8')
from piper import PiperVoice
import numpy as np
M = Path(r'F:/ai-models/voice/piper/vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx')
PHRASES = {
 'A':  'Hôm nay tôi có lịch gì',
 'A2a': 'Tạo lịch họp nhóm lúc ba giờ chiều ngày mai',
 'A2b': 'hủy',
 'B1': 'Nhắc mình uống thuốc lúc tám giờ tối',
 'B2': 'Việc nộp báo cáo cuối tháng dời sang thứ sáu nhé',
 'B3': 'Chiều mai mình rảnh không, có gì vướng không nhỉ',
 'C1': 'Xin chào, bạn khỏe không',
 'C2': 'Giải thích ngắn về quang hợp',
 'F1': 'Chất nào hấp thụ ánh sáng trong quá trình đó',
 'M1': 'Tên tôi là Minh',
 'M2': 'Tôi vừa nói tên tôi là gì',
 'M3': 'Cảm ơn bạn',
}
v = PiperVoice.load(M, config_path=M.with_suffix('.onnx.json'), use_cuda=False)
for k, t in PHRASES.items():
    pcm = b''; sr = None
    for c in v.synthesize(t):
        pcm += c.audio_int16_bytes; sr = c.sample_rate
    a = np.frombuffer(pcm, dtype='<i2').astype(np.float32)
    p16 = np.clip(np.interp(np.arange(int(len(a)*16000/sr))*sr/16000, np.arange(len(a)), a), -32768, 32767).astype('<i2').tobytes()
    # 300 ms lead silence + 600 ms tail silence so energy/VAD stays well-formed
    p16 = b'\0' * (2 * 4800) + p16 + b'\0' * (2 * 9600)
    n = 1920
    p16 += b'\0' * ((-len(p16)) % n)
    with wave.open(str(OUT / f'{k}.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(p16)
    print(k, sr, len(p16) / 32000, 's', t)
