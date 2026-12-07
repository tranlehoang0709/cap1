# Preflash4 (read-only) 2026-12-04
Port COM4 (CH343) free. Only esptool read ops used (chip-id, flash-id, read-flash x3). No write/erase.
1. PASS chip: ESP32-S3, MAC 68:ee:8f:4c:b5:7c, flash mfr 68 dev 4018, 16MB quad 3.3V.
2. PASS partition table (device preflash4-pt.bin sha CE40CFE7...; build file sha 4811619C... differs in raw hash but all entries identical): nvs 0x9000/0x4000, otadata 0xd000/0x2000, phy_init 0xf000/0x1000, ota_0 0x20000/0x3f0000, ota_1 0x410000/0x3f0000, assets 0x800000/0x800000.
3. PASS otadata: entry0 seq=1 state=2 (VALID) crc valid; entry1 erased (0xFF). Active = (1-1)%2 = ota_0.
4. PASS active slot dump: reports\esp32-rollback\preflash4-active-ota0.bin, 4128768 B, SHA256 69C85727D4AC619766A9ACFD062C06BBB277E5A285CA507BA83D036F80B8AD18 (full slice; bytes after image are all 0xFF).
   app_desc: project xiaozhi, version(field) 17:13:09-ish layout: date Dec  3 2026, time 17:13:09, idf v6.0.2.
   Image-prefix SHA256: first 2838864 B = 9acc14ce7455343113db1040c1f283a477ace6900e0f9488d5c4697a0c8b3d52 => MATCHES diag #3 flash image.
   Not matching: preflash-active-ota0.bin slice (6506cfea... is full-slice hash of an older image), BOOT-hold 6ECA7294 (2847584 prefix differs: 5fcc793d...), TLS-diag 694e0f5e (xiaozhi.bin 2847584 B; not running).
   => Running firmware = diag #3 (built Dec 3 17:13:09, IDF v6.0.2), NOT boot-hold nor TLS-diag.
5. PASS NVS copy: reports\esp32-rollback\preflash4-nvs.bin, 16384 B, SHA256 93B784135FE467327E08BB3C9A2429775500681911D9165D7070F0A2910DE216. Namespace 'websocket' present (string found; contents not printed).
   Also saved preflash4-pt.bin, preflash4-otadata.bin (read copies).
6. PASS commands (not executed). Active=ota_0, so app-only to 0x20000 is effective:
   esptool.exe -p COM4 -b 460800 --chip esp32s3 write-flash 0x20000 F:\codecapstone\tichhopv5\xiaozhi-esp32\build\xiaozhi.bin
   (xiaozhi.bin 2847584 B is the TLS-diag/current build; otadata seq=1 stays pointing to ota_0, no otadata write needed.)
   Rollback app-only: esptool.exe -p COM4 -b 460800 --chip esp32s3 write-flash 0x20000 F:\codecapstone\tichhopv5\reports\esp32-rollback\preflash4-active-ota0.bin
   (If active were ota_1, writing 0x20000 would have no effect; would need writing 0x410000 or otadata rewrite - N/A here.)
