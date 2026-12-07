# Supervisor - Flash #6 plan (2026-12-05), chỉ đọc log

Nguồn: reports/esp32-wss-20261205/flash5-boot-serial.log dòng 370-678 (BOOT 01:19:38), sdkconfig.

## 1. Trình tự handshake #5 (ms theo esp_log)
- 387357 TX ClientHello: record 164 B (không phải 194 B; 194 là con số cũ/khác offer).
- 387397-387457 RX ServerHello: rec len 67, ext total 23 B (log không liệt kê từng extension).
- 387527-387597 RX Certificate: rec len 4085 (1 record, <=4096 -> khớp MFL 2^12 nhưng chưa chứng minh server echo MFL).
- 387807 parse cert xong (0.2 s). 387837-387907 RX SKE rec len 300, sig rsa_pkcs1_sha512.
- 387987-388057 RX rec len 4 = ServerHelloDone (KHÔNG có CertificateRequest: "parse certificate request" chỉ đọc rồi "reuse previously read message").
- 388187-388507 ECDHE tính toán 0.32 s; 388527 TX CKE record 42 B => body 37 = 4+1+32 -> curve X25519 (P-256 sẽ là 75 B).
- 388667 TX CCS (6 B) -> f_send -0x0050, errno 104 (RST đã tới trong ~140 ms sau CKE).
- Server silence-wait của client: 388057 -> 388527 = ~0.47-0.54 s (<1.0 s).

## 2. Kết luận giả thuyết
- "ESP chậm > ngưỡng 1.0 s": REJECTED như nguyên nhân chính (#5 0.54 s vẫn RST).
- Lỗi cert/verify: REJECTED (verify_flags=0, server không đòi client cert).
- RST xảy ra SAU khi edge nhận CKE (hoặc trong 140 ms trước CCS): CONFIRMED vị trí; nguyên nhân OPEN.
- MFL (CONFIG_MBEDTLS_SSL_MAX_FRAGMENT_LENGTH=y, OUT_CONTENT_LEN=4096 -> ESP gửi ext max_fragment_length): OPEN, nghi vấn cao nhất về "nội dung gói" (Go crypto/tls không hỗ trợ MFL; nếu edge echo/không echo bất thường hoặc proxy L4 xử lý khác).
- CKE X25519 do PSA tạo bị edge từ chối: OPEN (edge thường gửi alert, không RST; RST gợi ý middlebox/AP hoặc edge L4).
- Đường Wi-Fi/AP/router (RST giả mạo, MSS/MTU): OPEN.

## 3. Thí nghiệm không cần flash
A. PC/Python raw socket (stdlib, không cài gói): replay ClientHello giống ESP (TLS1.2, suite 0xC02F duy nhất, SNI, MFL=4, EMS, ALPN nếu bật, groups/sigalgs theo mbedtls) qua Ethernet; xem ServerHello có echo MFL (type 1) không và edge có RST sau CKE không. Muốn hoàn tất CKE cần thư viện ECDHE: chỉ dùng nếu `cryptography` SẴN CÓ. Biến thể: có/không MFL, X25519 vs P-256.
B. Cùng test qua Wi-Fi "Quangminh" (PC nối Wi-Fi, bind IP Wi-Fi) -> phân biệt đường mạng vs nội dung gói. CẦN người dùng cho phép PC nối Wi-Fi.
C. ngrok dashboard Events/Traffic Inspector cho thời điểm ESP connect: CẦN người dùng (tài khoản).
D. pcap phía router/mirror port: CẦN quyền router.

## 4. Spec firmware #6 (cờ riêng CONFIG_AIVA_TLS_DIAG_BIO, board N16R8)
- Wrapper mbedtls_ssl_set_bio quanh send/recv của esp_tls: log ms, len, 5 B header record (type/ver/len), errno; KHÔNG log payload sau ClientHello.
- Log hex đầy đủ ClientHello (không bí mật) + danh sách extension id; parse ServerHello extensions id (echo MFL? EMS? ticket? renego?).
- Sau TX CKE và trước CCS: recv(MSG_PEEK|MSG_DONTWAIT) -> ghi nhận alert (type 21, mức/mô tả), FIN (0), RST (104) và thời điểm.
- Log mbedtls_ssl_get_ciphersuite và group (sau SKE).
- Rủi ro: log UART thêm ~10-30 ms/record, không đổi luồng; giữ log ở INFO một lần/kết nối.
- Biến thể sửa lỗi (chỉ khi A/#6 cho thấy MFL liên quan): CONFIG_MBEDTLS_SSL_MAX_FRAGMENT_LENGTH=n trong profile N16R8 (thay đổi mbedtls toàn cục của build đó; IN_CONTENT 16384 đã đủ, ảnh hưởng chỉ RAM/kích thước record). Tốt nhất làm thành build #6b riêng, không gộp với #6.

## 5. Thứ tự
1) Thí nghiệm A (không cần quyền). 2) Hỏi người dùng B/C. 3) Build #6 = chỉ chẩn đoán BIO+PEEK+ClientHello hex. 4) #6b tắt MFL chỉ khi có bằng chứng. Flash vẫn cần điều kiện đã duyệt; COM4 đang bị PID 18384 giữ.

