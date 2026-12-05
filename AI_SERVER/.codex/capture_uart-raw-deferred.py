"""Passive UART capture; opt-in --raw sends only local raw diagnostic commands. No reset or AI."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.logging import diagnostic_path, redact_sensitive


def collect_raw(port, directory, dump_only=False):
    """Retrieve a completed bounded capture; never alter conversation/audio settings."""
    import zlib
    started = time.monotonic()
    armed = dump_only
    dump_sent = dump_only
    frames, data, header = [], bytearray(), None
    if dump_only:
        port.write(b'raw dump\n')
    else:
        port.write(b'raw start\n')
    while time.monotonic() - started < 180:
        line = port.readline().decode('ascii', errors='replace').strip()
        if 'AIVA_RAW1 ARMED ' in line:
            armed = True
            started = time.monotonic()
            print('RAW_CAPTURE_ARMED: eight seconds; follow the controlled trial instructions.', flush=True)
        if armed and not dump_sent and time.monotonic() - started >= 9:
            port.write(b'raw dump\n')
            dump_sent = True
        if 'AIVA_RAW1 ERROR' in line or 'AIVA_RAW1 idle required' in line:
            raise ValueError('Firmware refused raw operation; capture remains on device: ' + line)
        if line.startswith('AIVA_RAW1 BEGIN '):
            if header is not None: raise ValueError('Duplicate raw header')
            header = dict(re.findall(r'(\w+)=([0-9a-f]+)', line))
            if not 0 < int(header['samples']) <= 128000 or not 0 < int(header['frames']) <= 1024:
                raise ValueError('Invalid capture bounds')
        elif line.startswith('AIVA_RAW1 FRAME '):
            values = list(map(int, line.split()[2:]))
            if len(values) != 7 or len(frames) >= 1024: raise ValueError('Invalid raw frame')
            frames.append(dict(zip(('index', 'offset', 'count', 'rate', 'at_us', 'shift', 'vad_observed'), values)))
        elif line.startswith('AIVA_RAW1 DATA '):
            _, _, offset, encoded = line.split()
            chunk = bytes.fromhex(encoded)
            if header is None or int(offset) != len(data) or not 0 < len(chunk) <= 128 or len(data)+len(chunk) > 512000:
                raise ValueError('Raw transport gap or overflow')
            data.extend(chunk)
        elif line.startswith('AIVA_RAW1 END '):
            crc = int(line.split('crc32=')[1], 16)
            if (header is None or len(data) != int(header['samples'])*4 or len(frames) != int(header['frames'])
                    or int(header['dropped']) != 0 or crc != int(header['crc32'],16) or zlib.crc32(data) != crc):
                raise ValueError('Raw capture incomplete or checksum mismatch')
            offset = index = 0
            previous_time = -1
            for f in frames:
                if (f['offset'] != offset or f['index'] != index or f['count'] <= 0 or f['rate'] != 16000
                        or f['at_us'] < previous_time or f['vad_observed'] not in (0,1)):
                    raise ValueError('Raw sample/metadata discontinuity')
                offset += f['count']; index += f['count']; previous_time = f['at_us']
            if offset*4 != len(data): raise ValueError('Frame coverage mismatch')
            stem = 'raw-i2s-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            raw_path = diagnostic_path(directory / (stem + '.bin'))
            meta_path = diagnostic_path(directory / (stem + '.json'))
            import hashlib
            metadata = {'format':'s32le', 'rate':16000, 'channels':1, 'crc32':f'{crc:08x}',
                        'sha256':hashlib.sha256(data).hexdigest(), 'frames':frames,
                        'max_hook_us':int(header['max_hook_us']), 'dropped_samples':int(header['dropped']),
                        'vad_note':'asynchronous latest AFE state, not a sample-accurate speech label'}
            with raw_path.open('xb') as output: output.write(data)
            with meta_path.open('x', encoding='utf-8') as output: json.dump(metadata,output,indent=2)
            print(f'RAW_CAPTURE_VERIFIED samples={offset} file={raw_path}',flush=True)
            return
    raise TimeoutError('Raw capture/dump timed out; no incomplete raw accepted')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', default='COM3')
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--seconds', type=int, default=900)
    parser.add_argument('--raw', action='store_true', help='Arm 8-second I2S diagnostic and dump after capture')
    parser.add_argument('--dump-only', action='store_true', help='Retrieve an existing raw capture; requires --raw')
    args = parser.parse_args()
    if args.dump_only and not args.raw: parser.error('--dump-only requires --raw')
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
    print('RAW_DIAGNOSTIC_READY' if args.raw else 'UART_READ_ONLY_READY', flush=True)
    try:
        if args.raw:
            collect_raw(port, directory, args.dump_only)
            return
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
        print(f'RAW_DIAGNOSTIC_CLOSED' if args.raw else f'UART_READ_ONLY_CLOSED lines={count}', flush=True)


if __name__ == '__main__':
    main()
