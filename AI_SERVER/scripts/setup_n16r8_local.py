"""Download local voice assets and create private N16R8 credentials once."""
import json
import secrets
import sys
from pathlib import Path
import urllib.request
from huggingface_hub import snapshot_download

root = Path(__file__).resolve().parents[2]
assets = root / "xiaozhi-esp32/.cache/n16r8-models"
assets.mkdir(parents=True, exist_ok=True)
snapshot_download("Systran/faster-whisper-small", cache_dir=assets / "whisper",
                  allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.txt", "preprocessor_config.json"])
piper = assets / "piper"
piper.mkdir(exist_ok=True)
for filename in ("vi_VN-vais1000-medium.onnx", "vi_VN-vais1000-medium.onnx.json"):
    target = piper / filename
    if not target.exists():
        urllib.request.urlretrieve("https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/vais1000/medium/" + filename, target)
private = root / "AI_SERVER/.env.n16r8"
if not private.exists():
    private.write_text("N16R8_DEVICE_TOKEN=" + secrets.token_urlsafe(32) +
        "\nN16R8_ALLOWED_NETWORK=192.168.1.0/24\nN16R8_MODELS_DIR=" + assets.as_posix() + "\n", encoding="utf-8")
from dotenv import dotenv_values
token = dotenv_values(private)["N16R8_DEVICE_TOKEN"]
board = root / "xiaozhi-esp32/main/boards/custom/esp32-s3-n16r8"
(board / "local_connection.h").write_text('#pragma once\n#define N16R8_LOCAL_URL "ws://192.168.1.136:8002/ws/dev-robot"\n#define N16R8_LOCAL_TOKEN ' + json.dumps(token) + '\n', encoding="utf-8")
config = json.loads((board / "config.json").read_text(encoding="utf-8"))
config["builds"] = [{"name": config["type"] + "-local", "sdkconfig_append": [
    "CONFIG_BOARD_TYPE_ESP32_S3_N16R8_TFT_INMP441_MAX98357A=y",
    "CONFIG_AIVA_DEV_VOICE=y", "CONFIG_AIVA_I2S_TX_DRAIN_PROOF=y",
    "CONFIG_LANGUAGE_VI_VN=y", 
    "CONFIG_USE_CUSTOM_WAKE_WORD=y", 'CONFIG_CUSTOM_WAKE_WORD="hello"',
    'CONFIG_CUSTOM_WAKE_WORD_DISPLAY="hello"',
    "CONFIG_SR_MN_EN_MULTINET5_SINGLE_RECOGNITION_QUANT8=y"]}]
(board / "config.local.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
print("Local models and private device profile ready; credentials were not printed.")
