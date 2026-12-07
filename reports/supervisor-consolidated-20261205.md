# Supervisor - Bao cao hop nhat sau flash #5 (2026-12-05, chi doc)

Nguon da doi chieu truc tiep: esp32-wss-20261205/flash5-boot-serial.log (dong 355-678), xiaozhi-esp32/sdkconfig,
managed_components/78__esp-ml307/src/esp/esp_ssl.cc, firmware-tls-*/sdkconfig, cac bao cao supervisor-flash6-plan/review,
tester-flash5-boot-analysis/verify, tester-clienthello-replay, tester-slow-client-tls, tester-flash6-verify, coder-tls-wire,
tester-audio-path-trace, tester-alert-ogg-pcm, supervisor-audio-baseline, esp32-wss-20261204 (flash3/flash4).
Khong sua source, khong flash, khong mo COM4, khong Git.

## TOM TAT PHAT HIEN MOI (P1 - sua ket luan cu cua chinh Supervisor)
Ket luan "ESP cham > 1.0 s: REJECTED" trong supervisor-flash6-plan va tester-flash5-boot-analysis la SAI PHEP DO:
khoang im lang 0.54 s duoc tinh tu luc ESP *doc xong* ServerHelloDone, trong khi phep thu slow-client tren PC chung minh
dong ho cua edge bat dau tu luc edge *gui* ca flight ServerHello..Done (+0.04 s sau ClientHello, gui mot lan).
Tinh lai tren log #5:
- ClientHello gui xong 387337; ESP bat dau doc ServerHello 387407 (flight da toi, ~387370-387400).
- CKE f_send tra 42 tai 388527 => CKE roi ESP ~1.10-1.16 s sau khi edge gui flight. Nguong edge do tren PC: 1.00 s (OK 0.95, FIN 1.04).
- Mo hinh: edge FIN o ~flight+1.04 s (~388410-388440) TRUOC khi CKE toi -> CKE den socket da dong -> edge tra RST ->
  lan send CCS 388667 (~140 ms sau) nhan ECONNRESET (errno 104, -0x0050). Khop day du vi tri, errno va do tre 140 ms.
- Nguyen nhan cham chinh: CONFIG_MBEDTLS_DEBUG=y, LEVEL_INFO (=2) + UART console 115200 baud, LOG_DEFAULT_LEVEL=3.
  Tu dong 420 (parse server hello) toi dong 644 (write CCS) log co 113 dong mbedtls, ~10.3 KB ky tu. 115200 baud ~ 11.5 KB/s
  => ~0.85-0.9 s chi de day log qua UART (ESP_LOG chan khi FIFO day). Thoi gian tinh toan thuc (cert ~0.2 s, ECDHE ~0.32 s) da nam
  trong 1.0 s neu khong co log. Cung cau hinh debug co trong sdkconfig artifact #4 va #5; flash3/4 log cung day mbedtls INFO.
- Day la SUY LUAN dinh luong, chua do bang thiet bi; nhung la giai thich duy nhat phu hop ca 4 nguon (log ESP, slow-client PC,
  replay PC chap nhan handshake, ngrok/Gateway khong thay request).

## A. Phan tich #5
1. Timeline: KHONG co dong "TLSDIAG-T d=" (hook chua cai vi handshake chay tron trong lan goi esp_tls_conn_new_async dau,
   socket blocking - coder-tls-wire giai thich). Timeline chi tu timestamp mbedtls (do phan giai 10 ms, da gom tre UART).
   387307 => write CH; 387337 CH 164 B; 387407-387487 ServerHello (ext 23 B); 387527-387807 Certificate 4085 B (parse+verify ~0.2-0.26 s);
   ~387837-387957 SKE 300 B rsa_pkcs1_sha512; 388007-388077 doc record 4 B = ServerHelloDone (trong buoc "parse certificate request");
   388097-388127 SHD "reuse previously read message"; 388157 "skip write certificate"; 388187-388507 ECDHE 0.32 s; 388527 CKE 42 B (X25519);
   388637 => write CCS; f_send -0x50; TLSDIAG 388595/388605 FAILED errno=104.
2. CertificateRequest: KHONG co. tester-flash5-boot-analysis ghi "CertificateRequest also received" la SAI (P2 tai lieu):
   record 4 B la SHD, va mbedtls "skip write certificate" xac nhan server khong yeu cau client cert.
3. Cipher 0xC02F: SUY LUAN, chua xac nhan truc tiep (TLSDIAG ciphersuite=n/a). Co so: chi offer 1 suite (FAST on), ServerHello parse OK,
   SKE ky RSA, CKE 42 B => ECDHE-RSA + X25519. Gan chac, nhung khong co dong log suite.
4. Verify cert: verify_flags=0x0 (verified OK), bundle DEFAULT_FULL, hostname verify giu nguyen. Khong phai loi cert.
5. So voi #4: cung vi tri (CCS), cung -0x0050/0x801a/WS 32794. #4 tong 3.49 s, #5 1.33 s (mbedtls) / 1.60 s (TLSDIAG).
   #5 nhanh hon ~2.2 s nhung van vuot nguong ~0.1-0.16 s.
