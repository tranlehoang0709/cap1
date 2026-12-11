# 31L.29.1 — Hello AIVA and physical BOOT button

Status: IMPLEMENTED, FULL_BUILD_PASS, USER_APPROVED_FLASH_AND_VERIFY_PASS, RECONNECTED. Official cap1 V9 source. Acoustic/button conversation acceptance remains pending user verification.

## Hardware verification

User clarified that P0 is RESET/EN; BOOT is the adjacent separate button. The first P0 observation did not change GPIO0; holding P0 removed the USB device. It was not assigned a GPIO function.

With the user holding the correct BOOT button, ESP32-S3 ROM reads confirmed GPIO0 output enable=false, input enable=true, IO_MUX=0xb00. GPIO_IN bit 0 was 0 while held and returned to 1 after the user released BOOT. Raw observation: gpio0-observation.json (763 samples, including transient release/repress). First unrelated P0 observation is retained separately in gpio0-first-observation.json.

Only ROM register reads were performed, followed by the approved hard reset into the existing firmware. No flash, erase, NVS reads/writes, credential or Wi-Fi changes. The old firmware reconnected with device_ref 4e07408562bedb8b, session_ref 6c8f8d7c412cd378, VOICE notification admission enabled/ready.

## Implementation and reuse

- config.h: BOOT_BUTTON_GPIO is now GPIO_NUM_0, active-low through the existing Button implementation. RESET/EN remains hardware-controlled and unassigned.
- AivaIotS3Board::InitializeButtons reuses OnClick -> Application::ToggleChatState. No press/release push-to-talk callbacks were added. Starting-state Wi-Fi configuration branch remains unchanged.
- Existing listening mode and LAN AFE VAD stop the turn after two seconds of silence following detected speech. No STT-based wake detector or intent router was introduced.
- LAN and Funnel build definitions now configure command `hello aiva`, display `Hello AIVA`. No standalone `hello` command is registered.
- CustomWakeWord::Initialize reuses the installed ESP-SR MultiNet5 English Q8 and bundled Flite G2P to convert the complete configured phrase to phoneme tokens. Removed the hello-only phoneme restriction; retained command validation and fail-closed registration. ELF contains the linked flite_g2p implementation.
- Existing application.cc heartbeat patch from 31L.28 is included: an open authenticated channel can send heartbeat outside Idle; reconnect bootstrap remains on the activation worker when Idle.
- Provider, model, STT/TTS, server workflows, endpoint, credentials and schema were not changed in this task.

## Build and checks

ESP-IDF 6.0.3, ESP32-S3, board aiva-iot-s3-st7789-lan, vi-VN, 16 MB flash. Canonical scripts/build.py configured the board; final idf.py build completed with exit 0 after the BOOT pin change.

Final log: build-boot-final.log. Firmware: xiaozhi-esp32/build/xiaozhi.bin, 3,433,056 bytes, app partition 0x3f0000, 0xa9da0 bytes (17%) free. SHA256 c77dcfc2a25f9f42f239bea8e1fec16f99b6b7229e00f8e1583fc8ee5c38f343.

Assets: build/generated_assets.bin, 3,550,740 bytes. SHA256 f20e69ea026c3fc2acfacf2c0329f40c7ec39ad54ab9d7e2e2a135d739c6729b. This image must accompany the application when a later flash is approved; the old assets still contain the old command.

Two targeted host source/config checks PASS: board variant wake configuration and BOOT GPIO configuration. Generated binary asset contract check PASS: English, duration 3000 ms, threshold 0.2, exactly one complete hello aiva command (asset-validation.json). These are not acoustic or physical voice E2E acceptance.

Build environment issues resolved without vendor changes: disabled compiler cache for this build after stalled cache processes; three pre-existing generated LVGL objects had zero-filled invalid ELF headers. They were backed up under corrupt-build-objects, removed individually, and rebuilt. No dependency versions or SDK source were changed.

## Acceptance still pending after separately approved flash

1. Hello AIVA starts the existing listening flow; Hello alone does not. Measure false activations and missed detections with the actual speaker/environment; registration alone does not guarantee acoustic rejection.
2. Single BOOT click starts listening without holding, then VAD ends the turn and the existing Server replies.
3. Both activation methods preserve repeated turns, heartbeat and reconnect.
4. RESET/EN and deliberate BOOT-at-reset bootloader entry, Wi-Fi configuration and persistent credentials remain operational.

The subsequent explicitly approved flash is documented below. No hardware activation PASS is claimed from build/registration alone. No commit/push, ngrok or business tests were run.

## Approved flash and reconnect — 11 December 2026, 16:44 UTC+7

User explicitly approved backing up current firmware, flashing only application/assets and rebooting, preserving Wi-Fi/credentials/endpoint/NVS.

Backup directory (outside Git): C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l29-20261211-164103. Bootloader, partition table, OTA selection metadata, both complete application slots and the complete assets partition were backed up with SHA256 hashes before writing. Actual on-device partition table matched the built partition table exactly. Valid OTA sequence=1, state=2 selects ota_0; the other selection entry is erased/invalid.

Only ota_0 at 0x20000 and assets at 0x800000 were programmed. No erase-all, bootloader, partition table, NVS, PHY or OTA-selection programming. Normal erase/program operations were confined to sectors covering the two authorized images. Both images passed post-write digest verification. The entire protected range 0x0–0x1ffff was read before/after and compared byte-for-byte, including NVS: unchanged. These protected bytes were not persisted or printed; only their SHA256 was recorded. See flash-result.json and flash.log.

Firmware automatically booted and connected to the existing server: OTA HTTP 200; robot session 6296c59d383dad93 at 16:44:02 UTC+7; device_ref 4e07408562bedb8b; VOICE notification admission enabled/ready. Endpoint and provisioned device identity were reused without changes.

Actual boot UART confirms mn5q8_en, English, 16000 Hz, 512-sample chunks, threshold 0.20, 3000 ms duration; command_id=1 phrase=hello aiva, phonemes=hcLb Vc, registration ESP_OK, supported=yes; command count=1. The emitted phoneme string is recorded as evidence, not a claim of verified pronunciation or acoustic accuracy. See boot-summary.json. Raw UART log is private in the backup directory. Firmware remains flashed; it was not reverted.

## Source locations

- main/audio/wake_words/custom_wake_word.cc: CustomWakeWord::Initialize (phoneme conversion/registration).
- main/boards/custom/aiva-iot-s3-st7789/config.json: LAN/Funnel custom wake commands.
- main/boards/custom/aiva-iot-s3-st7789/config.h: GPIO0 assignment.
- main/boards/custom/aiva-iot-s3-st7789/aiva_iot_s3_board.cc: InitializeButtons (existing callback retained, explanatory comment).
- main/boards/custom/aiva-iot-s3-st7789/README.md: measured hardware and wake documentation.
- scripts/tests/test_build.py and scripts/tests/test_secure_wifi_provisioning.py: updated requirements for the verified configuration.

Snapshots and focused source diff are in before/ and source.diff; artifact hashes are in build-artifacts.json. Existing unrelated V9 changes were preserved.
