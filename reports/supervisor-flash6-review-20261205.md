# Supervisor review flash #6 (TLS wire diag) - 2026-12-05 (read-only)

Verdict: DUYET CO DIEU KIEN (P1: CMakeLists ngoai pham vi -> can Project Owner xac nhan).

Evidence: coder-tls-wire-20261205.txt; git diff main/CMakeLists.txt (7 dong, trong `if(CONFIG_AIVA_N16R8_TLS_WIRE_DIAG)`);
sdkconfig.diff = 1 dong `+CONFIG_AIVA_N16R8_TLS_WIRE_DIAG=y`; Kconfig default n, depends N16R8 && AIVA_DEV_VOICE && TLS_DIAGNOSTIC;
esp_ssl_diag.h: mine() = s_active && task==s_task, PEEK = MSG_PEEK|MSG_DONTWAIT, 3 lan, delay 20 ms chi khi EAGAIN; wire::end() goi sau vong handshake.
MANIFEST xiaozhi.bin sha256 1af59ac3...8b87.

1. CMakeLists (P1 scope): thay doi hoan toan trong co; co tat -> khong co linker flag, board khac khong the bat (depends N16R8). Phuong an thay the khong sua CMake: esp_tls khong expose ssl ctx truoc handshake trong esp_tls_conn_new_async blocking (handshake chay trong cung call) -> phai dung esp_tls custom/ sua esp_tls (IDF, ngoai pham vi hon) hoac doi socket sang non-blocking (doi hanh vi, khong so sanh duoc #4/#5). --wrap la cach it xam lan nhat. Khuyen nghi: hoi PO 1 cau.
2. --wrap: ap dung toan bo link N16R8 khi co bat, nhung ngoai task dang ket noi/ngoai cua so -> pass-through (1 bien volatile + so sanh task handle, khong dang ke). OTA/HTTP khac task -> khong log. Khong ISR. Hai task cung handshake dong thoi: chi task arm duoc log; s_* khong khoa nhung chi task do ghi -> chap nhan cho diag (P2). Khong log payload sau CCS; ClientHello hex chi co random/SNI/ext cong khai, khong bi mat.
3. PEEK: khong consume (MSG_PEEK), khong block; tre toi da 40 ms truoc CCS. RST/alert van con trong socket cho recv sau. Rui ro: lam doi thoi diem CCS 40 ms -> neu server/ middlebox nhay timing thi ket qua co the khac #4/#5 (P2, ghi nhan khi so sanh). Kconfig help ghi "<=100 ms" lech voi code 40 ms (P2 doc).
4. Sua d=: hop ly (handshake nam tron trong call dau). Moc thu cong +0 ms o first send dung y nghia "ClientHello send"; dong "=> write client hello" goc bi mat - chap nhan.
5. Cach ly: chi them TLS_WIRE_DIAG=y; FAST/TLS_DIAGNOSTIC, verify/bundle/hostname/cipher/MFL, I2S_ISR_IRAM_SAFE, TX_DRAIN_PROOF, TASK_WDT, BOOT-hold giu nguyen (theo diff + bao cao Coder).
6. Flash #6: DUYET sau khi PO tra loi "Dong y sua main/CMakeLists.txt (chi them --wrap mbedtls_net_send/recv duoi co CONFIG_AIVA_N16R8_TLS_WIRE_DIAG, mac dinh tat) cho flash #6 chan doan TLS?".
Dieu kien: rollback moi (read ota0 active + otadata + pt) truoc flash, ghi sha256; xac nhan partition active; verify sha256 xiaozhi.bin = 1af59ac3...8b87; chi write_flash app (khong erase_flash/NVS); COM4 chi Coder mo; sau test giu khong commit.
