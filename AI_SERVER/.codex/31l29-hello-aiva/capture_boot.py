"""Observe UART after esptool releases COM3; never toggle reset or send commands."""
import json
import time
from pathlib import Path
import serial

here = Path(__file__).resolve().parent
backup = Path(json.loads((here / 'backup-manifest.json').read_text())['directory'])
deadline = time.monotonic() + 120
port = None
while time.monotonic() < deadline:
    candidate = serial.Serial()
    candidate.port = 'COM3'
    candidate.baudrate = 115200
    candidate.timeout = 0.2
    candidate.dtr = False
    candidate.rts = False
    try:
        candidate.open()
        port = candidate
        break
    except serial.SerialException:
        candidate.close()
        time.sleep(0.2)
if port is None:
    raise RuntimeError('COM3 did not become available after flash')
print('UART_CAPTURE_OPEN_NO_RESET', flush=True)
data = bytearray()
end = time.monotonic() + 45
try:
    while time.monotonic() < end:
        data.extend(port.read(4096))
finally:
    port.close()
(backup / 'post-flash-uart.log').write_bytes(data)
text = data.decode('utf-8', errors='replace')
markers = ['Wake detector ready:', 'Wake phrase registration:', 'MultiNet command list updated:',
           'Loaded app from partition at offset', 'error', 'panic', 'Backtrace']
safe = [line for line in text.splitlines() if any(m in line for m in markers)
        and not any(m in line.lower() for m in ['credential', 'token', 'password', 'proof'])]
summary = {'bytes': len(data), 'private_log': str(backup / 'post-flash-uart.log'), 'markers': safe}
(here / 'boot-summary.json').write_text(json.dumps(summary, indent=2))
print(json.dumps(summary), flush=True)
