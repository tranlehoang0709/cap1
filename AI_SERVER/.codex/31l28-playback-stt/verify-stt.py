import asyncio,json,sys,time,wave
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

async def main():
    out=Path(__file__).parent
    baseline=json.loads((out/'stt-analysis.json').read_text(encoding='utf-8'))
    base=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live')
    adapter=LocalSTTAdapter(LocalSTTSettings());rows=[]
    cases=[]
    for c in baseline['cases'][:3]:
        with wave.open(str(base/c['source']),'rb') as w:pcm=w.readframes(w.getnframes())
        cases.append((c['case'],pcm))
    cases.extend((('silence',np.zeros(16000*3,dtype='<i2').tobytes()),
                  ('noise',np.clip(np.random.default_rng(31).normal(0,600,16000*3),-32768,32767).astype('<i2').tobytes())))
    for name,pcm in cases:
        context=AudioContext(deadline=time.monotonic()+adapter.settings.timeout_seconds)
        audio=BoundedAudioInput(AudioMetadata('pcm',16000,1,60,'s16le'),context,
                                 max_frames=1000,max_bytes=len(pcm)+1920)
        for offset in range(0,len(pcm),1920):audio.feed(AudioFrame(pcm[offset:offset+1920]),metadata=audio.metadata)
        audio.finish();start=time.monotonic()
        result=await transcribe(adapter,audio,context)
        row={'case':name,'text':result.text,'total_ms':(time.monotonic()-start)*1000,'is_final':result.is_final}
        if name in ('silence','noise'):assert not result.text
        elif name=='incident':
            expected=' '.join(s['text'].strip() for s in json.loads((out/'word-check.json').read_text(encoding='utf-8'))[0]['segments'])
            assert result.text==expected
            row['criterion']='Same aligned replay result through public adapter; human word accuracy not independently accepted'
        else:
            old=next(c for c in baseline['cases'] if c['case']==name)
            assert result.text==' '.join(s['text'].strip() for s in old['segments'])
        rows.append(row);print(json.dumps(row,ensure_ascii=True),flush=True)
    (out/'stt-verification.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
asyncio.run(main())
