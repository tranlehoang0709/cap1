# Tester design: BOOT hold 5s -> Wi-Fi config (esp32-s3-n16r8) - 2026-12-04
Read-only analysis. No build, flash, source edit or Git performed. Nothing below is a PASS result; "static finding" = observed in source.

## 1. Test cases
### (a) Static/host, runnable now
| ID | Criterion | PASS if | Status |
|---|---|---|---|
| BOOT-S01 | Diff scope | git diff touches only esp32_s3_n16r8_tft_board.cc (+optional board-local test/header); no common/application/audio change | not yet run (no Coder diff) |
| BOOT-S02 | Single owner of GPIO0 | Only one Button on GPIO_NUM_0 in this board build | static: PASS-candidate (see sec 2) |
| BOOT-S03 | Short click preserved | OnClick still calls ToggleChatState with no extra state check | to verify on diff |
| BOOT-S04 | Long-press handler | Registered via OnLongPress (not PressDown timer); guarded: only when state==Idle (app.GetDeviceState), calls EnterWifiConfigMode via Board (WifiBoard) | to verify on diff |
| BOOT-S05 | No recording on hold | No PressDown/PressUp handler calling StartListening/ToggleChatState; long_press_time=5000 passed to Button ctor | to verify on diff |
| PROV-S01 | Provisioning untouched | wifi_board.cc, aiva-components/esp-wifi-connect, ssid prefix "Xiaozhi", ap_password, StartNetwork config unchanged (git diff empty for them) | to verify |
| NVS-S01 | No erase added | diff has no Settings::EraseAll/EraseKey/nvs_flash_erase/nvs_erase_* ; "websocket", "device" namespaces not touched | to verify |
| REG-S01 | Pinout/audio/TFT/sdkconfig | config.h, sdkconfig.defaults*, usb_provision.h unchanged; CONFIG_I2S_ISR_IRAM_SAFE=y and drain-proof flag still set | to verify |
| TLS-S01 | No security downgrade | grep diff/config for CONFIG_*SKIP_COMMON_NAME/CERT verify/ESP_TLS_INSECURE/watchdog off: none added | to verify |
| REG-S02 | Host tests | python -m unittest discover -s scripts/tests -v passes | not run |

### (b) Needs ESP-IDF 6.0.2 build
| ID | PASS if |
|---|---|
| BOOT-B01 | scripts/build.py for the n16r8 variant exits 0, exactly one DECLARE_BOARD, no new warnings in changed file |
| REG-B01 | Built sdkconfig still has CONFIG_I2S_ISR_IRAM_SAFE=y; image fits partition |
| NVS-B01 | partition table / nvs partition label unchanged vs device-partition-table.bin |

### (c) Needs hardware/flash - NOT RUNNABLE (flash #4 not used) -> BLOCKED
| ID | PASS if |
|---|---|
| BOOT-H01 | Idle, short press (<1s): log "BOOT: toggle chat", state idle->connecting (existing behavior) |
| BOOT-H02 | Idle, hold 5s: enters WifiConfiguring, TFT shows Xiaozhi-XXXX SSID/192.168.4.1; no connecting state, no mic/listening, no OPEN audio channel in USB log |
| BOOT-H03 | Hold 3-4.9s then release: either toggle chat once or nothing (define with Manager: with long_press_time=5000 the click fires on release <5s, i.e. a 4s hold acts as a click - confirm acceptable); never config mode |
| BOOT-H04 | Hold in Connecting/Listening/Speaking/WifiConfiguring: no config re-entry, no crash |
| BOOT-H05 | Release after 5s hold fires no extra toggle (no click after LONG_PRESS_START) |
| PROV-H01 | Phone sees Xiaozhi-*, portal at 192.168.4.1 loads, scan lists SSIDs, password save works |
| PROV-H02 | After save, device reboots/reconnects with new SSID, gets IP, SNTP/UTC valid |
| NVS-H01 | Before/after provisioning, NVS keys websocket/url,token,version and device/uid,credential read back identical (via existing USB status without printing secrets: compare hashes) |
| REG-H01 | Mic RMS nonzero, speaker output, TFT UI, no panic/WDT over 5 min |
| TLS-H01 | WSS result recorded separately (see sec 3); not a criterion of this feature |

## 2. Static conflict analysis (findings)
- Only one handler on GPIO0 in this board: esp32_s3_n16r8_tft_board.cc:31 `Button boot_button_{GPIO_NUM_0}` and :154 OnClick. Grep of boards/custom/esp32-s3-n16r8 shows no other Button; usb_provision.h only uses Settings (device/uid,credential; websocket/url,token,version), no GPIO. README says "no BOOT button assumed" (doc now stale; Coder should update).
- Application, audio, wake word: no registration for GPIO0/boot in main/application.cc or main/audio (grep). Only board-level Button.
- Button class (boards/common/button.cc): ctor Button(gpio, active_high, long_press_time, short_press_time, power_save); OnLongPress wires to BUTTON_LONG_PRESS_START. No PressDown handler exists for this board, so nothing starts listening at press-down. Hold-induced recording risk comes only from SINGLE_CLICK on release. Per Manager's note of iot_button 4.2.3 (not re-verified by me): click emitted on release only if held < long_press_ticks; after LONG_PRESS_START no click. Hence 5s hold with long_press_time=5000 yields config mode only, no recording. Risk: holds of 1-4.9s still produce a click (toggle chat) on release, because long_press_time 0 -> library default; with 5000 window click covers up to 5s. Verify on hardware BOOT-H03/H05.
- State effects of a click in Idle (application.cc:1120): protocol not open -> SetDeviceState(Connecting) -> ContinueOpenAudioChannel; with channel open -> SetListeningMode (Listening). In Listening a click closes the channel. In WifiConfiguring a click switches to AudioTesting (:1105) - mic loopback test, existing xiaozhi behavior; note it as side effect if user clicks in config mode.
- EnterWifiConfigMode (wifi_board.cc:206): accepts Speaking/Notifying/Listening/Idle: calls ResetProtocol, waits 1s, StopStation, StartWifiConfigMode; Starting state handled directly; other states (Connecting, Activating, WifiConfiguring...) log error and return. Recommended guard: long-press handler acts only when Idle (matches requirement).
- Credential erase: no NVS erase in this path. The only erase hits: ssid_manager.cc:84-85 nvs_erase_key for unused slots of the Wi-Fi ssid/password keys in the wifi namespace (normal list rewrite; touches only wifi ssidN/passwordN), Settings::EraseKey("download_url") in application.cc:543 (OTA), nvs_flash_erase in rndis_board.cc, system_reset.cc, sensecap_watcher.cc (other boards / factory reset path; system_reset not invoked by config mode - confirm with call-site grep if Coder touches it). websocket/url, websocket/token, device/uid/credential are not erased by EnterWifiConfigMode. Wi-Fi namespace is separate from websocket and device namespaces.
- Residual risk: StartNetwork re-run after config; ctor sets websocket/url only if empty - fine. Pressing BOOT at reset (GPIO0 low at boot) enters ROM download mode: holding BOOT during power-up is unrelated to this feature; document.

