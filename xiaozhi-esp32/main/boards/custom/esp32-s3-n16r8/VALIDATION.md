# Validation history (ported from originating project)

This file is ported unmodified in substance from the originating sibling
project (`tichhopv1/xiaozhi-esp32/main/boards/custom/esp32-s3-n16r8`) for
reference only. It describes build/flash/physical results obtained in that
other repository's environment (its own ESP-IDF install, PlatformIO setup,
COM4 device, and `.cache/n16r8-validation/` logs). None of those commands
were re-run in this repository (`tichhopv5`) as part of this port: this
machine has no ESP-IDF (`idf.py`) installed, so no build, flash or physical
check has been performed here. Do not treat the PASS/FAIL results below as
evidence for this repository; they apply only to the original project.

---

# Integration validation — 2026-11-20 (original project)

## Subsequent COM4 device trial

After the source-only checks below, the user authorized a physical trial and
explicitly declined a backup. The in-progress flash read was stopped; its
partial output is not a usable backup. The saved new-board merged image was
flashed on COM4 at 921600 baud and esptool hash verification PASSED.
Chip identification confirmed ESP32-S3 rev 0.2, 16-MB flash and embedded 8-MB
PSRAM. A 35-second UART capture confirmed the correct SKU, IDF 6.0.2, 8-MB
PSRAM at 80 MHz, ILI9341/LVGL initialization and simplex audio initialization.
These initialization logs do not prove visual output or audio quality.

The capture contains repeated `Brownout detector was triggered` resets around
Wi-Fi AP startup, followed by a boot that remained in provisioning through
21 seconds uptime. Stable boot acceptance therefore FAILED. Power integrity
needs physical investigation; the exact cause has not been established.
No brownout protection or shared runtime logic was changed. Wi-Fi credentials
were absent; AP `Xiaozhi-B57D` and portal `192.168.4.1` started. Router/server,
capture/playback, BLE and visual checks remain NOT RUN.
Status: source integration added; physical acceptance NOT RUN (in the
originating project).

## Results (originating project)

| Check | Result | Evidence / limit |
| --- | --- | --- |
| New board build, ESP-IDF 6.0.2 | PASS | Configure, compile, link and merge-bin completed, firmware 2.4.2 |
| SD1 build | PASS | `custom/xiaozhi-s3-tft --name xiaozhi-s3-tft`, exit 0, merge-bin completed |
| SD2 stable build | PASS | `custom/aiva-iot-s3-st7789 --name aiva-iot-s3-st7789`, exit 0, merge-bin completed |
| Real hardware, all boards | PARTIAL | See brownout/boot note above; not all checks run |

Commands were run in the originating project from its firmware directory with
its own installed ESP-IDF SDK.

## Port note for this repository (tichhopv5)

Only the following was performed when porting into this repository:

- Created `main/boards/custom/esp32-s3-n16r8/` with the source files listed in
  this board's `README.md`, preserving GPIO/hardware constants unchanged.
- Added exactly one `elseif(CONFIG_BOARD_TYPE_ESP32_S3_N16R8_TFT_INMP441_MAX98357A)`
  block to `main/CMakeLists.txt`.
- Added exactly one `config BOARD_TYPE_ESP32_S3_N16R8_TFT_INMP441_MAX98357A`
  entry to the `choice BOARD_TYPE` block in `main/Kconfig.projbuild`.
- No other file in this repository was modified.
- No `idf.py`/build was run in this repository (not installed on this
  machine). Only static checks (JSON validity, regex matches for
  `BOARD_TYPE`/`BOARD_NAME`, absence of duplicate `BOARD_DIR`/
  `CONFIG_BOARD_TYPE_*`) were performed. Full physical/compile acceptance for
  this repository remains NOT RUN and is a remaining risk.
