# Integration validation â€” 2026-11-20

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
Evidence: `.cache/n16r8-validation/com4-flash.log` and `com4-boot.log`.
The original source-only results below describe the earlier stage.

Status: source integration added; physical acceptance NOT RUN.

## Workspace analysis

Firmware: `xiaozhi-esp32`. Existing board families are discovered recursively
under `main/boards/`; the project supports ESP32, S3, C3, C5, C6, P4 and S31
targets, filtered by SDK/target configuration. The local custom boards were
SD1 `custom/xiaozhi-s3-tft` and SD2 `custom/aiva-iot-s3-st7789` (stable,
LAN, dev-voice and funnel variants). SD1 uses a provisional ST7789 240x320;
SD2 uses ST7789 240x240 and NS4168. Neither identity was repurposed.

Board discovery/build chain: board `config.json` -> `scripts/build.py` ->
Kconfig board choice -> CMake `BOARD_DIR` -> board source and `DECLARE_BOARD`.
GPIOs are local to each board's `config.h`. Memory configuration comes from
project/target defaults plus variant overrides. Common modules remain in
`main/audio`, `main/display`, `main/boards/common`, `main/protocols`, and
`main/application.*` / `main/device_state_machine.*`.

Wi-Fi starts through `WifiBoard::StartNetwork()` and `WifiManager`;
optional BLE provisioning is guarded by `USE_ESP_BLUFI_WIFI_PROVISIONING`.
These paths were reused without editing them.

High-risk existing files deliberately left unchanged: all old board sources,
GPIO headers and variants; SDK defaults; root CMake; component manifest;
build script; application, state machine, audio codec/service, networking,
protocols, and shared display code. Only the required additive registration
in `main/Kconfig.projbuild` (3 lines) and `main/CMakeLists.txt` (5 lines) touches
tracked pre-existing files. No target default, public API or event is changed.
Initial Git worktree was clean. No commit, push, reset, or flash was performed.

## Added files

Under `main/boards/custom/esp32-s3-n16r8-tft-inmp441-max98357a/`:

- `config.h`: supplied GPIOs, 16-kHz audio, 240x320 display and 2-MHz SPI.
- `config.json`: unique reported type/name, ESP32-S3 target, explicit selection.
- `esp32_s3_n16r8_tft_board.cc`: board initialization and one factory; reuses
  ILI9341, common LVGL display/backlight, simplex audio and Wi-Fi implementations.
- `README.md`: wiring, build commands, compatibility limits and physical checks.
- `VALIDATION.md`: this report.

Also added `scripts/tests/test_n16r8_board.py` for discovery, configuration
switching, GPIO conflicts, and effective memory defaults.

## Results

| Check | Result | Evidence / limit |
| --- | --- | --- |
| New board build, ESP-IDF 6.0.2 | PASS | Configure, compile, link and merge-bin completed, firmware 2.4.2 |
| SD1 build | PASS | `custom/xiaozhi-s3-tft --name xiaozhi-s3-tft`, exit 0, merge-bin completed |
| SD2 stable build | PASS | `custom/aiva-iot-s3-st7789 --name aiva-iot-s3-st7789`, exit 0, merge-bin completed |
| Other existing variants | NOT RUN | SD2 LAN/dev-voice/funnel and unrelated board families were not built |
| New board host tests | PASS | 3 tests, including switching to/from both old board selections |
| Existing build-script tests | PASS | 68 tests after adding registration |
| Complete host test suite | FAILED (environment) | 94 tests: 92 pass, 2 compiler/linker errors |
| C++ formatting | PASS | `clang-format --dry-run -Werror` on both new C++/header files |
| Diff whitespace | PASS | `git diff --check` |
| Old source/GPIO preservation | PASS (source) | No diff in old board files or shared runtime/defaults |
| Real hardware, all boards | NOT RUN | No flash, capture/playback or physical regression claim |

Commands were run from the firmware directory with the installed
`F:\ngonnguvisual\v6.0.2\esp-idf` SDK; no SDK/dependency requirement was upgraded.

```powershell
python scripts/build.py custom/esp32-s3-n16r8-tft-inmp441-max98357a --name esp32-s3-n16r8-tft-inmp441-max98357a
python scripts/build.py custom/xiaozhi-s3-tft --name xiaozhi-s3-tft
python scripts/build.py custom/aiva-iot-s3-st7789 --name aiva-iot-s3-st7789
python -m unittest discover -s scripts/tests -v
python -m unittest discover -s scripts/tests -p test_n16r8_board.py -v
python -m unittest discover -s scripts/tests -p test_build.py -q
git diff --check
```

