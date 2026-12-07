# TLS PC experiments - ngrok edge thickness-outshine-gathering.ngrok-free.dev (2026-12-04)
Pham vi: chi chan doan tu PC (openssl 3.5.9 s_client). Khong sua source/flash/ngrok/Wi-Fi. Khong in token.
PC KHONG phai diem quan sat traffic ESP -> chi la bang chung gian tiep ve phia server/edge.

sdkconfig that: TLS1.2 only (TLS1_3 khong bat), ECDHE_RSA + ECDHE_ECDSA + RSA kex, GCM + CBC, curves secp256r1/384/521/256k1/BP/Curve25519,
SSL_MAX_FRAGMENT_LENGTH=y, CLIENT_SSL_SESSION_TICKETS=y, ALPN=y, IN_CONTENT_LEN=16384, OUT_CONTENT_LEN=4096, DYNAMIC_BUFFER=y.
Suite ESP thuong luong: khong biet (log esp32-wss-20261204 khong ghi).

## T1 offer giong ESP (TLS1.2, X25519:P-256, 8 suite ECDHE GCM/CBC, -no_ticket, SNI dung, IPv4)
- ALPN none va ALPN http/1.1: edge chon TLS1.2 ECDHE-ECDSA-AES128-GCM-SHA256, ky ecdsa_secp256r1_sha256, "No ALPN negotiated" (ca khi offer http/1.1).
- Cert: *.ngrok-free.dev ECDSA P-256 (ky ECDSA-SHA384 boi LE YE1); chain 4 cert (leaf, YE1, Root YE, ISRG Root X2), PEM ~4837 byte.
- Handshake+request ~2.4 s tren PC (gom sleep 2 s cua script; khong dung de do latency).
- Khi chi offer suite RSA: edge chon ECDHE-RSA-AES128-GCM-SHA256, rsa_pss_rsae_sha256, cert RSA2048, chain 3 cert RSA (2048,2048,4096).
  -> chuoi cert phu thuoc loai suite; ESP offer ECDSA suite truoc se nhan chain ECDSA (nho hon).
## T2 GET /ws/dev-robot + Upgrade: websocket (khong token): HTTP/1.1 401 Unauthorized (edge cho qua toi agent/backend). Chi ghi status.
## T3 lap 10 lan
- Full list: 10/10 handshake xong va HTTP 401, khong reset sau ClientKeyExchange (0/10 loi).
- Offer mot suite duy nhat (10 lan moi suite): ECDHE-RSA-AES128-GCM 10/10; ECDHE-ECDSA-AES128-GCM 10/10; ECDHE-RSA-AES256-GCM-SHA384 9/10 (1 lan loi, chua phan tich nguyen nhan);
  ECDHE-RSA-AES128-SHA256 (CBC) 0/10 (edge khong ho tro CBC SHA256 -> khong nen la suite ESP dung thanh cong).
## T4 mang
- A (IPv4): 18.141.129.246, 52.220.121.212, 13.229.3.203, 18.136.148.247, 18.139.9.214. AAAA: 2406:da18:27f:c800/c801/c802::... (5 dia chi).
- IPv6 truc tiep tu PC cung TLS1.2 ECDHE-ECDSA-AES128-GCM OK, HTTP 200. IPv4 va IPv6 deu hoat dong; ESP nen IP nao: khong biet.
- ping -f: payload 1372 OK (38-40 ms); 1472 bi router 192.168.1.1 tra "needs fragmentation" => PMTU PC < 1500 (xem dong duoi cho muc tim thay).
- Tim thay: payload 1464 OK, 1472 fail => PMTU PC giua 1492 va 1499 (co the PPPoE 1492). Chuoi cert ~4.8 KB PEM (~3 KB DER) chia nhieu segment; day la duong PC, khong phai duong ESP.

## Ket luan (gian tiep)
- Edge ngrok chap nhan offer kieu ESP (TLS1.2, X25519/P-256, GCM) 10/10, khong reset sau ClientKeyExchange, WS upgrade toi duoc agent (401).
- Gia thuyet "edge tu choi/reset offer mbedTLS" khong duoc ung ho tu PC; van de nhieu kha nang nam o phia ESP (RAM/buffer, chain ECDSA ~3 KB, thoi gian/SNTP, Wi-Fi/MTU) - can log phia ESP de xac nhan.
- Luu y: edge KHONG ho tro CBC-SHA256; neu ESP chi con offer CBC thi se fail.
