# ESP32-S3 N16R8 + TFT + INMP441 + MAX98357A

Independent hardware identity: `esp32-s3-n16r8-tft-inmp441-max98357a`.
This board does not replace SD1 (`custom/xiaozhi-s3-tft`) or SD2
(`custom/aiva-iot-s3-st7789`). Do not cross-flash their OTA images.

## Wiring

| Module | Signal | GPIO |
| --- | --- | --- |
| TFT | SCK / MOSI / DC / CS / RESET / BL | 21 / 47 / 40 / 41 / 45 / 42 |
| INMP441 | WS / BCLK / SD | 4 / 5 / 6 |
| MAX98357A | DIN / BCLK / WS | 7 / 15 / 16 |

Power modules from 3V3 with common GND, following the supplied tested wiring.
INMP441 L/R goes to GND (left slot); MAX98357A SD/EN goes to 3V3.
Connect the 4-ohm, 2-W speaker across SPK+ and SPK-; **never ground SPK-**.
GPIO45 is an ESP32-S3 strapping pin. Keep the tested RESET connection;
verify its levels during power-up and reset. No substitute pin is assigned.
No button, LED, touch controller, or battery pin was supplied, so none is added.
Wi-Fi provisioning uses the existing hotspot flow; no BOOT button is assumed.

## Hardware integration

- `esp32_s3_n16r8_tft_board.cc`: one `WifiBoard` factory; existing
  `SpiLcdDisplay`, `PwmBacklight`, and `NoAudioCodecSimplex` implementations.
- Display: existing `esp_lcd_ili9341` dependency, SPI2, mode 0, **2 MHz**,
  RGB565, 240x320. No fallback to ST7789. BGR order, no inversion, X mirroring,
  and zero offsets are initial settings requiring on-device verification.
  The physical LCD IC is unverified. The supplied working test is transcribed in `ili9341_init.h` via the existing
  driver's vendor configuration. GPIO41 CS stays LOW on this dedicated bus;
  GPIO45 reset uses high 20 ms, low 100 ms, high 150 ms. MADCTL is 0x48.
  Physical display acceptance is still required.
- Mic: I2S1 RX, 16 kHz, 32-bit left slot, existing conversion/clamping to PCM16.
  The shared codec's default PCM shift (12) is retained; check capture level and
  clipping against the standalone recording before accepting the hardware.
