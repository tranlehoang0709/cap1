# Runtime + BOOT#1 analysis (read-only), 2026-12-05 ~00:05 local (UTC+7)

## Runtime
- 8081 /health -> {"status":"ok","runtime":"cloud"} (python PID 10840, AI_SERVER run_dev.py, started 23:43 local)
- 8001 /health -> {"status":"ok"} (llama-server PID 21736, gemma4-12b-q4_k_m.gguf, api-key-file enabled)
- ngrok 4040 PID 1936: https://thickness-outshine-gathering.ngrok-free.dev -> http://127.0.0.1:8081 (OK)
- WS handshake without token: 127.0.0.1:8081/ws/dev-robot -> 403; via ngrok https -> 403; Gateway log shows "connection rejected (403)" for both, ngrok /api/requests/http shows GET /ws/dev-robot 403. Path ngrok -> Gateway confirmed.
- "runtime":"cloud" is NOT a conflict: start_local_stack.ps1 sets AI_RUNTIME=cloud with comment "only selects the app branch that mounts /ws/dev-robot; no Cloud provider is used"; also ROBOT_AI_MODE=local, BACKEND_MODE=development-mock. (.env.local has AI_RUNTIME=local, but the script overrides in-process.) Label is misleading, not a bug to fix for function.
- Local chain config (.env.local): STT faster-whisper small int8 cpu vi; LLM http://127.0.0.1:8001/v1 (Gemma); TTS Piper vi_VN-vais1000-medium.
- Presence: faster-whisper-small snapshot present (model blob 461MB); Piper onnx 60.3MB + json present; gguf 6.9GB present and served by 8001. NOT verified at runtime: Gateway actually loading Whisper/Piper and calling 8001 (no ESP session since restart). llama.err.log shows one "Invalid API Key" 401 at 10:59 (earlier, unrelated to ESP).

## Serial capture
- PID 20500 alive (python -I cap.py, parent 7768, started 12/4 17:15:48). Log flash4-boot-serial.log growing (1,835,047 -> 1,847,196 B within minutes, last line 00:04). COM4 holding inferred from growth (per-process handle not queryable). No restart needed, no new capture started.

## BOOT timeline (log has 2 BOOT clicks, identical failure)
BOOT#1 17:19:40 local (fw ms), serial log lines 284-607:
- 231268 "BOOT: toggle chat", idle->connecting; 231908 CreateWebSocket; 231938 ws Connect begin (host thickness-outshine-gathering.ngrok-free.dev:443, cert bundle, hostname verify), rssi -39, int_free 123.8K
- 232038 ClientHello written (194 B); 232178-232248 ServerHello parsed (TLS1.2); 232378-234238 Certificate parsed/verified (~1.9 s); ServerKeyExchange/HelloDone processed; client ClientKeyExchange written ~235268
- 235273 CERTIFICATE_VERIFY skipped, CHANGE_CIPHER_SPEC write -> f_send() = -0x0050 (ECONNRESET), handshake returned -0x0050, total 3485-3498 ms
- 235294 "handshake FAILED conn_state=3 TLSv1.2 ciphersuite=n/a verify_flags=0x0 (verified OK)"; fd=54 errno=104 SO_ERROR=0; esp_err 0x801a
- 235518 WebSocket Failed to connect; 235548 WS code=32794; connecting->idle; 235558 Alert [cancel] "Khong the ket noi den dich vu..."
- Wi-Fi stable: connected 14326 ms, IP 17551 ms, rssi -39..-42, no disconnect events around BOOT.
BOOT#2 23:11:49 (fw 21111248): same sequence, fail at 21114820 (+3559 ms), -0x0050, errno 104, same Alert.
(Also an unexpected POWERON reset at 17:19:59, 15 s after BOOT#1: cause not in log excerpt reviewed; chua du bang chung.)

Conclusion: TLS handshake did NOT complete in either attempt. Failure is TLS-layer (peer reset while client sends CKE/CCS, TCP RST from the ngrok edge side), BEFORE any HTTP Upgrade. No 401/404/101 status line was ever received, so it is NOT the HTTP-layer wrong-upstream symptom (wrong upstream at 8001 would give 401/404 after a successful TLS). Cause of the reset is not proven by logs (candidates: ngrok tunnel/edge state during the bad 8001 config / restart; slow ~3 s client crypto before CKE). Verified-OK certificate (verify_flags=0x0).
Timing: both BOOTs (17:19 and 23:11) are earlier than the ngrok/Gateway restart at 23:43; no BOOT has been tested since the fix.

## Speaker noise
- Only audio events around failure: "Alert [cancel]" at +10 ms, then "AudioCodec: Set output enable to true" ~610 ms later (BOOT#1 236168; BOOT#2 21115718), disabled 16 s later in BOOT#2. No I2S/codec error lines, no OGG/Opus decode errors, no TTS lines.
- No WS session existed, so TTS playback is impossible; the only playback path active is the local error alert. So the noise is consistent with local alert playback, but the log does not prove the sound content/hardware cause. "Chua du bang chung" for why it is distorted. No pinout/gain suggestion.

## Gateway/ngrok correlation
- Gateway logs (UTC) have no connection from ESP at 10:19 UTC or 16:11 UTC (ESP BOOTs); only my two tokenless 403 probes at 17:04:22 UTC. Older robot sessions on 12-03 only. ngrok /api/requests/http only holds the current-run request (my probe). The ESP never reached the Gateway.

## Readiness for BOOT#2
Pass: Gateway 8081 up; ngrok -> 8081; WS route reachable via ngrok (403 w/o token); llama 8001 up; Whisper/Piper/gguf files present; serial capture running; Wi-Fi/RSSI fine.
Not yet: no ESP session verified end-to-end; TLS reset root cause unproven (firmware-side vs ngrok state at that time) - the single decisive test is a new BOOT now; the Gateway/STT/Piper/Gemma pipeline not yet runtime-exercised by the robot path (first load of Whisper/Piper may add latency). Nothing needs changing before retry; if -0x0050 recurs with the corrected ngrok, the fault is client/TLS-side and needs deeper work. "runtime":"cloud" label need not be fixed.
No source, service, ngrok, NVS or Git changes made; no tokens printed.
