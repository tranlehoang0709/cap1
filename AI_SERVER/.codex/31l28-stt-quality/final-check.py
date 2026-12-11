import asyncio,hashlib,json,sys,time,wave
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local import stt as module
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
from app.models.audio import AudioFrame,AudioMetadata
from app.services.audio_context import AudioContext
from app.services.audio_input import BoundedAudioInput
from app.services.stt import transcribe

OUT=Path(__file__).parent
BASE=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
def load(p):
 with wave.open(str(p),'rb') as w:return np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').copy()
async def main():
 adapter=LocalSTTAdapter(LocalSTTSettings());await adapter.load();rows=[];quality=[]
 original=module.pa01_delete_diagnostic
 def record(stage,**fields):
  if stage=='stt.quality':quality.append(fields)
  original(stage,**fields)
 module.pa01_delete_diagnostic=record
 baseline=json.loads((OUT/'real-check.json').read_text(encoding='utf-8'))
 source_map={
  'short_cancel':OUT/'short_cancel.wav','short_agree':OUT/'short_agree.wav',
  'real_vietnamese':BASE/'turn-c6c40b8b50a60782-fb3037f2a2791ea8.wav',
  'incident':BASE/'turn-c6c40b8b50a60782-428a5f82b4df0094.wav'}
 noises={'silence':np.zeros(48000,dtype='<i2'),
  'noise_white':np.random.default_rng(31).normal(0,600,48000).astype('<i2'),
  'noise_low':np.random.default_rng(32).normal(0,20,48000).astype('<i2'),
  'noise_hum':(2000*np.sin(2*np.pi*120*np.arange(48000)/16000)).astype('<i2')}
 cases=[]
 for b in baseline['cases']:
  name=b['case'];a=load(source_map[name]) if name in source_map else noises[name]
  assert hashlib.sha256(a.tobytes()).hexdigest()==b['sha256']
  cases.append((name,a,b['expected'],b['before']))
 archived=json.loads((OUT/'natural-short-sources.json').read_text(encoding='utf-8'))
 for index in [0,len(archived)//2,len(archived)-1]:
  c=archived[index];cases.append(('archive_short_'+str(index),load(Path(c['wav'])),c['text'],None))
 for name,a,expected,before in cases:
  ctx=AudioContext(deadline=time.monotonic()+30)
  audio=BoundedAudioInput(AudioMetadata('pcm',16000,1,60,'s16le'),ctx,max_frames=1000,max_bytes=a.nbytes+1920)
  pcm=a.tobytes()
  for pos in range(0,len(pcm),1920):audio.feed(AudioFrame(pcm[pos:pos+1920]),metadata=audio.metadata)
  audio.finish();quality.clear();start=time.monotonic();r=await transcribe(adapter,audio,ctx)
  q=quality[-1] if quality else None
  row={'case':name,'seconds':len(a)/16000,'text':r.text,'ms':(time.monotonic()-start)*1000,
       'before':before,'expected':expected,'quality':q}
  if expected is not None:
   row['accuracy']='PASS' if r.text.casefold().strip(' .?!')==expected.casefold().strip(' .?!') else 'FAIL'
  row['alignment_rejection']=bool(q and q['rejected_segments'])
  rows.append(row)
  (OUT/'final-check.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
  print(json.dumps({k:v for k,v in row.items() if k!='quality'},ensure_ascii=True),flush=True)
 # Do not hide pre-existing isolated-short recognition failures.
 assert all(not r['text'] for r in rows if r['case'].startswith('noise') or r['case']=='silence')
 assert next(r for r in rows if r['case']=='short_cancel')['alignment_rejection']
 assert next(r for r in rows if r['case']=='short_cancel')['text']==''
asyncio.run(main())
