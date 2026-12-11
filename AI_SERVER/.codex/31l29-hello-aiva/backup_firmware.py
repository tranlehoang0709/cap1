"""Read-only backup before explicitly approved application/assets-only flash."""
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from esptool.targets.esp32s3 import ESP32S3ROM

root = Path(__file__).resolve().parents[3]
out = Path(os.environ['LOCALAPPDATA']) / 'AIVA-IoT' / 'firmware-backups' / datetime.now().strftime('v9-31l29-%Y%m%d-%H%M%S')
out.mkdir(parents=True)
manifest = {'directory': str(out), 'files': {}, 'no_nvs_read_or_write': True}
rom = ESP32S3ROM('COM3', baud=115200)
loader = None
try:
    rom.connect(mode='default-reset', attempts=2)
    loader = rom.run_stub()
    table = loader.read_flash(0x8000, 0x1000)
    expected = (root / 'xiaozhi-esp32/build/partition_table/partition-table.bin').read_bytes()
    if table[:len(expected)] != expected:
        (out / 'partition-table.actual.bin').write_bytes(table)
        raise RuntimeError('Actual partition table differs from build; stop before flash')
    print('PARTITION_TABLE_EXACT_MATCH', flush=True)
    for name, offset, length in [('bootloader.bin', 0, 0x8000),
                                 ('partition-table.bin', 0x8000, 0x1000),
                                 ('otadata.bin', 0xd000, 0x2000),
                                 ('ota_0.bin', 0x20000, 0x3f0000),
                                 ('ota_1.bin', 0x410000, 0x3f0000),
                                 ('assets.bin', 0x800000, 0x800000)]:
        print('BACKUP_START', name, hex(offset), hex(length), flush=True)
        data = table if name == 'partition-table.bin' else loader.read_flash(offset, length)
        (out / name).write_bytes(data)
        manifest['files'][name] = {'offset': offset, 'length': len(data),
                                   'sha256': hashlib.sha256(data).hexdigest()}
        (out / 'manifest.json').write_text(json.dumps(manifest, indent=2))
        print('BACKUP_OK', name, flush=True)
    local = Path(__file__).with_name('backup-manifest.json')
    local.write_text(json.dumps(manifest, indent=2))
    print('BACKUP_COMPLETE', str(out), flush=True)
finally:
    if loader is not None:
        loader.hard_reset()
    else:
        rom.hard_reset()
    rom._port.close()