6. errno/SO_ERROR/alert/lifecycle: errno 104, SO_ERROR 0 (loi da bi tieu thu boi send), esp_err 0x801a. Khong doc socket sau CKE
   nen khong co du lieu alert/FIN truc tiep tu ESP. Socket dong trong esp-tls failure path (main task).
7. Timeout: khong cham timeout nao (fail 1.6 s sau CH; ws Connect FAILED 1687 ms). DNS conn_new 1.53 s truoc handshake, khong lien quan
   (edge tinh tu ServerHello, phep "pre" delay tren PC OK).
8. Gateway + ngrok cung thoi diem (~01:19:40): ngrok 4040 khong co request moi (moi nhat 00:25:53, 403 tu probe PC);
   dev_gateway khong co dong dev-robot cho ESP. => fail o TLS, truoc HTTP Upgrade/auth. (Gia dinh dong ho may chu = dong ho serial.)
9. Wi-Fi: khong co disconnect, RSSI -39/-41, ps=0; heap noi 122 KB, largest 94 KB -> khong co dau hieu het RAM.

### Bang gia thuyet sau #5
| Gia thuyet | Trang thai | Bang chung |
|---|---|---|
| Edge dong do client cham CKE > 1.0 s sau server flight | OPEN - DAN DAU (truoc day ghi REJECTED nham) | CKE ~1.10-1.16 s sau flight; slow-client PC: FIN 1.04 s moi lan; RST khi ghi sau FIN; 140 ms CKE->CCS |
| Log mbedtls INFO qua UART 115200 la phan lon do tre | OPEN - dinh luong manh | ~10.3 KB log giua ServerHello va CCS = ~0.9 s UART |
| MFL extension | REJECTED | Replay PC a/b, c/d: edge khong echo MFL, hanh vi giong het, handshake chap nhan |
| Noi dung ClientHello / fingerprint mbedtls | REJECTED phan lon (chua byte-by-byte 164 B) | Replay 143-151 B, cung suite/X25519: chap nhan |
| CKE X25519/PSA bi edge tu choi | YEU (OPEN thap) | Edge chap nhan X25519 tu PC; tu choi noi dung se la alert, khong phai FIN/RST theo thoi gian |
| Cert/verify, cipher bi tu choi, DNS, auth/403 | REJECTED | verify 0x0; ServerHello OK; fail truoc Upgrade |
| CertificateRequest/client cert | REJECTED | "skip write certificate" |
| RST gia tu Wi-Fi/AP/NAT | OPEN thap | Khong can de giai thich; chi can xet neu ban #6 nhanh < 1 s van fail |
| Het RAM/timeout | REJECTED | heap on dinh, khong timeout |

## B. Phep thu doi chung WSS LAN
- Dieu kien hop le (cert hop le + hostname ma firmware tin): can domain that, cert cong khai chain toi CA trong DEFAULT_FULL,
  DNS tro hostname ve IP LAN, TLS server tam tren PC, va ESP phai doi URL WSS (NVS/firmware/cau hinh) -> VUOT PHAM VI
  (chi phi/credential/domain, doi cau hinh ESP). Chi la phuong an, CAN Project Owner neu muon. Khong WS, khong self-signed, khong tat verify.
- Theo bang chung moi, phep thu LAN KHONG con can thiet de ra quyet dinh: no se thanh cong vi khong co nguong 1 s cua ngrok edge,
  nhung khong noi gi them ve ngrok.
- Phep thu khong flash, gia tri cao (khong can quyen them, PC Ethernet hien tai): mo rong slow.py/ch.py de tai tao DUNG nhip ESP:
  gui CKE tai flight+1.12 s, roi CCS tai +0.14 s; ghi nhan FIN o +1.04 s, va recv/send sau do tra RST (ECONNRESET) hay khong.
  Neu ra ECONNRESET o lan ghi CCS => tai tao 1:1 loi ESP. Them diem 0.90 s (phai OK).
