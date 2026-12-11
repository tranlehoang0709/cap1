import hashlib,json,sys,time,wave
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
s=LocalSTTSettings();m=LocalSTTAdapter(s)._load_sync()
p=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live/turn-c6c40b8b50a60782-428a5f82b4df0094.wav')
with wave.open(str(p),'rb') as w:pcm=w.readframes(w.getnframes())
samples=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
report={'pcm_sha256':hashlib.sha256(pcm).hexdigest(),'cases':[]};original=m.generate_with_fallback;active=None
def generate(*args,**kwargs):
 result=original(*args,**kwargs)
 active['decode_passes'].append({'raw_text':args[2].decode(result[0].sequences_ids[0]),
                               'no_speech_prob':result[0].no_speech_prob})
 return result
m.generate_with_fallback=generate
for name,extra in [('before',{}),('after',{'word_timestamps':True,'hallucination_silence_threshold':s.vad_min_silence_ms/1000})]:
 active={'case':name,'decode_passes':[]};start=time.monotonic()
 segments,info=m.transcribe(samples,language=s.language,task='transcribe',beam_size=s.beam_size,
   vad_filter=True,vad_parameters={'min_silence_duration_ms':s.vad_min_silence_ms},condition_on_previous_text=False,**extra)
 active['segments']=[{'text':g.text,'start':g.start,'end':g.end} for g in segments]
 active['ms']=(time.monotonic()-start)*1000;report['cases'].append(active)
 print(json.dumps(active,ensure_ascii=True),flush=True)
Path(__file__).with_suffix('.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
