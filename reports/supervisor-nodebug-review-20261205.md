# Supervisor review - build #6' (MBEDTLS_DEBUG=n) - 2026-12-05
Ket luan: DUYET flash #6' (co dieu kien muc e). Chi doc; khong flash/COM4/git.

## Bang chung da doc
- reports/coder-tls-nodebug-20261205.txt; artifact xiaozhi-esp32/reports/firmware-tls-nodebug-20261205/ (MANIFEST, sdkconfig.diff, bin/elf/map).
- git diff config.diag3.json: vs HEAD co MBEDTLS_DEBUG y->n, bo DEBUG_LEVEL_INFO, them TLS_FAST_HANDSHAKE=y (dong nay da co tu #5, chua commit - khong phai thay doi moi cua #6').
- sdkconfig.diff vs #5: chi MBEDTLS_DEBUG(+DEBUG_LEVEL_*) bien mat + dong "WIRE_DIAG is not set" (WIRE_DIAG #5 cung off -> no-op).
- tester-esp-cadence-replay-20261205.md: CKE->CCS 140 ms; CCS tai ESP ~1.27 s sau SH-recv, ~1.07-1.27 s sau flight; edge FIN ~1.0 s.

## (a) Pham vi - PASS
Dung MOT thay doi TLS hieu luc (MBEDTLS_DEBUG=n). Chi profile N16R8 diag3. Khong source .cc/.h. Cert bundle/verify, cipher list, hostname, WDT, I2S_ISR_IRAM_SAFE, TX_DRAIN_PROOF khong doi. Khong tat verify/auth/WDT.

## (b) RAM/flash/audio - chap nhan
Flash -37968 B (2850576 -> 2812608), du trong partition. DIRAM 40.79% (con 202 KB); #5 khong ghi so DIRAM -> P2: Tester/Coder bo sung so DIRAM #5 (idf.py size tren artifact #5) de doi chieu, khong chan flash. Audio: khong doi I2S/codec; giam ~113 dong log/~10 KB UART trong handshake, du kien giam ~90 ms blocking. Heap runtime chua do -> do bang log heap snapshot sau boot.

## (c) Mat TLSDIAG-T - du bang chung cho quyet dinh nhi phan
Neu FAIL van con: tong thoi gian handshake, errno/SO_ERROR, verify flags, heap; cong voi Gateway/ngrok (thoi diem ServerHello gui, FIN/RST cua edge) va pcap PC neu co. Du de ket luan "debug khong phai nguyen nhan chinh". Khong du de chia pha. De xuat nho nhat (KHONG thuc hien bay gio, chi khi #6' FAIL): ghi esp_timer_get_time() vao mang tinh 8 phan tu tai cac buoc state machine (doc mbedtls_ssl_context->state sau moi lan mbedtls_ssl_handshake_step neu wrapper co, hoac ham hook san co trong esp_ssl diag patch) va IN SAU khi handshake ket thuc/fail. Khong log trong cua so. Chi N16R8, gated CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC.

## (d) Tieu chi flash #6'
PASS (ca 3): serial co tls_info version/ciphersuite + verify flags=0 khong errno 104; WSS hello/handshake app thanh cong (state chuyen sang connected, nhan hello tu server); Gateway/ngrok log ghi ket noi WS tu ESP32 + it nhat 1 frame audio/hello hai chieu. Tong handshake ghi tren serial <1.0 s tu ServerHello (hoac <~1.2 s tong tu ClientHello).
FAIL: errno 104/-0x50 hoac ngrok ghi dong ket noi truoc Finished; lap lai >=2/3 lan boot -> FAIL xac nhan.
INCONCLUSIVE: khong toi buoc TLS (WiFi/DNS/boot loi) -> khong tinh.
Du phong neu van >1.0 s: uoc luong con lai sau bo debug ~ cert parse+verify 0.2 s + ECDHE (keygen+shared) 0.32 s + SKE signature verify RSA/ECDSA ~0.1-0.2 s + CKE/CCS/Finished ~0.05 s => ~0.7-0.8 s CPU, sat nguong. Thu tu de xuat (moi buoc mot thay doi, can duyet): 1) Hang doi gioi han: kiem tra CPU freq 240 MHz va tranh tac vu nang (audio/wakeword/display) chay song song luc handshake - tri hoan khoi tao AFE/wakeword den sau connect (it thay doi nhat, khong dung TLS); 2) uu tien ECDHE-ECDSA P-256 + bat MBEDTLS_ECP_FIXED_POINT_OPTIM / HW ECC accel neu chua; 3) TLS session resumption/ticket; 4) dung LAN WSS khong qua ngrok edge (tranh timeout edge) - can PO neu thay doi kien truc expose.

## (e) Dieu kien flash/rollback
- Manager/PO cho phep flash; chi COM4 board N16R8; chi ghi ota_0/app nhu cac lan #4/#5; KHONG erase_flash/NVS.
- Truoc flash: doc lai backup preflash7 (pt/otadata/active ota0) vao reports/esp32-rollback/, doi chieu sha256 xiaozhi.bin voi MANIFEST.
- Gateway + ngrok dang chay duy nhat 1 tien trinh moi loai; bat log truoc khi reset.
- Rollback: flash lai preflash7-active-ota0.bin (hoac artifact #5) tai cung offset; neu boot loop >3 lan hoac mat audio/brownout -> rollback ngay.

## Defects
- P0: khong.
- P1: khong (chua co bang chung device; khong phai loi build).
- P2: thieu so DIRAM #5 de so sanh; heap runtime chua do; mat per-phase timing (chap nhan cho lan flash nay).