The two existing C++ tests `test_i2s_tx_drain_fence` and
`test_voice_playback_guard` require a host `clang++`. It was absent from PATH;
the installed ESP clang produced unresolved unwind symbols when used for these
host executables. A process-local Windows-target attempt could not find a
complete host Visual Studio/Windows SDK environment. No test or production
logic was weakened to bypass this. A working host C++ toolchain is required
to rerun the full suite to PASS.

New-board generated `sdkconfig` confirmed exactly one board selection,
`CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y`, `partitions/v2/16m.csv`,
`CONFIG_SPIRAM_MODE_OCT=y`, `CONFIG_SPIRAM_TYPE_AUTO=y`, and 80-MHz PSRAM.
Compile database selected only the new custom board's source. This validates
configuration selection, not actual fitted Flash/PSRAM capacity.

Local build logs and the new merged image are retained under the Git-ignored
`.cache/n16r8-validation/`. Build scripts generate local `sdkconfig`, `build/`,
resolved components and a lockfile; they do not change tracked SDK defaults or
dependency declarations. Re-run the desired old variant's build command when
switching back; preserve its exact `--name` for LAN/dev/funnel use.
The last generated local build is SD2 stable. The separately saved new-board
image is `.cache/n16r8-validation/new-merged-binary.bin` (10,052,873 bytes).

## Remaining acceptance and risks

The full hardware checklist is in `README.md`. In particular, the physical LCD
IC and exact standalone initialization array are unverified; screen inversion,
RGB order and LVGL performance at 2 MHz need testing. GPIO45 remains a strapping
pin. Shared mic PCM shift/gain and 32-bit speaker wire slots need comparison
against the standalone audio test. No extra BLE service was implemented; GATT
read/write and BluFi interoperability remain unverified. Confirm 8-MB PSRAM at
boot and smoke-test the user's actual old variant, including AI/network/audio.

This change is **not yet eligible for full acceptance**: the complete host
suite and physical checks must pass. Source preservation and a successful
build do not prove that an old or new device runs identically on hardware.

## White-screen isolation and user confirmation

The exact supplied standalone diagnostic was built in the ignored cache and
flashed temporarily to the existing app slot at 0x20000. Serial confirmed all
five color phases; the user confirmed visible color cycling. The assistant
firmware was then rebuilt with a temporary new-board-only red-frame probe
before constructing SpiLcdDisplay: each row is transferred through the existing
ILI9341 panel driver and drained with tx_param(-1), followed by a 5-second pause.
Build and flash/hash verification PASSED. The user confirmed red followed by
the actual UI. The 17-second probe log showed driver, LVGL and Wi-Fi configuration
startup without observed brownout in that short capture. Exact root cause of
the prior white screen is not yet isolated. The red probe remains in this
development build; it is not a finalized production boot sequence.
Audio/AI/BLE acceptance remains pending. Old-board code is unchanged.
Evidence: tft-standalone-{build,flash,boot}.log and
tft-probe-{build,flash,boot}.log under .cache/n16r8-validation/.

## Provisioning text overlap follow-up

The user photo showed the shared notification label overlapping status/icons
on 240x320. Added board-local N16R8Display in provisioning_display.h, overriding
only provisioning presentation and its dismissal on status change. It creates
an opaque full-screen layer and 14-pixel text, with password split into two
16-character lines without changing its value. Existing boards and shared
Wi-Fi/display logic are unchanged. Build PASS; COM4 flash/hash verification PASS;
four board host tests PASS. Physical readability awaits
user confirmation. Logs: provisioning-layout-build.log and
provisioning-layout-flash.log in .cache/n16r8-validation/.

## PlatformIO workflow

Added platformio.ini and three scripts/platformio_* bridge files. The installed
PlatformIO IDE extension was confirmed through VS Code CLI. PlatformIO Core
6.2.0 with espressif32 6.13.0 ran the default new-board Build successfully
(exit 0, SUCCESS), delegating to installed ESP-IDF 6.0.2. Initial PlatformIO
package setup installed its platform-required toolchains; the firmware compiler
remains the SDK-exported toolchain. No framework/dependency manifest was changed.
A bridge host test PASS verifies Upload depends on Build, path/port arguments
are passed separately, and subprocess failure codes propagate. Physical Upload
through the new PlatformIO button was not run; the user requested self-upload.
Monitor is configured COM4/115200 with DTR/RTS inactive. PIO outputs are under
ignored .cache/platformio. SDK defaults and old board workflows are unchanged.
Evidence: .cache/n16r8-validation/platformio-build.log.

