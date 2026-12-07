# Slow-client TLS experiment vs ngrok edge (PC only, 2026-12-05)

Script: C:\Users\thmze\AppData\Local\Temp\claude\s\975923514974\scratchpad\slow.py (python -I). Raw: ec.txt, rsa.txt, ec2.txt, rsa2.txt in the same dir.
Method: local TCP proxy -> edge IPv4:443 (thickness-outshine-gathering.ngrok-free.dev). ClientHello and server->client forwarded immediately; every later client->server chunk held D s ("post"), or ClientHello held D s ("pre"). openssl s_client -tls1_2 -groups X25519:P-256 -no_ticket, sending GET /ws/dev-robot Upgrade (no token). 3 runs per point, ECDSA and RSA cipher.

## Result (times from ClientHello at proxy)
Edge sends full ServerHello..Done flight at +0.04 s (all cases).
| D (post) | ECDSA | RSA |
|---|---|---|
| 0, 0.3, 0.6, 0.8, 0.9, 0.95 | handshake OK 3/3 (HTTP 403 returned) | OK 3/3 |
| 1.0 (earlier run), 1.1, 2, 3 | FAIL 3/3, server FIN at +1.04 s | FAIL 3/3, FIN +1.04 s |
D=3.5/4/5/8 not run (plan changed once the constant 1.04 s FIN was seen; D=3 already identical, no variation).
FIN, not RST, was visible at proxy (recv returned b""), edge closed first, client had sent nothing after ClientHello.
"pre" (ClientHello delayed 0.5/1/2 s): OK 3/3 each, both ciphers; edge timer starts at ServerHello flight, not at TCP connect.

## Conclusion
- YES, there is a time threshold: edge closes the connection if the client does not send ClientKeyExchange within ~1.0 s after the server hello flight (OK at 0.95 s, closed at 1.0 s; closing at +1.04 s = flight +1.00 s). Same for ECDSA and RSA suites.
- ESP silent ~3.2 s (CKE sent at +3.2 s) is far ABOVE the threshold (~3x). The edge would have closed at ~+1.04 s; ESP only noticed on the write at +3.24 s (-0x0050, ECONNRESET), which is consistent with the log (the peer had already closed ~2 s earlier).
- Hypothesis "edge resets because client is slow" is CONFIRMED. Fix direction (not applied): cut client time between ServerHello and CKE below ~1 s (ESP cert-chain parse ~1.9 s is the cost: avoid parsing/verifying the large chain before sending CKE, e.g. smaller chain / ECDSA-only, higher CPU freq, or skip/lighter verify, or bypass ngrok edge with a local/direct TLS endpoint).
- Caveat: "post" delays each later chunk, so total silence >= D; the threshold is on first silence after the server flight, which is what ESP exhibits. No source/ngrok/Gateway/ESP changes made. No token used.
