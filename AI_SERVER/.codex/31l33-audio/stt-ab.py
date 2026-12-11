"""Whole real captured turns, same Whisper model; diagnostics, no device/business execution."""
import hashlib,json,sys,time,wave,shutil
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local.stt import LocalSTTAdapter
OUT=Path(__file__).parent
source=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
adapter=LocalSTTAdapter();model=adapter._load_sync();settings=adapter.settings
report={'model':settings.model,'scope':'WHOLE_REAL_SERVER_DECODED_WAV_AB; NOT MICROPHONE_RAW_OR_DEVICE_ACCEPTANCE','cases':[]}
refs=['af81b3ddd438676c','a7eb5a3d0da50aa6','b4c0fabefcb8f152','f9651679e5ac0890']
for index,ref in enumerate(refs):
    path=source/f'turn-26d034865bd4e0ab-{ref}.wav'
    shutil.copyfile(path,OUT/path.name)
    with wave.open(str(path),'rb') as w:
        assert (w.getnchannels(),w.getsampwidth(),w.getframerate())==(1,2,16000)
        pcm=w.readframes(w.getnframes())
    samples=np.frombuffer(pcm,dtype=np.int16).astype(np.float32)/32768
    row={'turn_ref':ref,'wav':path.name,'sha256':hashlib.sha256(pcm).hexdigest(),
         'seconds':len(samples)/16000,'peak':float(np.max(np.abs(samples))),
         'clip_fraction':float(np.mean(np.abs(samples)>=32767/32768)), 'decodes':[]}
    for aligned in ((False,True) if index%2==0 else (True,False)):
        start=time.monotonic()
        segments,info=model.transcribe(samples,language=settings.language,task='transcribe',beam_size=settings.beam_size,
            vad_filter=True,vad_parameters={'min_silence_duration_ms':settings.vad_min_silence_ms},
            condition_on_previous_text=False,word_timestamps=aligned,
            hallucination_silence_threshold=settings.vad_min_silence_ms/1000 if aligned else None)
        values=[{'text':s.text,'start':s.start,'end':s.end,'no_speech_prob':s.no_speech_prob,
                 'avg_logprob':s.avg_logprob,'compression_ratio':s.compression_ratio} for s in segments]
        row['decodes'].append({'profile':'31l28_aligned' if aligned else 'before_31l28_alignment',
            'text':' '.join(s['text'].strip() for s in values),'segments':values,
            'vad_seconds':info.duration_after_vad,'elapsed_ms':(time.monotonic()-start)*1000})
    report['cases'].append(row)
(OUT/'stt-ab.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps([{'turn':r['turn_ref'],'seconds':r['seconds'],'decodes':[{k:d[k] for k in ('profile','text','elapsed_ms')} for d in r['decodes']]} for r in report['cases']],ensure_ascii=False))