## 3. TLS evidence summary (NET_CONN_RESET -0x0050) - separate from provisioning
Evidence read: reports/esp32-wss-20261204/{postflash3-tester-report.txt, remaining-tls-hiss-tester.txt, tls-change-cipher-spec-analysis.txt, pc-tls12-x25519-ipv4-current.txt}, esp32-wss-20261203/tester-report.txt, esp32-runtime-routing-20261203.txt, logs/esp32-gateway.err.log (the other esp32-*.log were not opened except via count: only gateway.err had matches).
- Failure point: TLS1.2 client; ClientHello 194B sent, ServerHello/Certificate/ServerHelloDone parsed, ClientKeyExchange 42B (consistent with X25519, inference) sent, keys derived, then send of 6-byte ChangeCipherSpec returns -80 (-0x0050 NET_CONN_RESET; errno EPIPE or ECONNRESET undistinguished) -> esp-tls 0x801a, WS code 32794, connecting->idle. So peer/path closed after ClientKeyExchange, before client Finished. Reproduced by USB record trigger and by physical BOOT click (83.74s idle->connecting, 88.00s fail, ~4.3s to fail).
- PC to same ngrok domain: TLSv1.2, X25519, cert *.ngrok-free.dev, verified peername - handshake works from PC (IPv4 file). Not equivalent to ESP offer (cipher/extension lists unknown).
- Gateway/ngrok server side: gateway.err.log shows only local auth tests (403 at 14:07, 2026-12-03); ngrok terminates TLS so the local gateway would never see this failure; ngrok-side inspector/log not collected. Routing: traffic policy admits websocket GET /ws/dev-robot only (rejects others with 404) - applies after TLS, so cannot explain a pre-Finished reset.
- Clock/NTP: UTC valid before failure (RTC retained over software reboot; cold-boot SNTP untested), so a cert-date failure is not indicated (and cert parsing happened). Certificate verification result not logged; "parsed" is not "verified".
- Wi-Fi nhà vs hotspot: hotspot comparison BLOCKED (AC-TLS04), no data. SNI/ALPN/MTU/cert bundle/heap: not logged. Heap note: stable SRAM 123763 B free in hiss window; no heap exhaustion evidence at failure time. MTU/fragmentation: no data (ClientHello 194B small).
- Packet capture: BLOCKED (no ESP-visible capture point, PktMon access denied).
Do not equate with provisioning: SoftAP/captive portal run before STA connect; WSS failure occurs post-IP and post-UTC.

### Ranked hypotheses (no-flash experiments)
1. Middlebox/ISP/router/Wi-Fi AP resets the flow after ClientKeyExchange (DPI, NAT/TCP timeout, MTU black hole on larger records) - discriminate: run same device from phone hotspot (needs user choice, no flash) and compare; capture on router/AP or on a PC-hosted Wi-Fi hotspot (ICS) as inline gateway with Wireshark/pktmon admin to see FIN/RST direction and timing.
2. ngrok edge rejects ESP's specific ClientHello/key-exchange behaviour (cipher/group/ext, e.g. missing extended_master_secret/signature_algorithms variance) - discriminate: replay ESP-like handshake from PC with openssl s_client forcing -tls1_2 -groups X25519 -cipher list from compiled mbedTLS config, -servername, and compare ngrok edge response; also test an alternate hostname/region or a non-ngrok TLS endpoint with same ESP (local gateway behind a different tunnel/own cert) to separate ngrok from the device stack.
3. Device mbedTLS/port issue (e.g. send after peer alert unread; write on closed socket after peer alert) - discriminate: obtain unread alert via PC-proxy capture; read-only: inspect compiled sdkconfig for cipher/ext (TLS1.2-only, ECDHE-RSA selected); only after steps 1-2 consider diagnostics firmware (needs flash, excluded).
4. Clock/cert verification path - low: UTC valid; verify with PC openssl "verify return code" using ESP's cert bundle roots.
5. Heap/MTU - low: heap stable; MTU test by PC with reduced MSS (ping -f -l / netsh interface ipv4 show subinterfaces) to check path MTU to ngrok.
Evidence gap: -0x0050 means the peer/path closed, not which side; TLS-H01 remains BLOCKED.

## 4. Not run / limits
Everything in (b) and (c) not run; no Coder diff yet; iot_button behavior taken from Manager's note; esp32-*.log other than gateway.err had no keyword matches and were not read line by line.
