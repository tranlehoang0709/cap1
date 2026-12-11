"""Real V9 socket/STT/Gemma/TTS; client ACKs are simulated, not device playback acceptance."""
import asyncio,json,sys,wave,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from websockets.asyncio.client import connect
from app.services.opus_codec import OpusCodec

OUT=Path(__file__).parent
async def main():
    metadata=json.loads((OUT.parent/'31l24c2-planning-v9/current-proof-metadata.json').read_text())
    proof=json.loads(Path(metadata['private_file']).read_text())
    wav=Path('C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live/turn-8a961abfe86d4a39-e832c668a0aed58f.wav')
    with wave.open(str(wav),'rb') as w:pcm=w.readframes(w.getnframes())
    encoder=OpusCodec(16000,60);decoder=OpusCodec(16000,60)
    report={'level':'REAL_V9_SERVER_SOCKET_STT_GEMMA_TTS; SIMULATED_CLIENT_ACK_NOT_DEVICE_E2E',
            'input':'Existing recorded Hello greeting; no business confirmation or write request','turns':[]}
    def save(): (OUT/'live-socket.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    async def receive(ws):
        item=await asyncio.wait_for(ws.recv(),25)
        return item if isinstance(item,bytes) else json.loads(item)
    try:
        async with connect('ws://127.0.0.1:8002/ws/robot',additional_headers={
            'Device-Uid':proof['deviceUid'],'Device-Credential':proof['credential'],'Protocol-Version':'1'},
            max_size=2_000_000) as ws:
            await ws.send(json.dumps({'type':'hello','version':1,'transport':'websocket',
                'audio_params':{'format':'opus','sample_rate':16000,'channels':1,'frame_duration':60},
                'features':{'aiva_half_duplex_v1':True,'aiva_lan_v1':True,'aiva_playback_progress_v1':True}}))
            hello=await receive(ws);sid=hello['session_id'];report['server_session']=sid;save()
            for mode in ('failed','timeout','delayed_complete','complete'):
                fail=mode in ('failed','timeout')
                start_time=time.monotonic();row={'simulated_ack_mode':mode,'received_frames':0,'controls':[]}
                report['turns'].append(row)
                await ws.send(json.dumps({'type':'listen','state':'start','mode':'manual','session_id':sid}))
                while True:
                    msg=await receive(ws)
                    if isinstance(msg,dict) and msg.get('type')=='status' and msg.get('state')=='listening':break
                assert msg['session_id']==sid;row['turn_id']=msg['turn_id']
                for offset in range(0,len(pcm),1920):
                    await ws.send(encoder.encode(pcm[offset:offset+1920].ljust(1920,b'\0')))
                await ws.send(json.dumps({'type':'listen','state':'stop','session_id':sid,'turn_id':row['turn_id']}))
                failed_sent=False
                while True:
                    msg=await receive(ws)
                    if isinstance(msg,bytes):
                        assert decoder.decode(msg)
                        row['received_frames']+=1
                        if mode=='failed' and row['received_frames']==3 and not failed_sent:
                            await ws.send(json.dumps({**binding,'type':'playback','state':'failed','audio_chunks':3}))
                            failed_sent=True
                        continue
                    row['controls'].append(msg);save()
                    if msg.get('type')=='tts' and msg.get('state')=='start':
                        binding={k:msg[k] for k in ('session_id','turn_id','playback_id')}
                        assert binding['turn_id']==row['turn_id']
                        await ws.send(json.dumps({**binding,'type':'playback','state':'ready','audio_chunks':0}))
                    elif msg.get('type')=='tts' and msg.get('state')=='stop' and not fail:
                        assert msg['audio_chunks']==row['received_frames']
                        if mode=='delayed_complete':
                            await ws.send(json.dumps({**binding,'type':'playback','state':'progress','audio_chunks':row['received_frames'],'played_chunks':max(0,row['received_frames']-40)}))
                            await asyncio.sleep(2.1)
                            await ws.send(json.dumps({**binding,'type':'playback','state':'progress','audio_chunks':row['received_frames'],'played_chunks':row['received_frames']}))
                        await ws.send(json.dumps({**binding,'type':'playback','state':'complete','audio_chunks':row['received_frames']}))
                    elif msg.get('type')=='status' and msg.get('state') in ('cancelled','complete'):
                        assert msg['turn_id']==row['turn_id']
                        assert msg['state']==('cancelled' if fail else 'complete')
                        row['terminal']=msg['state']
                        if fail:
                            await ws.send(json.dumps({**binding,'type':'playback','state':'complete','audio_chunks':row['received_frames']}))
                        break
                row['total_ms']=(time.monotonic()-start_time)*1000;save()
            assert report['turns'][0]['turn_id']!=report['turns'][1]['turn_id']
            await ws.send(json.dumps({'type':'heartbeat','session_id':sid}))
            while (msg:=await receive(ws)).get('type')!='heartbeat':pass
            assert msg['accepted'] is True
            report['heartbeat_after_second_turn']=msg
            report['status']='PASS_REAL_SOCKET_FAILED_TIMEOUT_PROGRESS_COMPLETE_SAME_SESSION_NOT_DEVICE_E2E'
            save();print(json.dumps({'status':report['status'],'turns':[r['terminal'] for r in report['turns']]}))
    finally:
        encoder.close();decoder.close();save()
asyncio.run(asyncio.wait_for(main(),150))