## Workspace-root PlatformIO environment

Added tichhopv1/platformio.ini at the user-requested workspace level. Restored
the missing firmware-folder platformio.ini and resolved the common builder
through custom_firmware_dir so both entry folders use the same firmware.
Build from tichhopv1 using PlatformIO Core returned SUCCESS / exit 0. Two
bridge tests PASS, covering both folder layouts and Upload dependency/failure
propagation. No device flash was run for this configuration-only follow-up.
Log: .cache/n16r8-validation/platformio-workspace-build.log in firmware.
The existing .vscode/platformio.ini was left untouched.

## Eight-letter AP password follow-up

The user requested only eight letters. The N16R8 board now overrides
StartNetwork to initialize the existing WifiManager with eight uniformly
sampled lowercase a-z letters before common network startup. The common
manager ignores repeated initialization, preserving this board-local config.
SSID prefix, locale, portal options and MAC-based hostname are retained.
No shared manager or old board code was changed for this request.
The provisioning overlay now displays the entire password on one line.
Build PASS; flash result is in .cache/n16r8-validation/password8-flash.log.
Wi-Fi router credentials and the local voice profile are not erased.

## Fixed AP password follow-up

The N16R8 provisioning AP password is now the fixed eight-letter string
`xiaozhis`. It remains the same after reboot. Only this board's profile changed;
the router password and existing Wi-Fi manager behavior for other boards remain
separate.

## N16R8 captive portal follow-up

The existing AP DNS points clients to 192.168.4.1 and existing phone probe URLs
redirect to the setup page. The N16R8 build now registers a final HTTP GET
wildcard redirect for other OS probe paths. Existing provisioning and API routes
take precedence. Build and app-only flash to COM4 PASS; phone popup behavior
still needs testing on the user's phone because the OS chooses whether to show it.

## Provisioning HTTP connection reset fix

The user's Windows PC joined Xiaozhi-B57D and received 192.168.4.2, but Chrome
reported ERR_CONNECTION_RESET at 192.168.4.1. UART instrumentation showed the
HTTP server accepted an AF_INET6 socket carrying an IPv4-mapped address; the
existing AP-only guard rejected every such socket because it required AF_INET.
For the N16R8 board the guard now also accepts IPv4-mapped IPv6 sockets only
when their embedded local IPv4 address is exactly 192.168.4.1. Native IPv4
and all other local addresses retain the existing AP-only restriction.

ESP-IDF build and app-only flash to COM4 PASS. After reconnecting Windows to
Xiaozhi-B57D, direct HTTP checks returned `200 OK` with the provisioning HTML
for `/`, and `302 Found` pointing to the setup page for `/gen_204`. This proves
the web page is reachable from that Windows client; phone popup behavior remains
OS-dependent.

## Provisioning JSON error fix

The web form reported `Unexpected token 'P', "Provisioni"... is not valid
JSON` after submit. The N16R8 `/session` endpoint had returned a token even
when the ten-minute window, measured from AP startup, had elapsed. `/submit`
then returned a plain-text 403 that the page attempted to parse as JSON.
For N16R8 the ten-minute window now begins when `/session` issues the token.
Build and app-only flash PASS. Live AP check from Windows: `/session` returned
a 32-character token and a harmless empty-SSID `/submit` returned HTTP 200
with JSON `success:false`, confirming token authorization and JSON handling.
No home Wi-Fi password was submitted during this check.

## Local voice bring-up after Wi-Fi provisioning

The user completed the captive portal. UART confirmed Quangminh association,
DHCP IP 192.168.1.152 and application idle. The local development profile skips
the shared OTA/assets check, so the first run initialized the audio engine
without speech models. The generated assets image, containing `srmodels.bin`,
was flashed to the existing assets partition at 0x800000. The N16R8 local board
now applies these local assets before AudioService initialization through its
GetAudioCodec hook; other board profiles retain their startup path.

After app-only rebuild and flash, UART confirmed the model loader succeeded,
MultiNet5 Q8 loaded, the `hello` phoneme command was accepted, and AFE reported
`detector=MultiNet`. Board-local I2S input conversion now uses shift 16 instead
of 12 based on observed raw mic levels. The new run reported zero PCM16 clips
and stayed up through a 45-second UART observation; the previous clipped run
reset with TG1WDT_SYS_RST within seconds. The AI server `/ready` returned true.
Wake detection by the user's voice, WebSocket admission from the ESP, and audible
response still require a physical conversation check. Windows has no explicit
inbound port 8002 firewall rule on the Public Ethernet profile.

