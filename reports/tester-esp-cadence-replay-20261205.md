# Replay nhip ESP (2026-12-05)
Script: C:\Users\thmze\AppData\Local\Temp\claude\s\643145035419\scratchpad\cad.py (python -I; tai dung ch.py; output cad.out cung thu muc). Edge 18.139.9.214:443, SNI thickness-outshine-gathering.ngrok-free.dev, suite 0xC02F, X25519, khong verify cert (PC), PC chi nghe, khong flash/COM4.

## 1. Do tren flash5-boot-serial.log (esp_log, phan giai 10 ms tick; sai so them vai chuc ms do UART khoa log)
| Moc | ms | Ghi chu |
| CH write / f_send 164 | 387307 / 387357 | |
| recv dau (5 B header ServerHello) | 387397 | ServerHello da co san trong buffer |
| ServerHello parsed | 387477-387487 | |
| Certificate 4085 B recv xong | 387597 | |
| SKE 300 B recv | 387907 | |
| SHD (4 B) recv | 388057 | thoi diem DOC, khong phai thoi diem toi |
| ECDHE tinh | 388187-388507 | 0.32 s |
| CKE f_send 42 B tra ve | 388527 | |
| CCS f_send = -80 (-0x50) | 388667 | CKE->CCS = 140 ms |
| TLSDIAG errno=104 | 388605 (dong ho TLSDIAG, lech ~+160 ms so voi esp_log: cung su kien FAIL esp_log 388727) | |
Ket luan do:
- Thoi diem edge GUI xong flight khong quan sat duoc tu log (khong co timestamp goi tin/TLSDIAG-T). Chi co can: SH toi ESP khong muon hon 387397.
- CKE - SH-recv-dau = 1.13 s (can TREN neu flight toi cung luc ServerHello; cert 4085 B + SKE + SHD thuc te da nam trong buffer som vi edge gui 1 burst - PC thay SHD toi trong vai chuc ms). CKE - SHD-doc = 0.47 s (can DUOI, vo nghia vat ly vi SHD toi truoc khi doc).
- Vay con so 1.10-1.16 s cua Supervisor: PHU HOP o can tren (1.13 s) nhung la can tren; khoang hop ly ~0.93-1.13 s (gia dinh flight toi trong <=200 ms sau SH). Khong xac dinh duoc chinh xac hon 0.1-0.2 s. QUAN TRONG: moc moi theo cadence la CCS(+Finished) tai ESP = 388667 -> 1.27 s sau SH-recv; CCS vao toi edge sau CKE +0.14 s => ~1.07-1.27 s sau flight.
- Con so 1.10-1.16 la do CKE; moc quyet dinh thuc ra la CCS/Finished (xem 2), tuc ~1.07-1.27 s.

## 2. Ket qua replay (moi muc x5, delay tinh tu luc PC nhan xong SHD; CCS+Finished gui CKE+0.14 s)
| delay CKE | CCS tai | ket qua 5/5 |
| 0.30 | 0.44 | Chap nhan: edge tra CCS (rec 0x14) ~0.50 s sau SHD. Khong FIN/RST/alert |
| 0.54 | 0.68 | Chap nhan: CCS server ~0.72-0.75 s. Khong FIN/RST/alert |
| 0.90 | 1.04 | FIN tu edge o 0.998-0.999 s sau SHD, tuc SAU khi CKE da gui (0.90) va TRUOC khi PC gui CCS (1.04). Khong alert, khong RST (khong gui tiep sau FIN) |
| 1.12 | (khong toi) | FIN o 0.997-0.999 s sau SHD, TRUOC khi gui CKE. Khong alert, khong RST |
Ket luan: GIA THUYET DUOC XAC NHAN theo dang chinh xac hon: edge dong bang FIN o ~1.00 s (+-0.003 s, rat deu = timer co dinh) tinh tu luc ket thuc flight server, nhung timer KHONG duoc CKE reset/thoa man; handshake phai xong phan CCS+Finished truoc 1.0 s. CKE o 0.90 s van bi dong (CCS du kien 1.04 s). Dieu kien "CKE cham >~1 s" can sua thanh "CCS/Finished phai toi truoc ~1.0 s sau flight" (CKE tai 0.90 van fail). ESP: CKE ~0.93-1.13 s, CCS ~1.07-1.27 s -> fail kha thi; thoi diem FIN la 1.0 s nen RST/errno 104 tren ESP khop (send CCS sau FIN -> RST).
Mo hinh nay khop #4 va #5 (dung >1 s), khong nhat thiet co CKE>1 s.

## 3. Chua chay / han che
- Chua thu delay 0.60-0.86 s de xac dinh ranh gioi CCS (<1.0 s hay CKE<1.0 s kem CCS): khong lam, chi cac muc yeu cau. Co the suy ra chi tu 0.54 (CCS 0.68 OK) va 0.90 (CCS 1.04 fail); chua tach duoc "CKE" vs "CCS" bang cach gui CCS som sat CKE.
- PC tren Ethernet, RTT PC khac ESP/Wi-Fi; moc 0 la luc PC nhan SHD, edge gui xong som hon (~RTT/2). FIN ~1.00 s co the la 1.0 s tinh tu luc edge nhan CH hoac gui flight, chua phan biet (sai so < 0.1 s).
- Cert khong verify (chi PC). Khong pcap. Khong thu edge IP khac.
