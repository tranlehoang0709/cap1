"""Generate local Vietnamese speech with Piper and transcribe it with Faster Whisper.

This is an offline STT smoke tool; it does not call Backend or mutate any database.
"""
from __future__ import annotations

import argparse, json, time, wave, unicodedata, numpy as np
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.core.local_stt_config import LocalSTTSettings
from app.core.local_tts_config import LocalTTSSettings


def edit_distance(a: list[str], b: list[str]) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        nxt = [i]
        for j, y in enumerate(b, 1):
            nxt.append(min(nxt[-1] + 1, row[j] + 1, row[j - 1] + (x != y)))
        row = nxt
    return row[-1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--text', action='append')
    ap.add_argument('--dataset', type=Path)
    ap.add_argument('--out', default='artifacts/stt-smoke')
    args = ap.parse_args()
    if not args.text and not args.dataset:
        ap.error('provide --text or --dataset')
    texts = list(args.text or [])
    if args.dataset:
        rows = json.loads(args.dataset.read_text(encoding='utf-8'))
        texts.extend(row['text'] if isinstance(row, dict) else row for row in rows)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    from piper import PiperVoice
    from faster_whisper import WhisperModel
    tts = LocalTTSSettings(); stt = LocalSTTSettings()
    voice = PiperVoice.load(tts.model_path, config_path=tts.config_path, use_cuda=False)
    model = WhisperModel(stt.model, device=stt.device, compute_type=stt.compute_type,
                         download_root=str(stt.cache_dir), local_files_only=True)
    report = []
    for index, text in enumerate(texts, 1):
        text = unicodedata.normalize('NFC', text)
        if '\ufffd' in text or text.encode('utf-8').decode('utf-8') != text:
            raise ValueError('invalid_unicode_input')
        wav_path = out / f'{index:03d}.wav'
        started = time.perf_counter()
        chunks = list(voice.synthesize(text))
        if not chunks:
            raise RuntimeError('piper_returned_no_audio')
        with wave.open(str(wav_path), 'wb') as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(chunks[0].sample_rate)
            for chunk in chunks:
                wav.writeframes(chunk.audio_int16_bytes)
        with wave.open(str(wav_path), 'rb') as source:
            samples = np.frombuffer(source.readframes(source.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = model.transcribe(
            samples, language=stt.language, task='transcribe', beam_size=stt.beam_size,
            vad_filter=True,
            vad_parameters={'min_silence_duration_ms': stt.vad_min_silence_ms},
            condition_on_previous_text=False)
        actual = ' '.join(seg.text.strip() for seg in segments).strip()
        ref_words, out_words = text.split(), actual.split()
        ref_chars, out_chars = list(text.replace(' ', '')), list(actual.replace(' ', ''))
        report.append({'id': index, 'reference': text, 'transcript': actual,
                       'wer': edit_distance(ref_words, out_words) / max(1, len(ref_words)),
                       'cer': edit_distance(ref_chars, out_chars) / max(1, len(ref_chars)),
                       'latency_ms': round((time.perf_counter() - started) * 1000, 2),
                       'unicode_nfc': unicodedata.normalize('NFC', text) == text,
                       'wav': str(wav_path)})
    with (out / 'report.jsonl').open('w', encoding='utf-8') as handle:
        for item in report: handle.write(json.dumps(item, ensure_ascii=False) + '\n')
    print(json.dumps({'count': len(report), 'report': str(out / 'report.jsonl')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
