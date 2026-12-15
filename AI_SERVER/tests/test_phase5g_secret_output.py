"""Phase 5G.3: stack scripts must not echo any configured value that can carry a secret.

Detection is by value (canaries), not by variable name.
"""
from tests.test_local_stt_profile import (KEY, env_file, free_port, needs_powershell, start,
                                          status)

import pytest

CANARY = "canary7Q"
# Names that no suffix filter would recognise, plus URL and free-text fields.
OPAQUE = {name: f"{CANARY}-{index:02d}-" + "x" * 40 for index, name in enumerate((
    "LOCAL_LLM_CHAT_TOKEN", "LOCAL_LLM_SYSTEM_PROMPT", "DB_PASSWORD", "ADMIN_PASSWORD",
    "SOME_CREDENTIAL", "PRIVATE_PASSPHRASE", "AUTHORIZATION", "NGROK_AUTHTOKEN",
    "AI_SERVER_BACKEND_DEVICE_TOKEN", "AI_SERVER_BACKEND_CONFIG_TOKEN",
    "AI_SERVER_BACKEND_QUOTA_TOKEN", "AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN",
    "AI_SERVER_MEMORY_CONFIRMATION_SECRET"))}
# Secrets pasted into the wrong field: the validator rejects them and must not echo them.
MALFORMED = [
    {"LOCAL_LLM_BASE_URL": f"http://user:{CANARY}@127.0.0.1:8001/v1"},
    {"LOCAL_LLM_TIMEOUT_SECONDS": CANARY},
    {"LOCAL_LLM_CHAT_TOKEN": CANARY},
    {"LOCAL_STT_DEVICE": CANARY},
    {"LOCAL_STT_MODEL": CANARY},
    {"LOCAL_TTS_ENGINE": CANARY},
    {"AI_SERVER_BACKEND_MODE": "integrated", "AI_SERVER_BACKEND_URL": f"http://user:{CANARY}@127.0.0.1:3000"},
    {"AI_SERVER_BACKEND_MODE": CANARY},
]
GATEWAY_MALFORMED = [
    {"AI_SERVER_GATEWAY_PUBLIC_HOST": f"user:{CANARY}@example.test"},
    {"AI_SERVER_LOCAL_URL": f"http://user:{CANARY}@127.0.0.1:8002"},
    {"AI_SERVER_LOCAL_WS_URL": f"ws://user:{CANARY}@127.0.0.1:8002/ws/robot"},
    {"AI_SERVER_GATEWAY_LOCAL_DEVICE_UIDS": f"{CANARY} !"},
]


def assert_silent(result):
    output = result.stdout + result.stderr
    assert CANARY not in output and KEY not in output, output


@needs_powershell
def test_valid_configuration_and_dry_run_never_echo_values(tmp_path):
    llama, ai = free_port(), free_port()
    result = status(env_file(tmp_path, llama, **OPAQUE), llama, ai)
    assert "config: VALID" in result.stdout
    assert_silent(result)
    assert_silent(start(tmp_path, llama, env_overrides=OPAQUE))


@needs_powershell
@pytest.mark.parametrize("overrides", MALFORMED)
def test_rejected_values_are_not_echoed(tmp_path, overrides):
    llama = free_port()
    result = status(env_file(tmp_path, llama, **overrides), llama, free_port(), "-ConfigOnly")
    assert result.returncode == 2, result.stdout
    assert_silent(result)


@needs_powershell
@pytest.mark.parametrize("overrides", GATEWAY_MALFORMED)
def test_rejected_gateway_values_are_not_echoed(tmp_path, overrides):
    llama = free_port()
    result = status(env_file(tmp_path, llama, **overrides), llama, free_port(), "-ConfigOnly", "-Gateway")
    assert result.returncode == 2, result.stdout
    assert_silent(result)
