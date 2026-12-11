import json,sys,wave,time
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
s=LocalSTTSettings();m=LocalSTTAdapter(s)._load_sync();rows=[]
baseline=json.loads(Path(__file__).with_name('stt-analysis.json').read_text(encoding='utf-8'))
base=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
for case in baseline['cases'][:3]:
 with wave.open(str(base/case['source']),'rb') as w:a=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768
 start=time.monotonic()
 segments,info=m.transcribe(a,language=s.language,task='transcribe',beam_size=s.beam_size,
   vad_filter=True,vad_parameters={'min_silence_duration_ms':s.vad_min_silence_ms},
   condition_on_previous_text=False,word_timestamps=True,hallucination_silence_threshold=s.vad_min_silence_ms/1000)
 row={'case':case['case'],'segments':[{'text':g.text,'start':g.start,'end':g.end,'words':[{'text':w.word,'p':w.probability,'start':w.start,'end':w.end} for w in g.words]} for g in segments]}
 row['ms']=(time.monotonic()-start)*1000;rows.append(row)
 print(json.dumps(row,ensure_ascii=True),flush=True)
Path(__file__).with_suffix('.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
