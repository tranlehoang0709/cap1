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
Wi-Fi provisioning uses the existing hotspot flow; holding the BOOT button (GPIO0) for about 1.5 s while starting or idle enters Wi-Fi config mode (existing Xiaozhi portal); a short click still toggles chat, and holds of 1.5 s or longer do not toggle chat.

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
`main/Kconfig.projbuild` and `main/CMakeLists.txt`. No existing board file or
shared runtime source is edited.

See `VALIDATION.md` (ported from the originating project for reference) for
the previous session's results and remaining checks; it describes a different
repository's environment and is not evidence of a build in this repository.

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

Compilation does not replace any of these device checks. This machine has no
ESP-IDF installation, so no build was run here; see the Coder/Manager report
for this change for exact static checks performed instead.

## Readable Wi-Fi setup

`provisioning_display.h` reuses the ST7789 screens (idle dog, network name in the status bar,
Wi-Fi setup); the layout follows the 240x320 panel. The AP password is `12345678` and is shown on
the setup screen.

## Authenticated build (same features as the ST7789 `-lan` build)

Build entry `esp32-s3-n16r8-tft-inmp441-max98357a-v9`. Wiring, ILI9341 setup and audio codec are
this board's own. USB commands over the UART port: `proof <uid> <credential>`,
`ws wss://<host>/ws/robot` (also sets the OTA address), `wifi`, `status`, `record`, `stop`,
`tone` (speaker test), `reboot`.
