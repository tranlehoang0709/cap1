# Flash5 BOOT analysis (read-only)
Log: reports/esp32-wss-20261205/flash5-boot-serial.log, BOOT at line 355 (01:19:38, t=386457ms).

## Timeline (mbedtls INFO timestamps, ms)
- 387167 TLS_FAST_HANDSHAKE on (only ECDHE-RSA-AES128-GCM-SHA256 offered): YES
- 387337 ClientHello written (164 B)
- 387467 ServerHello read (67 B); negotiated suite NOT logged (ciphersuite=n/a at fail; only FAST on-line confirms offer). Signature alg in SKE: rsa_pkcs1_sha512
- 387607 -> 387807 Certificate (4085 B record) parse+verify = ~200 ms (parse certificate 387547..387807; ~260 ms incl. read). Cert count not logged. verify_flags=0x0 at fail print
- 387857 -> 387957 SKE parse+verify ~100 ms
- 388097-388127 ServerHelloDone parsed (CertificateRequest also received)
- 388187 -> 388507 write CKE (ECDHE keygen + shared secret) ~320 ms; CKE sent 42 B OK at 388527
- 388577-388607 derive keys, ~30 ms
- 388667 CCS write: f_send() returned -80 (-0x0050) -> handshake fail
- 388585 TLSDIAG: handshake FAILED, 1602 ms since ClientHello write (mbedtls ClientHello->fail = 1330 ms); conn_new total 1594 ms
- errno=104 (ECONNRESET), SO_ERROR=0, esp_err=0x801a, mbedtls -0x50; "TLSDIAG-T d=" lines are not present in this log, deltas derived from mbedtls timestamps
- ws Connect FAILED after 1687 ms, WS code=32794 (0x801a); no HTTP upgrade status (never reached)
- State connecting -> idle; Alert [cancel] "Loi: Khong the ket noi den dich vu, vui long thu lai sau" (388857)
- Wi-Fi: no disconnect events in window; rssi -39/-41; ps=0 (PERFORMANCE). Heap: int_free ~122-123 KB, int_largest 94208, SRAM min 112335
- No peek/FIN/alert info logged; socket closed in esp-tls on failure path from main task

## #4 vs #5
| Stage | #4 | #5 |
|---|---|---|
| Certificate parse | ~1.88 s | ~0.20-0.26 s |
| SKE | ~0.37 s | ~0.10 s |
| CKE | ~1.03 s | ~0.32 s |
| Total ClientHello..fail | ~3.49 s | ~1.33 s (mbedtls) / 1.60 s (TLSDIAG) |
| Client silence after ServerHelloDone to CCS write | ~1.4 s (SKE-> CKE end, #4 figure) | ~0.54 s (388127 -> 388667) |
| Result | -0x0050 at CCS | -0x0050 at CCS |

Silence after ServerHelloDone is ~0.54 s, below the ~1.0 s edge threshold measured on PC, yet reset still occurs. Total time from ClientHello to reset 1.33 s. (Note: #4 silence figure is derived from the numbers given in the task, not re-read.)

## Classification: (B) still reset before CCS (-0x0050), errno 104, same position as #4. Not cert verify fail, not cipher rejection (ServerHello was parsed, flow continued to CKE), not DNS, not HTTP/auth.

## Server side (read only)
- /health on 8081: {"status":"ok","runtime":"cloud"}
- ngrok 4040 /api/requests/http: newest entries are 00:25:53 (GET /ws/dev-robot 403, from earlier PC probes); NO request at ~01:19:40. dev_gateway logs end 00:25 (err.log) / out.log modified 01:20 but contains no dev-robot line for the ESP. => ESP connection never reached HTTP layer: failure is TLS before Upgrade, not auth after Upgrade. (Caveat: Gateway/ngrok clock vs serial wall clock assumed same host time zone.)

## Audio facts
- 388857 Alert cancel; 389467 "AudioCodec: Set output enable to true"; 405467 "Set output enable to false" (~16 s on). No TTS/stream logs, no I2S error/underrun lines, no volume line in window. Mic AudioSignal logging continues (rms 480-1040, peak up to 11831 in the window, i.e. after boot press mic still sampled; no "listening" state logged: state returns to idle). Alert sound is local (cancel alert), no emoji "cancel" found. Cause of hoarse sound: no evidence either way.

## Conclusion / next step
Failing step: TCP-level reset (ECONNRESET) when client writes CCS, after CKE sent, ~0.54 s after ServerHelloDone; speed-up did cut handshake from 3.49 s to 1.33 s but did not fix. Next (no action taken): log peek/recv before CCS to find when FIN/RST arrives; compare to PC handshake with same ciphersuite/client behaviour; check ngrok edge side for the ESP's source (e.g. client cert request / CertificateRequest ignored - ngrok edge sends CertificateRequest, consider whether edge expects reply timing), and test with the Gateway reachable through ngrok non-TLS-terminated alternative. Audio: add log around alert playback before drawing conclusions.
