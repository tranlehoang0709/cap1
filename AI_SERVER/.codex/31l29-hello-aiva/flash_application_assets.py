"""Explicitly approved V9 app/assets-only flash; refuse mismatched backup/layout."""
import binascii
import hashlib
import json
import struct
from pathlib import Path
from esptool.targets.esp32s3 import ESP32S3ROM
from esptool.cmds import write_flash, verify_flash

here = Path(__file__).resolve().parent
root = here.parents[2]
manifest = json.loads((here / 'backup-manifest.json').read_text())
backup = Path(manifest['directory'])
for name, meta in manifest['files'].items():
    data = (backup / name).read_bytes()
    assert len(data) == meta['length']
    assert hashlib.sha256(data).hexdigest() == meta['sha256']
assert set(manifest['files']) == {'bootloader.bin', 'partition-table.bin', 'otadata.bin', 'ota_0.bin', 'ota_1.bin', 'assets.bin'}
ota = (backup / 'otadata.bin').read_bytes()
entries = []
for offset in (0, 4096):
    seq = struct.unpack_from('<I', ota, offset)[0]
    state, crc = struct.unpack_from('<II', ota, offset + 24)
    valid = seq != 0xffffffff and state not in (3, 4) and crc == (binascii.crc32(struct.pack('<I', seq), 0xffffffff) & 0xffffffff)
    entries.append({'seq': seq, 'state': state, 'valid': valid})
# This inspected device uses valid sequence 1 -> ota_0; no OTA selection write.
assert entries[0] == {'seq': 1, 'state': 2, 'valid': True} and not entries[1]['valid']
artifacts = json.loads((here / 'build-artifacts.json').read_text())
images = []
for name, address, capacity in [('xiaozhi.bin', 0x20000, 0x3f0000), ('generated_assets.bin', 0x800000, 0x800000)]:
    data = (root / 'xiaozhi-esp32/build' / name).read_bytes()
    assert len(data) == artifacts[name]['bytes'] and len(data) <= capacity
    assert hashlib.sha256(data).hexdigest() == artifacts[name]['sha256']
    images.append((address, data))
rom = ESP32S3ROM('COM3', baud=115200)
loader = None
try:
    rom.connect(mode='default-reset', attempts=2)
    loader = rom.run_stub()
    protected = loader.read_flash(0, 0x20000)
    assert protected[0x8000:0x9000] == (backup / 'partition-table.bin').read_bytes()
    assert protected[0xd000:0xf000] == ota
    print('BACKUP_LAYOUT_ACTIVE_OTA0_AND_ARTIFACT_HASHES_VERIFIED', flush=True)
    write_flash(loader, images, erase_all=False, compress=True, force=False, no_progress=True)
    verify_flash(loader, images)
    after = loader.read_flash(0, 0x20000)
    assert after == protected, 'Protected bootloader/partition/NVS/otadata/PHY region changed'
    result = {'status': 'FLASH_AND_VERIFY_PASS', 'active_partition': 'ota_0',
              'written_offsets': ['0x20000', '0x800000'], 'whole_flash_erase': False,
              'protected_0_to_0x20000_unchanged': True,
              'protected_sha256': hashlib.sha256(after).hexdigest(),
              'artifact_hashes': {k: artifacts[k] for k in ('xiaozhi.bin', 'generated_assets.bin')}}
    (here / 'flash-result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)
finally:
    if loader is not None:
        loader.hard_reset()
    else:
        rom.hard_reset()
    rom._port.close()
