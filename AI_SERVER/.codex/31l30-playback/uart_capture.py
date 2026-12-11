"""Bounded development UART observation, no reset, commands or firmware writes."""
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import time
from datetime import datetime, timezone
import serial

here = Path(__file__).resolve().parent
backup = Path(json.loads((here / 'deployment-backup.json').read_text())['directory'])
handler = RotatingFileHandler(backup / 'uart-live.log', maxBytes=10_000_000, backupCount=3, encoding='utf-8')
formatter = logging.Formatter('%(asctime)s.%(msecs)03dZ %(message)s', datefmt='%Y-%m-%dT%H:%M:%S')
formatter.converter = time.gmtime
handler.setFormatter(formatter)
logger = logging.getLogger('uart31l30')
logger.setLevel(logging.INFO)
logger.addHandler(handler)
deadline = time.monotonic() + 4 * 3600
state = {'pid': os.getpid(), 'status': 'WAITING_COM3', 'started_utc': datetime.now(timezone.utc).isoformat(),
         'duration_seconds': 14400, 'private_log': str(backup / 'uart-live.log'), 'markers': []}
state_file = here / 'uart-capture-state.json'

def save():
    state_file.write_text(json.dumps(state, indent=2), encoding='utf-8')

save()
port = None
pending = bytearray()
try:
    while time.monotonic() < deadline and not (here / 'stop-uart').exists():
        if port is None:
            candidate = serial.Serial()
            candidate.port, candidate.baudrate, candidate.timeout = 'COM3', 115200, .2
            candidate.dtr = candidate.rts = False
            try:
                candidate.open()
                port = candidate
                pending.clear()
                state['status'] = 'CAPTURING_NO_RESET'
                save()
                logger.info('UART opened without reset or output commands')
            except serial.SerialException:
                candidate.close()
                time.sleep(.2)
                continue
        try:
            pending.extend(port.read(4096))
            while b'\n' in pending:
                raw, _, rest = pending.partition(b'\n')
                pending = bytearray(rest)
                text = raw.decode('utf-8', errors='replace').rstrip('\r')
                if any(word in text.lower() for word in ('credential', 'password', 'authorization', 'bearer', 'proof=', 'token=')):
                    logger.info('[sensitive UART line omitted]')
                    continue
                logger.info('%s', text)
                if any(word in text for word in ('Wake detector ready:', 'Wake phrase registration:', 'MultiNet command list updated:',
                                                 'ELF file SHA256:', 'Playback state=', 'rst:0x', 'Guru Meditation', 'Backtrace:',
                                                 'Wake word detected:', 'Task watchdog', 'Brownout', 'Server connection')):
                    state['markers'] = (state['markers'] + [{'utc': datetime.now(timezone.utc).isoformat(), 'line': text}])[-80:]
                    save()
            if len(pending) > 16384:
                logger.warning('Overlong unterminated UART line discarded')
                pending.clear()
        except serial.SerialException:
            logger.warning('UART disconnected; waiting without reset')
            port.close()
            port = None
            state['status'] = 'WAITING_COM3'
            save()
finally:
    if port is not None:
        port.close()
    state['status'] = 'STOPPED'
    save()
    handler.close()