- Speaker: I2S0 TX, 16 kHz, application PCM16. The existing codec applies volume
  and writes 32-bit I2S slots. This differs from a standalone 16-bit wire slot;
  MAX98357A supports 16/24/32-bit I2S per the
  [manufacturer](https://www.analog.com/en/products/max98357a.html).
  Playback and channel selection still require physical verification.
- Memory inherits the unchanged project defaults: 16-MB QIO flash,
  `partitions/v2/16m.csv`, octal PSRAM at 80 MHz. ESP-IDF detects PSRAM capacity;
  verify **8 MB** at boot. No fixed-capacity Kconfig value is invented.
- Wi-Fi uses `WifiBoard::StartNetwork()` and the existing Wi-Fi manager.
  BLE provisioning remains the existing optional `USE_ESP_BLUFI_WIFI_PROVISIONING`
  setting, disabled by default. No advertising or custom GATT service is added.
  Standalone BLE initialization/advertising PASS does not prove firmware GATT.
- Application/state machine, AI, WebSocket/MQTT, packet/event formats, wake word,
  and audio processing remain shared and unmodified. This board does not enable
  SD2-specific LAN/USB console or experimental TX-drain flags.

## Build selection

Run from `xiaozhi-esp32` after exporting the existing ESP-IDF **6.0.2** environment:

```powershell
python scripts/build.py --list-boards
python scripts/build.py custom/esp32-s3-n16r8-tft-inmp441-max98357a --name esp32-s3-n16r8-tft-inmp441-max98357a
```

ESP-IDF 5.5.3 + PlatformIO was the user's standalone hardware-test environment,
not evidence that this complete application has been validated with that SDK.
No framework/dependency requirement is changed here.

Existing board commands remain:

```powershell
python scripts/build.py custom/xiaozhi-s3-tft --name xiaozhi-s3-tft
python scripts/build.py custom/aiva-iot-s3-st7789 --name aiva-iot-s3-st7789
```

For an existing SD2 LAN/dev/funnel setup, retain its exact previous `--name`.
The script changes local generated `sdkconfig` and `build/`; run the appropriate
command again when switching boards. Kconfig target defaults are unchanged.

## Change scope and verification

New board files: this README, `config.h`, `config.json`, and
`esp32_s3_n16r8_tft_board.cc`. Existing files changed: only additive entries in
`main/Kconfig.projbuild` and `main/CMakeLists.txt`. New host tests live in
`scripts/tests/test_n16r8_board.py`; they exercise discovery, switching to/from
both old boards without reusing stale selection, pin conflicts, and effective
Flash/PSRAM defaults. No existing board file or shared runtime source is edited.

```powershell
python -m unittest discover -s scripts/tests -v
git diff --check
```

See `VALIDATION.md` for this session's actual results and remaining checks.

## Physical acceptance checklist (NOT RUN in this change)

1. Confirm new board identity, 16-MB flash, 8-MB PSRAM, partition fit, cold boot
   and reset stability with TFT RESET on GPIO45.
2. Compare LCD initialization with the working standalone program. Show full
   red/green/blue/white/black frames; check stripes, RGB order, inversion,
   orientation, full 240x320 bounds, backlight, and sustained LVGL updates at 2 MHz.
3. Record left-channel mic PCM16 at 16 kHz; check amplitude, silence, clipping,
   and voice. Play known PCM16 and recorded speech through MAX98357A; check
   32-bit wire framing, channel selection, volume, power, and audio continuity.
4. Check Wi-Fi scan/provision/connect/RSSI/reconnect and the existing server
   authentication, streaming voice, wake/VAD, playback, interruption and OTA flow.
   If BLE provisioning is selected separately, verify a compatible BluFi client,
   advertising, connection, and its existing GATT read/write behavior.
5. Rebuild and smoke-test the user's actual old board/variant: GPIOs, boot,
   display, capture/playback, Wi-Fi and existing AI behavior must match baseline.

Compilation and host tests do not replace any of these device checks.

## Readable Wi-Fi setup

`provisioning_display.h` supplies a board-local full-screen provisioning layer,
using the built-in 14-pixel font, left alignment and separate SSID/password/URL
sections. This board uses the fixed 8-letter lowercase AP password `xiaozhis`
and displays it on one line. A subsequent status change
hides this layer and returns to the shared UI. Common display code is untouched.

## PlatformIO in VS Code (Windows)

Open the **xiaozhi-esp32 folder itself**, containing platformio.ini, in VS Code.
The installed PlatformIO extension exposes environment `n16r8-ili9341`.
Use Project Tasks -> n16r8-ili9341 -> General -> Build / Upload / Monitor,
or the toolbar checkmark / arrow / serial monitor. Close Monitor before Upload.
COM4 and 115200 baud are configured; change upload_port and monitor_port in
platformio.ini if Windows assigns a different port.

Build and Upload deliberately delegate to the existing ESP-IDF 6.0.2 workflow;
this is not a conversion to PlatformIO bundled ESP-IDF. Upload first builds the
exact new-board variant, then uses idf.py flash (bootloader, partitions, app,
and assets). It does not erase the whole flash explicitly. A wrong sdkconfig
board selection causes the Flash wrapper to fail. No device is flashed by Build.

Machine paths are in custom_idf_path, custom_idf_tools_path and
custom_idf_python_env. Adjust them on another computer. PIO Clean removes its
cache only; it does not run ESP-IDF fullclean. Existing scripts/build.py commands
and the old board defaults remain unchanged. PlatformIO framework/toolchain
packages are not used to compile this firmware; the exported IDF SDK is used.

CLI from the firmware folder, using this machine installed Core:

```powershell
& "F:/PIOCore/penv/Scripts/platformio.exe" run -e n16r8-ili9341
& "F:/PIOCore/penv/Scripts/platformio.exe" run -e n16r8-ili9341 -t upload
& "F:/PIOCore/penv/Scripts/platformio.exe" device monitor -p COM4 -b 115200
```

Bridge files: platformio.ini, scripts/platformio_select_builder.py,
scripts/platformio_idf_builder.py and scripts/platformio_idf.ps1.

### Open the whole tichhopv1 workspace

A second platformio.ini at the workspace root now exposes the same
n16r8-ili9341 environment. Open tichhopv1 directly and choose PlatformIO
Project Tasks -> n16r8-ili9341 -> Build / Upload / Monitor. The root config
sets custom_firmware_dir=xiaozhi-esp32; the firmware-folder config defaults
to its own directory. Both use the same builder and SDK. Root PlatformIO
cache stays under xiaozhi-esp32/.cache/platformio-workspace/. Change port/SDK
options in the platformio.ini belonging to the folder currently open.
