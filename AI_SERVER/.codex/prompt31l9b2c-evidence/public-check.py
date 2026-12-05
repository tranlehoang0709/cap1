import asyncio,json,os,ssl
from pathlib import Path
import httpx
from websockets.asyncio.client import connect
OUT=Path(__file__).parent
async def main():
 secrets=json.loads((Path(os.environ['TEMP'])/'aiva-31l9b2a/credentials.json').read_text())
 headers={'Device-Uid':secrets['deviceUid'],'Device-Credential':secrets['credential'],'Protocol-Version':'1'}
 origin='https://desktop-m27leua.tail022082.ts.net:8443'
 async with httpx.AsyncClient(trust_env=False,timeout=30,verify=True) as c:
  r=await c.post(origin+'/xiaozhi/ota/',headers=headers,json={});r.raise_for_status()
  assert r.json()['websocket']['url']==origin.replace('https:','wss:')+'/ws/robot'
  ota={'http':r.status_code,'wss_url':r.json()['websocket']['url']}
 async with connect(ota['wss_url'],additional_headers=headers,ssl=ssl.create_default_context(),proxy=None,open_timeout=30) as ws:
  await ws.send(json.dumps({'type':'hello','version':1,'transport':'websocket','features':{'aiva_half_duplex_v1':True,'aiva_lan_v1':True},
    'audio_params':{'format':'opus','sample_rate':16000,'channels':1,'frame_duration':60}}))
  hello=json.loads(await asyncio.wait_for(ws.recv(),15));assert hello['type']=='hello'
  transport=ws.transport;tls=transport.get_extra_info('ssl_object')
  result={'ota':ota,'tls_version':tls.version(),'certificate_verified':True,'hello':hello,'audio_sent':False}
 (OUT/'public-check.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
asyncio.run(main())
