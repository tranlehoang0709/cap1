"""Physical-only N16R8 setup; never echo credential, preserve Wi-Fi NVS."""
import json
from pathlib import Path
import re
import time
import serial

root = Path(__file__).resolve().parents[1]
proof = json.loads((root/'BE/.env.n16r8-provision.json').read_text(encoding='utf-8'))
tunnel = (root/'artifacts/n16r8-tunnel.err.log').read_text(encoding='utf-8',errors='replace')
urls = re.findall(r'https://[a-z0-9-]+\.trycloudflare\.com',tunnel)
if not urls:
    raise SystemExit('TUNNEL_URL_MISSING')
url = urls[-1].replace('https:','wss:')+'/ws/dev-robot'
s = serial.Serial('COM4',115200,timeout=.2)
s.dtr=False
s.rts=False

def wait_for(marker,seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        line=s.readline().decode('utf-8','replace').strip()
        if marker in line:
            print(marker,flush=True)
            return True
    return False

try:
    # Opening CH343 may reset the board; allow network/assets startup to finish.
    start=time.monotonic()
    while time.monotonic()-start<27:
        s.readline()
    s.write(('proof '+proof['deviceUid']+' '+proof['credential']+'\n').encode())
    s.flush()
    if not wait_for('N16R8_PROOF_SAVED',8):raise RuntimeError('PROOF_NOT_ACKNOWLEDGED')
    s.write(('ws '+url+'\n').encode());s.flush()
    if not wait_for('N16R8_ENDPOINT_SAVED',8):raise RuntimeError('ENDPOINT_NOT_ACKNOWLEDGED')
    s.write(b'reboot\n');s.flush()
    end=time.monotonic()+35
    while time.monotonic()<end:
        line=s.readline().decode('utf-8','replace').strip()
        if re.search(r'Got IP|StateMachine|N16R8_USB|Connecting to server|Connected to server|Server hello|Websocket|WS:|esp-tls|error|Error',line) and not re.search(r'token|password|Bearer|credential|Device-Credential',line,re.I):
            print(line,flush=True)
finally:
    s.close()
