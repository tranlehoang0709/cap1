from pathlib import Path
import os,sys,json,hashlib,inspect,runpy,time
from datetime import datetime,timezone
root=Path(r"E:/learn/AI_Project/cap1/AI_SERVER")
sys.path.insert(0,str(root))
from dotenv import load_dotenv
load_dotenv(root/'.env.local',override=False)
os.environ['AI_RUNTIME']='local'
from app.services import live_local,orchestrator,turn_input,opus_codec
from app.api import lan_robot
from app.clients.local import stt
from app.core import logging as diag
mods=(live_local,orchestrator,lan_robot,turn_input,opus_codec,stt)
evidence={'timestamp':datetime.now(timezone.utc).isoformat(),'pid':os.getpid(),'runtime':'local','capture_file':os.environ.get('PA01_DIAG_CAPTURE_FILE'),'capture_device_ref':os.environ.get('PA01_DIAG_CAPTURE_DEVICE_REF'),'capture_turns':os.environ.get('PA01_DIAG_CAPTURE_TURNS'),'remaining_seconds':round(diag._pa01_capture_deadline-time.monotonic()),'source':{m.__name__:{'path':m.__file__,'sha256':hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()} for m in mods},'ag01_end_input_reuse':'self.end_input(at_ms)' in inspect.getsource(turn_input.HalfDuplexTurn._apply),'ag03_shared_pcm_limit':'pcm_input_limit_bytes' in inspect.getsource(live_local),'ag04_no_decoder_reset':not hasattr(opus_codec.OpusCodec,'reset_decoder'),'origin_https':os.environ.get('AIVA_NOTIFY_AUDIO_ORIGIN','').startswith('https://'),'wav_capture':'capture_stt_pcm' in inspect.getsource(stt)}
assert all(evidence[k] for k in ('ag01_end_input_reuse','ag03_shared_pcm_limit','ag04_no_decoder_reset','origin_https','wav_capture'))
Path(os.environ['PA01_DIAG_CAPTURE_FILE']).with_name('startup.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
print('17AJ_SOURCE_CAPTURE_READY',flush=True)
runpy.run_path(str(root/'scripts/run_local.py'),run_name='__main__')