## Bổ sung theo chỉ thị mới
A. Phân tích #5 bổ sung
- Không có dòng "TLSDIAG-T d=" -> timeline chỉ từ timestamp mbedtls (độ phân giải 10 ms, có trễ UART). CHƯA xác nhận: suite 0xC02F (TLSDIAG ghi n/a vì fail trước khi hoàn tất; suy luận gián tiếp: chỉ offer 1 suite + ServerHello parse OK -> gần chắc 0xC02F, nhưng chưa log trực tiếp), danh sách extension ServerHello (23 B), có alert hay không (không đọc socket sau CKE).
- Đã xác nhận: verify_flags=0x0; không CertificateRequest; curve X25519 (CKE 42 B); RST (errno 104, SO_ERROR=0 vì lỗi đã được tiêu thụ) phát hiện ở lần send CCS, ~140 ms sau CKE; không timeout (fail 1.6 s sau ClientHello, timeout ws chưa chạm); DNS conn_new 1.53 s (trước handshake, không ảnh hưởng).
- So #4: cùng vị trí (CCS), cùng errno; cert 1.88->0.2 s, total 3.49->1.33-1.6 s. Ngrok 4040/Gateway: không có request ~01:19:40 (TLS fail trước Upgrade).
- REJECTED: chỉ do ESP chậm >1.0 s; cert chain/verify chậm hay lỗi; từ chối cipher; DNS; auth/HTTP 403.
- OPEN: MFL ext; nội dung CKE X25519/PSA; đường Wi-Fi/AP (RST giả); hành vi edge với fingerprint ClientHello mbedtls.
B. Đối chứng WSS LAN
- Khả thi chỉ khi có domain thật + cert công khai (vd. Let's Encrypt DNS-01) chain lên CA có trong bundle DEFAULT_FULL, và DNS (công khai hoặc split) trỏ hostname về IP LAN. Cần: domain/DNS (chi phí/credential -> hỏi Project Owner), cấp cert, chạy TLS server tạm trên PC. Rủi ro: quản lý khóa riêng, thay URL WSS trên ESP (đổi cấu hình/NVS hoặc firmware -> ngoài phạm vi, chỉ báo). Không dùng self-signed/tắt verify.
- Rẻ hơn, không flash: PC replay ClientHello giống ESP qua Wi-Fi (mục 3A+3B) -> phân biệt mạng vs nội dung gói với ngrok.
C. Ràng buộc #6
- #6 = chỉ chẩn đoán (BIO wrapper, PEEK sau CKE, hex ClientHello, extension ServerHello, suite/group); không đổi thông số TLS. Không đề xuất SIZE->PERF hay đổi internal RAM (không có bằng chứng). Nếu sau đó bằng chứng chỉ MFL: #6b đổi DUY NHẤT MFL=n; tác động: RAM không tăng (IN 16384 giữ nguyên), audio không ảnh hưởng; vẫn cần trình bày trước khi áp dụng.
- Cổng trước flash: source diff, SHA256 bin, sdkconfig sinh ra (diff chỉ cờ diag), cert bundle không đổi + verify bật, cách ly N16R8, rollback read-only ota_0 #5 + otadata + PT, active partition + offset 0x20000; app-only. Vượt phạm vi -> dừng, báo.
- Không lặp thí nghiệm không có thông tin mới: ưu tiên 3A (thông tin mới về MFL/echo) trước mọi flash.
