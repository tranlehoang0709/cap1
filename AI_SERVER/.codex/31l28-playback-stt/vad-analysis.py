import json,wave
from pathlib import Path
import numpy as np
from faster_whisper.vad import get_vad_model,get_speech_timestamps,VadOptions
BASE=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
files=['turn-c6c40b8b50a60782-428a5f82b4df0094.wav','turn-c6c40b8b50a60782-0f2b1e2424c138f7.wav','turn-c6c40b8b50a60782-fb3037f2a2791ea8.wav']
rows=[]
for f in files:
 with wave.open(str(BASE/f),'rb') as w:samples=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768
 probs=get_vad_model()(np.pad(samples,(0,512-len(samples)%512)))
 row={'file':f,'speech_probability_percentiles':np.percentile(probs,[0,25,50,75,90,95,99,100]).tolist(),'above_threshold_seconds':{str(t):float(np.sum(probs>=t)*.032) for t in (.5,.6,.75,.9,.95)},'threshold_chunks':{str(t):get_speech_timestamps(samples,VadOptions(threshold=t,min_silence_duration_ms=2000)) for t in (.5,.75,.9)},'probabilities':probs.tolist()}
 rows.append(row)
 print(json.dumps({k:v for k,v in row.items() if k!='probabilities'}),flush=True)
Path(__file__).with_suffix('.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
