# ClientHello replay tu PC (2026-12-05)
Script: C:\Users\thmze\AppData\Local\Temp\claude\s\975923514974\scratchpad\ch.py (python -I, cryptography 51.0.0 co san, khong cai goi). Edge 18.139.9.214:443, SNI thickness-outshine-gathering.ngrok-free.dev, suite chi 0xC02F, X25519, handshake day du (khong verify cert), gui CKE(42B record)+CCS+Finished AES128-GCM. Moi bien the x5.
Do dai ClientHello record dung duoc: a=143, b=138, c=151, d=146 B (khong khop dung 164 B cua ESP; thu tu/danh sach extension mbedtls khong doi chieu byte-by-byte, chi xap xi).
Bien the: a=MFL(4096,code4), b=khong MFL, c=MFL+session_ticket+EMS, d=khong MFL+ticket+EMS.
Ket qua (5/5 moi bien the, giong nhau):
- Server KHONG echo max_fragment_length o ca a,c (ext server: a/b [11,0]; c/d [35,23,11,0]).
- Record server: ServerHello 54/62, Certificate 4085, SKE 300, SHD 4 -> khop so lieu ESP (4085/300); khong chia record theo MFL (4085>1 fragment 4096 vua OK).
- Sau CKE+CCS+Finished: a,b server tra CCS (rec20) ~43 ms; c,d tra NewSessionTicket (rec22,133B) ~43 ms => handshake duoc CHAP NHAN. Khong RST, khong FIN, khong alert (type 21) o bat ky lan nao.
Ket luan: MFL la nguyen nhan phan ung khac cua edge = REJECTED (a vs b, c vs d: hanh vi y het). Edge khong reset khi nhan CKE/CCS tu ban dung kich thuoc/noi dung tuong tu, ca khi 4085B Certificate.
Gia thuyet con lai: ECONNRESET ~140 ms sau CKE xuat phat tu duong Wi-Fi/AP/NAT/modem (gap goi ghi CCS/Finished tu ESP, hoac mbedtls ghi CCS khi gui lien tiep ngay sau CKE), khong do noi dung ClientHello. De xac nhan: chay cung ESP qua Ethernet/hotspot khac, hoac pcap phia AP; lien quan toi tai/RAM ESP (cert 4085B + ghi) cung nen loai tru. Chua lam: dung ClientHello dung 164 B byte-by-byte, kiem tra qua IP edge khac (chi dung 18.139.9.214).
