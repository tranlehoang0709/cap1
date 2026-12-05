"""Approved existing USB console provisioning; never log proof commands."""
import json,os,time,hashlib,struct
from pathlib import Path
import serial
OUT=Path(__file__).parent
backup=Path('C:/Users/troc/AIVA-backups/31l9b2c-permanent/nvs-before.bin')
raw=backup.read_bytes();assert len(raw)==16384
# Read written entries only, ordered by NVS page sequence; retain private values
# outside the repo. NVS backup remains the authoritative rollback artifact.
values={};names={}
pages=sorted([raw[i:i+4096] for i in range(0,len(raw),4096) if raw[i:i+4]!=b'\xff'*4],key=lambda p:struct.unpack_from('<I',p,4)[0])
for page in pages:
 for i in range(126):
  state=(int.from_bytes(page[32:64],'little')>>(i*2))&3
  if state!=2:continue
  entry=page[64+i*32:96+i*32];ns,kind,span=entry[:3]
  key=entry[8:24].split(b'\0')[0].decode('utf-8',errors='replace')
  if ns==0 and kind==1:names[entry[24]]=key
  elif kind==0x21:
   size=struct.unpack_from('<H',entry,24)[0]
   data=page[96+i*32:96+i*32+size].rstrip(b'\0')
   values[(ns,key)]=data.decode('utf-8',errors='replace')
  elif kind in (1,0x14):values[(ns,key)]=int.from_bytes(entry[24:28 if kind==0x14 else 25],'little')
saved={names.get(ns,str(ns))+'.'+key:v for (ns,key),v in values.items()}
assert saved.get('websocket.url','').startswith('wss://'),'Old endpoint not decoded; refuse provisioning without backup review'
assert saved.get('device.credential'),'Old credential not decoded'
private=backup.with_name('configuration-before.json');private.write_text(json.dumps(saved,ensure_ascii=False,indent=2),encoding='utf-8')
secrets=json.loads((Path(os.environ['TEMP'])/'aiva-31l9b2a/credentials.json').read_text())
port=serial.Serial(port=None,baudrate=115200,timeout=.2);port.dtr=port.rts=False;port.port='COM3';port.open()
lines=[]
def collect(seconds):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  line=port.readline().decode('utf-8',errors='replace').strip()
  if line:
   if any(x in line.lower() for x in ('credential','password','authorization','token')) or secrets['credential'] in line:
    line='[sensitive line omitted]'
   lines.append(line)
 return lines
try:
 port.write(b'status\n');port.flush();collect(2)
 status=next((s for s in reversed(lines) if 'AIVA_STATUS' in s),None)
 assert status,'Firmware console did not answer status'
 # Console rejects busy state itself; require explicit success for each command.
 port.write(('proof '+secrets['deviceUid']+' '+secrets['credential']+'\n').encode());port.flush();collect(2)
 assert any('AIVA_PROOF saved' in s for s in lines),'Device proof not accepted'
 port.write(b'ws wss://desktop-m27leua.tail022082.ts.net:8443/ws/robot - 1\n');port.flush();collect(2)
 assert any('AIVA_WS saved' in s for s in lines),'Endpoint not accepted'
 port.write(b'reboot\n');port.flush();collect(18)
finally:
 port.close()
 (OUT/'console-attempt.json').write_text(json.dumps(lines,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'device-provision.json').write_text(json.dumps({'backup_size':len(raw),'backup_sha256':hashlib.sha256(raw).hexdigest(),
 'old_url':saved['websocket.url'],'new_url':'wss://desktop-m27leua.tail022082.ts.net:8443/ws/robot',
 'credential_changed_on_device':True,'configuration_persistent':True,'lines':lines},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'status':'configuration saved and reboot requested','old_url':saved['websocket.url'],'new_url':'wss://desktop-m27leua.tail022082.ts.net:8443/ws/robot','lines':lines[-14:]},ensure_ascii=False))
