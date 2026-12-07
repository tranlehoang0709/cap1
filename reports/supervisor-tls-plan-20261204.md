# Supervisor TLS plan - 2026-12-04 (read-only)

## 1. PC observation point
- PC: Ethernet 192.168.1.91/24, IPv4 gateway 192.168.1.1 (IPv6 fe80::1); Wi-Fi adapter disconnected; SharedAccess stopped (tester AC-TLS03).
- ESP32: sta ip 192.168.1.76, gw 192.168.1.1 (reboot1-events.jsonl). arp -a now does not list .76 (device not active or not talked to).
- Conclusion: PC KHONG quan sat duoc traffic ESP32 -> ngrok (not gateway, not ICS, switched LAN + Wi-Fi AP). Empty PC capture is not evidence.
- Alternatives: router/AP port-mirror or router tcpdump; PC Mobile Hotspot (ICS) on Intel 7260 with ESP joining it (requires Wi-Fi creds on ESP = user decision, NVS write -> Owner); phone hotspot as network-path A/B (no capture, but isolates home router/ISP).

## 2. Log evidence (postflash3-record-trigger.jsonl)
- write client hello 205082 ms; ServerHello parsed 205262 (ext 23 bytes); parse certificate 205322->207262 (~1.94 s); SKE 207312->207712 (~0.4 s, ECDHE signature verify); cert request 207832; CKE 42 bytes sent; CCS send fails 208422 ms.
- ClientHello -> error ~3.34 s. Same pattern in configuration-attempt and hiss-observation (fail at -0x0050, same ctx).
- f_send -80 = EPIPE/ECONNRESET (not distinguished). No TLS alert read. No Wi-Fi disconnect near the failure (disconnects in logs are reboots only, reason 8).
- Heap before Connect: free_internal ~115 KB, stack HWM 3940 words -> no memory evidence.
- Missing: negotiated ciphersuite/group, ClientHello hex, errno, SO_ERROR, peer FIN/RST timing, pending alert, cert verify flags, Wi-Fi PS state, RSSI at failure.

## 3. Firmware config (xiaozhi-esp32/sdkconfig)
- TLS1.2 only (TLS1_3 off); X25519 + ECDH on; HW SHA/AES/MPI on; DYNAMIC_BUFFER=y; IN 16384 / OUT 4096; MAX_FRAGMENT_LENGTH=y; mbedTLS session tickets=y (esp-tls ticket off); TCP MSS 1440, SND/WND 5760.
- No esp_wifi_set_ps in this board -> IDF default WIFI_PS_MIN_MODEM active.
- Suspects: (a) DYNAMIC_BUFFER frees/reallocates out buffer around CKE->CCS; (b) peer closed after receiving CKE (bad key/MAC-unrelated alert sent and not read); (c) modem sleep delaying/losing segments; (d) ~3.3 s handshake vs edge timeout (unlikely, PC also takes time; ngrok timeout normally >10 s).

## 4. ngrok local API
- 127.0.0.1:4040/api/tunnels: single tunnel "command_line", https -> http://127.0.0.1:8001, conns count 0. HTTPS endpoint terminates TLS at ngrok edge; failed handshakes never reach agent, so local API cannot show them. Edge-side events need ngrok dashboard (account access = Owner).

## 5. Hypotheses
| H | Status | Evidence |
|---|---|---|
| ngrok rejects ClientHello | REJECTED | ServerHello, cert, SKE all received |
| Wi-Fi disconnect at failure | REJECTED (current logs) | no disconnect event near 208422 |
| Heap/stack exhaustion | OPEN-low | 115 KB free before Connect, no alloc error logged |
| Peer RST/alert after CKE (e.g. ECDHE key/signature mismatch, suite issue) | OPEN | no alert read, errno unknown |
| Wi-Fi power save / home path drops | OPEN | PS default MIN_MODEM; no A/B network test |
| DYNAMIC_BUFFER interaction | OPEN | config on; no proof |
| Handshake too slow -> edge timeout | OPEN-low | 3.3 s total |

## 6. Ordered experiments
No flash:
1. Phone hotspot A/B (if ESP already can join a second SSID without NVS write; else Owner decision).
2. PC: openssl s_client -tls1_2 -groups X25519 -cipher ECDHE-RSA-AES128-GCM-SHA256 (and ECDHE-ECDSA variants), -no_ticket, -maxfraglen 4096, with 3 s artificial delay before CKE impossible in openssl -> use python ssl only for suite/MFL/ticket acceptance check. Record which suite ngrok chooses for an mbedTLS-like offer.
3. Router capture / port mirror if router supports it.
Needs flash #4 (bundle with BOOT-hold, diagnostics only, no behavior change):
- Log negotiated suite (mbedtls_ssl_get_ciphersuite) + version before CKE; log errno and getsockopt(SO_ERROR) on f_send failure; try mbedtls_ssl_read once after failure to catch pending alert; esp_tls error_handle last_error/esp_tls_error_flags (currently discarded in EspSsl).
- Timestamp each handshake step (already partly via debug); RSSI + PS mode at Connect.
- esp_wifi_set_ps(WIFI_PS_NONE) during Connect (Kconfig-guarded, revertible) - this is a diagnostic+candidate fix; Owner/Manager must accept it is a behavior change.
- Optional: CONFIG_MBEDTLS_DYNAMIC_BUFFER=n test build only if heap allows (sdkconfig change -> Owner).
