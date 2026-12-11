import json,sys,wave,time
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from faster_whisper.vad import VadOptions
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
out=Path(__file__).parent;s=LocalSTTSettings();m=LocalSTTAdapter(s)._load_sync();rows=[]
original=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
for name,p in [('short_cancel',out/'short_cancel.wav'),('short_agree',out/'short_agree.wav'),
 ('incident',original/'turn-c6c40b8b50a60782-428a5f82b4df0094.wav'),
 ('natural_short_agree',original/'turn-c6c40b8b50a60782-341411479663fd7b.wav')]:
 with wave.open(str(p),'rb') as w:a=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768
 start=time.monotonic()
 seg,info=m.transcribe(a,language='vi',beam_size=s.beam_size,vad_filter=True,
  vad_parameters={'min_silence_duration_ms':s.vad_min_silence_ms},condition_on_previous_text=False,
  word_timestamps=True,hallucination_silence_threshold=VadOptions().speech_pad_ms/1000,
  no_speech_threshold=s.no_speech_threshold,log_prob_threshold=s.log_prob_threshold)
 row={'case':name,'threshold':VadOptions().speech_pad_ms/1000,
      'segments':[{'text':g.text,'start':g.start,'end':g.end,'no_speech_prob':g.no_speech_prob,'avg_logprob':g.avg_logprob} for g in seg]}
 row['ms']=(time.monotonic()-start)*1000;rows.append(row);print(json.dumps(row,ensure_ascii=True),flush=True)
(out/'pad-guard-check.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
