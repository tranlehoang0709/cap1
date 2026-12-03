"""Opt-in passive UART capture. Never writes commands, toggles reset, or loads AI."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.logging import diagnostic_path, redact_sensitive


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', default='COM3')
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--seconds', type=int, default=900)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 900:
        parser.error('Capture must be bounded to 1..900 seconds')
    directory = diagnostic_path(args.directory)
    path = diagnostic_path(directory / 'uart-com3.jsonl')
    if not directory.is_dir():
        parser.error('Use an existing private capture directory')
    import serial
    port = serial.Serial(port=None, baudrate=115200, timeout=.2)
    port.dtr = port.rts = False
    port.port = args.port
    port.open()
    start, count = time.monotonic(), 0
    print('UART_READ_ONLY_READY', flush=True)
    try:
        while time.monotonic() - start < args.seconds and not (directory / 'stop-uart').exists():
            raw = port.readline()
            if not raw:
                continue
            text = raw.decode('utf-8', errors='replace').strip()
            if any(word in text.lower() for word in ('credential', 'password', 'authorization',
                                                     'api_key', 'access_token', 'device_token')):
                text = '[sensitive line omitted]'
            stamp = re.search(r'\((\d+)\)', text)
            record = {'timestamp': datetime.now(timezone.utc).isoformat(),
                      'firmware_ms': int(stamp[1]) if stamp else None,
                      'line': redact_sensitive(text)}
            # Close per record so a separate reader can inspect live evidence.
            with path.open('a', encoding='utf-8') as output:
                output.write(json.dumps(record, ensure_ascii=False) + '\n')
            count += 1
    finally:
        port.close()
        print(f'UART_READ_ONLY_CLOSED lines={count}', flush=True)


if __name__ == '__main__':
    main()
