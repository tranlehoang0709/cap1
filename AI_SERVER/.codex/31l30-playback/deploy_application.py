"""Approved 31L.30.1 application-only backup/flash; no assets or metadata write."""
import binascii
import hashlib
import json
import os
import struct
from datetime import datetime
from pathlib import Path
from esptool.targets.esp32s3 import ESP32S3ROM
from esptool.cmds import write_flash, verify_flash

here = Path(__file__).resolve().parent
root = here.parents[2]
manifest = json.loads((here / 'build-artifacts.json').read_text())
app = (root / manifest['application']['file']).read_bytes()
assert hashlib.sha256(app).hexdigest() == manifest['application']['sha256']
assert len(app) == manifest['application']['bytes']
backup = Path(os.environ['LOCALAPPDATA']) / 'AIVA-IoT/firmware-backups' / datetime.now().strftime('v9-31l30-%Y%m%d-%H%M%S')
backup.mkdir(parents=True)
rom = ESP32S3ROM('COM3', baud=115200)
loader = None
try:
    rom.connect(mode='default-reset', attempts=2)
    loader = rom.run_stub()
    table = loader.read_flash(0x8000, 0x1000)
    built_table = (root / 'xiaozhi-esp32/build/partition_table/partition-table.bin').read_bytes()
    assert table[:len(built_table)] == built_table, 'Actual partition layout differs; stop'
    ota = loader.read_flash(0xd000, 0x2000)
    candidates = []
    for off in (0, 4096):
        seq = struct.unpack_from('<I', ota, off)[0]
        state, crc = struct.unpack_from('<II', ota, off + 24)
        if seq != 0xffffffff and state not in (3, 4) and crc == (binascii.crc32(struct.pack('<I', seq), 0xffffffff) & 0xffffffff):
            candidates.append(seq)
    assert candidates, 'No valid OTA selection; no inferred slot or metadata update'
    slot = (max(candidates) - 1) % 2
    offset, capacity = (0x20000 + slot * 0x3f0000), 0x3f0000
    assert len(app) <= capacity and app[0] == 0xe9
    print('VERIFIED_PARTITION', 'ota_' + str(slot), hex(offset), flush=True)
    (backup / 'partition-table.bin').write_bytes(table)
    (backup / 'otadata.bin').write_bytes(ota)
    previous = loader.read_flash(offset, capacity)
    previous_file = backup / ('ota_' + str(slot) + '.bin')
    previous_file.write_bytes(previous)
    assert hashlib.sha256(previous_file.read_bytes()).digest() == hashlib.sha256(previous).digest()
    backup_meta = {'directory': str(backup), 'slot': slot, 'offset': offset, 'capacity': capacity,
                   'application_backup_sha256': hashlib.sha256(previous).hexdigest()}
    (backup / 'manifest.json').write_text(json.dumps(backup_meta, indent=2))
    (here / 'deployment-backup.json').write_text(json.dumps(backup_meta, indent=2))
    print('CURRENT_APPLICATION_BACKED_UP', str(previous_file), flush=True)
    # Hash every byte outside the selected application slot. Never persist NVS.
    protected = [(0, offset), (offset + capacity, 0x1000000 - offset - capacity)]
    before = [loader.flash_md5sum(at, length) for at, length in protected]
    assets_md5 = loader.flash_md5sum(0x800000, 3550740)
    expected_assets = (root / 'xiaozhi-esp32/build/generated_assets.bin').read_bytes()
    assert hashlib.sha256(expected_assets).hexdigest() == manifest['assets_sha256']
    assert assets_md5 == hashlib.md5(expected_assets).hexdigest(), 'Assets do not match verified Hello AIVA image'
    write_flash(loader, [(offset, app)], erase_all=False, compress=True, force=False, no_progress=True)
    verify_flash(loader, [(offset, app)])
    after = [loader.flash_md5sum(at, length) for at, length in protected]
    assert after == before, 'Flash outside selected application slot changed'
    result = {'status': 'APPLICATION_ONLY_FLASH_VERIFY_PASS', 'written_offset': hex(offset),
              'written_bytes': len(app), 'app_sha256': hashlib.sha256(app).hexdigest(),
              'backup_directory': str(backup), 'all_outside_application_unchanged': True,
              'assets_written': False, 'whole_flash_erase': False,
              'protected_ranges': [{'offset': hex(at), 'length': hex(length), 'md5': digest}
                                   for (at, length), digest in zip(protected, after)]}
    (here / 'deployment-result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)
finally:
    (loader or rom).hard_reset()
    rom._port.close()
