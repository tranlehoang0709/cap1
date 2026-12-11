import json, sys, wave
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings

OUT=Path(__file__).parent
BASE=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
cases={
 'incident':'turn-c6c40b8b50a60782-428a5f82b4df0094.wav',
 'real_cancel_speech':'turn-c6c40b8b50a60782-0f2b1e2424c138f7.wav',
 'real_clock_speech':'turn-c6c40b8b50a60782-fb3037f2a2791ea8.wav',
}
settings=LocalSTTSettings();model=LocalSTTAdapter(settings)._load_sync()
report={'settings':settings.model_dump(mode='json'),'cases':[]}
def analyze(name,samples,source):
    samples=samples.astype(np.int16)
    windows=samples[:len(samples)//320*320].reshape(-1,320).astype(np.float64)
    rms=np.sqrt(np.mean(windows**2,axis=1))
    row={'case':name,'source':source,'seconds':len(samples)/16000,
         'rms':float(np.sqrt(np.mean(samples.astype(np.float64)**2))),
         'peak':int(np.max(np.abs(samples.astype(np.int32)))),
         'rms_window_percentiles':np.percentile(rms,[0,25,50,75,95,100]).tolist()}
    segments,info=model.transcribe(samples.astype(np.float32)/32768,language=settings.language,
        task='transcribe',beam_size=settings.beam_size,vad_filter=True,
        vad_parameters={'min_silence_duration_ms':settings.vad_min_silence_ms},
        condition_on_previous_text=False)
    row['info']={'duration':info.duration,'duration_after_vad':info.duration_after_vad}
    row['segments']=[{'text':s.text,'start':s.start,'end':s.end,'avg_logprob':s.avg_logprob,
                      'no_speech_prob':s.no_speech_prob,'compression_ratio':s.compression_ratio,
                      'temperature':s.temperature} for s in segments]
    report['cases'].append(row)
    (OUT/'stt-analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(row,ensure_ascii=True),flush=True)
for name,file in cases.items():
    with wave.open(str(BASE/file),'rb') as wav:
        assert (wav.getframerate(),wav.getnchannels(),wav.getsampwidth())==(16000,1,2)
        samples=np.frombuffer(wav.readframes(wav.getnframes()),dtype='<i2')
    analyze(name,samples,file)
analyze('silence',np.zeros(16000*3,dtype=np.int16),'synthetic_zero_PCM')
analyze('noise',np.clip(np.random.default_rng(31).normal(0,600,16000*3),-32768,32767).astype(np.int16),'synthetic_seeded_white_noise')
