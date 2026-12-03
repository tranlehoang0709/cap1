"""External verification of the ngrok -> /ws/dev-robot path. Never prints the token."""
import asyncio, json, os, sys, urllib.request, urllib.error
import websockets

HOST = "thickness-outshine-gathering.ngrok-free.dev"
TOKEN = open(os.path.join(os.environ["LOCALAPPDATA"], "aiva", "dev-robot.token")).read().strip()
HELLO = {"type": "hello", "version": 1, "transport": "websocket",
         "audio_params": {"format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60},
         "features": {"aiva_half_duplex_v1": True}}


def http(method, path):
    req = urllib.request.Request(f"https://{HOST}{path}", method=method,
                                 headers={"ngrok-skip-browser-warning": "true"},
                                 data=b"{}" if method == "POST" else None)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


async def ws(path, token, label):
    headers = {"Protocol-Version": "1", "Device-Id": "verify-ext", "Client-Id": "verify-ext"}
    if token is not None:
        headers["Authorization"] = "Bearer " + token
    try:
        async with websockets.connect(f"wss://{HOST}{path}", additional_headers=headers,
                                      open_timeout=15, max_size=4096) as sock:
            await sock.send(json.dumps(HELLO))
            msg = json.loads(await asyncio.wait_for(sock.recv(), 10))
            return f"{label}: CONNECTED hello_type={msg.get('type')} session={'yes' if msg.get('session_id') else 'no'}"
    except Exception as e:  # noqa: BLE001
        return f"{label}: REJECTED {type(e).__name__} {str(e)[:80]}"


async def main():
    out = []
    for m, p in (("GET", "/health"), ("GET", "/"), ("POST", "/internal/web-chat"),
                 ("GET", "/openapi.json"), ("POST", "/ws/dev-robot"), ("GET", "/ws/dev-robot"),
                 ("GET", "/ws/robot"), ("GET", "/xiaozhi/ota/")):
        out.append(f"HTTP {m} {p}: {http(m, p)}")
    out.append(await ws("/ws/dev-robot", TOKEN, "WSS correct token"))
    out.append(await ws("/ws/dev-robot", "x" * 64, "WSS wrong token"))
    out.append(await ws("/ws/dev-robot", None, "WSS missing token"))
    out.append(await ws("/ws/robot", TOKEN, "WSS other path /ws/robot"))
    out.append(await ws("/ws/dev-echo", TOKEN, "WSS other path /ws/dev-echo"))
    print("\n".join(out))

asyncio.run(main())
