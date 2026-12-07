# Supervisor review - TLS diag build (2026-12-04), chi doc

Ket luan: CHAP NHAN DUNG cho flash #4 (dieu kien ben duoi). Khong P0. 2 P1, 3 P2.

1. Co lap co (OK). Moi them moi cua Coder nam trong `#if CONFIG_AIVA_N16R8_TLS_DIAGNOSTIC`, cac #if can bang.
   Ngoai le duy nhat ngoai #if: `#include "esp_ssl_diag.h"` o esp_ssl.cc (header chi co sdkconfig.h + #if -> rong khi tat) - vo hai.
   Bien static/extern "C" probe nam trong #if. Kconfig `depends on BOARD_TYPE_ESP32_S3_N16R8... && AIVA_DEV_VOICE` -> board khac khong the bat.
   Cac hunk ngoai #if trong board .cc (esp_timer.h, local_time_sync, BOOT hold) va websocket_protocol.cc (TimePolicy) la thay doi co san cua user (boot-hold/time), khong phai cua diag.
   P2: chua build lai voi co tat (Coder tu nhan) -> chi la suy luan tinh.
2. managed_components (P1). esp_ssl.cc bi sua + file moi esp_ssl_diag.h trong 78__esp-ml307 (hash khoa trong dependencies.lock b364afdf...).
   Component manager co the bao "modified on disk"/tai lai -> mat thay doi, build khong tai lap. De xuat (chi de xuat, can Owner duyet vi lien quan Git):
   (a) luu patch `patches/esp-ml307-tls-diag.patch` + script ap dung/kiem tra trong repo; hoac (b) copy component vao `components/esp-ml307` (local override) chi cho ban diag. Sau dieu tra: go bo, khoi phuc ban goc.
3. Connect async (OK). Da doi chieu IDF v6.0.2 esp_tls.c:581-610: sync = vong lap esp_tls_low_level_conn, async = mot lan goi cung ham; cfg.non_block=false va timeout_ms=0
   -> socket van blocking sau connect (esp_tls.c:472), khong WANT_READ/WRITE, khong timeout moi. Khac biet: mat dong "Failed to open new connection" (P2) va them ESP_LOG giua cac buoc (vai ms UART, MBEDTLS_DEBUG da bat san). Khong che -0x0050.
4. Lead close kep/peek:
   - Close kep trong Disconnect (close(fd) roi esp_tls_conn_destroy) la loi that cua vendor (fd co the bi tai su dung) nhung CHI xay ra sau khi Connect thanh cong (Disconnect goi tu ~EspSsl). Loi cu -0x0050 xay ra TRONG handshake (truoc ClientChangeCipherSpec, ~3.3 s sau ClientHello, ~208422 ms) -> luc do chua co ssl_receive task, khong co Disconnect cua chinh ket noi nay.
   - Timeout 10 s o web_socket.cc:180/198 chi bat dau sau khi TLS xong -> khong the gay reset 3.3 s.
   - Connect chay tren main loop (ContinueOpenAudioChannel); caller CloseAudioChannel qua Schedule/main loop (application.cc ~450, 1132, 1812, ResetProtocol) khong xen duoc. Chi Reboot (1715), upgrade (1738), callback AEC (1873) chay task khac - chua co bang chung kich hoat luc do. BOOT click goi ToggleChatState -> Schedule (main loop).
   - Peek MSG_PEEK|MSG_DONTWAIT chi o EspSsl::Send -> KHONG kich hoat cho loi trong handshake (P2: gioi han, khong sai).
   => Gia thuyet "fd bi task khac dong" it kha nang cho loi cu; log moi se xac nhan/bac bo (Disconnect()/CloseAudioChannel co task+caller_pc).
5. Gia tri chan doan: phan biet duoc: (i) dong cuc bo/task khac (log Disconnect/CloseAudioChannel truoc failure), (ii) Wi-Fi (STA_DISCONNECTED reason, BEACON_TIMEOUT, LOST_IP, rssi, ps), (iii) TCP vs TLS stage, (iv) SO_ERROR/errno luc that bai (ECONNRESET=peer/ngrok RST). Kem mbedTLS INFO (alert).
   Thieu (P1, nen them neu re): chua phan biet RST tu peer vs lwIP abort cuc bo (ERR_ABRT do het pbuf/heap) - ca hai deu ra ECONNRESET. Them: snap heap da co; nen bat `CONFIG_LWIP_DEBUG` khong can - thay vao do so khop timestamp voi ngrok/AI_SERVER log va (neu co) pcap tren PC. Khong bat buoc truoc flash.
6. Bi mat: kiem tra tung ESP_LOG moi - chi host/port (khong URL/query/token), state, ret/errno, fd, heap, rssi/ps, con tro, dong status HTTP <=47 byte cua phan hoi upgrade (khong headers). Khong log token/mat khau/key. OK.

Khuyen nghi: DUNG ban nay cho flash #4 (SHA256 694e0f5e...), dieu kien: Owner/Manager cho phep flash nhu quy trinh; ghi log serial day du + log ngrok/AI_SERVER cung khung gio; khong erase_flash/NVS. Sau dieu tra, xu ly P1 muc 2 truoc moi build chinh thuc.
