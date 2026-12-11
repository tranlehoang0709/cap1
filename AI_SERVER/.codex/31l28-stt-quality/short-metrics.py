import json,sys,wave
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
s=LocalSTTSettings();m=LocalSTTAdapter(s)._load_sync();out=Path(__file__).parent;rows=[]
for name in ['short_cancel','short_agree']:
 with wave.open(str(out/(name+'.wav')),'rb') as w:a=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768
 segments,info=m.transcribe(a,language='vi',beam_size=s.beam_size,vad_filter=True,
  vad_parameters={'min_silence_duration_ms':2000},condition_on_previous_text=False,word_timestamps=True,hallucination_silence_threshold=2,
  no_speech_threshold=s.no_speech_threshold,log_prob_threshold=s.log_prob_threshold)
 row={'case':name,'duration':len(a)/16000,'vad_duration':info.duration_after_vad,'segments':[g._asdict() for g in segments]}
 rows.append(row);print(json.dumps(row,ensure_ascii=True))
(out/'short-metrics.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
