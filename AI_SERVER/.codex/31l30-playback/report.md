# 31L.30.1 — Playback recovery

Status: SOURCE_IMPLEMENTED, SERVER_DEPLOYED, TARGETED_18_PASS, REAL_PROVIDER_SOCKET_SMOKE_4_PASS, FULL_FIRMWARE_BUILD_PASS. Application subsequently flashed with explicit user approval; see deployment section below. Physical ESP32 acceptance and exact historical missing-ACK cause remain unverified.

## Proven failures and boundaries

The preceding audit records three missing complete ACKs, each timing out about 2.06 seconds after the last packet. No failed ACK was received for those incidents. UART was not captured at those times; watchdog, reboot, power failure and actual queue depth cannot be established retrospectively.

Two source defects are verified:

1. RobotAudioOutput assumed a paced final send left at most one frame of tail. ESP32 has a bounded decode queue, playback queue and in-flight tasks; successful writes to a socket do not prove these queues are empty. A fixed post-send grace therefore cannot represent remaining media. Completion additionally requires the existing I2S two-cycle drain fence and main-loop polling.
2. HandleToggleChatEvent and WakeWordInvoke closed the audio channel while Listening. BOOT/repeated activation can thus produce a normal WebSocket disconnect without reboot. No historical button trace establishes whether this branch caused the reported particular 1000 closes.

Do not claim an electrically proven historical root cause or permanent physical stability from these source findings alone.

## Shared mechanism reused

- Existing RobotAudioOutput, VoicePlaybackGuard, Protocol, AudioContext, Orchestrator recovery and decoder reset remain authoritative. No new playback engine/router/classifier.
- Negotiated optional aiva_playback_progress_v1 adds playback progress with audio_chunks and played_chunks, bound to the existing session/turn/playback identity. played_chunks counts successful I2S writes, not physical completion or business execution.
- After stop, the existing guard reports monotonic output-count advances. Duplicate progress does not extend waiting; invalid/regressive counters remain protocol errors. Completion still requires all expected frames, empty queues and the existing hardware drain fence. Progress is never completion evidence.
- Server wait budget is remaining frame count × negotiated 60 ms + existing 2 s drain/network grace, capped by the unchanged parent response deadline. Progress reduces the remaining media estimate. Missing progress/legacy firmware conservatively uses total media, within that same parent deadline; no Gemma timeout or token/context changes.
- Explicit failed ACK and complete-with-missing-frame-count cancel only the bound playback. Late/retired ACKs cannot prove or cancel a new turn. Existing owner/session/turn/generation and malformed-counter guards remain.
- Existing error recovery releases playback and sends cancelled on the same socket; no blind replay.
- BOOT during half-duplex Listening is idempotent. BOOT during Speaking aborts only the active LAN turn, resets queues and starts fresh listening on the existing channel. Real wake detection during Listening preserves existing capture; WakeWordInvoke does not disconnect it. Other transports retain existing behavior.
- Added firmware diagnostic received/played/queue-idle/output-drained state for the subsequent physical test. No changes to I2S drain proof itself, models, business workflows, STT/TTS, Wi-Fi, credentials, schema or conversation profile.

## Verification

Three new tests initially failed on the old Server implementation. Final targeted XML: targeted.xml (9 PASS), interrupt.xml (2 PASS), identity.xml (7 PASS), 18 total. Covers progress vs physical proof, invalid progress, parent deadline, failed ACK phases, wrong identity, malformed counts, missing frames, ACK timeout, late ACK, recovery and next turn on one authenticated TestClient socket. Actual Orchestrator cancellation releases its playback queue, returns ready without receipt, and processes a following turn. Provider dependencies in these tests are fixtures, not physical voice acceptance.

Real runtime smoke used official AI 8002, current device authentication, recorded greeting audio, actual STT/Gemma/TTS and a single real WebSocket. Client ACKs were simulated, not speaker evidence. No business confirmation or mutation request.

|Mode|Frames received|Terminal|Total latency|
|---|---:|---|---:|
|failed ACK midstream|3|cancelled|2288 ms|
|missing ACK|36|cancelled|9201 ms|
|delayed completion (> old grace), with queue-progress contract|38|complete|6367 ms|
|normal following turn|36|complete|4237 ms|

All four used one Server session, 3d094b34e09c453fa739ea87e5762a33; heartbeat accepted afterward. No automatic retry/new inference for recovery. These measurements are different generated replies, not a matched before/after latency benchmark. Added 2.1 s in delayed mode was an explicit simulated client queue delay.

Two C++ host tests could not execute: no native host clang++/C++ toolchain is installed. ESP clang targets embedded architectures, not a usable Windows host runtime; WSL is absent. The extended guard host test includes long-frame sequences and 120 consecutive guard cycles, but those assertions are NOT counted as executed PASS. Full ESP-IDF compilation/link does pass. No compiler was installed and no full regression was run.

