# Tester pre-flash #6 - 2026-12-05
Read-only on board (esptool read-flash/flash-id only). No write/erase, no source edit, no NVS, no git.
Tool: F:\ngonnguvisual\Espressif\python_env\idf6.0_py3.14_env\Scripts\esptool.exe (v5.6.0)

1 Re-check build: PASS
- Get-FileHash xiaozhi-esp32\build\xiaozhi.bin = 1AF59AC30B975663219F50BD2BD9290066044ADD0CB805FF195D7E178B5C8B87 (2853664 B); artifact reports\firmware-tls-wire-20261205\xiaozhi.bin same hash.
- Compare-Object sdkconfig #5 (firmware-tls-fast-20261205) vs #6 (firmware-tls-wire-20261205): only `+CONFIG_AIVA_N16R8_TLS_WIRE_DIAG=y`.
- #6 sdkconfig: `# CONFIG_ESP_TLS_INSECURE is not set`, BUNDLE_DEFAULT_FULL=y, CROSS_SIGNED_VERIFY=y; no SKIP_VERIFY match.

2 Board identity: PASS
- `esptool --chip esp32s3 -p COM4 -b 460800 flash-id`: ESP32-S3 (QFN56) rev v0.2, Wi-Fi/BT5, PSRAM 8MB (AP_3v3), MAC 68:ee:8f:4c:b5:7c (matches earlier chip-id.txt), flash mfr 68 dev 4018, detected 16MB, quad, 3.3V.

3 Rollback #5 read-only: PASS
- PT 0x8000 (4096 B) -> preflash6-pt.bin sha256 CE40CFE7...A23D. Entries: nvs 0x9000/0x4000, otadata 0xd000/0x2000, phy_init 0xf000, ota_0 0x20000/0x3f0000, ota_1 0x410000/0x3f0000, assets 0x800000/0x800000. Identical to preflash5-pt.bin.
- otadata 0xd000 (8192 B) -> preflash6-otadata.bin sha256 8BA3B110...91A3. seq0=1, seq1=0xFFFFFFFF -> active = ota_0 (app offset 0x20000). Identical to preflash5-otadata.bin.
- ota_0 0x20000 len 0x3F0000 (4128768 B) -> preflash6-active-ota0.bin full sha256 D84FD0CD...7A48.
- Compare to artifact #5 xiaozhi.bin (xiaozhi-esp32\reports\firmware-tls-fast-20261205, 2849552 B): sha256 of first 2849552 B of ota_0 = 14E2DC10FC74E72EAD8FD6DAFF2F97968A3F6DFBA10329D782D1ECB64086C3DB == bin #5 sha 14E2DC10...C3DB. MATCH: device runs binary #5.
- (preflash5-active-ota0.bin full sha 181E5694... differs, as expected: it captured #4 pre-state.)

4 Commands (NOT run)
- Flash #6 app-only: `esptool --chip esp32s3 -p COM4 -b 460800 --before default-reset --after hard-reset write-flash --flash-mode dio --flash-size 16MB --flash-freq 80m 0x20000 f:\codecapstone\tichhopv5\xiaozhi-esp32\build\xiaozhi.bin`
- Rollback to #5 (from device backup): `esptool --chip esp32s3 -p COM4 -b 460800 write-flash 0x20000 f:\codecapstone\tichhopv5\reports\esp32-rollback\preflash6-active-ota0.bin` (add `0xd000 ...\preflash6-otadata.bin` only if otadata changed). Equivalent: write 0x20000 xiaozhi-esp32\reports\firmware-tls-fast-20261205\xiaozhi.bin.

COM4 released (each esptool call exited with hard reset; no process left holding it). Overall: all items PASS; runtime behaviour of #6 not tested.