- Can quyen Project Owner: (1) PC noi Wi-Fi "Quangminh"/hotspot de chay cung script (chi can neu ban #6 nhanh van fail);
  (2) ngrok dashboard Traffic Inspector/Events (tai khoan) - TLS fail truoc HTTP nen gan nhu chac khong hien gi; uu tien thap;
  (3) pcap router - khong can luc nay.

## C. Chon firmware #6
- Build #6 hien tai (TLS wire diag, sha256 1af59ac3...8b87): KHONG con la lua chon thong tin cao nhat.
  * No GIU nguyen mbedtls debug INFO va THEM log (hex ClientHello ~330 ky tu x2, dong TLSWIRE moi send/recv, ServerHello ext) TRUOC CKE
    -> day CKE muon hon nua (>1.2 s) -> gan chac lai fail o CCS. Thong tin moi duy nhat: PEEK thay FIN/RST sau CKE va dong suite. Gia tri co,
    nhung la xac nhan, khong sua; va phan PEEK co the duoc tai tao tren PC (muc B) khong can flash.
  * PEEK 40 ms nam SAU CKE, nen khong anh huong nguong 1 s (quyet dinh o CKE); chi lui CCS <=40 ms -> rui ro timing P2, khong doi ket qua.
  * Van con P1 chua dong: CMakeLists --wrap can PO xac nhan.
- De xuat #6 thay the, MOT thay doi duy nhat, dua tren bang chung #5: tat log debug mbedtls trong build N16R8 diag:
  CONFIG_MBEDTLS_DEBUG=n (hoac giu DEBUG nhung CONFIG_MBEDTLS_DEBUG_LEVEL_WARN; chon 1). Giu TLS_FAST, TLS_DIAGNOSTIC (dong tom tat FAILED/OK
  + errno/verify_flags it dong), verify/bundle/hostname/auth/MFL/I2S khong doi. Khong cham SIZE/PERF, IN/OUT_CONTENT_LEN, internal RAM.
  * Tac dong RAM/flash: giam (bot code/chuoi debug); audio: khong anh huong (con giam tai CPU/UART trong luc TLS).
  * Ky vong: flight->CKE ~0.25-0.35 s (cert 0.2 + ECDHE 0.32 tinh toan, mot phan song song I/O) < 1.0 s.
  * Tieu chi: PASS neu "handshake OK" + HTTP 101 tren ngrok/Gateway; neu van -0x0050 o CCS -> gia thuyet thoi gian bi bac bo,
    luc do moi chay #6 wire diag (tren nen debug tat) + PC qua Wi-Fi (can quyen).
  * Luu y: neu chi giu TLSDIAG mark co chon loc thi phai bao dam khong in moi record; muc tieu < ~20 dong log trong handshake.
  * Lam rollback + gate nhu cu (preflash6 read, sha256, app-only 0x20000, khong erase/NVS). Sua sdkconfig/Kconfig profile = thay doi
    cau hinh firmware -> can Manager trinh PO; PO da duyet co dieu kien flash #6 nhung chua duyet noi dung nay.

## D. Am thanh (doc lap TLS)
Da doi chieu: asset exclamation.ogg sach (peak 74%, khong clip/DC/pop, tonal); Opus 16 kHz/60 ms = codec 16 kHz, khong resample;
Write() int16*(v/100)^2*65536 -> int32, khong tran o moi volume; I2S Philips 32-bit slot, MONO LEFT (phat ca 2 kenh), bit_shift; DMA 6x240 = 90 ms,
auto_clear -> underrun phat 0 (im, khong lap); 1 Write = 60 ms -> du phong ~30 ms; tick 10 ms; enable 16 s = timeout 15 s + tick 1 s (giai thich xong);
tre Alert->enable 610 ms ~ flush SPI 2 MHz man hinh (suy luan).
REJECTED: asset ban, sai rate/resample, tran so hoc, DMA lap buffer, "16 s do asset". OPEN: underrun do CPU (H5 - UART log mbedtls cung
chiem CPU/I/O luc alert phat ngay sau TLS fail), nhieu tuong quan TX-enable (H6, 3/3 episode, mic peak 0.33-0.36 FS khi TX bat khong du lieu),
16-bit vs 32-bit slot so voi bai test cu, volume NVS chua doc, pop bat/tat clock.
Khong can flash: nghe scratchpad out_vol70_top16.wav tren PC; doc datasheet MAX98357A (32-bit Philips, SD/GAIN) doi chieu - khong doi pinout;
quan sat bang mat day SD/GAIN. Sau khi #6 (debug tat) chay: so sanh nghe alert -> neu re giam => ung ho H5 mien phi.
Can flash (chi de xuat, rieng TLS, khong gop): log thoi gian moi Write/blocking i2s_channel_write va dem queue rong; ton sine qua Write();
TX enable khong du lieu voi mic tat de tach H6; dem on_sent tre khi Wi-Fi/TFT ban. Khong de xuat doi gain/pinout/phan cung.

## Khuyen nghi buoc tiep theo nho nhat
1. (Khong flash, khong can quyen) Tester chay replay PC nhip ESP: CKE tai flight+1.12 s, CCS +0.14 s, va doi chung 0.90 s;
   ghi FIN/RST/errno. Ky vong ECONNRESET o CCS khi 1.12 s.
2. Neu tai tao duoc: Manager trinh PO flash #6' = chi CONFIG_MBEDTLS_DEBUG=n (hoac LEVEL_WARN) tren profile N16R8, thay cho build wire diag;
   Coder build, Tester gate (sdkconfig diff 1 dong muc tieu, verify/bundle khong doi, rollback). Gac build 1af59ac3 va cau hoi CMakeLists.
3. Am thanh: chua flash rieng; nghe lai sau #6'.
