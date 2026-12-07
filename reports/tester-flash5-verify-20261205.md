# Tester verify build #5 (TLS fast handshake), 2026-12-05
Artifacts: xiaozhi-esp32\reports\firmware-tls-fast-20261205\ (not at repo-root reports\). No flash/erase/write/Git/source change.

1 PASS (note). Recomputed SHA256 of all 13 files match MANIFEST (MANIFEST line for itself = e3b0c442... empty-file hash, cosmetic, non-matching by design). build\xiaozhi.bin = 14E2DC10...C3DB, 2849552 B = 0x2B7B10, equal to artifact. Header: magic 0xE9, 6 segs, app_desc magic 0xABCD5432, project xiaozhi, version 2.4.2, idf v6.0.2, built Dec 5 2026 00:33:42. Fits ota_0 (0x3F0000 at 0x20000, partitions\v2\16m.csv). flasher_args.json: app offset 0x20000 = xiaozhi.bin.
2 PASS. sdkconfig == artifact sdkconfig (fc no diff). Diff vs #4 artifact (firmware-tls-diag-20261204\sdkconfig): only +CONFIG_AIVA_N16R8_TLS_FAST_HANDSHAKE=y. (vs scratchpad sdkconfig.before: also +TLS_DIAGNOSTIC, since that predates #4.) Present: I2S_ISR_IRAM_SAFE=y, AIVA_I2S_TX_DRAIN_PROOF=y, ESP_TASK_WDT_EN=y, ESP_INT_WDT=y, BUNDLE_DEFAULT_FULL=y, CROSS_SIGNED_VERIFY=y, MBEDTLS_TLS_ENABLED=y, KEY_EXCHANGE_ECDHE_RSA=y, GCM_C=y, SSL_PROTO_TLS1_2=y; ESP_TLS_INSECURE not set; no SKIP_VERIFY.
3 PASS. esp_ssl.cc hash F0283FC3...F9B9 (= patches). static const int s_aiva_fast_ciphersuites[]={MBEDTLS_TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256,0} line 68 inside #if FAST_HANDSHAKE (64-69); value 0xC02F (ssl_ciphersuites.h). Assigned cfg.ciphersuites_list at line 99 in #if; crt_bundle_attach kept (line 97); no skip_common_name/INSECURE. #if/#endif balanced 16/16 (+1 #else). apply/revert on scratchpad copy (...\scratchpad\t5): APPLY OK -> F0283FC3; REVERT OK -> D37FFE4B (orig); diag.h removed. Kconfig default n, depends on N16R8 board && AIVA_DEV_VOICE. TLS_FAST only in config.diag3.json (n16r8); no other board config*.json. ELF has TLSDIAG-T, "TLS_FAST_HANDSHAKE on", "BOOT: toggle chat", "BOOT: click ignored". ESP_LOG lines reviewed: only fixed names, host, codes, hdr bytes; no token/key. Caveat: peek logs record header bytes only; cipher list applies to every EspSsl::Connect user (coder noted).
4 PASS. x509_crt_bundle (66699 B) contains "ISRG Root X1" (python -I).
5 BLOCKED. esptool (F:\ngonnguvisual\Espressif\python_env\idf6.0_py3.14_env\Scripts\esptool.exe, v5.6.0) -p COM4 chip-id: "Could not open COM4 ... Access is denied" (PID 20500 python capture holds it). Not done: chip-id, partition table, otadata, ota_0 read, preflash5-active-ota0.bin, 694e0f5e prefix check. User must pause PID 20500; then run read-only:
  esptool.exe -p COM4 -b 460800 --chip esp32s3 read-flash 0x20000 0x3F0000 reports\esp32-rollback\preflash5-active-ota0.bin (+ read-flash 0x8000 0xC00 / 0xd000 0x2000; then SHA256 of first 2847584 B must be 694e0f5e...fe5e24).
6 Planned (NOT run): pause PID 20500 first, then
  esptool.exe -p COM4 -b 460800 --chip esp32s3 write-flash 0x20000 xiaozhi-esp32\build\xiaozhi.bin
  Rollback: esptool.exe -p COM4 -b 460800 --chip esp32s3 write-flash 0x20000 reports\esp32-rollback\preflash5-active-ota0.bin (only after item 5 captured; or the #4 first 2847584 B).
  Restart serial capture immediately after flash (hard reset runs app at once). Slot ota_0 only if otadata says ota_0 active (verify in item 5).
Overall: build artifact items 1-4 PASS; item 5 BLOCKED; flash gate not satisfied until 5 completes.

## Update item 5 (coordinator follow-up)
PID 20500 CommandLine confirmed to contain cap.py. Stop-Process -Id 20500 + read-only esptool reads were DENIED by the permission system; nothing was stopped or read. Item 5 remains BLOCKED. COM4 still held by PID 20500 (not released). Final planned commands (not run): esptool.exe -p COM4 -b 460800 --chip esp32s3 write-flash 0x20000 xiaozhi-esp32\build\xiaozhi.bin ; rollback: same with reports\esp32-rollback\preflash5-active-ota0.bin (does not exist yet).

## FINAL item 5 (read-only, user approved; supersedes BLOCKED above)
COM4 free (no cap.py/esptool/monitor process). chip-id OK (MAC 68:ee:8f:4c:b5:7c). read-flash done: preflash5-pt.bin, preflash5-otadata.bin, preflash5-active-ota0.bin (4128768 B) in reports\esp32-rollback\. Device hard-reset; serial capture NOT restarted; COM4 now free.
| # | Condition | Status | Evidence |
|1| #5 hash = manifest, 2849552 B <= 0x3F0000 | PASS | 14E2DC10...C3DB |
|2| rollback full + prefix 2847584 B = #4 | PASS | full SHA256 181e5694b4d9d697622da07f94fbcbcb0154aa5216126ab187b8ef1011f13dba; prefix = 694e0f5e...fe5e24; rest all 0xFF; app_desc xiaozhi 2.4.2 Dec 4 2026 16:39:25 idf v6.0.2 |
|3| active = ota_0 | PASS | otadata sector0 seq=1 (slot (1-1)%2=0 -> ota_0), state=0x2 VALID, CRC ok; sector1 erased |
|4| partition table + otadata valid | PASS | nvs 0x9000, otadata 0xd000, phy 0xf000, ota_0 0x20000/0x3F0000, ota_1 0x410000/0x3F0000, assets 0x800000/0x800000; MD5 entry ok |
|5| COM4 free / size fits | PASS | see above |
Flash (not run, needs user approval): esptool.exe -p COM4 -b 460800 --chip esp32s3 write-flash 0x20000 xiaozhi-esp32\build\xiaozhi.bin
Rollback: esptool.exe -p COM4 -b 460800 --chip esp32s3 write-flash 0x20000 reports\esp32-rollback\preflash5-active-ota0.bin
