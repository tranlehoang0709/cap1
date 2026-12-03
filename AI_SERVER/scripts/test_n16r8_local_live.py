"""Synthetic voice round trip. Playback ACKs here are simulated, not hardware proof."""
import asyncio
import json
import os
from pathlib import Path
import sys
import wave
from dotenv import load_dotenv
from piper import PiperVoice
from websockets.asyncio.client import connect

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from app.services.opus_codec import OpusCodec, PCMOpusFrames


async def main():
    load_dotenv(root / ".env.n16r8")
    models = Path(os.environ["N16R8_MODELS_DIR"])
    voice = PiperVoice.load(models / "piper/vi_VN-vais1000-medium.onnx")
    pcm = b"".join(chunk.audio_int16_bytes for chunk in voice.synthesize("Xin chào. Bạn tên là gì?"))
    encoder = PCMOpusFrames(22050, 16000, max_chunk_bytes=65536)
    packets = []
    for offset in range(0, len(pcm), 65536):
        packets.extend(encoder.feed(pcm[offset:offset + 65536]))
    packets.extend(encoder.finish())
    encoder.close()
    headers = {"Authorization": "Bearer " + os.environ["N16R8_DEVICE_TOKEN"],
               "Protocol-Version": "1", "Device-Id": "synthetic-probe", "Client-Id": "synthetic-probe"}
    codec = OpusCodec(16000, 60)
    audio = []
    async with connect(os.environ.get("N16R8_TEST_WS_URL", "ws://192.168.1.136:8002/ws/dev-robot"), additional_headers=headers,
                       proxy=None, max_size=4096) as ws:
        await ws.send(json.dumps({"type": "hello", "version": 1, "transport": "websocket",
            "features": {"aiva_half_duplex_v1": True}, "audio_params": {
                "format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60}}))
        hello = json.loads(await ws.recv())
        session = hello["session_id"]
        await ws.send(json.dumps({"type": "listen", "state": "start", "mode": "auto", "session_id": session}))
        await ws.recv()
        for packet in packets:
            await ws.send(packet)
            await asyncio.sleep(.06)
        await ws.send(json.dumps({"type": "listen", "state": "stop", "session_id": session}))
        while True:
            message = await asyncio.wait_for(ws.recv(), 120)
            if isinstance(message, bytes):
                audio.append(codec.decode(message))
                continue
            event = json.loads(message)
            print(event.get("type"), event.get("state", event.get("code", "")), flush=True)
            if event.get("type") == "tts" and event.get("state") in ("start", "stop"):
                state = event["state"]
                await ws.send(json.dumps({"type": "playback", "state": "ready" if state == "start" else "complete",
                    "session_id": session, "turn_id": event["turn_id"], "playback_id": event["playback_id"],
                    "audio_chunks": 0 if state == "start" else event["audio_chunks"]}))
                if state == "stop":
                    await asyncio.sleep(2)  # Let the server consume the completion ACK.
                    break
            if event.get("type") == "error":
                raise RuntimeError("Voice pipeline failed")
    codec.close()
    if not audio:
        raise RuntimeError("No audio output")
    path = root / ".test-artifacts/n16r8-local-reply.wav"
    path.parent.mkdir(exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"".join(audio))
    print("Synthetic voice round trip PASS; simulated playback ACK, not physical playback.")


if __name__ == "__main__":
    asyncio.run(main())
