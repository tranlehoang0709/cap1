# 31L.31 — Official system device/Website acceptance

Acceptance opened 11 December 2026, approximately 19:18 UTC+7. Source: E:/learn/AI_Project/cap1, branch tichhopv9, HEAD 32e0f084 plus the existing uncommitted fixes. No application source/config changes made in this preflight. Started stopped services using existing run.bat; no auxiliary server, test DB, mock, simulator or business write.

## Readiness evidence

|Component|Official endpoint|Evidence|
|---|---|---|
|MySQL|3306, aiva_iot|Read-only SELECT: 37 BASE TABLEs; audit cursor 972|
|Backend|3000/health|HTTP 200, status ok; PID 19740, cap1 source|
|Frontend|3100/login|HTTP 200 HTML; PID 12784, cap1 source|
|AI Cloud|8000/health|HTTPS 200, runtime cloud; PID 13092, cap1 source|
|Gemma llama.cpp|8001|PID 16996, official llama-b12283 CUDA executable; AI Local reports model READY|
|AI Local|8002/ready|HTTP 200 READY, Gemma/STT/TTS/chat_auth/voice READY; PID 19652, cap1 source|
|Gateway|8081|PID 12908, cap1 source; actual device OTA HTTP 200 and successful authenticated handshake|
|Xiaozhi|Existing endpoint/credential|session_ref 230cbed532895717 at 19:16:24 UTC+7; device_ref 4e07408562bedb8b, notify/VOICE admission enabled/ready|

Cloud local health probe accepted the existing local self-signed TLS certificate for that read-only request only; no TLS/runtime configuration was changed. No test inference was sent. No process was found using the old worktree; Gemma is a standalone installed runtime outside cap1, not worktree application code. Isolated ports 43000/48002/48081/43316 remain stopped.

Firmware deployment baseline: application 31L.30.1 was flashed and verified at ota_0 0x20000; SHA256 acce8910043f65a47035c68427a1b094b493ca365f76e53a4657ea2d3399b3d1. Existing Hello AIVA assets retained. See ../31l30-playback/deployment-result.json. No reset or firmware operation was performed for this preflight.

## Capture and evidence

- UART observer restarted because the previous metadata PID no longer existed. Actual current PID is 2892; status CAPTURING_NO_RESET; started 19:16:39 UTC+7, four-hour bounded observer, approximately through 23:16:39. It sends no commands/reset and retries a genuine USB disappearance. Rotating private UART log: C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l30-20261211-190353/uart-live.log. Capture state: ../31l30-playback/uart-capture-state.json.
- Device-scoped business JSONL and original STT WAVs: C:/Users/troc/AppData/Local/AIVA-IoT/native-dev/business-capture/official-live/. Existing scope device_ref 4e07408562bedb8b; transcript, native calls/arguments/validation/pending, available Gemma diagnostics, pre-TTS, playback ACK/wait are retained. Existing JSONL rotation settings remain 50 MB/file, five backups. No stop-capture flag.
- Server/Gateway structured evidence and timing: AI_SERVER/logs/ai_server.log and rotations. Service consoles remain the original run.bat CMD windows.
- MySQL verification uses existing audit_logs, domain receipts and read-only SQL readback after user actions; no global SQL general-log/binlog configuration changes. mysql-preflight.json records initial DB/table count/audit cursor.
- Capture coverage is the existing instrumentation: Gemma request/generation diagnostics are not a guaranteed byte-for-byte raw wire dump; Backend console/structured trace may not include every HTTP body, and there is no capture of every executed SQL statement. Missing payload/raw response evidence must be explicitly marked absent rather than inferred. No source/config changes were made to manufacture this coverage.

## Acceptance discipline

No functional PASS/FAIL summary is closed during this session. User performs all Website/device operations, including real consent/confirmation. Do not generate business writes or confirmation on their behalf. Do not auto-fix code, restart services or reset the device during acceptance. Observe transcript, routing/tool arguments, workflow/pending/revision, Backend execution, receipt/SQL readback, pre-TTS, physical ACK, queue timing, WebSocket close/reconnect and UART reset/panic evidence. Distinguish proposals from committed mutation and playback ACK from user consent.

Wait for the user to report the end before producing the final PASS/FAIL/BLOCKED matrix. Report any interrupted capture/readiness truthfully; do not reset a device to improve acceptance results. No commit/push.

Website: http://localhost:3100/login

## Live connection recheck — 19:20:51 UTC+7

User reported that Xiaozhi still appeared disconnected. Read-only inspection found established localhost proxy sockets on Gateway 8081 and AI 8002, with no close after physical session 230cbed532895717. Fresh UART reports continuously increasing uptime (approximately 963 seconds), microphone/AFE processing and stable free SRAM around 121659; no reboot is evidenced in this interval. MultiNet counters still report detected=0, and Server has no new listen/voice request since handshake. These facts establish live transport/firmware activity, not successful physical activation.

The UART observer PID recorded earlier was no longer alive after the long preflight process-inspection command was interrupted; its metadata was stale. Observer was relaunched in a separate completed command, without reset or serial output. Verified actual PID 10036, capture start 19:20:40 UTC+7, fresh UART lines through 19:20:51; four-hour capture window now runs approximately to 23:20:40. Await one physical BOOT click and a harmless spoken query to distinguish activation from transport issues. Do not edit wake recognition or restart/reset during this acceptance without approval.

Realtime logs:

```powershell
Get-Content -LiteralPath 'E:/learn/AI_Project/cap1/AI_SERVER/logs/ai_server.log' -Tail 30 -Wait
Get-Content -LiteralPath 'C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l30-20261211-190353/uart-live.log' -Tail 30 -Wait
```