## Slow response and invisible state follow-up

The live ESP sent a WebSocket connection from 192.168.1.152 to the local AI
server. UART also recorded a physical `hello` detection and transitions from
idle to connecting to listening. The N16R8 display now draws a board-local
blue status banner with ASCII labels for ready, connecting, listening and
replying; the shared UI remains in place. The local server's prior energy gate
was 250 PCM RMS while observed idle mic level was around 800, making ambient
noise hold the turn open until the 14-second limit. It now uses a 1500 RMS
threshold, 1.2-second silence closure and an 8-second upper bound. Local server
tests (4) and synthetic voice round trip PASS. Firmware build, app-only flash
and UART boot check PASS. The physical speaking/display timing after this change
still requires user observation; the server now logs capture duration and a
turn failure code without logging speech content.

## Physical empty transcript follow-up

The N16R8 server accepted a live WebSocket from 192.168.1.152. A physical
utterance then stopped after 1.33 seconds with peak RMS 1610 and only one
60-ms frame above the 1500 gate. Faster-Whisper returned an empty transcript,
so Ollama never received a question and no answer was played. The N16R8 local
server now retains a minimum 5-second capture window and a 7-second maximum,
then applies the same silence rule. The server restarted, `/ready` passed and
the four local runtime tests passed. A fresh physical utterance is needed to
judge transcription and speaker quality. The selected Ollama model remains
`llama3.2:latest` at the new PC's `127.0.0.1:11434/v1`; `gemma4:12b` is
installed but not selected.

## White TFT follow-up (2026-11-22)
The user reported white from boot, including no pre-LVGL red frame. Refreshing assets/UI alone did not fix it. The original standalone color diagnostic was temporarily flashed app-only; the user confirmed all colors worked. The N16R8 board now configures DC/RST/CS/backlight GPIO together with pulls disabled and known initial levels, matching that diagnostic, and reasserts CS after creating SPI panel IO. Firmware AI was restored app-only; build and hash verification passed. The user confirmed red followed by the interface. Local assets now refresh the display theme and status changes invalidate the screen. No ST7789 files were changed in this follow-up.

## BOOT chat fallback (2026-11-22)
The user reported no response/no state transition to hello. UART confirmed Wi-Fi and idle, with no wake event during the captured interval. Added board-local GPIO0 BOOT OnClick -> Application::ToggleChatState, using the existing application path. Build and app-only flash hash verification PASS. Physical button/conversation result pending. ST7789 files unchanged.

## Vietnamese language follow-up (2026-11-22)
User confirmed BOOT starts an audible answer and power cycling restores TFT, but reported Chinese speech. The N16R8 local profile previously inherited LANGUAGE_ZH_CN. Its config.local.json and generator now select LANGUAGE_VI_VN and disable Chinese. Generated language config confirmed vi-VN. Native Gemma requests explicitly request Vietnamese. Runtime tests: 5 passed. Firmware language build passed; flash log: vietnamese-flash.log. User confirmation of Vietnamese physical playback remains pending. The TFT hardware reset now occurs after SPI/DC initialization to match the standalone diagnostic. Old ST7789 board profiles are unchanged.

## Vietnamese board UI (2026-11-22)
Board-local provisioning instructions and overlay status labels now use Vietnamese with the current theme text font rather than the ASCII-only default font. Unknown statuses preserve the supplied application message. Build passed; app-only flash recorded in vi-ui-flash.log. Physical diacritic/layout confirmation pending. ST7789 board files untouched.

## Reset after Wi-Fi fix (2026-11-22)
UART showed the device had been uploaded as stable SKU without -local and AIVA_DEV_VOICE disabled. Wi-Fi succeeded, then common assets/OTA activation ran. LVGL panicked with InstrFetchProhibited; decoded frames include lv_font_get_glyph_width and lv_text_get_width. Board-local overlay labels now hold shared ownership of their font and rebind font styles in SetTheme under the display lock. PlatformIO default in both workspace/firmware ini files is now n16r8-local to prevent accidental stable uploads. PlatformIO local build PASS; app-only flash hash verified. A 50-second UART capture confirmed local SKU, DHCP 192.168.1.152, activation to idle and no repeat panic/reset. No ST7789 source/config changed.
