import asyncio,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import httpx
from websockets.asyncio.client import connect
OUT=Path(__file__).parent
async def main():
 secret=json.loads((Path(os.environ['TEMP'])/'aiva-31l9b2a/credentials.json').read_text())
 headers={'Device-Uid':secret['deviceUid'],'Device-Credential':secret['credential'],'Protocol-Version':'1'}
 hello={'type':'hello','version':1,'transport':'websocket','features':{'aiva_half_duplex_v1':True,'aiva_lan_v1':True,'aiva_notify_ack_v1':True},
     'audio_params':{'format':'opus','sample_rate':16000,'channels':1,'frame_duration':60}}
 result=[]
 for case,url,opts in [('direct','ws://127.0.0.1:48002/ws/robot',{}),
    ('gateway','ws://desktop-m27leua.tail022082.ts.net:8443/ws/robot',{'host':'127.0.0.1','port':48081})]:
  async with connect(url,additional_headers=headers,open_timeout=15,proxy=None,**opts) as ws:
   await ws.send(json.dumps(hello));response=json.loads(await asyncio.wait_for(ws.recv(),10))
   assert response['type']=='hello' and response['audio_params']==hello['audio_params']
   assert not response['features'].get('aiva_notify_ack_v1',False),'Read-only smoke must not claim delivery'
   result.append({'case':case,'handshake':True,'hello':response,'audio_sent':False})
   (OUT/'handshake.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
 async with httpx.AsyncClient(trust_env=False,timeout=15) as h:
  ota=await h.post('http://127.0.0.1:48081/xiaozhi/ota/',headers={**headers,'Host':'desktop-m27leua.tail022082.ts.net:8443'},json={})
  assert ota.status_code==200,(ota.status_code,ota.text[:150])
  body=ota.json();assert body['websocket']['url']=='wss://desktop-m27leua.tail022082.ts.net:8443/ws/robot'
  result.append({'case':'ota','http':200,'websocket_url':body['websocket']['url']})
 (OUT/'handshake.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
asyncio.run(main())
