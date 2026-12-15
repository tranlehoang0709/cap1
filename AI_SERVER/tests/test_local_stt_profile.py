"""Hardware runtime profiles: STT settings, ENV templates and local stack scripts.

Offline only: fake model factory and fake loopback HTTP servers, no llama-server.
"""
import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from dotenv import dotenv_values
from pydantic import ValidationError

from app.clients.local import stt as stt_module
from app.clients.local.stt import LocalSTTAdapter
from app.core.local_stt_config import LocalSTTSettings
from app.core.runtime_config import LocalLLMSettings

ROOT = Path(__file__).resolve().parents[1]
START = ROOT / "scripts" / "start_local_stack.ps1"
STATUS = ROOT / "scripts" / "status_local_stack.ps1"
POWERSHELL = shutil.which("powershell") if os.name == "nt" else None
needs_powershell = pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell required")
KEY = "unit-test-key-do-not-print"
CHAT_TOKEN = "unit-test-chat-token-do-not-print-" + "x" * 20


@pytest.fixture(autouse=True)
def clean_local_environment(monkeypatch):
    for name in list(os.environ):
        if name.upper().startswith("LOCAL_"):
            monkeypatch.delenv(name)


def settings_from_template(monkeypatch, filename):
    values = dotenv_values(ROOT / filename)
    for name, value in values.items():
        if name.startswith("LOCAL_STT_"):
            monkeypatch.setenv(name, value)
    return values, LocalSTTSettings()


def test_default_profile_remains_nvidia_cuda_float16():
    settings = LocalSTTSettings()
    assert (settings.device, settings.compute_type) == ("cuda", "float16")


@pytest.mark.parametrize("device,compute", [
    ("cuda", "float16"), ("cuda", "int8_float16"), ("cpu", "int8")])
def test_supported_combinations(device, compute):
    settings = LocalSTTSettings(device=device, compute_type=compute)
    assert (settings.device, settings.compute_type) == (device, compute)


@pytest.mark.parametrize("device,compute", [
    ("cpu", "float16"), ("cpu", "int8_float16"), ("cuda", "int8")])
def test_incompatible_combinations_are_rejected_with_reason(device, compute):
    with pytest.raises(ValidationError, match=f"LOCAL_STT_DEVICE={device} requires"):
        LocalSTTSettings(device=device, compute_type=compute)


@pytest.mark.parametrize("values", [
    {"device": "xpu"}, {"device": "auto"}, {"compute_type": "float32"},
    {"device": "cpu"},  # no silent compute type substitution
])
def test_unknown_or_incomplete_selection_is_rejected(values):
    with pytest.raises(ValidationError):
        LocalSTTSettings(**values)


def test_environment_selects_cpu_int8_and_keeps_pcm_limit(monkeypatch):
    monkeypatch.setenv("LOCAL_STT_DEVICE", "cpu")
    monkeypatch.setenv("LOCAL_STT_COMPUTE_TYPE", "int8")
    settings = LocalSTTSettings()
    assert settings.pcm_input_limit_bytes == min(5_000_000, 120 * 16000 * 2)
    assert LocalSTTSettings(max_duration_seconds=1).pcm_input_limit_bytes == 32000


def test_vad_silence_loads_from_environment_but_stays_fixed(monkeypatch):
    monkeypatch.setenv("LOCAL_STT_VAD_MIN_SILENCE_MS", "2000")
    assert LocalSTTSettings().vad_min_silence_ms == 2000
    monkeypatch.setenv("LOCAL_STT_VAD_MIN_SILENCE_MS", "1500")
    with pytest.raises(ValidationError):
        LocalSTTSettings()


def test_client_passes_cpu_int8_to_model_factory_offline():
    stt_module._models.clear()
    calls = []
    adapter = LocalSTTAdapter(LocalSTTSettings(device="cpu", compute_type="int8"),
                              model_factory=lambda *args, **kwargs: calls.append(kwargs) or object())
    asyncio.run(adapter.load())
    stt_module._models.clear()
    assert calls[0]["device"] == "cpu" and calls[0]["compute_type"] == "int8"
    assert calls[0]["local_files_only"] is True


