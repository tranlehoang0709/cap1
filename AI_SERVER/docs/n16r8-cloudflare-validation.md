# N16R8 Cloudflare validation

## Current follow-up: 2026-11-22

N16R8 private firmware URL now uses
`wss://hydraulic-dist-dealtime-significantly.trycloudflare.com/ws/dev-robot`.
Build and app-only COM4 flash PASS, hash verified. Existing Wi-Fi NVS retained.
Missing/invalid bearer tokens returned 403; valid token negotiated hello/Opus.

The N16R8-only Ollama adapter now uses native `/api/chat`, `think:false`,
context 2048 and up to 256 output tokens. The OpenAI-compatible request had
returned empty content after spending its token budget on reasoning. Native
Gemma4:12b returned HTTP 200 with Vietnamese content. CPU STT workers are
limited to two threads/one worker, and numerical library thread counts are
bounded only in the N16R8 runner after observed allocation failures.

Full synthetic voice round trip through the new WSS hostname PASS: STT,
Gemma4:12b, Piper, Opus and simulated playback acknowledgements. This does not
prove physical mic/speaker playback or operation on different Wi-Fi networks.
Runtime tests: 5 passed. No ST7789 source/configuration changed in this follow-up.

The sections below describe the earlier hostname and earlier failed tests.

Origin: `http://127.0.0.1:8002`; runtime `app.n16r8_local:create_app`.
Public socket: `wss://layout-atlantic-virginia-receiving.trycloudflare.com/ws/dev-robot`.

The runner disables proxy header trust. Opt-in `N16R8_TUNNEL_LOOPBACK=1`
allows the actual loopback peer used by cloudflared; bearer token validation
still runs before WebSocket accept. Forwarded client addresses do not bypass
authentication. Existing LAN admission and audio framing remain unchanged.
Private token stays in ignored `.env.n16r8` and board `local_connection.h`.

Actual checks on 2026-11-21:

- Runtime tests: 5 passed.
- Public WSS missing token: HTTP 403 before upgrade.
- Public WSS invalid token: HTTP 403 before upgrade.
- Public WSS correct token: accepted, protocol-v1 hello/Opus negotiation passed.
- Synthetic voice through WSS: FAILED provider_error; client timed out waiting
  for audio. This is not a successful AI/audio round trip.
- N16R8 WSS firmware built and app-only flash hash verified on COM4.
- Real ESP restarted, rejoined stored Wi-Fi and received 192.168.1.152.
  No wake event or physical WSS connection observed during 50-second capture;
  physical TLS/WSS, audio playback and operation on a different Wi-Fi remain
  UNCONFIRMED. Audio channel opens on the existing wake-word flow.
- cloudflared command targets port 8002, not 11434. Ollama already listens on
  `[::]:11434`; this task did not publish it through the tunnel. External
  reachability of that pre-existing listener was not verified.

Quick Tunnel hostname can change when restarted; update the private board URL
and rebuild if that happens. Prefer a fixed named tunnel for continuing use.
