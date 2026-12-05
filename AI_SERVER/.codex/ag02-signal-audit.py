import json,re,wave,array,math
from pathlib import Path
from datetime import datetime
base=Path(r'C:/Users/troc/AppData/Local/Temp/aiva-17aj-20261203-004700'); repo=Path(r'E:/learn/AI_Project/cap1/AI_SERVER/.codex')
u=[json.loads(l) for l in (repo/'17aj-uart-analysis.jsonl').read_text(encoding='utf-8').splitlines()];t=[json.loads(l) for l in (repo/'17aj-turn-analysis.jsonl').read_text(encoding='utf-8').splitlines()];out=[]
for r in t:
 if r['stage']!='stt.input_start':continue
 stopidx=max(i for i,x in enumerate(u) if 'listen.stop sent=1' in x['line'] and x['timestamp']<r['timestamp']);wakeidx=max(i for i in range(stopidx) if 'Wake callback' in u[i]['line']);chunk=u[wakeidx:stopidx+1];stop=u[stopidx];stopms=stop['firmware_ms'];f=next(base.glob('*'+r['turn_ref']+'.wav'))
 with wave.open(str(f),'rb') as w: v=array.array('h',w.readframes(w.getnframes()));rate=w.getframerate()
 events=[];speech=None;first_silence=False;reassertions=0
 for i,x in enumerate(chunk,wakeidx+1):
  if 'transition=silence' in x['line']:first_silence=True
  if 'transition=speech' in x['line']:
   if first_silence:reassertions+=1
   speech=x
  if 'transition=silence' in x['line'] and speech:
   start=len(v)/rate+(speech['firmware_ms']-stopms)/1000;end=len(v)/rate+(x['firmware_ms']-stopms)/1000;a=max(0,int(start*rate));b=min(len(v),int(end*rate));seg=v[a:b]
   events.append(dict(uart_line=i,speech_ms=speech['firmware_ms'],silence_ms=x['firmware_ms'],duration_ms=x['firmware_ms']-speech['firmware_ms'],estimated_wav_interval=[round(start,3),round(end,3)],rms=round(math.sqrt(sum(k*k for k in seg)/len(seg))) if seg else None,acoustic_class='UNDETERMINED: approximate alignment, no raw pre-AFE capture or controlled environment label'));speech=None
 out.append(dict(turn=r['turn_ref'],wake_uart_line=wakeidx+1,stop_uart_line=stopidx+1,wake_to_stop_s=(stopms-u[wakeidx]['firmware_ms'])/1000,wav_s=len(v)/rate,frames=len(v)//960,reassertions=reassertions,events=events))
raw=[]
for i,x in enumerate(u,1):
 if '2026-12-02T17:49:29'<=x['timestamp']<='2026-12-02T17:52:29' and 'mic_i2s32_pre_pcm_conversion' in x['line']:
  nums=dict(re.findall(r'(\w+)=([\d.]+)',x['line']));raw.append(dict(line=i,**nums))
report=dict(turns=out,raw_stats_windows_ending_during_six_turn_period=dict(windows=len(raw),samples=sum(int(x['samples']) for x in raw),clip_shift12=sum(int(x['clip_if_shift12']) for x in raw),clip_shift16=sum(int(x['clip_if_shift16']) for x in raw)),alignment_warning='WAV is Opus-decoded post-AFE with queued wake audio; alignment by final stop is approximate, AFE latency unmeasured. Not raw AFE input.')
(repo/'ag02-signal-audit.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps({'turn_summary':[{k:v for k,v in x.items() if k!='events'} for x in out],'raw':report['raw_stats_windows_ending_during_six_turn_period']},indent=2))
