"""Live Cloudflare admission probe; never print credentials."""
import asyncio
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

URL = os.environ.get("N16R8_TEST_WS_URL", "wss://hydraulic-dist-dealtime-significantly.trycloudflare.com/ws/dev-robot")

async def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env.n16r8")
    for label, token in (("missing", None), ("invalid", "invalid-token"),
                         ("valid", os.environ["N16R8_DEVICE_TOKEN"])):
        headers = {"Protocol-Version": "1"}
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            async with connect(URL, additional_headers=headers, proxy=None, open_timeout=20) as ws:
                assert label == "valid", "Unauthorized handshake accepted"
                await ws.send(json.dumps({"type":"hello","version":1,"transport":"websocket",
                    "features":{"aiva_half_duplex_v1":True},"audio_params":{
                    "format":"opus","sample_rate":16000,"channels":1,"frame_duration":60}}))
                reply = json.loads(await asyncio.wait_for(ws.recv(), 10))
                assert reply["type"] == "hello" and reply["audio_params"]["format"] == "opus"
                print("valid token: PASS WSS hello/Opus")
        except InvalidStatus as exc:
            assert label != "valid" and exc.response.status_code == 403
            print(label + " token: PASS rejected HTTP 403 before upgrade")

if __name__ == "__main__":
    asyncio.run(main())