def test_intel_template(monkeypatch):
    values, settings = settings_from_template(monkeypatch, ".env.local.intel_b580.example")
    assert (settings.device, settings.compute_type) == ("cpu", "int8")
    assert LocalLLMSettings(base_url=values["LOCAL_LLM_BASE_URL"]).base_url.endswith(":8001/v1")
    for name, value in values.items():
        if name.endswith(("_KEY", "_TOKEN", "_SECRET")):
            assert not value, name
    assert "LOCAL_LLM_MAX_OUTPUT_TOKENS" not in values
    # Phase 5G.2B: made explicit without changing the effective defaults.
    assert values["LOCAL_LLM_MAX_CONTEXT_TOKENS"] == "8192"
    assert values["LOCAL_NATIVE_TOOL_CHOICE"] == "required"
    assert values["LOCAL_NATIVE_TOOLS_ENABLED"] == "true"
    assert values["CALENDAR_VOICE_WRITES_ENABLED"] == "false"


def test_nvidia_template_still_selects_cuda(monkeypatch):
    _, settings = settings_from_template(monkeypatch, ".env.local.example")
    assert (settings.device, settings.compute_type) == ("cuda", "float16")


# --- PowerShell scripts -------------------------------------------------------

def powershell(*arguments):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("LOCAL_", "AI_SERVER_"))}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           *map(str, arguments)], capture_output=True, text=True, env=env, timeout=90)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def fake_server(routes):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            code, body = routes.get(self.path, (404, {}))
            payload = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()


def llama_routes(model="gemma-4-test", health=200):
    return {"/health": (health, {}), "/v1/models": (200, {"data": [{"id": model}]})}


def ready_body(status):
    part = {"status": status}
    return {"status": status, "runtime": "local", "llama_server": part, "stt": part, "tts": part,
            "chat_auth": status}


def env_file(tmp_path, llama_port, **overrides):
    values = {"LOCAL_LLM_BASE_URL": f"http://127.0.0.1:{llama_port}/v1", "LOCAL_LLM_API_KEY": KEY,
              "LOCAL_LLM_CHAT_TOKEN": CHAT_TOKEN,
              "LOCAL_STT_DEVICE": "cpu", "LOCAL_STT_COMPUTE_TYPE": "int8",
              "AI_SERVER_BACKEND_MODE": "development-mock", **overrides}
    path = tmp_path / "env.test"
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items() if v is not None), encoding="ascii")
    return path


def status(path, llama_port, ai_port, *extra):
    return powershell("-File", STATUS, "-LlamaPort", llama_port, "-AiPort", ai_port,
                      "-Python", sys.executable, "-EnvFile", path, *extra)


@needs_powershell
@pytest.mark.parametrize("script", [START, STATUS], ids=["start", "status"])
def test_powershell_syntax(script):
    command = ("$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile("
               f"'{script}',[ref]$null,[ref]$e); $e; exit $e.Count")
    result = powershell("-Command", command)
    assert result.returncode == 0, result.stdout


@needs_powershell
def test_scripts_never_stop_processes_or_expose_llama():
    source = START.read_text(encoding="ascii") + STATUS.read_text(encoding="ascii")
    for forbidden in ("Stop-Process", "taskkill", "0.0.0.0", "F:\\ngrok", "C:\\Users\\", "F:\\"):
        assert forbidden not in source


@needs_powershell
def test_status_unavailable(tmp_path):
    llama, ai = free_port(), free_port()
    result = status(env_file(tmp_path, llama), llama, ai)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "config: VALID" in result.stdout
    assert result.stdout.count("port_listening=False") >= 2
    assert "ai-server-local: process_running=" in result.stdout


