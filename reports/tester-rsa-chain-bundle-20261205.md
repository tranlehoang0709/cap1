# RSA chain / bundle / sdkconfig analysis (read-only, 2026-12-05)
1. Edge RSA chain (TLS1.2, ECDHE-RSA-AES128-GCM-SHA256 accepted; server key RSA 2048):
 - [0] CN=*.ngrok-free.dev; issuer LE YR1; serial 05048CC3188AEE63B97BDA12B9587983C243; RSA2048 sha256WithRSA; 2026-11-24..2027-02-22; SHA256 D4:58:60:53:64:7A:22:24:59:D2:6C:EC:49:ED:F6:8B:FF:DA:1E:77:0C:44:A7:C6:84:F4:A9:BA:0E:09:99:C8
 - [1] LE YR1; issuer ISRG Root YR; serial A20253F15F2691C05DC1CE13B9BCCA4E; RSA2048 sha256WithRSA; 2025-09-03..2028-09-02; SHA256 13:94:96:34:D9:9C:D6:FD:6A:A8:0B:C0:34:FE:FA:CC:EB:19:69:FE:EF:98:65:86:71:3E:CD:BB:05:75:8D:3F
 - [2] ISRG Root YR (cross-signed, NOT self-signed); issuer ISRG Root X1; serial F24B6D17F9D9AD7CB1C9FEA78782699F; RSA4096 sha256WithRSA; 2026-05-13..2032-09-02; SHA256 07:26:39:D0:B1:40:D5:BF:FA:E1:6A:D9:C3:F6:CC:60:86:04:06:21:F5:1E:E6:1A:6D:46:A8:91:5C:07:CF:76
 - Unsent anchor = ISRG Root X1 (issuer of last cert).
2. Bundle: sdkconfig CERTIFICATE_BUNDLE=y, DEFAULT_FULL, MAX_CERTS=200, CROSS_SIGNED_VERIFY=y, no custom CA. Decoded build/esp-idf/mbedtls/x509_crt_bundle: 144 certs; ISRG-matching entries: ISRG Root X1 (RSA4096 key, 550B) and ISRG Root X2 (120B). ISRG Root YR itself is NOT in bundle (only as cross-signed cert sent by server).
 => RSA chain anchors on ISRG Root X1: PRESENT -> verifiable with current bundle (X1 signs the sent YR cert; last cert's issuer found by bundle callback). ECDSA chain anchors on X2: present. Not executed on ESP: this is static bundle analysis; real verify needs on-device test.
3. PC openssl speed (reference ratio only, not ESP): ECDSA P-256 verify 15240/s (65.6us); RSA2048 verify 63459/s (15.8us); RSA4096 verify 16812/s (59.5us). Per-op RSA2048 ~4.2x faster than ECDSA verify, RSA4096 ~1.1x faster. RSA chain = 3 cert verifies (2048,4096,4096 keys) + SKE RSA2048 verify; ECDSA chain = 4 certs + ECDSA SKE. On ESP32-S3 software ECDSA is much slower relatively while RSA public op uses HW MPI (HARDWARE_MPI=y), so the gain should be larger than PC ratio; ECDHE keygen/shared secret (ECP) stays the same in both.
4. sdkconfig levers (current -> effect):
 - CPU_FREQ 240 MHz (max already).
 - ECP_NIST_OPTIM=y (good). ECP_FIXED_POINT_OPTIM NOT set -> enabling speeds ECDH keygen/ECDSA verify of fixed base (small RAM cost); candidate.
 - HARDWARE_MPI/AES/SHA=y (note: no hardware ECC for S3). MPI_USE_INTERRUPT=y (minor latency overhead).
 - MBEDTLS_COMPILER_OPTIMIZATION_SIZE=y -> switching to PERF may speed bignum/ECP notably; strong candidate.
 - EXTERNAL_MEM_ALLOC=y (mbedtls heap in PSRAM, octal 80 MHz, SPIRAM_USE_MALLOC, ALWAYSINTERNAL=2048, reserve 98304): bignum on PSRAM is slower; candidate = internal mem for mbedtls (RAM permitting). DYNAMIC_BUFFER=y adds malloc/free churn per record (minor).
 - Cache 32KB I/64B-line D; SPIRAM_FETCH_INSTRUCTIONS/XIP not set.
 - MBEDTLS_DEBUG=y level 2 (INFO) -> logging cost during handshake (UART); candidate to disable. SELF_TEST=y (no handshake effect, size only).
 - ECDSA_DETERMINISTIC=y affects signing only; no verify effect. HW RSA DS peripheral y (irrelevant client).
 - WiFi PS: no CONFIG-level lever found (STA_DISCONNECTED_PM_ENABLE=y); runtime esp_wifi_set_ps(WIFI_PS_NONE) is relevant for latency, FREERTOS_HZ=100.
Conclusion: RSA chain is verifiable with current bundle (anchor ISRG Root X1 present). Levers worth trying in order: offer only ECDHE-RSA; PERF optimization instead of SIZE; mbedtls internal memory; disable mbedtls debug; ECP_FIXED_POINT_OPTIM; WIFI_PS_NONE.
