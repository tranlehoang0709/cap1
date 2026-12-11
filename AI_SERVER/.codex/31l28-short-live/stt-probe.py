import sys,json,wave,time
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
s=LocalSTTSettings();model=LocalSTTAdapter(s)._load_sync()
base=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
file=base/'turn-cb341a97b46b1912-d53bcf86a05fe648.wav'
with wave.open(str(file),'rb') as w:pcm=w.readframes(w.getnframes())
a=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768;rows=[]
for beam in (s.beam_size,1,10):
 started=time.monotonic()
 seg,info=model.transcribe(a,language='vi',task='transcribe',beam_size=beam,vad_filter=True,
   vad_parameters={'min_silence_duration_ms':s.vad_min_silence_ms},condition_on_previous_text=False,
   word_timestamps=True,hallucination_silence_threshold=s.vad_min_silence_ms/1000)
 row={'beam':beam,'audio_seconds':len(a)/16000,'vad_seconds':info.duration_after_vad,
      'segments':[{'text':g.text,'start':g.start,'end':g.end,'no_speech_prob':g.no_speech_prob,
                   'avg_logprob':g.avg_logprob,'words':[{'word':w.word,'start':w.start,'end':w.end,'p':w.probability} for w in g.words]} for g in seg]}
 row['ms']=(time.monotonic()-started)*1000;rows.append(row);print(json.dumps(row,ensure_ascii=True),flush=True)
Path(__file__).with_suffix('.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