@needs_powershell
def test_status_distinguishes_loading_loaded_and_ready(tmp_path):
    openapi = (200, {"info": {"title": "AIVA-IoT AI Server"}, "paths": {"/local/chat": {}}})
    with fake_server(llama_routes(health=503)) as llama, \
            fake_server({"/openapi.json": openapi, "/ready": (503, ready_body("NOT_READY"))}) as ai:
        result = status(env_file(tmp_path, llama), llama, ai, "-Deep")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "health_ready=False model='' state=PORT_LISTENING" in result.stdout
    assert "llm=NOT_READY" in result.stdout and "voice_ready=False" in result.stdout
    with fake_server(llama_routes()) as llama, \
            fake_server({"/openapi.json": openapi, "/ready": (200, ready_body("READY"))}) as ai:
        result = status(env_file(tmp_path, llama), llama, ai, "-Deep")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "state=MODEL_LOADED" in result.stdout and "voice_ready=True state=HEALTH_READY" in result.stdout
    assert KEY not in result.stdout + result.stderr


@needs_powershell
def test_status_invalid_configuration(tmp_path):
    llama, ai = free_port(), free_port()
    path = env_file(tmp_path, llama, LOCAL_STT_COMPUTE_TYPE="float16",
                    AI_SERVER_BACKEND_MODE="integrated")
    result = status(path, llama, ai, "-ConfigOnly")
    assert result.returncode == 2, result.stdout + result.stderr
    assert "LOCAL_STT_DEVICE=cpu requires" in result.stdout
    assert "BackendSettings" in result.stdout
    assert KEY not in result.stdout + result.stderr


def start(tmp_path, llama_port, *, key_in_file=KEY, alias="gemma-4-test", env_overrides=None, extra=()):
    for name in ("llama-server.exe", "model.gguf"):
        (tmp_path / name).write_text("not executable", encoding="ascii")
    (tmp_path / "keys.txt").write_text(key_in_file + "\n", encoding="ascii")
    return powershell("-File", START, "-LlamaExe", tmp_path / "llama-server.exe",
                      "-ModelPath", tmp_path / "model.gguf", "-ModelAlias", alias,
                      "-ApiKeyFile", tmp_path / "keys.txt", "-LlamaPort", llama_port,
                      "-Python", sys.executable, "-LogDir", tmp_path / "logs",
                      "-EnvFile", env_file(tmp_path, llama_port, **(env_overrides or {})), "-DryRun", *extra)


def port_busy(port):
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) == 0


needs_free_ai_port = pytest.mark.skipif(port_busy(8002), reason="Port 8002 is in use")


@needs_powershell
@needs_free_ai_port
def test_start_dry_run_plans_loopback_vulkan_launch(tmp_path):
    result = start(tmp_path, free_port())
    assert result.returncode == 0, result.stdout + result.stderr
    output = result.stdout.replace("\r", "").replace("\n", "")
    for expected in ("--alias gemma-4-test", "--host 127.0.0.1", "-c 8192", "-ngl 999", "--jinja"):
        assert expected in output
    assert " -np " not in output and KEY not in output
    assert not (tmp_path / "logs").exists()


@needs_powershell
@needs_free_ai_port
def test_start_does_not_duplicate_a_ready_llama(tmp_path):
    with fake_server(llama_routes()) as llama:
        result = start(tmp_path, llama)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "already ready" in result.stdout and "DRY RUN: " + str(tmp_path) not in result.stdout


@needs_powershell
def test_start_refuses_port_owned_by_another_model(tmp_path):
    with fake_server(llama_routes(model="other-model")) as llama:
        result = start(tmp_path, llama)
        assert port_busy(llama), "the running service must be left alone"
    assert result.returncode != 0
    assert "Nothing was stopped" in result.stderr


@needs_powershell
@pytest.mark.parametrize("kwargs", [
    {"key_in_file": "some-other-key"},
    {"env_overrides": {"LOCAL_STT_COMPUTE_TYPE": "float16"}},
], ids=["key-mismatch", "invalid-stt"])
def test_start_fails_closed_before_launching(tmp_path, kwargs):
    result = start(tmp_path, free_port(), **kwargs)
    assert result.returncode != 0
    assert "nothing was started" in result.stderr.lower()
    assert KEY not in result.stdout + result.stderr


