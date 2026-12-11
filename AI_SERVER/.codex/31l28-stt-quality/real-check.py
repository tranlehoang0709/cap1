import asyncio,hashlib,importlib.util,json,sys,time,wave
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
from app.models.audio import AudioFrame,AudioMetadata
from app.services.audio_context import AudioContext
from app.services.audio_input import BoundedAudioInput
from app.services.stt import transcribe

OUT=Path(__file__).parent
BASE=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
settings=LocalSTTSettings();adapter=LocalSTTAdapter(settings)
spec=importlib.util.spec_from_file_location('baseline_stt',OUT/'before/AI_SERVER/app/clients/local/stt.py')
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
before=old.LocalSTTAdapter(settings);before._load_sync=adapter._load_sync
def wav(file):
 with wave.open(str(BASE/file),'rb') as w:
  assert (w.getframerate(),w.getnchannels(),w.getsampwidth())==(16000,1,2)
  return np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').copy()
def crop(file,target):
 a=wav(file);m=adapter._load_sync()
 segments,_=m.transcribe(a.astype(np.float32)/32768,language='vi',beam_size=settings.beam_size,
    vad_filter=True,vad_parameters={'min_silence_duration_ms':settings.vad_min_silence_ms},
    condition_on_previous_text=False,word_timestamps=True,hallucination_silence_threshold=2)
 words=[w for s in segments for w in s.words]
 wanted=target.split();selected=[]
 for i in range(len(words)-len(wanted)+1):
  if [w.word.strip(' .?!,').casefold() for w in words[i:i+len(wanted)]]==wanted:
   selected=words[i:i+len(wanted)];break
 assert selected,(file,[w.word for w in words])
 first,last=selected[0].start,selected[-1].end
 # Derived test audio only: isolate real recorded phonemes, add silence to
 # avoid neighboring words and retain the actual short utterance duration.
 clip=a[max(0,int(first*16000)-320):min(len(a),int(last*16000)+320)]
 return np.pad(clip,(3200,3200)),{'source':file,'word_start':first,'word_end':last,'label':target}

async def run():
 report={'model':settings.model,'cases':[],'derived_clips':[]}
 async def once(engine,pcm):
  ctx=AudioContext(deadline=time.monotonic()+settings.timeout_seconds)
  audio=BoundedAudioInput(AudioMetadata('pcm',16000,1,60,'s16le'),ctx,max_frames=1000,max_bytes=len(pcm)+1920)
  for pos in range(0,len(pcm),1920):audio.feed(AudioFrame(pcm[pos:pos+1920]),metadata=audio.metadata)
  audio.finish();start=time.monotonic();r=await transcribe(engine,audio,ctx)
  return {'text':r.text,'ms':(time.monotonic()-start)*1000}
 await adapter.load()
 cases=[]
 for name,file in [('short_cancel','turn-c6c40b8b50a60782-d4bbdba263e76105.wav'),
                    ('short_agree','turn-c6c40b8b50a60782-341411479663fd7b.wav')]:
  label='hủy' if name=='short_cancel' else 'đồng ý'
  a,meta=crop(file,label);report['derived_clips'].append(meta)
  with wave.open(str(OUT/(name+'.wav')),'wb') as w:
   w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(a.astype('<i2').tobytes())
  cases.append((name,a,label))
 cases.extend([
  ('silence',np.zeros(16000*3,dtype='<i2'),''),
  ('noise_white',np.random.default_rng(31).normal(0,600,16000*3).astype('<i2'),''),
  ('noise_low',np.random.default_rng(32).normal(0,20,16000*3).astype('<i2'),''),
  ('noise_hum',(2000*np.sin(2*np.pi*120*np.arange(48000)/16000)).astype('<i2'),''),
  ('real_vietnamese',wav('turn-c6c40b8b50a60782-fb3037f2a2791ea8.wav'),None),
  ('incident',wav('turn-c6c40b8b50a60782-428a5f82b4df0094.wav'),None)])
 for name,a,label in cases:
  pcm=a.astype('<i2').tobytes()
  pair={'case':name,'seconds':len(a)/16000,'sha256':hashlib.sha256(pcm).hexdigest(),
        'before':await once(before,pcm),'after':await once(adapter,pcm)}
  pair['unchanged']=pair['before']['text']==pair['after']['text']
  pair['expected']=label
  pair['status']='PASS' if pair['unchanged'] and (label is None or pair['after']['text'].casefold().strip(' .?!')==label) else 'FAIL'
  report['cases'].append(pair)
  (OUT/'real-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
  print(json.dumps(pair,ensure_ascii=True),flush=True)
 assert all(c['status']=='PASS' for c in report['cases'])
asyncio.run(run())
