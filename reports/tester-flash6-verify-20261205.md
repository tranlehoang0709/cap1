# Tester verify build #6 (TLS wire diag) - 2026-12-05
No device access, no source edits, no git writes.

1 Artifact integrity: PASS. All 13 MANIFEST SHA256 match; build\xiaozhi.bin == artifact (1af59ac3...8b87), 2853664 B; magic E9; header project "xiaozhi", ver 2.4.2, 01:34:02 Dec 5 2026, IDF v6.0.2; 2853664 < ota_0 0x3F0000 (4128768); flasher_args app 0x20000. Current build sdkconfig == artifact sdkconfig.
2 sdkconfig: PASS. Diff vs #5 = only `+CONFIG_AIVA_N16R8_TLS_WIRE_DIAG=y`. Present: I2S_ISR_IRAM_SAFE=y, AIVA_I2S_TX_DRAIN_PROOF=y, ESP_TASK_WDT_EN=y, ESP_INT_WDT=y, BUNDLE_DEFAULT_FULL=y, CROSS_SIGNED_VERIFY=y, TLS_FAST_HANDSHAKE=y, MAX_FRAGMENT_LENGTH=y (same in #5), ESP_TLS_INSECURE not set, no SKIP_VERIFY.
3 Source: PASS.
- managed esp_ssl.cc = FF44A7CF...FBF826, diag.h = 076CD83D...C762. Apply/revert on a copy in scratchpad: APPLY OK, REVERT OK (D37FFE4B...E700, diag.h removed).
- Kconfig: default n, depends on board && AIVA_DEV_VOICE && TLS_DIAGNOSTIC. Only config.diag3.json enables it (grep of all board config*.json).
- main\CMakeLists.txt diff: +7 lines, inside `if(CONFIG_AIVA_N16R8_TLS_WIRE_DIAG)` (--wrap=mbedtls_net_send/recv only).
- esp_ssl.cc: 18 #if / 18 #endif. diff vs original: 226 insertions, 0 deletions, so cert bundle/hostname/crt_bundle_attach untouched. ciphersuites_list line identical to #5 patch (ECDHE-RSA-AES128-GCM-SHA256 only, from TLS_FAST).
- ELF: TLSWIRE x13, TLSDIAG-T x6, BOOT x33. Map: __wrap_mbedtls_net_send @0x4202e0ec, __wrap_mbedtls_net_recv @0x4202e510.
- New logs: phase names, lengths, errno, record headers, alert bytes, ClientHello/ServerHello hex (public handshake data), HTTP status line. No keys/secrets/payload logged. Note: ClientHello hex includes client random and SNI host (non-secret).
4 Commands (NOT run):
- Flash app-only: `esptool --chip esp32s3 -p COM4 -b 460800 --before default-reset --after hard-reset write-flash --flash-mode dio --flash-size 16MB --flash-freq 80m 0x20000 f:\codecapstone\tichhopv5\xiaozhi-esp32\build\xiaozhi.bin`
- Rollback #5 (ota_0 backup first): `esptool --chip esp32s3 -p COM4 read-flash 0x20000 0x3D0000 ...\esp32-rollback\preflash6-active-ota0.bin` (ota_0 0x20000..0x3F0000 as per layout; confirm partition table); restore: `esptool ... write-flash 0x20000 preflash6-active-ota0.bin` (+ otadata 0xd000 if changed). Alternative without device read: re-flash artifact #5 xiaozhi.bin from reports\firmware-tls-fast-20261205 (hash verified present there).
- Status: BLOCKED for creating preflash6-active-ota0.bin. COM4 held by PID 18384 (python, still running); preflash6-active-ota0.bin does not exist. User must stop PID 18384 or grant permission.

Overall: items 1-3 PASS; item 4 BLOCKED (backup read needs COM4). Runtime behaviour not tested (nothing flashed).