def planned(result):
    return (result.stdout + result.stderr).replace("\r", "").replace("\n", "")


@needs_powershell
@needs_free_ai_port
@pytest.mark.parametrize("mode", ["auto", "on", "off"])
def test_start_passes_flash_attention_only_when_asked(tmp_path, mode):
    result = start(tmp_path, free_port(), extra=("-FlashAttention", mode))
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"-fa {mode}" in planned(result)


@needs_powershell
@needs_free_ai_port
def test_start_default_has_no_flash_attention_or_parallel(tmp_path):
    output = planned(start(tmp_path, free_port()))
    assert "DRY RUN" in output and " -fa " not in output and " -np " not in output


@needs_powershell
def test_start_rejects_unknown_flash_attention(tmp_path):
    result = start(tmp_path, free_port(), extra=("-FlashAttention", "fast"))
    assert result.returncode != 0 and "FlashAttention" in result.stderr
    assert "DRY RUN" not in result.stdout and not (tmp_path / "logs").exists()


@needs_powershell
@needs_free_ai_port
@pytest.mark.parametrize("context", [8192, 16384])
def test_start_benchmark_profiles(tmp_path, context):
    result = start(tmp_path, free_port(),
                   extra=("-ContextSize", context, "-Parallel", 1, "-GpuLayers", 999))
    assert result.returncode == 0, result.stdout + result.stderr
    output = planned(result)
    for expected in (f"-c {context}", "-np 1", "-ngl 999"):
        assert expected in output
    assert KEY not in output and CHAT_TOKEN not in output


@needs_powershell
@pytest.mark.parametrize("overrides,message", [
    ({"LOCAL_LLM_CHAT_TOKEN": ""}, "chat_token"),
    ({"LOCAL_LLM_CHAT_TOKEN": None}, "LOCAL_LLM_CHAT_TOKEN: required"),
    ({"LOCAL_LLM_CHAT_TOKEN": "short-secret-value"}, "chat_token"),
    ({"AI_SERVER_BACKEND_MODE": "integrated"}, "BackendSettings"),
], ids=["empty-token", "missing-token", "short-token", "missing-backend"])
def test_preflight_fails_before_anything_starts(tmp_path, overrides, message):
    llama, ai = free_port(), free_port()
    started = time.monotonic()
    result = start(tmp_path, llama, env_overrides=overrides)
    assert time.monotonic() - started < 60
    assert result.returncode != 0 and "nothing was started" in result.stderr.lower()
    assert message in result.stdout and "config: CONFIG_INVALID" in result.stdout
    assert "DRY RUN" not in result.stdout and not (tmp_path / "logs").exists()
    for secret in (KEY, CHAT_TOKEN, "short-secret-value"):
        assert secret not in result.stdout + result.stderr
    checked = status(env_file(tmp_path, llama, **overrides), llama, ai)
    assert checked.returncode == 2 and "config: CONFIG_INVALID" in checked.stdout


@needs_powershell
def test_passive_status_separates_valid_configuration_from_readiness(tmp_path):
    requested = []

    class Routes(dict):
        def get(self, path, default=None):
            requested.append(path)
            return super().get(path, default)

    openapi = (200, {"info": {"title": "AIVA-IoT AI Server"}, "paths": {"/local/chat": {}}})
    with fake_server(llama_routes()) as llama, fake_server(Routes({"/openapi.json": openapi})) as ai:
        result = status(env_file(tmp_path, llama), llama, ai)
    output = result.stdout
    assert "config: VALID (settings only, not runtime readiness)" in output
    assert "runtime: voice readiness NOT_CHECKED" in output
    # /ready and /health load STT/TTS; the default status must not call them.
    assert requested == ["/openapi.json"]
    assert KEY not in output + result.stderr and CHAT_TOKEN not in output + result.stderr