## Runtime and firmware

Only AI Local 8002 restarted and loaded cap1 V9 source, PID 5724. Backend/Gemma/Gateway were reused. Physical device reconnected session_ref 5174c2c549d29c01; the separate synthetic-client smoke session_ref is 8587c3190bc103e9 and must not be confused with physical evidence.

Full firmware build: ESP-IDF 6.0.3, aiva-iot-s3-st7789-lan, Hello AIVA/BOOT GPIO0/heartbeat retained, app 0x3464f0 (3,433,712) bytes, 17% app partition free. Fixed artifact xiaozhi-31l30.bin, SHA256 acce8910043f65a47035c68427a1b094b493ca365f76e53a4657ea2d3399b3d1. Assets SHA256 f20e69ea026c3fc2acfacf2c0329f40c7ec39ad54ab9d7e2e2a135d739c6729b is unchanged from flashed 31L.29. Assets do not require reflashing. Application-only deployment was subsequently approved and completed; see below.

## Remaining acceptance

The application backup/partition/flash gate is now complete with protected regions preserved. Continuous UART and Server capture are running. Before claiming physical completion, check repeated BOOT/listening, long voice replies, BOOT interruption, matching failed ACK/missing frame/timeout recovery where safely reproducible, late ACK, repeated turns and heartbeat on one actual device socket. Do not deliberately corrupt authentication or reset the device to simulate a recoverable playback issue.

The three earlier text-only business safety XFAIL remain outside this playback change and were not rerun or removed. Permanent/24-hour stability is not yet an accepted result.

Snapshots: before/. Focused changes: source.diff and changes.json. Build log: build.log. Runtime evidence: live-socket.json/log. New tests: AI_SERVER/tests/test_playback_recovery_31l30.py; existing playback tests extended. No commit/push.


## Approved application-only deployment ? 11 December 2026, 19:05 UTC+7

- Explicit user approval received. Actual partition table matched the V9 build. Valid OTA selection resolves ota_0 at 0x20000, capacity 0x3f0000.
- Current complete application partition backed up outside Git: C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l30-20261211-190353/ota_0.bin. Backup SHA256 and partition metadata are recorded in deployment-backup.json and the private backup manifest.
- Only 3,433,712 application bytes programmed at 0x20000. App SHA256 acce8910043f65a47035c68427a1b094b493ca365f76e53a4657ea2d3399b3d1. Post-write verification passed. Assets were not programmed. No erase-all, partition/bootloader/NVS/OTA-selection writes.
- Before and after hashes of every byte outside the selected application partition matched: ranges 0x0?0x1ffff and 0x410000?0xffffff. This includes NVS, Wi-Fi/credential/endpoint storage, bootloader, partition table, OTA metadata, inactive application and all assets. These protected bytes were not saved or printed. See deployment-result.json and deployment.log.
- Existing server remained running: Backend health 200, AI Local READY on PID 5724, Gateway PID 18640. Device automatically reconnected at 19:05:02 UTC+7, session_ref 0fdc8fb3b92d935d, device_ref 4e07408562bedb8b, VOICE notification admission enabled/ready.
- UART confirms mn5q8_en, 16000 Hz, threshold 0.20 and one registered hello aiva command, ESP_OK supported=yes. This proves initialization, not actual acoustic recognition or a physical button press.
- UART observer is read-only, sends no commands or reset, retries an actual USB disconnect, rotates at 10 MB with three backups and runs for four hours (approximately until 23:04:47 UTC+7). Actual observer PID is in uart-capture-state.json (17852 at launch). A stop-uart file in this artifact directory ends only UART observation; it does not stop the device or Server.
- Private live UART: C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l30-20261211-190353/uart-live.log. Sensitive credential/password/authorization lines are omitted.
- Existing device-scoped business capture remains enabled: C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live/turn.jsonl, device_ref 4e07408562bedb8b, 50 MB per JSONL file, five backups, no stop-capture flag. Audio/transcript/pre-TTS/pending/native-call capture settings were retained. Server runtime log: AI_SERVER/logs/ai_server.log.
- No business code changes, no rerun of passed tests, no model/config/credential change, no commit/push during deployment.
- READY_FOR_DEVICE_TEST. Physical Hello AIVA, BOOT, repeated/long playback and interruption/timeout recovery acceptance is pending real user speech/button actions. No permanent/24-hour PASS is claimed.

Realtime logs in PowerShell:

```powershell
Get-Content -LiteralPath 'C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l30-20261211-190353/uart-live.log' -Tail 30 -Wait
Get-Content -LiteralPath 'E:/learn/AI_Project/cap1/AI_SERVER/logs/ai_server.log' -Tail 30 -Wait
```
