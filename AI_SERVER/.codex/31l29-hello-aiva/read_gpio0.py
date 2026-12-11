"""Approved ROM-only GPIO observation; no flash/NVS/register writes."""
import json
import time
from pathlib import Path
from esptool.targets.esp32s3 import ESP32S3ROM

out = Path(__file__).with_name('gpio0-observation.json')
rom = ESP32S3ROM('COM3', baud=115200)
samples = []
try:
    rom.connect(mode='default-reset', attempts=2)
    enable = rom.read_reg(0x60004020)
    mux = rom.read_reg(0x60009004)
    header = {'chip': rom.CHIP_NAME, 'gpio_output_enabled': bool(enable & 1),
              'gpio_input_enabled': bool(mux & (1 << 9)), 'mux': hex(mux)}
    print(json.dumps(header), flush=True)
    if header['gpio_output_enabled'] or not header['gpio_input_enabled']:
        raise RuntimeError('GPIO0 is not already an enabled input; no registers changed')
    print('READY_PRESS_RELEASE_P0: observe for 90 seconds', flush=True)
    deadline = time.monotonic() + 90
    previous = None
    while time.monotonic() < deadline:
        level = rom.read_reg(0x6000403c) & 1
        sample = {'utc_epoch': time.time(), 'level': level}
        samples.append(sample)
        if level != previous:
            print(json.dumps(sample), flush=True)
            previous = level
        time.sleep(0.1)
    out.write_text(json.dumps({'configuration': header, 'samples': samples}, indent=2))
finally:
    try:
        rom.hard_reset()
    finally:
        rom._port.close()
